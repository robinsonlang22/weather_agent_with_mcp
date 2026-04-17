"""
mcp-server.py
---------------------
FastMCP server exposing two tools:
  • search_location  – geocode a city name → lat/lon
  • get_weather      – fetch current conditions for lat/lon

Run standalone:
    python mcp-server.py
"""

from datetime import datetime, timedelta
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("weather")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get(url: str, params: dict[str, Any]) -> dict[str, Any]:
    async with httpx.AsyncClient() as client:
        r = await client.get(url, params=params, timeout=10.0)
        r.raise_for_status()
        return r.json()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool()
async def search_location(city: str, count: int = 1) -> str:
    """Search for a city's coordinates (latitude and longitude).
    Use this tool BEFORE get_weather if you need precise coordinates.

    Args:
        city:  City name to search, e.g. 'Hangzhou'
        count: Number of results to return (default 1)
    """
    try:
        data = await _get(
            "https://geocoding-api.open-meteo.com/v1/search",
            {"name": city, "count": count, "language": "en", "format": "json"},
        )
    except Exception as e:
        return f"Geocoding API error: {e}"

    if "results" not in data or not data["results"]:
        return f"No location found for '{city}'."

    lines = []
    for res in data["results"]:
        lines.append(
            f"City: {res.get('name')}, Country: {res.get('country')}, "
            f"Admin: {res.get('admin1')}, Lat: {res['latitude']}, Lon: {res['longitude']}"
        )
    return "\n".join(lines)


@mcp.tool()
async def get_weather(lat: float, lon: float) -> str:
    """Fetch current weather conditions for a coordinate pair.
    Returns temperature, feels-like, humidity, cloud cover, wind speed,
    precipitation, weather code, and day/night status.

    Args:
        lat: Latitude of the location
        lon: Longitude of the location
    """
    try:
        data = await _get(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,apparent_temperature,weather_code,"
                    "wind_speed_10m,precipitation,relative_humidity_2m,cloud_cover"
                ),
                "daily": "sunrise,sunset",
                "timezone": "auto",
                "temperature_unit": "celsius",
            },
        )
    except Exception as e:
        return f"Weather API error: {e}"

    current = data["current"]
    daily = data["daily"]

    now = datetime.fromisoformat(current["time"])
    sunrise = datetime.fromisoformat(daily["sunrise"][0])
    sunset = datetime.fromisoformat(daily["sunset"][0])
    next_sunrise = sunrise + timedelta(days=1)

    if now < sunrise:
        status = "Pre-dawn"
        diff = sunrise - now
    elif now < sunset:
        status = "Daytime"
        diff = sunset - now
    else:
        status = "Nighttime"
        diff = next_sunrise - now

    h, m = int(diff.total_seconds() // 3600), int((diff.total_seconds() % 3600) // 60)
    next_event = "sunrise" if status in ("Pre-dawn", "Nighttime") else "sunset"
    time_str = f"{h}h {m}m until {next_event}"

    return (
        f"Temperature: {current['temperature_2m']}°C, "
        f"Feels like: {current['apparent_temperature']}°C, "
        f"Humidity: {current['relative_humidity_2m']}%, "
        f"Cloud cover: {current['cloud_cover']}%, "
        f"Weather code: {current['weather_code']}, "
        f"Wind: {current['wind_speed_10m']} km/h, "
        f"Precipitation: {current['precipitation']} mm, "
        f"Status: {status} ({time_str})"
    )

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run(transport="stdio")