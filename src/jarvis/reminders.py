"""Timers and reminders: working out when, saying it, keeping them, and noticing when they're due.

Times are worked out here, never by the AI: it doesn't know the time of day (and a small local model would get the
sums wrong). Tools pass times the way the user said them; everything is kept as epoch seconds and shown in the PC's
local time."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, time as clock_time
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)

MAX_AHEAD_S = 366 * 24 * 3600
NO_WHEN = "Pick a date and a time."
NOT_FUTURE = "Pick a time in the future."
TOO_FAR = "That's more than a year away."

# "7", "7:30", "19.30", "19:00:00", "7pm", "7:30 PM", "7 a.m.": small local models write times their own way
_CLOCK = re.compile(r"^\s*(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?\s*(?:([ap])\.?\s*m\.?)?\s*$", re.I)
_DATE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})")
_PAGE_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # what a date input gives
_PAGE_TIME = re.compile(r"[0-9]{2}:[0-9]{2}(?::[0-9]{2})?")  # what a time input gives, with seconds in some browsers


# --- working out when -----------------------------------------------------------------------
def resolve_due(now: float, in_minutes: float | None = None, at: str | None = None, period: str | None = None,
                date: str | None = None) -> float:
    """When something is due, as epoch seconds. ValueError (a sentence for the AI) if it can't be worked out.

    `at` with no `date` (or with today's) is the next time that clock time comes round; an hour of 1-12 with no
    am/pm is whichever half of the day comes first. On another day with no am/pm, 1-6 is afternoon, 7-11 morning,
    12 noon."""
    if in_minutes is not None:
        if in_minutes <= 0:
            raise ValueError("The time must be in the future.")
        due = now + in_minutes * 60
    elif at:
        hour, minute, said = _parse_clock(at)
        period = said or ((period or "").lower().replace(".", "") or None)
        period = period if period in ("am", "pm") else None
        if date:
            day = _parse_date(date, now)
            if day == datetime.fromtimestamp(now).date():  # "today at 7" at 3 pm is this evening
                hours = _hours(hour, period)
            else:
                hours = [_hour_on_a_day(hour, period)]
            ahead = [t for t in (datetime.combine(day, clock_time(h, minute)).timestamp() for h in hours) if t > now]
            if not ahead:
                raise ValueError("That time has already passed.")
            due = min(ahead)
        else:
            today = datetime.fromtimestamp(now).date()
            # Built from calendar days (not +86400 s), so "at 7" stays 7 o'clock across a clock change.
            candidates = [datetime.combine(today + timedelta(days=days), clock_time(h, minute)).timestamp()
                          for h in _hours(hour, period) for days in (0, 1)]
            due = min(c for c in candidates if c > now)
    else:
        raise ValueError("No time given: ask the user when.")
    if due - now > MAX_AHEAD_S:
        raise ValueError("That's more than a year away.")
    return due


def due_at(now: float, date: str, at: str) -> float:
    """When the page's date ("YYYY-MM-DD") and 24-hour time ("HH:MM" or "HH:MM:SS", the seconds dropped) fall, in the
    PC's local time, as epoch seconds. ValueError (a sentence for the page) if they are no real time, are not in the
    future, or are more than a year away. No am/pm guessing: that is `resolve_due`, for the voice tools."""
    if not (isinstance(date, str) and isinstance(at, str)
            and _PAGE_DATE.fullmatch(date) and _PAGE_TIME.fullmatch(at)):
        raise ValueError(NO_WHEN)
    try:
        due = datetime.strptime(f"{date} {at[:5]}", "%Y-%m-%d %H:%M").timestamp()
    except (ValueError, OverflowError, OSError):
        raise ValueError(NO_WHEN) from None
    if due <= now:
        raise ValueError(NOT_FUTURE)
    if due - now > MAX_AHEAD_S:
        raise ValueError(TOO_FAR)
    return due


def _parse_clock(at: str) -> tuple[int, int, str | None]:
    """(hour, minute, "am"/"pm" if written in the time)."""
    m = _CLOCK.match(at or "")
    hour, minute = (int(m.group(1)), int(m.group(2) or 0)) if m else (-1, -1)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Couldn't read the time {at!r}: pass it as H:MM.")
    return hour, minute, (m.group(3).lower() + "m") if m.group(3) else None


def _parse_date(date: str, now: float):
    today = datetime.fromtimestamp(now).date()
    word = date.strip().lower()
    if word in ("today", "tomorrow"):
        return today + timedelta(days=word == "tomorrow")
    m = _DATE.match(date)
    try:
        return datetime.strptime(m.group(1) if m else word, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Couldn't read the date {date!r}: pass it as YYYY-MM-DD.") from None


def _hours(hour: int, period: str | None) -> list[int]:
    """The 24-hour hours a spoken hour could mean."""
    if hour == 0 or hour > 12:
        return [hour]
    if period == "am":
        return [hour % 12]
    if period == "pm":
        return [hour % 12 + 12]
    return [hour % 12, hour % 12 + 12]


def _hour_on_a_day(hour: int, period: str | None) -> int:
    choices = _hours(hour, period)
    if len(choices) == 1:
        return choices[0]
    return hour if 7 <= hour <= 12 else hour % 12 + 12  # "Friday at 3" is the afternoon; "at 9" the morning


# --- saying it ------------------------------------------------------------------------------
def say_clock(when: float) -> str:
    """'7 pm', '7:30 am'."""
    t = datetime.fromtimestamp(when)
    hour = t.hour % 12 or 12
    suffix = "am" if t.hour < 12 else "pm"
    return f"{hour} {suffix}" if t.minute == 0 else f"{hour}:{t.minute:02d} {suffix}"


def say_when(when: float, now: float) -> str:
    """'7 pm today', '9 am tomorrow', '9 am on Wednesday', '9 am on 12 December'."""
    return f"{say_clock(when)} {say_day(when, now)}"


def say_day(when: float, now: float) -> str:
    """'today', 'tomorrow', 'yesterday', 'on Wednesday', 'on 12 December'."""
    t, today = datetime.fromtimestamp(when), datetime.fromtimestamp(now)
    days = (t.date() - today.date()).days
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days == -1:
        return "yesterday"
    if 2 <= days <= 6:
        return f"on {t:%A}"
    return f"on {t.day} {t:%B}"


def say_duration(seconds: float) -> str:
    """'45 seconds', '1 minute and 30 seconds', '1 hour and 15 minutes', '2 days and 18 hours' (only the two largest
    units: seconds dropped from an hour or more, minutes from a day or more)."""
    s = round(seconds)
    if s >= 86400:
        days, hours = divmod(round(s / 3600), 24)
        return _and(_count(days, "day"), _count(hours, "hour"))
    if s >= 3600:
        hours, minutes = divmod(round(s / 60), 60)
        return _and(_count(hours, "hour"), _count(minutes, "minute"))
    minutes, secs = divmod(s, 60)
    return _and(_count(minutes, "minute"), _count(secs, "second")) or "0 seconds"


def _count(n: int, unit: str) -> str:
    return "" if n == 0 else f"{n} {unit}" if n == 1 else f"{n} {unit}s"


def _and(*parts: str) -> str:
    return " and ".join(p for p in parts if p)


# --- keeping them -----------------------------------------------------------------------------
MAX_ITEMS = 50
MAX_TIMER_S = 24 * 3600
SNOOZE_WINDOW_S = 30 * 60  # "snooze" works this long after something went off
LATE_S = 120  # later than this, the announcement says when it was due
_KINDS = ("timer", "reminder")
JUST_FIRED_S = 60  # "stop the timer" this soon after one went off means that one, not another
_ALL = {"all", "every", "everything", "timers", "reminders"}
_ALL_IF_ALONE = {"both", "them"}  # "both", "all of them"; but "call them back" is a reminder's words
_KIND_WORDS = {"timer": "timer", "timers": "timer", "reminder": "reminder", "reminders": "reminder"}
_FILLER = {"the", "my", "a", "an", "for", "about", "to", "that", "this", "one", "ones", "of", "and", "please"}
_NUMBER_WORDS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())} | {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
_UNIT_WORDS = {"second": "second", "seconds": "second", "sec": "second", "secs": "second",
               "minute": "minute", "minutes": "minute", "min": "minute", "mins": "minute",
               "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour"}
# In the words _words() makes: a length, largest unit first ("1 hour and 30 minute", "90 minute"), and a time of day
# ("7 pm", "7.30 am"). Each becomes one word, so that a part of one ("minute", "pm") names nothing by itself.
_AMOUNT = r"(\d+(?:\.\d+)?)"
_LENGTH = re.compile(rf"\b{_AMOUNT} hour(?:(?: and)? {_AMOUNT} minute)?(?:(?: and)? {_AMOUNT} second)?\b"
                     rf"|\b{_AMOUNT} minute(?:(?: and)? {_AMOUNT} second)?\b|\b{_AMOUNT} second\b")
_LENGTH_S = (3600, 60, 1, 60, 1, 1)  # what one of each amount in _LENGTH is, in seconds
_TIME = re.compile(r"\b(\d{1,2})(?:\.(\d\d))? ([ap]m)\b")
_MEASURE = re.compile(r"\d+s|[\d.]+[ap]m|hour|minute|second|am|pm")  # a length or a time, or a stray part of one


@dataclass(frozen=True)
class Item:
    id: str
    kind: str  # "timer" or "reminder"
    text: str  # a timer's label (may be empty) or what to remind about
    due: float  # epoch seconds
    seconds: float = 0.0  # a timer's length

    def to_dict(self) -> dict:
        return asdict(self)


class Reminders:
    """Timers and reminders, kept in a JSON file. Thread-safe; every change is saved, then listeners are told."""

    def __init__(self, path: Path | None, clock: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self._lock = threading.Lock()
        self._items: list[Item] = self._load()
        self._fired: list[Item] = []  # what went off last, for "snooze"
        self._fired_at = 0.0
        self._listeners: list[Callable[[], None]] = []
        self._stop = threading.Event()

    # --- changes ------------------------------------------------------------------------
    def add_timer(self, seconds: float, label: str | None = None) -> Item:
        if not 1 <= seconds <= MAX_TIMER_S:
            raise ValueError("A timer can run from one second to 24 hours.")
        label = re.sub(r"(?:^|\s+)timer$", "", " ".join((label or "").split()), flags=re.I)[:40]  # "pasta timer"
        return self._add(Item(_new_id(), "timer", label, self.clock() + seconds, float(seconds)))

    def add_reminder(self, text: str, due: float) -> Item:
        text = " ".join((text or "").split())[:200]
        if not text:
            raise ValueError("What should I remind them about? Ask the user.")
        return self._add(Item(_new_id(), "reminder", text, float(due)))

    def cancel(self, item_id: str) -> Item | None:
        with self._lock:
            found = next((i for i in self._items if i.id == item_id), None)
            if found is not None:
                self._items.remove(found)
                self._save()
        if found is not None:
            self._tell()
        return found

    def pop_due(self) -> list[Item]:
        """Take out what is due now, saved before anyone says it: it can't go off twice."""
        now = self.clock()
        with self._lock:
            due = [i for i in self._items if i.due <= now]
            if not due:
                return []
            self._items = [i for i in self._items if i.due > now]
            # Within a minute of the last ones, they are said together or back to back: "snooze" means them all.
            earlier = self._fired if now - self._fired_at <= JUST_FIRED_S else []
            self._fired, self._fired_at = earlier + due, now
            self._save()
        self._tell()
        return due

    def snooze(self, minutes: float = 10) -> list[Item]:
        """Bring back what just went off, `minutes` from now. [] if nothing went off in the last 30 minutes."""
        now = self.clock()
        with self._lock:
            if not self._fired or now - self._fired_at > SNOOZE_WINDOW_S:
                return []
            again = [replace(i, id=_new_id(), due=now + minutes * 60) for i in self._fired]
            self._fired = []
            self._items = sorted(self._items + again, key=lambda i: i.due)
            self._save()
        self._tell()
        return again

    # --- reading ------------------------------------------------------------------------
    def items(self) -> list[Item]:
        with self._lock:
            return list(self._items)

    def find(self, which: str) -> tuple[list[Item], bool]:
        """The items `which` means ("pasta", "the 10 minute timer", "the 7 pm reminder", "pasta and rice",
        "all timers", "both"), and whether it meant all of those it found."""
        parts = [p for p in re.split(r"\band\b|,|&|\bplus\b", which or "") if p.strip()]
        found, everything, content = self._find(which)
        if len(found) == 1 and len(content) == 1:  # "1 hour and 30 minutes": one length, when a timer has it
            return found, everything
        if len(parts) > 1:  # "pasta and rice": each part one item of its own
            picks = [self._find(p) for p in parts]
            if all(len(found) == 1 and content for found, _, content in picks) and \
                    len({found[0].id for found, _, _ in picks}) == len(picks):
                return [found[0] for found, _, _ in picks], True
        return found, everything

    def just_fired(self, kind: str | None = None) -> list[Item]:
        """What went off in the last minute (of `kind`, if given)."""
        with self._lock:
            if self.clock() - self._fired_at > JUST_FIRED_S:
                return []
            return [i for i in self._fired if kind is None or i.kind == kind]

    def snapshot(self) -> dict:
        """For the interface: what's running, and the PC's clock (a phone's may be off)."""
        return {"now": self.clock(), "items": [i.to_dict() for i in self.items()]}

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    # --- noticing when they're due ----------------------------------------------------------
    def check(self, on_due: Callable[[list[Item]], None], ready: Callable[[], bool] | None = None,
              on_held: Callable[[list[Item]], None] | None = None) -> None:
        """Hand what is due to `on_due`. While `ready()` is false (Jarvis paused) it stays saved, untouched;
        `on_held` is told what is due then (every check: it must not act twice on the same one)."""
        if ready is not None and not ready():
            if on_held is not None:
                with self._lock:
                    waiting = [i for i in self._items if i.due <= self.clock()]
                if waiting:
                    try:
                        on_held(waiting)
                    except Exception:  # noqa: BLE001
                        log.exception("telling about held reminders failed")
            return
        due = self.pop_due()
        if due:
            try:
                on_due(due)
            except Exception:  # noqa: BLE001 - a failed announcement must not stop the next ones
                log.exception("announcing a reminder failed")

    def start(self, on_due: Callable[[list[Item]], None], every_s: float = 1.0,
              ready: Callable[[], bool] | None = None,
              on_held: Callable[[list[Item]], None] | None = None) -> threading.Thread:
        """Check once a second, by the wall clock: after sleep or a restart, overdue items go off at once."""
        self._stop.clear()

        def run() -> None:
            while not self._stop.wait(every_s):
                self.check(on_due, ready, on_held)

        thread = threading.Thread(target=run, name="reminders", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()

    # --- inside -------------------------------------------------------------------------
    def _find(self, which: str) -> tuple[list[Item], bool, set[str]]:
        words = _words(which or "")
        everything = any(w in _ALL for w in words)
        kinds = {_KIND_WORDS[w] for w in words if w in _KIND_WORDS}
        content = {w for w in words if w not in _ALL and w not in _KIND_WORDS and w not in _FILLER}
        if content and content <= _ALL_IF_ALONE:
            everything, content = True, set()
        candidates = [i for i in self.items() if not kinds or i.kind in kinds]
        if not content:
            return candidates, everything, content
        exact = {w for w in content if _MEASURE.fullmatch(w)}  # a length or a time said has to be the item's own
        scored = [(len(content & names), i) for i in candidates if exact <= (names := _describe(i))]
        best = max((s for s, _ in scored), default=0)
        return [i for s, i in scored if best and s == best], everything, content

    def _add(self, item: Item) -> Item:
        with self._lock:
            if len(self._items) >= MAX_ITEMS:
                raise ValueError(f"There are {MAX_ITEMS} timers and reminders already: cancel some first.")
            self._items = sorted(self._items + [item], key=lambda i: i.due)
            self._save()
        self._tell()
        return item

    def _tell(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001
                log.exception("reminders listener failed")

    def _load(self) -> list[Item]:
        if not self.path or not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            entries = data.get("items") if isinstance(data, dict) else None
            if not isinstance(entries, list):
                raise ValueError("no item list")
        except (OSError, ValueError) as e:
            log.warning("ignoring unreadable reminders file: %s", e)
            return []
        items = []
        for e in entries:
            try:
                items.append(Item(id=str(e["id"]), kind=_kind(e["kind"]), text=str(e.get("text") or ""),
                                  due=_number(e["due"]), seconds=_number(e.get("seconds") or 0)))
            except (TypeError, KeyError, ValueError, AttributeError):
                log.warning("skipping a bad reminder: %r", e)
        return sorted(items, key=lambda i: i.due)

    def _save(self) -> None:
        """Called with the lock held. Written to a temporary file first, so a crash never leaves half a file."""
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"items": [i.to_dict() for i in self._items]}, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("could not save reminders: %s", e)


def _words(text: str) -> list[str]:
    """Lower-case words, with a length or a time of day as one word each: "Ten minutes" -> ["600s"],
    "1 hour and 30 minutes" -> ["5400s"], "7:30 PM" -> ["7.30pm"]. A unit left over stays a word: "hour"."""
    text = re.sub(r"\b([ap])\.\s?m\b", r"\1m", text.lower())  # "7 p.m."
    words = re.findall(r"\d+\.\d+|[a-z0-9']+", text.replace(":", "."))
    out, i = [], 0
    while i < len(words):
        n, j = _NUMBER_WORDS.get(words[i]), i + 1
        if n is not None and n >= 20 and j < len(words) and _NUMBER_WORDS.get(words[j], 10) < 10:
            n, j = n + _NUMBER_WORDS[words[j]], j + 1  # "twenty five"
        if n is None and words[i] in ("a", "an", "the") and j < len(words) and _UNIT_WORDS.get(words[j]) in (
                "hour", "minute"):
            n = 1  # "an hour", "the minute": one of them ("the second" is a place in a row, not a length)
        # a number word before a unit or am/pm reads like the digit; "one" alone stays a word
        if n is not None and j < len(words) and (words[j] in _UNIT_WORDS or words[j] in ("am", "pm")):
            out.append(str(n))
            i = j
            continue
        out.append(_UNIT_WORDS.get(words[i], words[i]))
        i += 1
    said = _LENGTH.sub(lambda m: f"{round(sum(float(n) * s for n, s in zip(m.groups(), _LENGTH_S) if n))}s",
                       " ".join(out))
    return _TIME.sub(lambda m: f"{int(m[1])}{'.' + m[2] if m[2] not in (None, '00') else ''}{m[3]}", said).split()


def _describe(item: Item) -> set[str]:
    """The words an item can be called by: a timer's label and length; a reminder's text and time, the time with
    or without its am/pm ("the 7 o'clock reminder")."""
    clock = say_clock(item.due)
    said = (say_duration(item.seconds),) if item.kind == "timer" else (clock, clock.split()[0])
    return {w for part in (item.text, *said) for w in _words(part)}


def _new_id() -> str:
    return uuid4().hex[:8]


def _kind(value) -> str:
    if value not in _KINDS:
        raise ValueError(f"unknown kind {value!r}")
    return value


def _number(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"not a number: {value!r}")
    return float(value)


# --- what Jarvis says when they go off ------------------------------------------------------------
def announcement(items: list[Item], now: float) -> list[str]:
    """Sentences for what just went off, in due order: 'Sir, your pasta timer is done.'"""
    lines = []
    for n, item in enumerate(sorted(items, key=lambda i: i.due)):
        late = now - item.due > LATE_S
        when = say_clock(item.due) if _same_day(item.due, now) else say_when(item.due, now)
        if item.kind == "timer":
            label = re.sub(r"\s*timer$", "", item.text, flags=re.I)
            name = f"your {label} timer" if label else f"your timer for {say_duration(item.seconds)}"
            line = f"{name} went off at {when}." if late else f"{name} is done."
        else:
            text = item.text.rstrip(" .!?")
            line = f"a reminder from {when}: {text}." if late else f"a reminder: {text}."
        lines.append(("Sir, " if n == 0 else "And ") + line)
    return lines


def _same_day(a: float, b: float) -> bool:
    return datetime.fromtimestamp(a).date() == datetime.fromtimestamp(b).date()
