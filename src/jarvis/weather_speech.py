"""The offline-mode weather sentences: with no Claude to phrase the forecast, these say it."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from jarvis.briefing import _degrees
from jarvis.reminders import say_clock


def speak_weather(result_json: str) -> Iterator[str]:
    """Offline-mode weather sentence (no Claude to phrase it), with temperatures and the time said as the
    briefing says them: "minus 3", "2 pm"."""
    import json

    try:
        w = json.loads(result_json)
    except ValueError:
        yield "I couldn't get the weather, sir."
        return
    if "error" in w:
        yield f"{w['error']}, sir."
        return
    if "days" in w:
        yield from speak_days(w)
        return
    if w.get("day"):  # a weekday: one sentence, like tomorrow's
        likely = f", {'snow' if w.get('precip_kind') == 'snow' else 'rain'} likely" if w.get("precip_kind") else ""
        yield f"{w['day']}: {w['condition']}, {_degrees(w['low'])} to {_degrees(w['high'])} degrees{likely}, sir."
        return
    if w.get("temperature") is not None:
        yield f"It's {_degrees(w['temperature'])} degrees and {w['condition']} in {w['location']}, sir."
    else:
        yield (f"{w['when'].capitalize()} in {w['location']}: {w['condition']}, "
               f"between {_degrees(w['low'])} and {_degrees(w['high'])} degrees, sir.")
    if w.get("rain_starts"):
        hour, minute = (int(x) for x in w["rain_starts"].split(":"))  # "14:00"
        when = say_clock(datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp())
        if w.get("rain_starts_day") == "tomorrow" and w.get("when") != "tomorrow":
            when += " tomorrow"
        yield f"{'Snow' if w.get('precip_kind') == 'snow' else 'Rain'} is likely from {when}."


def speak_days(w: dict) -> Iterator[str]:
    """Offline summary of a week or weekend: which days are wet, then the range and the warmest day."""
    days = w["days"]
    if not days:
        yield "I couldn't get the weather, sir."
        return

    def on(labels: list[str]) -> str:  # "today and tomorrow", "on Friday and Saturday"
        names = " and ".join(labels)
        return names if any(label in ("today", "tomorrow") for label in labels) else f"on {names}"

    wet = [d for d in days if d.get("precip_kind")]
    kinds = {d["precip_kind"] for d in wet}
    what = "Rain and snow" if len(kinds) > 1 else "Snow" if kinds == {"snow"} else "Rain"
    span = "weekend" if w.get("when") == "weekend" else "week"
    if not wet:
        yield f"Dry {on([days[0]['day']]) if len(days) == 1 else 'all ' + span}."
    elif len(wet) == len(days):
        yield f"{what} {on([days[0]['day']]) if len(days) == 1 else 'all ' + span}."
    else:
        yield f"{what} {on([d['day'] for d in wet])}, dry otherwise."
    low, warmest = min(d["low"] for d in days), max(days, key=lambda d: d["high"])
    line = f"Between {_degrees(low)} and {_degrees(warmest['high'])} degrees"
    if len(days) > 1 and any(d["high"] != warmest["high"] for d in days):
        line += f", warmest {on([warmest['day']])}"
    yield f"{line}, sir."
