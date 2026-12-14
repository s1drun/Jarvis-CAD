"""Weather via Open-Meteo (free, no API key)."""

from __future__ import annotations

import logging
from datetime import date

import httpx

log = logging.getLogger(__name__)

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 5.0
# "now" and "today" look this many hours ahead even when that runs past midnight. Under a day, so that a
# clock time ("02:00") can only mean one hour.
LOOK_AHEAD_HOURS = 12

# WMO weather interpretation codes -> short spoken phrases.
WMO_CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "light freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "light freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers",
    85: "light snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}
SNOW_CODES = {71, 73, 75, 77, 85, 86}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SPAN_WHENS = ("week", "weekend")  # forecasts that list several days
LONG_WHENS = (*SPAN_WHENS, *WEEKDAYS)  # the ones that need more than today and tomorrow
LONG_FORECAST_DAYS = 8  # today and the next seven: covers any weekday and a whole week


def _condition(code: int | None) -> str:
    return WMO_CODES.get(code, "unknown conditions") if code is not None else "unknown conditions"


def _precip_kind(code: int | None, temperature: float | None, units: str) -> str:
    """Whether what falls in an hour is "snow" or "rain": by that hour's weather code, else by frost."""
    if code is not None and code >= 51:  # 51 and up are the precipitation codes; below are sky and fog
        return "snow" if code in SNOW_CODES else "rain"
    freezing = 32.0 if units == "imperial" else 0.0
    return "snow" if temperature is not None and temperature <= freezing else "rain"


def _best_match(results: list[dict], city: str, region: str) -> dict:
    """Pick the geocoder result the user meant: matching region first, then exact name, then rank."""
    def score(place: dict) -> tuple[bool, bool]:
        in_region = bool(region) and region.lower() in (
            str(place.get("country", "")).lower(), str(place.get("admin1", "")).lower())
        exact = str(place.get("name", "")).lower() == city.lower()
        return in_region, exact
    return max(results, key=score)  # max keeps the first (best-ranked) result on ties


def get_weather(location: str, when: str = "now", units: str = "metric") -> dict:
    """Weather for `location`. `when` is "now", "today", "tomorrow", "week", "weekend" or a weekday name.
    Never raises."""
    when = when.strip().lower()
    if when not in ("now", "today", "tomorrow", *LONG_WHENS):
        when = "now"
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            city, _, region = (part.strip() for part in location.partition(","))
            geo = client.get(GEOCODE_URL, params={"name": city, "count": 10, "language": "en"})
            geo.raise_for_status()
            results = geo.json().get("results") or []
            if not results:
                return {"error": f"I couldn't find {location}"}
            place = _best_match(results, city, region)
            params = {
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "hourly": "precipitation_probability,temperature_2m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "timezone": "auto",
                "forecast_days": LONG_FORECAST_DAYS if when in LONG_WHENS else 2,
                "wind_speed_unit": "kmh",
                "temperature_unit": "fahrenheit" if units == "imperial" else "celsius",
            }
            fc = client.get(FORECAST_URL, params=params)
            fc.raise_for_status()
            data = fc.json()
    except (httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("weather lookup failed: %s", e)
        return {"error": "I couldn't reach the weather service"}

    try:
        return _parse(place, data, when, units)
    except (KeyError, IndexError, TypeError) as e:
        log.warning("unexpected weather response: %s", e)
        return {"error": "The weather service sent something I couldn't read"}


def _day_entry(daily: dict, i: int, units: str) -> dict:
    """The compact summary of day `i` of the daily forecast."""
    code, high, chance = daily["weather_code"][i], daily["temperature_2m_max"][i], daily["precipitation_probability_max"][i]
    wet = (code is not None and code >= 51) or (chance is not None and chance > 50)
    return {
        "date": daily["time"][i],
        "condition": _condition(code),
        "high": high,
        "low": daily["temperature_2m_min"][i],
        "precip_chance": chance,
        # By the day's code, else by whether the whole day is frosty (its high): None on a dry day.
        "precip_kind": _precip_kind(code, high, units) if wet else None,
    }


def _parse_days(place: dict, daily: dict, when: str, units: str) -> dict:
    """A weekday (shaped like "tomorrow", plus its name) or the days of "week" / "weekend"."""
    name = ", ".join(p for p in (place.get("name"), place.get("country")) if p)
    dates = [date.fromisoformat(d) for d in daily["time"]]
    today = dates[0].weekday()
    if when in WEEKDAYS:
        i = (WEEKDAYS.index(when) - today) % 7
        entry = _day_entry(daily, i, units)
        return {
            "location": name, "when": when, "day": WEEKDAYS[dates[i].weekday()].capitalize(),
            "temperature": None, "feels_like": None, "condition": entry["condition"],
            "high": entry["high"], "low": entry["low"], "precip_chance": entry["precip_chance"],
            "wind_kmh": None, "rain_starts": None, "rain_starts_day": None, "precip_kind": entry["precip_kind"],
        }
    if when == "week":
        indices = range(min(7, len(dates)))
    else:  # the coming Saturday and Sunday; on a Saturday today and tomorrow, on a Sunday today
        saturday = (5 - today) % 7 if today != 6 else 0
        indices = [i for i in (saturday, saturday + 1) if i < len(dates) and dates[i].weekday() >= 5]
    days = []
    for i in indices:
        label = "today" if i == 0 else "tomorrow" if i == 1 else WEEKDAYS[dates[i].weekday()].capitalize()
        days.append({"day": label, **_day_entry(daily, i, units)})
    return {"location": name, "when": when, "days": days}


def _parse(place: dict, data: dict, when: str, units: str = "metric") -> dict:
    if when in LONG_WHENS:
        return _parse_days(place, data["daily"], when, units)
    current, hourly, daily = data["current"], data["hourly"], data["daily"]
    day = 1 if when == "tomorrow" else 0
    name = ", ".join(p for p in (place.get("name"), place.get("country")) if p)

    if when == "tomorrow":
        temperature = feels_like = None
        condition = _condition(daily["weather_code"][day])
        wind = None
        start_after = f"{daily['time'][day]}T00:00"
    else:
        temperature = current["temperature_2m"]
        feels_like = current["apparent_temperature"]
        condition = _condition(current["weather_code"])
        wind = current["wind_speed_10m"]
        start_after = current["time"][:13] + ":00"  # the current hour

    target_date = daily["time"][day]
    codes, temperatures = hourly.get("weather_code") or [], hourly.get("temperature_2m") or []
    rain_starts = rain_starts_day = precip_kind = None
    chance = None  # the highest chance in the hours looked at: those still to come, not the whole day
    hours = 0  # hourly entries looked at so far, the current hour included
    for i, (t, prob) in enumerate(zip(hourly["time"], hourly["precipitation_probability"])):
        if t < start_after:
            continue
        # Not only the target date: at 23:15 that would hide rain that starts at midnight.
        if not (t.startswith(target_date) or (day == 0 and hours < LOOK_AHEAD_HOURS)):
            break
        hours += 1
        if prob is None:
            continue
        chance = prob if chance is None else max(chance, prob)
        if prob > 50 and rain_starts is None:
            rain_starts = t[11:16]  # the first hour with precipitation likely; precip_kind says rain or snow
            rain_starts_day = "today" if day == 0 and t.startswith(target_date) else "tomorrow"
            precip_kind = _precip_kind(codes[i] if i < len(codes) else None,
                                       temperatures[i] if i < len(temperatures) else None, units)
    if day == 1 or chance is None:
        chance = daily["precipitation_probability_max"][day]

    return {
        "location": name,
        "when": when,
        "temperature": temperature,
        "feels_like": feels_like,
        "condition": condition,
        "high": daily["temperature_2m_max"][day],
        "low": daily["temperature_2m_min"][day],
        "precip_chance": chance,
        "wind_kmh": wind,
        "rain_starts": rain_starts,
        "rain_starts_day": rain_starts_day,
        "precip_kind": precip_kind,
    }
