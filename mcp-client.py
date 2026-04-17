"""
mcp-client.py
----------------
Thin CLI wrapper around the LangGraph weather agent.

The heavy lifting (tool loop, structured output, summarizer) now lives
entirely inside weather_agent.py.  This file is just:
  1. A chat REPL that calls the agent for each query.
  2. An optional fallback bare-MCP mode (no LLM) for debugging tools.

Usage:
    # Agent mode – uses weather_agent.py
    python mcp-client.py

Dependencies:
    pip install mcp openai python-dotenv langchain-mcp-adapters
"""

import asyncio
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Agent mode
# ---------------------------------------------------------------------------

async def agent_chat_loop() -> None:
    """Interactive REPL backed by the full LangGraph weather agent."""
    # Import here so the file is still runnable in bare-MCP mode
    # even if langchain-mcp-adapters isn't installed.
    from weather_agent import run as agent_run

    print("\nWeather Agent (LangGraph + MCP)")
    print("Type your query or 'quit' to exit.\n")

    while True:
        try:
            query = input("Query: ").strip()
            if not query:
                continue
            if query.lower() == "quit":
                break
            response = await agent_run(query)
            print(f"\n{response}\n")
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"\nError: {e}\n")

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main() -> None:
        await agent_chat_loop()


if __name__ == "__main__":
    asyncio.run(main())