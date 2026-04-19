"""
weather_agent.py
----------------
LangGraph agent that loads its tools dynamically from the MCP server
via langchain-mcp-adapters.

Harness changes (Meta-Harness arXiv:2603.28052):
  1. System prompt injected into chatbot_node — workflow + format rules are
     established before the first LLM call, not deferred to a summarizer.
  2. summarizer_node removed — chatbot already has all tool data in context,
     a second structured-output LLM call was redundant and doubled cost.
  3. error_node added — guards against infinite tool-call loops by counting
     steps in state; forces a graceful exit after MAX_TOOL_CALLS iterations.
     (Paper §A.2: agents burning 30-40 extra steps re-verifying a solved task.)

Usage:
    python weather_agent.py "What's the weather in Berlin and Tokyo?"

Dependencies:
    uv add langchain-mcp-adapters langgraph langchain langchain-openai \
                python-dotenv requests typing-extensions
"""

import asyncio
import os
import sys
from typing import Annotated, Literal

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from typing_extensions import TypedDict

# langchain-mcp-adapters turns MCP tools into LangChain-compatible tools
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

MAX_TOOL_CALLS = 10  # hard ceiling on tool-call iterations per query

class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    tool_call_count: int  # incremented each time we enter tools node


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

model = init_chat_model(
    model=os.getenv("LLM_MODEL_ID"),
    model_provider="openai",
    base_url=os.getenv("LLM_BASE_URL"),
    api_key=os.getenv("LLM_API_KEY"),
)

SYSTEM_PROMPT = """You are a thoughtful, humorous, and life-loving yet extremely precise weather assistant.

WORKFLOW (follow strictly):
1. Always call search_location first to get coordinates for any city name.
2. Then call get_weather with the returned lat/lon.
3. After all tool calls are done, write the final briefing directly — no extra commentary.

OUTPUT FORMAT — use this exact structure for every city:
  🌍 [City Name], [Country]
  🌡️  Temp: X°C (Feels like Y°C)
  💧 Humidity: Z% | ☁️  Clouds: W%
  💨 Wind: V km/h | 🌧️  Precip: U mm
  ⏰ Status: [Day/Night status and time until next event]

TONE RULES:
- Opening line (~120-150 chars): warm and humorous, like texting an old friend.
  Nighttime → cozy and comforting. Daytime → energetic.
  Mention sunshine based on cloud cover.
- Closing suggestions: practical advice grounded in the actual numbers.
- NEVER drop any numeric value returned by a tool.
"""


# ---------------------------------------------------------------------------
# Graph builder  (called after MCP tools are resolved)
# ---------------------------------------------------------------------------

def build_graph(tools: list, checkpointer=None):
    """Compile a LangGraph StateGraph using the provided MCP tools."""

    bound_model = model.bind_tools(tools)

    def chatbot_node(state: AgentState):
        # Inject system prompt on the very first call (Meta-Harness §B.3:
        # bootstrap context before the first LLM turn).
        messages = state["messages"]
        if not any(isinstance(m, SystemMessage) for m in messages):
            messages = [SystemMessage(content=SYSTEM_PROMPT)] + list(messages)
        return {"messages": [bound_model.invoke(messages)]}

    async def tools_node_with_count(state: AgentState):
        # Delegate actual execution to ToolNode, then increment the counter.
        tool_executor = ToolNode(tools)
        result = await tool_executor.ainvoke(state)
        return {
            **result,
            "tool_call_count": state.get("tool_call_count", 0) + 1,
        }

    def error_node(state: AgentState):
        # Reached when the agent exceeds MAX_TOOL_CALLS.
        # Inject a forced-stop message so the chatbot writes a graceful reply
        # with whatever data it has, rather than looping further.
        return {
            "messages": [
                AIMessage(
                    content=(
                        f"[Loop guard] Stopped after {MAX_TOOL_CALLS} tool calls. "
                        "Please summarise the weather data collected so far and "
                        "apologise briefly for any missing cities."
                    )
                )
            ]
        }

    def should_continue(state: AgentState) -> Literal["tools", "error", "__end__"]:
        last = state["messages"][-1]
        if not last.tool_calls:
            return "__end__"
        if state.get("tool_call_count", 0) >= MAX_TOOL_CALLS:
            return "error"
        return "tools"

    workflow = StateGraph(AgentState)
    workflow.add_node("chatbot", chatbot_node)
    workflow.add_node("tools", tools_node_with_count)
    workflow.add_node("error", error_node)

    workflow.add_edge(START, "chatbot")
    workflow.add_conditional_edges("chatbot", should_continue)
    workflow.add_edge("tools", "chatbot")
    workflow.add_edge("error", "chatbot")  # let chatbot write the graceful reply

    return workflow.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------------------
# Async entry point
# ---------------------------------------------------------------------------

async def run(query: str) -> str:
    """Connect to the MCP server, build the agent, invoke it, return output."""
    mcp_client = MultiServerMCPClient(
        {
            "weather": {
                "command": "python",
                "args": ["mcp-server.py"],
                "transport": "stdio",
            }
        }
    )
    tools = await mcp_client.get_tools()
    async with AsyncSqliteSaver.from_conn_string("weather_memory.db") as checkpointer:
        agent = build_graph(tools, checkpointer=checkpointer)
        config = {"configurable": {"thread_id": "session"}}
        result = await agent.ainvoke(
            {"messages": [("user", query)], "tool_call_count": 0}, config
        )
        return result["messages"][-1].content


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "What's the weather like in Halle?"
    print(asyncio.run(run(query)))