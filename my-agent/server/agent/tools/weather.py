import json
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.tool import Tool


class WeatherArgs(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    city: str = Field(min_length=2, max_length=150, description="City name, optionally followed by a comma and country or state.")


def fetch_json(url: str, params: dict) -> dict:
    with urlopen(f"{url}?{urlencode(params)}", timeout=8) as response:
        return json.load(response)


def get_weather(args: WeatherArgs) -> str:
    try:
        places = fetch_json("https://geocoding-api.open-meteo.com/v1/search", {
            "name": args.city, "count": 1,
        })
        if not places.get("results"):
            return f"No location found for {args.city}. Ask for the city and country."

        place = places["results"][0]
        forecast = fetch_json("https://api.open-meteo.com/v1/forecast", {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
            "timezone": "auto",
        })
        current = forecast["current"]
        location = ", ".join(filter(None, (place["name"], place.get("admin1"), place.get("country"))))
        return (
            f"Open-Meteo weather for {location} at {current['time']} ({forecast['timezone']}): "
            f"{current['temperature_2m']} °C, humidity {current['relative_humidity_2m']}%, "
            f"precipitation {current['precipitation']} mm, wind {current['wind_speed_10m']} km/h."
        )
    except (OSError, ValueError, KeyError, TypeError):
        return "Current weather is unavailable from Open-Meteo. Please try again later."


weather_tool = Tool(
    name="get_weather",
    description="Look up the current weather for a specified city, including temperature, humidity, precipitation and wind.",
    args=WeatherArgs,
    execute=get_weather,
)
