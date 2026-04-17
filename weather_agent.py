"""
weather_agent.py
----------------
LangGraph agent that loads its tools dynamically from the MCP server
via langchain-mcp-adapters.  The summarizer node produces a structured
WeatherBriefing using Pydantic.

Usage:
    python weather_agent.py "What's the weather in Berlin and Tokyo?"

Dependencies:
    uv add langchain-mcp-adapters langgraph langchain langchain-openai \
                python-dotenv pydantic requests
"""

import asyncio
import os
import sys
from typing import List, Literal

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field

# langchain-mcp-adapters turns MCP tools into LangChain-compatible tools
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class WeatherBriefing(BaseModel):
    summary: str = Field(
        description="A warm, professional summary of the weather. Use a helpful assistant tone."
    )
    detailed_reports: List[str] = Field(
        description=(
            "One string per city. MUST include EVERY data point: "
            "Temperature, Feels like, Humidity, Cloud cover, Weather code, "
            "Wind, Precipitation, and Status. Use emojis for readability."
        )
    )
    suggestions: str = Field(
        description="Practical advice based on the exact weather conditions."
    )


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

model = init_chat_model(
    model=os.getenv("LLM_MODEL_ID"),
    model_provider="openai",
    base_url=os.getenv("LLM_BASE_URL"),
    api_key=os.getenv("LLM_API_KEY"),
)

SUMMARIZER_PROMPT = """
You are a thoughtful, humorous, and life-loving yet extremely precise weather assistant.
Format the tool data into a briefing. Answer in English.

RULES for 'detailed_reports':
1. NEVER drop any numeric data provided by the tool.
2. Format each city's report strictly like this example:
   " [City Name]
     emp: X°C (Feels like Y°C)
     Humidity: Z% |  Clouds: W%
     Wind: V km/h |  Precip: U mm
     Status: [Day/Night status]"

Maintain a warm tone in 'summary' and 'suggestions', but be ruthless about
data completeness in 'detailed_reports'.

Task: Write a greeting of ~120-150 characters. Requirements:
1. Like chatting with an old friend – warm and humorous.
2. Nighttime → warm and comforting; daytime → full of energy.
3. Based on cloud cover, mention if there will be sunshine.

Enter the main text directly; no tags or metadata.
"""


# ---------------------------------------------------------------------------
# Graph builder  (called after MCP tools are resolved)
# ---------------------------------------------------------------------------

def build_graph(tools: list):
    """Compile a LangGraph StateGraph using the provided MCP tools."""

    bound_model = model.bind_tools(tools)
    structured_llm = model.with_structured_output(WeatherBriefing)

    def chatbot_node(state: MessagesState):
        return {"messages": [bound_model.invoke(state["messages"])]}

    def summarizer_node(state: MessagesState):
        response: WeatherBriefing = structured_llm.invoke(
            state["messages"] + [("system", SUMMARIZER_PROMPT)]
        )
        content = (
            f"{response.summary}\n\n"
            + "\n\n".join(response.detailed_reports)
            + f"\n\n{response.suggestions}"
        )
        return {"messages": [AIMessage(content=content)]}

    def should_continue(state: MessagesState) -> Literal["tools", "summarizer"]:
        last = state["messages"][-1]
        return "tools" if last.tool_calls else "summarizer"

    workflow = StateGraph(MessagesState)
    workflow.add_node("chatbot", chatbot_node)
    workflow.add_node("tools", ToolNode(tools))
    workflow.add_node("summarizer", summarizer_node)

    workflow.add_edge(START, "chatbot")
    workflow.add_conditional_edges("chatbot", should_continue)
    workflow.add_edge("tools", "chatbot")
    workflow.add_edge("summarizer", END)

    return workflow.compile()


# ---------------------------------------------------------------------------
# Async entry point
# ---------------------------------------------------------------------------

async def run(query: str) -> str:
    """Connect to the MCP server, build the agent, invoke it, return output."""
    mcp_client = MultiServerMCPClient(
        {
            "weather": {
                # Adjust the path to wherever weather-mcp-server.py lives
                "command": "python",
                "args": ["mcp-server.py"],
                "transport": "stdio",
            }
        }
    )
    tools = await mcp_client.get_tools()
    agent = build_graph(tools)
    result = await agent.ainvoke({"messages": [("user", query)]})
    return result["messages"][-1].content


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "What's the weather like in Halle?"
    print(asyncio.run(run(query)))