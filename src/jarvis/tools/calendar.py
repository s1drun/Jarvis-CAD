"""The calendar tools: list, add and remove events on the user's Google Calendar, answered in speakable sentences.

Removing never happens here on the AI's word: calendar_remove only makes one event the *pending removal*. The
brain then asks the user itself, and only a yes within PENDING_S calls confirm()."""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, time as clock_time, timedelta
from typing import Callable, NamedTuple

from jarvis.gcal import NOT_CONNECTED_MSG, CalendarError, Event
from jarvis.reminders import _hours, _parse_clock, _parse_date, resolve_due, say_clock, say_day, say_when
from jarvis.tools.buses import UNREACHABLE_MSG as BUSES_DOWN_MSG, Buses, fold
from jarvis.tools.outcome import Changed
from jarvis.tools.timers import _minutes, _text

log = logging.getLogger(__name__)

NAMES = ("calendar_events", "calendar_add", "calendar_remove", "calendar_next")
NEXT_DAYS = 7
LIST_MAX = 6
MAX_DAYS = 14
SEARCH_DAYS = 30
DEFAULT_MINUTES = 60
PENDING_S = 120
SHARED_MSG = "That one has other people on it, sir. Better remove it in Google Calendar."
NOT_OWN_MSG = "That one isn't in your own calendar, sir. I can only remove your own events."
REMOVED_MSG = "Removed, sir."
GONE_MSG = "That one was already gone, sir."
# Words that don't name an event: matching on them alone would pick the wrong one ("the call WITH the bank").
_FILLER = {"the", "my", "a", "an", "event", "events", "calendar", "from", "in", "on", "that", "this", "one",
           "it", "entry", "appointment", "with", "for", "to", "at", "and", "of", "about", "today", "tomorrow",
           "am", "pm", "please", "remove", "delete", "monday", "tuesday", "wednesday", "thursday", "friday",
           "saturday", "sunday"}
_DAY_COUNT = re.compile(r"(\d+)\s*(w(?:ee)?k)?", re.I)  # "7 days", "2 weeks": small models write the unit too



class _Advice(NamedTuple):
    text: str
    addressed: bool = False  # the sentence already says "sir" itself


__all__ = ["Calendar", "NAMES", "NOT_CONNECTED_MSG", "SHARED_MSG", "NOT_OWN_MSG", "REMOVED_MSG", "GONE_MSG"]


class Calendar:
    def __init__(self, client, clock: Callable[[], float] = time.time, config=None, buses=None):
        self.client = client  # jarvis.gcal.GoogleCalendar, or None when the calendar isn't set up
        self.clock = clock
        self.config = config  # for the bus settings; None: no bus advice
        self.buses = buses if buses is not None else Buses()
        self._pending: Event | None = None
        self._pending_at = 0.0

    # --- the tools ---------------------------------------------------------------------------
    def run(self, name: str, args: dict) -> str:
        """Call a calendar tool with what the AI sent (a small local model may send extra, missing or odd values).
        A ValueError is a sentence for the AI (a time it couldn't read)."""
        if self.client is None:
            return NOT_CONNECTED_MSG
        a = args if isinstance(args, dict) else {}
        try:
            if name == "calendar_events":
                return self.list_events(_text(a.get("date")), _days(a.get("days")))
            if name == "calendar_add":
                minutes = _minutes(a.get("duration_minutes"))
                return self.add(_text(a.get("title")) or "", _text(a.get("date")), _text(a.get("at")),
                                _text(a.get("period")), minutes, a.get("all_day") is True)
            if name == "calendar_next":
                return self.next_event()
            if name == "calendar_remove":
                return self.remove(_text(a.get("which")) or "", _text(a.get("date")), _text(a.get("at")),
                                   _text(a.get("period")))
        except CalendarError as e:
            return str(e)
        raise KeyError(name)

    def list_events(self, date: str | None, days: int) -> str:
        now = self.clock()
        start, end = self._range(date, min(days, MAX_DAYS))
        note = ""
        if days > MAX_DAYS:  # more was asked for ("this month"): say how far this looked, or it passes for all of it
            span = "next" if start.date() == datetime.fromtimestamp(now).date() else "first"
            note = f" Only the {span} {MAX_DAYS} days are covered: I can't look at more than that at once."
        events = self.client.events(start, end)
        if not events:
            return "Nothing in your calendar then." + note
        said = [_say(e, now) for e in events[:LIST_MAX]]
        if len(events) > LIST_MAX:
            said.append(f"{len(events) - LIST_MAX} more")
        if len(said) == 1:
            return f"In your calendar: {said[0]}." + note
        return f"In your calendar: {', '.join(said[:-1])}, and {said[-1]}." + note

    def next_event(self) -> str:
        """The next timed event that hasn't ended (within a week): when and where, and the bus to it."""
        now = self.clock()
        start = datetime.fromtimestamp(now).astimezone()
        events = self.client.events(start, start + timedelta(days=NEXT_DAYS))
        coming = sorted((e for e in events if not e.all_day and e.end.timestamp() > now), key=lambda e: e.start)
        if not coming:
            return "Nothing in your calendar for the next week, sir."
        event = coming[0]
        if event.start.timestamp() <= now:  # in it now: say so, and still say what comes after
            here = f"You're in {event.title} until {say_clock(event.end.timestamp())}, sir."
            after = next((e for e in coming if e.start.timestamp() > now), None)
            return f"{here} {self._next_sentence(after, now)}" if after else here
        return self._next_sentence(event, now)

    def _next_sentence(self, event: Event, now: float) -> str:
        """"Next is X at 10 am tomorrow in Y, sir. Take the ..." for an event still to start."""
        day = say_day(event.start.timestamp(), now)
        when = say_clock(event.start.timestamp()) + ("" if day == "today" else f" {day}")
        place = f" in {event.location}" if event.location else ""
        said = f"Next is {event.title} at {when}{place}"
        advice = self._bus_advice(event, now)
        if advice is None:
            return said + ", sir."
        return f"{said}. {advice.text}" if advice.addressed else f"{said}, sir. {advice.text}"

    def lesson_line(self, events: list[Event], now: float) -> str | None:
        """For the briefing: the first timed event still to start, and the bus to it; None when there is none,
        there are no bus settings or the bus timetable can't be reached (then the briefing says no more)."""
        ahead = sorted((e for e in events if not e.all_day and e.start.timestamp() > now), key=lambda e: e.start)
        if not ahead:
            return None
        event = ahead[0]
        advice = self._bus_advice(event, now, quiet=True)
        if advice is None:
            return None
        place = f" in {event.location}" if event.location else ""
        return f"First up is {event.title}{place}. {advice.text}"

    def _bus_advice(self, event: Event, now: float, quiet: bool = False) -> _Advice | None:
        """Which bus to take for `event` and when to leave home; None with no bus settings (or, if `quiet`, when
        the timetable can't be reached)."""
        config = self.config
        if config is None or not config.bus_from.strip() or not config.bus_to.strip():
            return None
        places = [fold(p) for p in config.bus_places if fold(p)]
        if places and event.location and not any(p in fold(event.location) for p in places):
            return None  # the bus doesn't go there; no place at all (a lesson without a room) still gets advice
        walk = timedelta(minutes=config.walk_minutes)
        arrive_by = event.start - timedelta(minutes=config.arrive_early_minutes)
        not_before = datetime.fromtimestamp(now).astimezone() + walk  # the first bus one can still reach
        try:
            plan = self.buses.plan(config.bus_from.strip(), config.bus_to.strip(), arrive_by, not_before)
        except Exception as e:  # noqa: BLE001 - Buses doesn't raise, but a lesson answer must not depend on it
            log.warning("bus lookup failed: %s", type(e).__name__)
            plan = None
        if plan is None:
            return None if quiet else _Advice(BUSES_DOWN_MSG, True)
        if plan.best is not None:
            return _Advice(self._take(plan.best, walk))
        late = plan.next
        if late is None:
            return _Advice("I can't find a bus that gets you there in time, sir.", True)
        if late.arrives <= event.start:  # not 5 minutes early, but still before it starts
            return _Advice(f"{self._take(late, walk, tail=False)}; it gets there at "
                           f"{say_clock(late.arrives.timestamp())}, cutting it fine.")
        now_word = " now" if event.start.date() == datetime.fromtimestamp(now).date() else ""
        return _Advice(f"You won't make it by bus{now_word}, sir; the next one gets there at "
                       f"{say_clock(late.arrives.timestamp())}.", True)

    @staticmethod
    def _take(ride, walk: timedelta, tail: bool = True) -> str:
        live = ", by live times" if ride.live else ""
        leave = say_clock((ride.departs - walk).timestamp())
        head = f"Take the {ride.line} at {say_clock(ride.departs.timestamp())} from {ride.stop}"
        return f"{head}{live}; leave home by {leave}." if tail else f"{head}{live} and leave home by {leave}"

    def add(self, title: str, date: str | None, at: str | None, period: str | None, minutes: float | None,
            all_day: bool) -> str:
        title = title.strip()
        if not title:
            raise ValueError("What should the event be called? Ask the user.")
        now = self.clock()
        if at and not all_day:
            start = datetime.fromtimestamp(resolve_due(now, at=at, period=period, date=date)).astimezone()
            length = timedelta(minutes=minutes if minutes and minutes > 0 else DEFAULT_MINUTES)
            event = self.client.add(title, start, start + length, all_day=False)
        elif date or all_day:  # all day with no date said: today
            day = _parse_date(date, now) if date else datetime.fromtimestamp(now).date()
            start = datetime.combine(day, clock_time()).astimezone()
            end = datetime.combine(day + timedelta(days=1), clock_time()).astimezone()
            event = self.client.add(title, start, end, all_day=True)
        else:
            raise ValueError("When is it? Ask the user for the day, and the time if it has one.")
        return Changed(f"Added {_say(event, now)}.")

    def remove(self, which: str, date: str | None, at: str | None = None, period: str | None = None) -> str:
        """Find the event `which` names (on `date`, at `at` if given). Exactly one of the user's own, named by every
        word: it becomes the pending removal and the brain asks. A looser match is only offered. Never deletes."""
        if self.pending is not None:  # two in one go: the first stays, as its question is the one the user hears
            return (f"One removal is already waiting for the user's answer ({self.question()}), so "
                    f"{which or 'this one'} was not asked about. Once they have answered, tell them it is still to "
                    "do and call calendar_remove for it again.")
        now = self.clock()
        if date:
            start, end = self._range(date, 1)
        else:
            start = datetime.fromtimestamp(now).astimezone()
            end = start + timedelta(days=SEARCH_DAYS)
        events = self.client.events(start, end)
        if at:  # before the words: "the event at 3" names no title, and the time alone may single one out
            hour, minute, said = _parse_clock(at)
            hours = _hours(hour, said or ((period or "").lower().replace(".", "") or None))
            events = [e for e in events if not e.all_day and e.start.hour in hours and e.start.minute == minute]
        found, exact = _match(which, events)
        if not found:
            return f"Nothing called {which or 'that'} in your calendar{' that day' if date else ' in the next month'}."
        own = [e for e in found if e.own]  # only the user's own calendar is ever removed from
        if not own:
            return NOT_OWN_MSG
        found = own
        if not exact:
            listed = ", ".join(_say(e, now) for e in found[:LIST_MAX])
            return (f"Closest: {listed}. Ask the user if that's the one; if so, call calendar_remove again with its "
                    "exact title.")
        if len({(e.title.lower(), e.start, e.end, e.all_day) for e in found}) > 1:
            listed = ", ".join(_say(e, now) for e in found[:LIST_MAX])
            return f"Several match: {listed}. Ask the user which one, by its day and time."
        event = found[0]  # copies with the same title and start can't be told apart: the first of them will do
        if event.shared:
            return SHARED_MSG
        if not event.own:  # unreachable above, but nothing else may ever become the pending removal
            return NOT_OWN_MSG
        self._pending, self._pending_at = event, now
        return f"Asked the user: {self.question()}"

    def today_events(self) -> list[Event] | None:
        """For the briefing: today's events still to come; None if not connected or unreachable."""
        if self.client is None:
            return None
        try:
            return self.client.events(*self._range(None, 1))
        except CalendarError:
            return None

    # --- the confirmation ----------------------------------------------------------------------
    @property
    def pending(self) -> Event | None:
        if self._pending is not None and self.clock() - self._pending_at > PENDING_S:
            self._pending = None
        return self._pending

    def question(self) -> str:
        event = self.pending
        return f"Remove {_say(event, self.clock())}, sir?" if event else ""

    def confirm(self) -> str:
        """The user said yes: remove the pending event."""
        event, self._pending = self.pending, None
        if event is None:
            return "There's nothing waiting to be removed, sir."
        try:
            removed = self.client.delete(event.id)
        except CalendarError as e:
            return str(e)
        return GONE_MSG if removed is False else REMOVED_MSG  # False: Google no longer had it

    def drop(self) -> bool:
        had, self._pending = self.pending is not None, None
        return had

    # --- helpers ---------------------------------------------------------------------------------
    def _range(self, date: str | None, days: int) -> tuple[datetime, datetime]:
        now = self.clock()
        day = _parse_date(date, now) if date else datetime.fromtimestamp(now).date()
        start = datetime.combine(day, clock_time()).astimezone()
        end = datetime.combine(day + timedelta(days=days), clock_time()).astimezone()
        if day == datetime.fromtimestamp(now).date():
            start = datetime.fromtimestamp(now).astimezone()  # today: from now on, so what's over isn't read out
        return start, end


def _days(value) -> int:
    """How many days were asked for, from 7, "7", "7 days" or "2 weeks"; 1 (the default) when not given or it can't
    be read. Not capped here: list_events caps it, and says so."""
    try:
        days = int(float(str(value).strip())) if _text(value) is not None else 1
    except (ValueError, OverflowError):
        m = _DAY_COUNT.search(str(value))
        days = int(m.group(1)) * (7 if m.group(2) else 1) if m else 1
    return max(1, days)


def _say(event: Event, now: float) -> str:
    if event.all_day:
        last = (event.end - timedelta(seconds=1)).timestamp()  # its last day: it ends at the midnight after
        if event.start.timestamp() <= now <= last:  # running now: never said by the day it began ("yesterday")
            day = say_day(last, now)
            return f"{event.title}, all day {day if day == 'today' else 'until ' + day.removeprefix('on ')}"
        return f"{event.title}, all day {say_day(event.start.timestamp(), now)}"
    return f"{event.title} at {say_when(event.start.timestamp(), now)}"


def _all_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", text.lower()))


def _words(text: str) -> set[str]:
    return _all_words(text) - _FILLER


def _match(which: str, events: list[Event]) -> tuple[list[Event], bool]:
    """(events, exact): those whose title has every word of `which` (exact), else any of them (not exact, only
    ever offered). No words ("it") and one event: that one; else one whose whole title was said ("the appointment"
    for "Appointment"), as such a title has no other words to go by."""
    wanted = _words(which)
    if not wanted:
        said = _all_words(which)
        named = [e for e in events if _all_words(e.title) and _all_words(e.title) <= said]
        return (events if len(events) == 1 else named), True
    every = [e for e in events if wanted <= _words(e.title)]
    if every:
        return every, True
    return [e for e in events if wanted & _words(e.title)], False
