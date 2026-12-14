"""The morning briefing: greeting, date, today's weather and today's reminders, in a few spoken sentences.

Said by itself the first time the user is at the PC in the morning (a template, no AI), and on request (the
morning_briefing tool: the AI phrases the same facts and may add what memory says about today)."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from jarvis.reminders import say_clock
from jarvis.tools.weather import get_weather

log = logging.getLogger(__name__)

MORNING_FROM, MORNING_UNTIL = 5, 12  # 5:00 until noon
ACTIVE_S = 60.0  # a keyboard or mouse touch this recent: the user is at the PC
AWAY_S = 30 * 60.0  # no touch for this long: the user was away (asleep, out), not on a coffee break
SLEPT = timedelta(minutes=5)  # checks this far apart: the PC was asleep
LIST_MAX = 4
SNOW_AT_OR_BELOW = {"metric": 2.0, "imperial": 36.0}  # a high this cold: precipitation may well be snow


def compose(now: datetime, weather: dict | None, items: list, units: str = "metric",
            events: list | None = None, lesson: str | None = None) -> list[str]:
    """The briefing's sentences. `weather` is get_weather(home, "today") or None (no home city); `items` are
    the timers and reminders (only today's reminders still to come are said); `events` are today's calendar
    events still to come, or None when the calendar isn't connected or can't be reached; `lesson` is the
    sentence about the first of them and the bus to it (None: nothing to add)."""
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    lines = [f"Good {part}, sir.", f"It's {now:%A}, the {_ordinal(now.day)} of {now:%B}."]
    lines += _weather(weather, now, units)
    if events:
        lines.append(_events(events))
        if lesson:
            lines.append(lesson)
    lines.append(_list(now, items))
    return lines


def today(config, reminders, now: datetime | None = None, weather=get_weather, calendar=None) -> list[str]:
    """The briefing for right now: looks up the home city's weather (if one is set), today's calendar events
    (if it's connected) and today's reminders."""
    now = now or datetime.now()
    w = weather(config.home_city, "today", config.units) if config.home_city else None
    items = reminders.items() if reminders is not None else []
    events = calendar.today_events() if calendar is not None else None
    return compose(now, w, items, config.units, events, _lesson(calendar, events, now))


def _lesson(calendar, events: list | None, now: datetime) -> str | None:
    """The calendar's sentence for the first timed event still ahead, with its bus; nothing if it has none or the
    bus timetable is down: the briefing goes on without it."""
    lesson_line = getattr(calendar, "lesson_line", None)
    if not events or lesson_line is None:
        return None
    try:
        return lesson_line(events, now.timestamp())
    except Exception:  # noqa: BLE001 - the bus part must never cost the briefing
        log.exception("lesson line failed")
        return None


class Mornings:
    """Decides when to give the briefing by itself: once a day, when the user comes to the PC between 5:00 and
    noon after being away (Jarvis just started, the PC slept, or no key or mouse touch for half an hour), unless
    it's turned off or Jarvis is paused. Someone still at the PC from the night before doesn't get it at 5:00.
    The day it was given (or asked for) is kept in `path`."""

    def __init__(self, path: Path | None, assistant, compose_now: Callable[[], list[str]],
                 idle_seconds: Callable[[], float | None], clock: Callable[[], datetime] = datetime.now):
        self.path = Path(path) if path else None
        self.assistant, self.compose_now, self.idle_seconds, self.clock = assistant, compose_now, idle_seconds, clock
        self._last = self._load()
        self._stop = threading.Event()
        self._away = True  # Jarvis just started: the user is arriving
        self._checked: datetime | None = None

    def tick(self) -> bool:
        """Check once; True if the briefing was handed over to be said."""
        now = self.clock()
        if self._checked is not None and now - self._checked > SLEPT:
            self._away = True  # no checks ran for a while: the PC was asleep
        self._checked = now
        try:
            idle = self.idle_seconds()
        except OSError as e:
            log.debug("no idle time: %s", e)
            return False
        if idle is None:
            return False
        if idle >= AWAY_S:
            self._away = True
        if idle > ACTIVE_S:
            return False
        arrived, self._away = self._away, False  # at the PC now
        if not arrived or not getattr(self.assistant.config, "morning_briefing", False) or self.assistant.paused:
            return False
        day = now.date().isoformat()
        if not MORNING_FROM <= now.hour < MORNING_UNTIL or self._last == day:
            return False
        self._last = day  # first: a briefing that fails isn't retried every 30 s all morning
        self._save()
        try:
            lines = self.compose_now()
        except Exception:  # noqa: BLE001 - a broken briefing must never take Jarvis down
            log.exception("morning briefing failed")
            return False
        self.assistant.announce(lines)
        return True

    def given(self) -> None:
        """The user asked for the briefing: in the morning, that was today's."""
        now = self.clock()
        if MORNING_FROM <= now.hour < MORNING_UNTIL:
            self._last = now.date().isoformat()
            self._save()

    def given_today(self) -> bool:
        """Today's briefing was already given, by itself or asked for."""
        return self._last == self.clock().date().isoformat()

    def start(self, every_s: float = 30.0) -> threading.Thread:
        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:  # noqa: BLE001
                    log.exception("morning check failed")
                self._stop.wait(every_s)

        thread = threading.Thread(target=loop, name="mornings", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()

    def _load(self) -> str | None:
        if not self.path or not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            return data.get("last") if isinstance(data, dict) else None
        except (OSError, ValueError) as e:
            log.warning("ignoring unreadable %s: %s", self.path.name, e)
            return None

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"last": self._last}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("could not save %s: %s", self.path.name, e)


# --- saying it ------------------------------------------------------------------------------
def _ordinal(n: int) -> str:
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _degrees(value: float) -> str:
    n = round(value)
    return f"minus {-n}" if n < 0 else str(n)


def _weather(w: dict | None, now: datetime, units: str) -> list[str]:
    if w is None:
        return []
    if "error" in w:
        return ["The weather service isn't answering."]
    city = str(w.get("location") or "").split(",")[0].strip() or "town"
    lines = [f"In {city} it's {_degrees(w['temperature'])} and {w['condition']}, "
             f"with a high of {_degrees(w['high'])} today."]
    if w.get("rain_starts"):
        hour, minute = (int(x) for x in w["rain_starts"].split(":"))
        when = say_clock(now.replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp())
        if w.get("rain_starts_day") == "tomorrow":
            when += " tomorrow"
        kind = w.get("precip_kind")
        if kind == "snow":
            what = "Snow"
        elif kind == "rain":
            what = "Rain"
        else:  # an older result: guess from the cold
            cold = w.get("high") is not None and w["high"] <= SNOW_AT_OR_BELOW.get(units, 2.0)
            what = "Snow or rain" if cold else "Rain"
        lines.append(f"{what} is likely from {when}.")
    return lines


def _events(events: list) -> str:
    events = sorted(events, key=lambda e: (not e.all_day, e.start))
    said = [f"{e.title}, all day" if e.all_day else f"{e.title} at {say_clock(e.start.timestamp())}"
            for e in events[:LIST_MAX]]
    if len(events) > LIST_MAX:
        said.append(f"{len(events) - LIST_MAX} more")
    if len(said) == 1:
        return f"In your calendar today: {said[0]}."
    return f"In your calendar today: {', '.join(said[:-1])}, and {said[-1]}."


def _list(now: datetime, items: list) -> str:
    start, day = now.timestamp(), now.date()
    todays = sorted((i for i in items if i.kind == "reminder" and i.due >= start
                     and datetime.fromtimestamp(i.due).date() == day), key=lambda i: i.due)
    if not todays:
        return "Nothing on your list for today."
    said = [f"{i.text.rstrip(' .!?')} at {say_clock(i.due)}" for i in todays[:LIST_MAX]]
    if len(todays) > LIST_MAX:
        said.append(f"{len(todays) - LIST_MAX} more")
    if len(said) == 1:
        return f"On your list today: {said[0]}."
    return f"On your list today: {', '.join(said[:-1])}, and {said[-1]}."
