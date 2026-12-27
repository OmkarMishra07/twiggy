"""City-level weather for meal suggestions. Only public city coordinates leave Twiggy."""
import time

import httpx
from pydantic import BaseModel, Field

from twiggy.schemas import CITIES


class Conditions(BaseModel):
    temperature_2m: float = Field(ge=-90, le=65)
    weather_code: int = Field(ge=0, le=99)
    precipitation: float = Field(ge=0, le=1000)


_cache: dict[str, tuple[float, Conditions]] = {}


async def current(city: str) -> Conditions | None:
    cached = _cache.get(city)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    lat, lng = CITIES[city]
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lng,
                "current": "temperature_2m,weather_code,precipitation",
            })
            values = Conditions.model_validate(response.raise_for_status().json()["current"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None
    _cache[city] = (time.monotonic() + 600, values)
    return values


def preference(city: str, conditions: Conditions | None) -> tuple[str, tuple[str, ...]]:
    if conditions is None:
        return "Weather is unavailable. Here are top-rated options nearby.", ()
    temperature = conditions.temperature_2m
    location = f"{city} · {temperature:.0f}°C"
    if conditions.precipitation > 0 or conditions.weather_code >= 51:
        return f"{location} · Wet weather. Try something warm.", ("sambar", "paratha", "pav bhaji", "chole", "masala")
    if temperature >= 30:
        return f"{location} · Hot outside. Try a lighter meal.", ("salad", "lemon rice", "bowl", "bhel", "idli", "fruit")
    if temperature <= 20:
        return f"{location} · Cool outside. Try a hearty meal.", ("makhani", "biryani", "paneer", "paratha", "curry")
    return f"{location} · Mild outside. Try a local favourite.", ("dosa", "roll", "chaat", "puri", "rice")


def recommendations(matches, keywords):
    options = [(dish, match["name"]) for match in matches for dish in match["dishes"]]

    def rank(option):
        dish, _ = option
        preferred = any(word in dish["name"].lower() for word in keywords)
        return (not preferred, -dish["rating"], dish["eta_minutes"], dish["price"])

    selected = {}
    for dish, restaurant in sorted(options, key=rank):
        base = dish["name"].split(" (")[0]
        selected.setdefault(base, f"{dish['name']} from {restaurant} · ₹{dish['price']} · {dish['eta_minutes']} min")
        if len(selected) == 3:
            break
    return list(selected.values())
