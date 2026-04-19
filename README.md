# weather-mcp

A weather assistant built with the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) and [LangGraph](https://langchain-ai.github.io/langgraph/). The MCP server exposes geocoding and weather tools; the LangGraph agent calls those tools and returns a human-friendly briefing.

## Architecture

```
mcp-client.py  →  weather_agent.py (LangGraph)  →  mcp-server.py (FastMCP)
                        ↑                                  ↑
                   LLM (OpenAI-compatible)          open-meteo.com API
```

- **`mcp-server.py`** — FastMCP server with two tools:
  - `search_location` — geocodes a city name to lat/lon via [Open-Meteo Geocoding API](https://open-meteo.com/en/docs/geocoding-api)
  - `get_weather` — fetches current conditions (temperature, humidity, wind, precipitation, day/night status, etc.) via [Open-Meteo Forecast API](https://open-meteo.com/en/docs)
- **`weather_agent.py`** — LangGraph agent that connects to the MCP server via `langchain-mcp-adapters` and runs a tool-calling loop. The graph has three nodes:
  - `chatbot` — calls the LLM with a system prompt that enforces the workflow and output format
  - `tools` — executes MCP tool calls and increments a step counter
  - `error` — loop guard: fires after `MAX_TOOL_CALLS` (10) iterations and instructs the LLM to summarise whatever data it has collected so far
  
  Conversation history is persisted across queries via an `AsyncSqliteSaver` checkpointer (`weather_memory.db`).
- **`mcp-client.py`** — Interactive CLI REPL that calls the agent for each query.

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv) (recommended) or pip
- An OpenAI-compatible LLM endpoint

## Setup

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd weather-mcp

# 2. Install dependencies
uv sync
# or: pip install -e .

# 3. Configure environment variables
cp .env.example .env   # then edit .env
```

Create a `.env` file with:

```env
LLM_MODEL_ID=gpt-4o        # or any OpenAI-compatible model ID
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-...
```

## Usage

### Interactive chat

```bash
python mcp-client.py
```

```
Weather Agent (LangGraph + MCP)
Type your query or 'quit' to exit.

Query: What's the weather in Berlin and Tokyo?
```

### Direct agent call

```bash
python weather_agent.py "What's the weather in Shanghai?"
```

### Run the MCP server standalone (for debugging)

```bash
python mcp-server.py
```

## Example output

```
Hey there! Berlin is wrapped in grey clouds while Tokyo is basking in sunshine ☀️

🌍 Berlin, Germany
🌡️  Temp: 14°C (Feels like 11°C)
💧 Humidity: 78% | ☁️  Clouds: 95%
💨 Wind: 22 km/h | 🌧️  Precip: 0.0 mm
⏰ Status: Daytime (3h 12m until sunset)

🌍 Tokyo, Japan
🌡️  Temp: 23°C (Feels like 22°C)
💧 Humidity: 55% | ☁️  Clouds: 10%
💨 Wind: 8 km/h | 🌧️  Precip: 0.0 mm
⏰ Status: Daytime (5h 40m until sunset)

Bring an umbrella in Berlin — that cloud cover means business. Tokyo is perfect for a stroll!
```

## Project structure

```
weather-mcp/
├── mcp-server.py       # FastMCP server (geocoding + weather tools)
├── mcp-client.py       # CLI REPL
├── weather_agent.py    # LangGraph agent (chatbot + tools + error nodes)
├── weather_memory.db   # SQLite conversation checkpointer (auto-created)
├── pyproject.toml
└── testcode/           # Earlier prototype scripts
```

## Dependencies

| Package | Purpose |
|---|---|
| `mcp` | MCP server/client protocol |
| `langchain-mcp-adapters` | Converts MCP tools into LangChain tools |
| `langchain` / `langchain-openai` | LLM abstraction & chat models |
| `langgraph-checkpoint-sqlite` | Persistent conversation memory via SQLite |
| `openai` | OpenAI-compatible API client |
| `httpx` | Async HTTP calls to open-meteo.com |
| `python-dotenv` | `.env` loading |

Weather data is provided free of charge by [Open-Meteo](https://open-meteo.com/). No API key required for the weather/geocoding APIs.
