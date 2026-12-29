"""What every tool says, and whether it counts as having changed something.

Written against the code as it was before step 4 (the tools stating their own outcome), so the rest of step 4
could prove it changed nothing: `CASES` pins, for every tool, the exact reply of every sentence the tool can say
(`text`) and whether it changed something (`changed`), first as the old text test (`brain._changed`) answered,
now as `registry.run_tool` says from the tool's own mark. Rows whose id starts with O<n> are oddities found in a
code-health review: O1 to O7 were fixed and O8 to O13 kept as they were.

The brain only asks "did it change" in `Brain._run`; `_run_kept` then keeps a turn whose later model call fails.
The last tests here pin that for all three brains (Claude, Ollama, llama-server).

To add a row for a reply the tools say today, write it with `"?", None` and run `python tests/test_tool_outcomes.py`:
it prints today's reply and answer for every row that still has a `?`. Check the answer by eye (did the tool
change something?) before writing both into the row.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, NamedTuple
from unittest.mock import MagicMock

import anthropic
import httpx
import pytest
from spotipy.exceptions import SpotifyException

from fake_cad import FakeApp, FakeAssembly, FakePart
from fakes import FakeClient, Turn, tool_use
from jarvis.addons.files import TOOL_TEMPLATE
from jarvis.addons.store import Addons
from jarvis.brain import DONE_MSG, Brain
from jarvis.config import Config
from jarvis.gcal import CalendarError, Event
from jarvis.memory import Memory
from jarvis.pc import PC, Window
from jarvis.projects import Projects
from jarvis.reminders import Reminders
from jarvis.tools.cad import Cad
from jarvis.tools.calendar import Calendar
from jarvis.tools.notes import Notes
from jarvis.tools.outcome import Changed
from jarvis.tools.projects import ProjectTools
from jarvis.tools.registry import CHANGING_TOOLS, ToolContext, dispatch, run_tool
from jarvis.tools.spotify import SpotifyController


class Case(NamedTuple):
    id: str
    tool: str
    args: dict
    setup: Callable[[Path], ToolContext]  # builds the context in tmp_path
    text: object  # the exact reply (a str; a list for the tools that answer with a picture)
    changed: bool  # whether it changed something (run_tool's answer)
    prep: Callable[[pytest.MonkeyPatch], None] | None = None  # patches a module for this row only


def ctx_of(**kw) -> ToolContext:
    kw.setdefault("spotify", None)
    kw.setdefault("config", Config(home_city="Tallinn"))
    return ToolContext(**kw)


# --- timers and reminders ----------------------------------------------------------------------------------------
NOW = datetime(2026, 12, 4, 15, 0).timestamp()  # Friday, 3 pm


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def timers(tmp, *, clock=None, timer=(), reminder=(), fired=0, many=0):
    """Reminders with a fixed clock; `timer` = (minutes, label), `reminder` = (text, in_minutes); the first `fired`
    of them (in the order given) have already gone off."""
    clock = clock or Clock()
    r = Reminders(tmp / "r.json", clock=clock)
    for minutes, label in timer:
        r.add_timer(minutes * 60, label)
    for text, in_minutes in reminder:
        r.add_reminder(text, clock() + in_minutes * 60)
    for i in range(many):
        r.add_timer(3600 + i, None)
    if fired:
        clock.t += 24 * 3600 if fired == 99 else 10 * 60
        r.pop_due()
    return ctx_of(reminders=r)


def fired_timers(tmp, *items):
    """Timers/reminders that were due 1 minute ago (just went off), plus others still running."""
    clock = Clock()
    r = Reminders(tmp / "r.json", clock=clock)
    for kind, text, minutes in items:
        if kind == "timer":
            r.add_timer(minutes * 60, text)
        else:
            r.add_reminder(text, clock() + minutes * 60)
    clock.t += 120
    r.pop_due()
    return ctx_of(reminders=r)


class BrokenReminders(Reminders):
    def add_timer(self, seconds, label=None):
        raise RuntimeError("boom")


TIMER_ROWS = [
    Case("set_timer-label", "set_timer", {"minutes": 10, "label": "pasta"}, timers, 'Pasta timer set for 10 minutes', True),
    Case("set_timer-no-label", "set_timer", {"minutes": 5, "label": None}, timers, 'Timer set for 5 minutes', True),
    Case("set_timer-seconds", "set_timer", {"minutes": "90 seconds"}, timers, 'Timer set for 1 minute and 30 seconds', True),
    Case("set_timer-no-minutes", "set_timer", {"label": None}, timers, 'How long should the timer run? Ask the user.', False),
    Case("set_timer-too-long", "set_timer", {"minutes": 1500}, timers, 'A timer can run from one second to 24 hours.', False),
    Case("set_timer-unreadable", "set_timer", {"minutes": "soon"}, timers, "Couldn't read the minutes 'soon': pass a number.", False),
    Case("set_timer-50-limit", "set_timer", {"minutes": 5}, lambda t: timers(t, many=50), 'There are 50 timers and reminders already: cancel some first.', False),
    Case("set_timer-tool-failed", "set_timer", {"minutes": 5},
         lambda t: ctx_of(reminders=BrokenReminders(t / "r.json", clock=Clock())), 'The set_timer tool failed: boom', False),
    Case("timers-unavailable", "set_timer", {"minutes": 5}, lambda t: ctx_of(), "Timers aren't available right now.", False),
    Case("set_reminder-at", "set_reminder",
         {"text": "call mum", "in_minutes": None, "at": "7:00", "period": None, "date": None}, timers, 'Reminder set for 7 pm today, in 4 hours: call mum', True),
    Case("set_reminder-in-minutes", "set_reminder",
         {"text": "check the oven", "in_minutes": 20, "at": None, "period": None, "date": None}, timers, 'Reminder set for 3:20 pm today, in 20 minutes: check the oven', True),
    Case("set_reminder-another-day", "set_reminder",
         {"text": "pay rent", "in_minutes": None, "at": "9:00", "period": None, "date": "2026-12-07"}, timers,
         'Reminder set for 9 am on Monday, in 2 days and 18 hours: pay rent', True),
    Case("O2-set_reminder-text-says-set-for", "set_reminder",
         {"text": "get the table set for dinner", "in_minutes": 30, "at": None, "period": None, "date": None},
         timers, 'Reminder set for 3:30 pm today, in 30 minutes: get the table set for dinner', True),
    Case("set_reminder-no-time", "set_reminder",
         {"text": "x", "in_minutes": None, "at": None, "period": None, "date": None}, timers, 'No time given: ask the user when.', False),
    Case("set_reminder-same-time-rolls-to-tomorrow", "set_reminder",
         {"text": "x", "in_minutes": None, "at": "3:00", "period": "pm", "date": None}, timers, 'Reminder set for 3 pm tomorrow, in 1 day: x', True),
    Case("set_reminder-negative", "set_reminder",
         {"text": "x", "in_minutes": -5, "at": None, "period": None, "date": None}, timers, 'The time must be in the future.', False),
    Case("set_reminder-bad-time", "set_reminder",
         {"text": "x", "in_minutes": None, "at": "25:99", "period": None, "date": None}, timers, "Couldn't read the time '25:99': pass it as H:MM.", False),
    Case("set_reminder-bad-date", "set_reminder",
         {"text": "x", "in_minutes": None, "at": "9:00", "period": None, "date": "tomorrowish"}, timers, "Couldn't read the date 'tomorrowish': pass it as YYYY-MM-DD.", False),
    Case("set_reminder-too-far", "set_reminder",
         {"text": "x", "in_minutes": 600000, "at": None, "period": None, "date": None}, timers, "That's more than a year away.", False),
    Case("set_reminder-no-text", "set_reminder",
         {"text": "", "in_minutes": 5, "at": None, "period": None, "date": None}, timers, 'What should I remind them about? Ask the user.', False),
    Case("set_reminder-50-limit", "set_reminder",
         {"text": "x", "in_minutes": 5, "at": None, "period": None, "date": None}, lambda t: timers(t, many=50),
         'There are 50 timers and reminders already: cancel some first.', False),
    Case("list_reminders-none", "list_reminders", {}, timers, "No timers or reminders are running. It's 3 pm.", False),
    Case("list_reminders-some", "list_reminders", {},
         lambda t: timers(t, timer=[(10, "pasta"), (5, None)], reminder=[("call mum", 240)]), "It's 3 pm. Timer for 5 minutes: 5 minutes left. Pasta timer: 10 minutes left. Reminder at 7 pm today to call mum.", False),
    Case("list_reminders-many", "list_reminders", {}, lambda t: timers(t, many=8), "It's 3 pm. Timer for 1 hour: 1 hour left. Timer for 1 hour: 1 hour left. Timer for 1 hour: 1 hour left. Timer for 1 hour: 1 hour left. Timer for 1 hour: 1 hour left. And 3 more.", False),
    Case("cancel_reminder-one", "cancel_reminder", {"which": "pasta"},
         lambda t: timers(t, timer=[(10, "pasta")], reminder=[("call mum", 240)]), 'Cancelled the pasta timer', True),
    Case("cancel_reminder-reminder", "cancel_reminder", {"which": "call mum"},
         lambda t: timers(t, timer=[(10, "pasta")], reminder=[("call mum", 240)]), 'Cancelled the reminder to call mum', True),
    Case("cancel_reminder-several", "cancel_reminder", {"which": "all timers"},
         lambda t: timers(t, timer=[(10, "pasta"), (5, "tea")], reminder=[("call mum", 240)]), 'Cancelled 2 timers', True),
    Case("cancel_reminder-everything", "cancel_reminder", {"which": "everything"},
         lambda t: timers(t, timer=[(10, "pasta"), (5, "tea")], reminder=[("call mum", 240)]), 'Cancelled 2 timers and 1 reminder', True),
    Case("cancel_reminder-nothing", "cancel_reminder", {"which": "pasta"}, timers, "There's nothing to cancel", False),
    Case("cancel_reminder-no-such", "cancel_reminder", {"which": "xylophone"},
         lambda t: timers(t, timer=[(10, "pasta")]), "There's no timer or reminder like that. Running: the pasta timer.", False),
    Case("cancel_reminder-which-one", "cancel_reminder", {},
         lambda t: timers(t, timer=[(5, None), (10, "pasta")]), 'Which one: the timer for 5 minutes, or the pasta timer?', False),
    Case("cancel_reminder-just-fired", "cancel_reminder", {"which": "timer"},
         lambda t: fired_timers(t, ("timer", "pasta", 1), ("timer", "rice", 10)), 'The pasta timer has already gone off. The rice timer is still running', False),
    Case("cancel_reminder-just-fired-only", "cancel_reminder", {"which": "the timer"},
         lambda t: fired_timers(t, ("timer", None, 1)), 'The timer for 1 minute has already gone off', False),
    Case("O2-cancel-which-one", "cancel_reminder", {},
         lambda t: timers(t, timer=[(10, "pasta")], reminder=[("get the table set for dinner", 30)]), 'Which one: the pasta timer, or the reminder to get the table set for dinner?', False),
    Case("O2-cancel-no-such-running", "cancel_reminder", {"which": "xylophone"},
         lambda t: timers(t, reminder=[("get the table set for dinner", 30)]), "There's no timer or reminder like that. Running: the reminder to get the table set for dinner.", False),
    Case("O2-cancel-already-gone-off", "cancel_reminder", {"which": "reminder"},
         lambda t: fired_timers(t, ("reminder", "get the table set for dinner", 1)), 'The reminder to get the table set for dinner has already gone off', False),
    Case("snooze_reminder-after-fire", "snooze_reminder", {"minutes": None},
         lambda t: fired_timers(t, ("timer", "pasta", 1)), 'Snoozed for 10 minutes', True),
    Case("snooze_reminder-minutes", "snooze_reminder", {"minutes": 5},
         lambda t: fired_timers(t, ("timer", "pasta", 1)), 'Snoozed for 5 minutes', True),
    Case("snooze_reminder-nothing", "snooze_reminder", {}, timers, "There's nothing to snooze", False),
]


# --- memory -----------------------------------------------------------------------------------------------------
def memory(tmp, *facts):
    m = Memory(tmp / "memory.json", clock=lambda: datetime(2026, 12, 4, 20, 0).timestamp())
    for f in facts:
        m.add(f)
    return ctx_of(memory=m)


def full_memory(tmp):
    m = Memory(tmp / "memory.json")
    for i in range(300):
        m.add(f"fact number {i}")
    return ctx_of(memory=m)


class BrokenMemory:
    def items(self):
        raise RuntimeError("boom")

    def add(self, text):
        raise RuntimeError("boom")


COFFEE = ("my sister is called Anna", "my brother is called Mart", "I take my coffee black",
          "Mart's birthday is in June")

MEMORY_ROWS = [
    Case("remember-new", "remember", {"fact": "my sister is called Anna"}, memory, "I'll remember that", True),
    Case("remember-already", "remember", {"fact": "My sister is called Anna."},
         lambda t: memory(t, "my sister is called Anna"), 'I already remember that', False),
    Case("remember-secret", "remember", {"fact": "my password is hunter2"}, memory, "I don't keep passwords, PINs or codes: a memory file isn't the place for them.", False),
    Case("remember-nothing", "remember", {}, memory, 'What should I remember? Ask the user.', False),
    Case("remember-too-long", "remember", {"fact": "x " * 200}, memory, "That's too long to remember: put it in one short sentence.", False),
    Case("remember-full", "remember", {"fact": "one more"}, full_memory, 'I can remember 300 things at most: forget some first.', False),
    Case("remember-tool-failed", "remember", {"fact": "my sister is called Anna"},
         lambda t: ctx_of(memory=BrokenMemory()), 'The remember tool failed: boom', False),
    Case("memory-unavailable", "remember", {"fact": "my sister is called Anna"}, lambda t: ctx_of(), "Memory isn't available right now.", False),
    Case("forget-empty", "forget", {"which": "my sister"}, memory, "There's nothing in my memory", False),
    Case("forget-done", "forget", {"which": "my sister's name"}, lambda t: memory(t, *COFFEE), 'Forgotten: my sister is called Anna', True),
    Case("forget-none-like-that", "forget", {"which": "my car"}, lambda t: memory(t, *COFFEE), "I don't remember anything like that", False),
    Case("forget-which-one", "forget", {"which": "Mart"}, lambda t: memory(t, *COFFEE), "Which one: 'Mart's birthday is in June', or 'my brother is called Mart'?", False),
    Case("forget-everything", "forget", {"which": "everything"}, lambda t: memory(t, *COFFEE), "To forget everything, use Forget everything under Memory in the page's settings", False),
    Case("forget-everything-about-one", "forget", {"which": "everything about my sister"},
         lambda t: memory(t, *COFFEE), 'Forgotten: my sister is called Anna', True),
]


# --- the PC ------------------------------------------------------------------------------------------------------
APPS = [("Steam", "C:\\Program Files (x86)\\Steam\\steam.exe"), ("Google Chrome", "Chrome"),
        ("Notepad", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"), ("Notepad++", "NPP"),
        ("Microsoft Word", "Word"), ("Microsoft Excel", "Excel"), ("Uninstall Steam", "uninstall")]
OWN_PID = 4242


class FakeWindows:
    """Stands in for Windows: what Jarvis asked it to do is recorded, nothing is done."""

    def __init__(self, apps=APPS, windows=(), muted=False, volume=0.5, fail=None, fail_lock=None):
        self.apps, self.open_windows, self.muted, self.volume, self.fail = list(apps), list(windows), muted, volume, fail
        self.fail_lock = fail_lock
        self.done = []

    def _maybe_fail(self):
        if self.fail:
            raise OSError(5, self.fail)

    def start_apps(self):
        return list(self.apps)

    def launch(self, app_id):
        self._maybe_fail()
        self.done.append(("launch", app_id))

    def windows(self):
        return list(self.open_windows)

    def ancestors(self, pid):
        return set()

    def console_windows(self):
        return set()

    def close_window(self, hwnd):
        self.done.append(("close", hwnd))

    def open_url(self, url):
        self.done.append(("url", url))

    def get_volume(self):
        return self.volume

    def set_volume(self, v):
        self.volume = v

    def get_mute(self):
        return self.muted

    def set_mute(self, m):
        self.muted = m

    def media_key(self, action):
        self.done.append(("media", action))

    def lock(self):
        if self.fail_lock:
            raise OSError(5, self.fail_lock)
        self.done.append(("lock",))


def pc(tmp, **kw):
    return ctx_of(pc=PC(FakeWindows(**kw), clock=Clock(0.0), own_pid=OWN_PID))


CHROME = Window(1, 100, "YouTube - Google Chrome", "chrome.exe")
CHROME_CLOSING = Window(1, 100, "Closing time - YouTube - Google Chrome", "chrome.exe")
STEAM = Window(2, 200, "Steam", "steam.exe")
NOTEPAD = Window(3, 300, "Untitled - Notepad", "notepad.exe")
NPP = Window(4, 400, "new 1 - Notepad++", "notepad++.exe")
EXPLORER = Window(5, 500, "File Explorer", "explorer.exe")
CHROME2 = Window(6, 600, "Docs - Google Chrome", "chrome.exe")
EDGE = Window(7, 700, "Docs - Microsoft Edge", "msedge.exe")

PC_ROWS = [
    Case("open_app-steam", "open_app", {"name": "Steam"}, pc, 'Opening Steam', True),
    Case("open_app-covers-more", "open_app", {"name": "chrome"}, pc, 'Opening Google Chrome', True),
    Case("open_app-unknown", "open_app", {"name": "Zorglub"}, pc, "I can't find a program called Zorglub on this PC", False),
    Case("open_app-which-one", "open_app", {"name": "microsoft"}, pc, 'Which one: Microsoft Excel, or Microsoft Word?', False),
    Case("open_app-no-name", "open_app", {}, pc, 'Which program? Ask the user.', False),
    Case("open_app-windows-refused", "open_app", {"name": "Steam"}, lambda t: pc(t, fail="Access is denied"),
         "Windows didn't let me do that (Access is denied)", False),
    Case("open_app-not-windows", "open_app", {"name": "Steam"}, lambda t: ctx_of(pc=PC(None)), 'PC control works on Windows only', False),
    Case("pc-unavailable", "open_app", {"name": "Steam"}, lambda t: ctx_of(), "PC control isn't available right now.", False),
    Case("close_app-program", "close_app", {"name": "steam"}, lambda t: pc(t, windows=[STEAM]), 'Closing Steam', True),
    Case("close_app-title-part", "close_app", {"name": "untitled"}, lambda t: pc(t, windows=[NOTEPAD]), 'Closing Untitled', True),
    Case("close_app-browser-itself", "close_app", {"name": "chrome"}, lambda t: pc(t, windows=[CHROME, CHROME2]),
         'Closing Chrome', True),
    Case("close_app-nothing-open", "close_app", {"name": "steam"}, pc, 'Nothing called steam is open', False),
    Case("close_app-protected", "close_app", {"name": "explorer"}, lambda t: pc(t, windows=[EXPLORER]), "I'd rather not close that, sir", False),
    Case("close_app-which-programs", "close_app", {"name": "note"}, lambda t: pc(t, windows=[NOTEPAD, NPP]),
         'Which one: Notepad, or Notepad++?', False),
    Case("close_app-exact-program-among-similar", "close_app", {"name": "notepad"},
         lambda t: pc(t, windows=[NOTEPAD, NPP]), 'Closing Notepad', True),
    Case("close_app-which-docs", "close_app", {"name": "docs"}, lambda t: pc(t, windows=[CHROME2, EDGE]), 'Which one: Docs - Google Chrome, or Docs - Microsoft Edge?', False),
    Case("close_app-browser-tab", "close_app", {"name": "youtube"},
         lambda t: pc(t, windows=[Window(1, 100, "YouTube - Google Chrome", "chrome.exe")]), 'YouTube is a tab in Google Chrome. I can only close the whole window, with all its tabs; say "close Chrome" for that', False),
    Case("O3-close_app-tab-refusal-starts-closing", "close_app", {"name": "closing time"},
         lambda t: pc(t, windows=[CHROME_CLOSING]), 'Closing time is a tab in Google Chrome. I can only close the whole window, with all its tabs; say "close Chrome" for that', False),
    Case("close_app-no-name", "close_app", {}, pc, 'Which program? Ask the user.', False),
    Case("open_website-youtube", "open_website", {"url": "youtube.com"}, pc, 'Opening youtube.com', True),
    Case("open_website-bare-name", "open_website", {"url": "youtube"}, pc, 'Opening youtube.com', True),
    Case("open_website-no-address", "open_website", {"url": None}, pc, 'Give me a web address, like youtube.com', False),
    Case("open_website-bad-scheme", "open_website", {"url": "javascript:alert(1)"}, pc, 'I only open web addresses (http or https)', False),
    Case("pc_volume-mute", "pc_volume", {"level": None, "step": None, "mute": True}, pc, 'PC sound muted', True),
    Case("O10-pc_volume-already-muted", "pc_volume", {"level": None, "step": None, "mute": True},
         lambda t: pc(t, muted=True), 'PC sound muted', True),
    Case("pc_volume-level", "pc_volume", {"level": 30, "step": None, "mute": None}, pc, 'PC volume at 30 percent', True),
    Case("pc_volume-step-up", "pc_volume", {"level": None, "step": "up", "mute": None}, pc, 'PC volume at 60 percent', True),
    Case("pc_volume-unmute", "pc_volume", {"level": None, "step": None, "mute": False},
         lambda t: pc(t, muted=True), 'PC sound on, at 50 percent', True),
    Case("pc_volume-level-unmutes", "pc_volume", {"level": 40, "step": None, "mute": None},
         lambda t: pc(t, muted=True), 'PC volume at 40 percent', True),
    Case("pc_volume-ask", "pc_volume", {"level": None, "step": None, "mute": None}, pc, 'PC volume is at 50 percent', False),
    Case("pc_volume-ask-muted", "pc_volume", {"level": None, "step": None, "mute": None},
         lambda t: pc(t, muted=True), 'PC volume is at 50 percent, muted', False),
    Case("O10-pc_volume-unmute-nothing-to-do", "pc_volume", {"level": None, "step": None, "mute": False}, pc,
         'PC volume at 50 percent', True),
    Case("O10-pc_volume-step-up-at-100", "pc_volume", {"level": None, "step": "up", "mute": None},
         lambda t: pc(t, volume=1.0), 'PC volume at 100 percent', True),
    Case("media_key-play_pause", "media_key", {"action": "play_pause"}, pc, 'Pressed play/pause', True),
    Case("media_key-next", "media_key", {"action": "next"}, pc, 'Skipped ahead', True),
    Case("media_key-previous", "media_key", {"action": "previous"}, pc, 'Went back', True),
    Case("media_key-stop", "media_key", {"action": "stop"}, pc, 'Pressed stop', True),
    Case("media_key-bad", "media_key", {"action": "rewind"}, pc, 'A media key is play_pause, next, previous or stop.', False),
    Case("lock_pc", "lock_pc", {}, pc, 'Locking the PC', True),
    Case("lock_pc-refused", "lock_pc", {}, lambda t: pc(t, fail_lock="Access is denied"), "Windows didn't let me do that (Access is denied)", False),
]


# --- calendar ---------------------------------------------------------------------------------------------------
CAL_NOW = datetime(2026, 12, 5, 20, 0).astimezone()  # Saturday, 8 pm


def at(day, hour=0, minute=0):
    return datetime(2026, 12, day, hour, minute).astimezone()


def event(title, day, hour=None, *, id=None, shared=False, minutes=60, own=True, location=""):
    if hour is None:
        start = at(day)
        return Event(id or title, title, start, start + timedelta(days=1), True, shared, own, location)
    start = at(day, hour)
    return Event(id or title, title, start, start + timedelta(minutes=minutes), False, shared, own, location)


class FakeGoogle:
    def __init__(self, events=(), fail=None):
        self.stored, self.fail = list(events), fail

    def events(self, start, end):
        if self.fail:
            raise CalendarError(self.fail)
        return [e for e in self.stored if e.end > start and e.start < end]

    def add(self, title, start, end, all_day):
        if self.fail:
            raise CalendarError(self.fail)
        return Event("new", title, start, end, all_day, False)

    def delete(self, event_id):
        return True


def calendar(tmp, *events, fail=None):
    return ctx_of(calendar=Calendar(FakeGoogle(events, fail), clock=Clock(CAL_NOW.timestamp())))


ADD_TIMED = {"title": "dentist", "date": "2026-12-11", "at": "15:00", "period": None, "duration_minutes": None,
             "all_day": None}
CAL_ROWS = [
    Case("calendar_add-timed", "calendar_add", ADD_TIMED, calendar, 'Added dentist at 3 pm on Friday.', True),
    Case("calendar_add-all-day", "calendar_add",
         {"title": "trip", "date": "2026-12-12", "at": None, "period": None, "duration_minutes": None,
          "all_day": True}, calendar, 'Added trip, all day on 12 December.', True),
    Case("calendar_add-all-day-today", "calendar_add",
         {"title": "trip", "date": None, "at": None, "period": None, "duration_minutes": None, "all_day": True},
         calendar, 'Added trip, all day today.', True),
    Case("calendar_add-no-title", "calendar_add", {**ADD_TIMED, "title": ""}, calendar, 'What should the event be called? Ask the user.', False),
    Case("calendar_add-no-time", "calendar_add", {**ADD_TIMED, "date": None, "at": None}, calendar, 'When is it? Ask the user for the day, and the time if it has one.', False),
    Case("calendar_add-bad-time", "calendar_add", {**ADD_TIMED, "at": "25:99"}, calendar, "Couldn't read the time '25:99': pass it as H:MM.", False),
    Case("calendar_add-unreachable", "calendar_add", ADD_TIMED,
         lambda t: calendar(t, fail="I can't reach Google Calendar right now, sir."), "I can't reach Google Calendar right now, sir.", False),
    Case("calendar-not-connected", "calendar_add", ADD_TIMED, lambda t: ctx_of(), "Your calendar isn't connected yet, sir. Run Jarvis setup.", False),
    Case("calendar-client-none", "calendar_add", ADD_TIMED,
         lambda t: ctx_of(calendar=Calendar(None, clock=Clock(CAL_NOW.timestamp()))), "Your calendar isn't connected yet, sir. Run Jarvis setup.", False),
    Case("calendar_events-some", "calendar_events", {"date": None, "days": 7},
         lambda t: calendar(t, event("presentation", 5, 21), event("gym", 6, 9), event("dentist", 8)), 'In your calendar: presentation at 9 pm today, gym at 9 am tomorrow, and dentist, all day on Tuesday.', False),
    Case("calendar_events-none", "calendar_events", {"date": None, "days": None}, calendar, 'Nothing in your calendar then.', False),
    Case("calendar_events-unreachable", "calendar_events", {"date": None, "days": None},
         lambda t: calendar(t, fail="I can't reach Google Calendar right now, sir."), "I can't reach Google Calendar right now, sir.", False),
    Case("calendar_next-coming", "calendar_next", {},
         lambda t: calendar(t, event("lecture", 6, 10, location="Room 4")), 'Next is lecture at 10 am tomorrow in Room 4, sir.', False),
    Case("calendar_next-none", "calendar_next", {}, calendar, 'Nothing in your calendar for the next week, sir.', False),
    Case("calendar_remove-asks", "calendar_remove", {"which": "presentation", "date": None},
         lambda t: calendar(t, event("presentation", 7, 18)), 'Asked the user: Remove presentation at 6 pm on Monday, sir?', False),
    Case("calendar_remove-nothing", "calendar_remove", {"which": "presentation", "date": None}, calendar, 'Nothing called presentation in your calendar in the next month.', False),
    Case("calendar_remove-shared", "calendar_remove", {"which": "presentation", "date": None},
         lambda t: calendar(t, event("presentation", 7, 18, shared=True)), 'That one has other people on it, sir. Better remove it in Google Calendar.', False),
    Case("calendar_remove-not-own", "calendar_remove", {"which": "presentation", "date": None},
         lambda t: calendar(t, event("presentation", 7, 18, own=False)), "That one isn't in your own calendar, sir. I can only remove your own events.", False),
    Case("calendar_remove-closest", "calendar_remove", {"which": "presentation final", "date": None},
         lambda t: calendar(t, event("presentation draft", 7, 18)), "Closest: presentation draft at 6 pm on Monday. Ask the user if that's the one; if so, call calendar_remove again with its exact title.", False),
    Case("calendar_remove-several", "calendar_remove", {"which": "gym", "date": None},
         lambda t: calendar(t, event("gym", 7, 9, id="a"), event("gym", 8, 9, id="b")), 'Several match: gym at 9 am on Monday, gym at 9 am on Tuesday. Ask the user which one, by its day and time.', False),
]


# --- notes ------------------------------------------------------------------------------------------------------
def notes(tmp, *existing, last=None):
    desk = tmp / "desk"
    desk.mkdir()
    for name, text in existing:
        (desk / f"{name}.txt").write_bytes(text.encode("utf-8"))
    n = Notes(folder=lambda: desk, open_file=lambda p: None)
    if last:
        n.last = desk / f"{last}.txt"
    return ctx_of(notes=n)


NOTE_ROWS = [
    Case("note-new", "note", {"action": "new", "title": "Shopping", "text": "milk"}, notes, 'Made the note Shopping on the desktop and opened it in Notepad.', True),
    Case("note-new-no-text", "note", {"action": "new", "title": "Shopping", "text": ""}, notes, 'What should the note say, sir?', False),
    Case("note-new-no-title", "note", {"action": "new", "text": "milk"}, notes, 'Made the note Note on the desktop and opened it in Notepad.', True),
    Case("note-add", "note", {"action": "add", "title": "Shopping", "text": "eggs"},
         lambda t: notes(t, ("Shopping", "milk\n")), 'Added it to Shopping.', True),
    Case("note-add-last", "note", {"action": "add", "text": "eggs"},
         lambda t: notes(t, ("Shopping", "milk\n"), last="Shopping"), 'Added it to Shopping.', True),
    Case("note-add-no-note", "note", {"action": "add", "title": "Garden", "text": "eggs"}, notes, "There's no note called Garden on the desktop, sir.", False),
    Case("note-add-which", "note", {"action": "add", "title": "plan", "text": "eggs"},
         lambda t: notes(t, ("plan 1", "a"), ("plan 2", "b")), 'Which note, sir: plan 1 or plan 2?', False),
    Case("note-add-no-last", "note", {"action": "add", "text": "eggs"}, notes, "Which note, sir? I haven't made one yet.", False),
    Case("note-read", "note", {"action": "read", "title": "Shopping"},
         lambda t: notes(t, ("Shopping", "milk\neggs\n")), 'milk\neggs', False),
    Case("note-read-missing", "note", {"action": "read", "title": "Garden"}, notes, "There's no note called Garden on the desktop, sir.", False),
    Case("O1-note-read-starting-added", "note", {"action": "read", "title": "Shopping"},
         lambda t: notes(t, ("Shopping", "Added milk to the list\n")), 'Added milk to the list', False),
    Case("O1-note-read-starting-made", "note", {"action": "read", "title": "Cake"},
         lambda t: notes(t, ("Cake", "Made a cake for Anna\n")), 'Made a cake for Anna', False),
    Case("O1-note-read-starting-cut", "note", {"action": "read", "title": "Hair"},
         lambda t: notes(t, ("Hair", "Cut my hair on Friday\n")), 'Cut my hair on Friday', False),
    Case("note-read-long", "note", {"action": "read", "title": "Long"},
         lambda t: notes(t, ("Long", "one two three four five six seven eight nine ten eleven twelve")), 'one two three four f … and 42 more characters.', False,
         lambda mp: mp.setattr("jarvis.tools.notes.READ_CHARS", 20)),
    Case("note-bad-action", "note", {"action": "delete", "title": "Shopping"}, notes, 'I can make a new note, add to one or read one, sir: new, add or read.', False),
    Case("notes-unavailable", "note", {"action": "read", "title": "Shopping"}, lambda t: ctx_of(), "Notes aren't available right now.", False),
]


# --- projects ---------------------------------------------------------------------------------------------------
def projects(tmp, *open_, cad=None, clock=None):
    ticks = iter(range(1_765_450_000, 1_765_460_000))  # one second per write: two opens never tie on "used"
    tools = ProjectTools(Projects(tmp / "projects", clock=clock or (lambda: float(next(ticks)))), cad=cad)
    for name in open_:
        tools.open(name)
    return ctx_of(project_tools=tools, projects=tools.store)


def adopting(tmp):
    cad_dir = tmp / "Jarvis CAD"
    (cad_dir / "boat").mkdir(parents=True)
    cad = Cad(connect=lambda: FakeApp(None), save_dir=lambda: cad_dir)
    return projects(tmp, cad=cad)


JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIx"
    "wcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAIAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAw"
    "QFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkK"
    "FhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmq"
    "KjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEB"
    "AQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRob"
    "HBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
    "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+P"
    "n6/9oADAMBAAIRAxEAPwDkKKKK8U/TD//Z"
)


def jpeg() -> bytes:
    """An 8 x 8 red JPEG, as bytes fixed here (an encoder upgrade must not change what the tool answers)."""
    import base64
    return base64.b64decode(JPEG_B64)


def with_pictures(tmp, n=2, data=None):
    """A project with n pictures, sent at a fixed local time (the reply says it)."""
    ctx = projects(tmp, "boat", clock=lambda: datetime(2026, 12, 11, 14, 2).timestamp())
    for i in range(n):
        ctx.projects.add_picture("boat", data if data is not None else jpeg(), f"what hull is this {i}")
    return ctx


PROJECT_ROWS = [
    Case("project-make", "project", {"action": "open", "name": "boat"}, projects, 'Made a new project called boat, sir.', True),
    Case("project-open-existing", "project", {"action": "open", "name": "Boat"},
         lambda t: (lambda c: (c.project_tools.close(), c)[1])(projects(t, "boat")), 'Opened the project boat, sir.', True),
    Case("project-switch", "project", {"action": "open", "name": "gearbox"}, lambda t: projects(t, "boat"),
         'Closed the project boat. Made a new project called gearbox, sir.', True),
    Case("project-already-open", "project", {"action": "open", "name": "boat"}, lambda t: projects(t, "boat"),
         'The project boat is already open, sir.', False),
    Case("project-make-adopts-cad-folder", "project", {"action": "open", "name": "boat"}, adopting, 'Made a new project called boat, sir. It uses the CAD project boat in Documents, Jarvis CAD.', True),
    Case("project-bad-name", "project", {"action": "open", "name": "a/b"}, projects, 'A project name can have letters, digits, spaces and dashes, up to 40 characters, sir.', False),
    Case("project-no-name", "project", {"action": "open"}, projects, 'Which project, sir?', False),
    Case("project-close", "project", {"action": "close"}, lambda t: projects(t, "boat"), 'Closed the project boat, sir; back to the general chat.', True),
    Case("project-close-none-open", "project", {"action": "close"}, projects, 'No project is open, sir.', False),
    Case("project-list-none", "project", {"action": "list"}, projects, 'You have no projects yet, sir. Say open project and a name to start one.', False),
    Case("project-list", "project", {"action": "list"}, lambda t: projects(t, "boat", "gearbox"), 'You have 2 projects, sir, most recent first: gearbox and boat. gearbox is open.', False),
    Case("project-bad-action", "project", {"action": "delete"}, projects, 'I can open, close or list projects, sir.', False),
    Case("project-unavailable", "project", {"action": "list"}, lambda t: ctx_of(), "Projects aren't available right now.", False),
    Case("project_picture-none-open", "project_picture", {"number": None}, projects, 'No project is open, sir.', False),
    Case("project_picture-no-pictures", "project_picture", {"number": None}, lambda t: projects(t, "boat"), 'The project boat has no pictures yet, sir.', False),
    Case("project_picture-list", "project_picture", {"number": None}, with_pictures, 'The project boat has 2 pictures, sir: 1, sent Friday 11 December at 14:02, about what hull is this 0; 2, sent Friday 11 December at 14:02, about what hull is this 1.', False),
    Case("project_picture-pick", "project_picture", {"number": 9}, with_pictures, 'The project boat has 2 pictures, sir: pick 1 to 2.', False),
    Case("project_picture-unreadable", "project_picture", {"number": 1},
         lambda t: with_pictures(t, data=b"\xff\xd8\xff\xe0not a picture"), "Picture 1 of the project boat can't be read, sir.", False),
    Case("project_picture-shows-one", "project_picture", {"number": 2}, with_pictures, [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAIAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDkKKKK8U/TD//Z'}}, {'type': 'text', 'text': 'Picture 2 of the project boat, sent Friday 11 December at 14:02, about what hull is this 1.'}], False),
]


# --- music ------------------------------------------------------------------------------------------------------
PC_DEVICE = {"id": "pc", "type": "Computer", "is_active": True, "name": "PC", "volume_percent": 60}
TV_DEVICE = {"id": "tv", "type": "TV", "is_active": False, "name": "Living Room TV", "volume_percent": 30}


def spotify(tmp, devices=(PC_DEVICE,), **configure):
    sp = MagicMock()
    sp.devices.return_value = {"devices": list(devices)}
    sp.search.return_value = {"artists": {"items": [{"name": "Daft Punk", "uri": "spotify:artist:dp"}]},
                              "tracks": {"items": [{"name": "Around the World", "uri": "spotify:track:atw",
                                                    "artists": [{"name": "Daft Punk"}]}]},
                              "albums": {"items": []}, "playlists": {"items": []}}
    sp.current_user_playlists.return_value = {"items": [{"name": "Jazz", "uri": "spotify:playlist:j"}]}
    sp.current_user_saved_tracks.return_value = {"items": [{"track": {"uri": "spotify:track:1"}}]}
    sp.current_playback.return_value = {"is_playing": True, "item": {"name": "Around the World",
                                                                      "artists": [{"name": "Daft Punk"}]}}
    for path, value in configure.items():
        target = sp
        *parents, leaf = path.split("__")
        for p in parents:
            target = getattr(target, p)
        if isinstance(value, Exception):
            getattr(target, leaf).side_effect = value
        else:
            getattr(target, leaf).return_value = value
    return ctx_of(spotify=SpotifyController(sp))


def no_device(tmp):
    return spotify(tmp, devices=())


RESTRICTED = SpotifyException(403, -1, "https://api.spotify.com/v1/me/player/pause:\nPlayer command failed: "
                                       "Restriction violated")
SPOTIFY_ROWS = [
    Case("spotify_play-worked", "spotify_play", {"query": "around the world", "kind": None}, spotify, 'Playing Around the World by Daft Punk', True),
    Case("spotify_play-not-found", "spotify_play", {"query": "zzzz", "kind": "album"}, spotify, "I couldn't find zzzz on Spotify.", False),
    Case("spotify_play-no-device", "spotify_play", {"query": "daft punk", "kind": None}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_play_playlist-worked", "spotify_play_playlist", {"name": "jazz"}, spotify, 'Playing your playlist Jazz', True),
    Case("spotify_play_playlist-not-found", "spotify_play_playlist", {"name": "polka"}, spotify, "I couldn't find a playlist called polka. The user's playlists are: Jazz", False),
    Case("spotify_play_liked-worked", "spotify_play_liked", {}, spotify, 'Playing 1 of your liked songs on shuffle', True),
    Case("spotify_play_liked-none", "spotify_play_liked", {},
         lambda t: spotify(t, current_user_saved_tracks={"items": []}), "You don't have any liked songs yet.", False),
    Case("spotify_pause-worked", "spotify_pause", {}, spotify, 'Paused', True),
    Case("spotify_pause-already", "spotify_pause", {}, lambda t: spotify(t, pause_playback=RESTRICTED), "It's already paused", False),
    Case("spotify_pause-no-device", "spotify_pause", {}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_resume-already-playing", "spotify_resume", {},
         lambda t: spotify(t, start_playback=SpotifyException(403, -1, "x:\nPlayer command failed: Restriction "
                                                                       "violated")), "It's already playing", False),
    Case("spotify_next-no-device", "spotify_next", {}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_resume-worked", "spotify_resume", {}, spotify, 'Resumed', True),
    Case("spotify_next-worked", "spotify_next", {}, spotify, 'Skipped to the next track', True),
    Case("spotify_previous-worked", "spotify_previous", {}, spotify, 'Back to the previous track', True),
    Case("spotify_previous-no-device", "spotify_previous", {}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_volume-level", "spotify_volume", {"level": 30, "step": None}, spotify, 'Volume set to 30 percent', True),
    Case("spotify_volume-step", "spotify_volume", {"level": None, "step": "down"}, spotify, 'Volume set to 45 percent', True),
    Case("spotify_volume-ask", "spotify_volume", {"level": None, "step": None}, spotify, 'Volume is at 60 percent', False),
    Case("spotify_volume-no-device", "spotify_volume", {"level": 30, "step": None}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_device-move", "spotify_device", {"device": "tv"}, lambda t: spotify(t, (PC_DEVICE, TV_DEVICE)),
         'Moved to Living Room TV, sir.', True),
    Case("spotify_device-list", "spotify_device", {"device": None}, lambda t: spotify(t, (PC_DEVICE, TV_DEVICE)),
         'Spotify can play on PC (playing now) and Living Room TV, sir.', False),
    Case("spotify_device-already-there", "spotify_device", {"device": "pc"},
         lambda t: spotify(t, (PC_DEVICE, TV_DEVICE)), 'Spotify is already playing on PC, sir.', False),
    Case("spotify_device-no-such", "spotify_device", {"device": "fridge"},
         lambda t: spotify(t, (PC_DEVICE, TV_DEVICE)), "I can't find a device like that, sir. Spotify can play on PC and Living Room TV.", False),
    Case("spotify_device-no-device", "spotify_device", {"device": "tv"}, no_device, "Spotify isn't open on any device, sir.", False),
    Case("spotify_now_playing", "spotify_now_playing", {}, spotify, 'Now playing: Around the World by Daft Punk', False),
    Case("spotify-not-set-up", "spotify_pause", {}, lambda t: ctx_of(), "Spotify isn't set up yet. Run Jarvis setup first.", False),
]


# --- SolidWorks -------------------------------------------------------------------------------------------------
BOX = ((-0.05, 0.0, -0.03), (0.05, 0.02, 0.03))  # 100 x 20 x 60 mm, Y up
SOLID = ("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")
DIMS = [("D1@Boss-Extrude1", 0.02, False), ("D1@Revolve1", 3.141592653589793, True), ("Width@Sketch1", 0.04, False)]
BOLT = dict(box=((-0.0065, 0.0, -0.0065), (0.0065, 0.035, 0.0065)), shanks=((0.008, 0.0, 0.0, 0.005, 0.035),))
RIBBED = dict(box=((-0.03, 0.0, -0.02), (0.03, 0.03, 0.02)),
              features=[("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion"), ("Sketch2", "ProfileFeature")])
PLATE = [{"action": "new_part", "name": "Plate"},
         {"action": "sketch_rectangle", "plane": "top", "width": 80, "height": 40}, {"action": "extrude", "depth": 5}]
WHEEL = [{"action": "new_part", "name": "Wheel"}, {"action": "sketch_circle", "diameter": 30},
         {"action": "extrude", "depth": 5}]


def cad_ctx(tmp, part=None, *pre, new=None, asm=None):
    """A Cad over a fake SolidWorks (FakeApp holding `part`), after running the `pre` cad_build steps."""
    app = FakeApp(part, new=new)
    if asm is not None:
        app.asm = asm
    cad = Cad(connect=lambda: app, save_dir=lambda: tmp / "Jarvis CAD")
    for step in pre:
        cad.run("cad_build", step)
    return ctx_of(cad=cad)


def part(**kw):
    kw.setdefault("box", BOX)
    return lambda t: cad_ctx(t, FakePart(**kw))


def not_running(tmp):
    """A Cad whose SolidWorks isn't running: connecting says so."""
    from jarvis.cad.geometry import CadError
    from jarvis.cad.solidworks import NOT_RUNNING

    def connect():
        raise CadError(NOT_RUNNING)
    return ctx_of(cad=Cad(connect=connect, save_dir=lambda: tmp / "Jarvis CAD"))


def gears(tmp, clashes=()):
    """A project with a plate and two gears, ready to assemble."""
    app = FakeApp(None)
    app.asm = FakeAssembly(clashes=clashes)
    cad = Cad(connect=lambda: app, save_dir=lambda: tmp / "Jarvis CAD")
    cad.run("cad_build", {"action": "new_project", "name": "Gearbox"})
    cad.run("cad_build", {"steps": PLATE})
    cad.run("cad_build", {"steps": WHEEL})
    for name, teeth in (("Gear 15", 15), ("Gear 45", 45)):
        cad.run("cad_build", {"steps": [{"action": "new_part", "name": name},
                                        {"action": "sketch", "plane": "top",
                                         "shapes": [{"type": "gear", "teeth": teeth, "center": [0, 0], "bore": 5}]},
                                        {"action": "extrude", "depth": 6}]})
    return cad, app


def assembly(tmp, *pre, clashes=(), fail=None):
    cad, app = gears(tmp, clashes)
    if fail:
        app.asm.fail = fail
    if pre:
        cad.run("cad_assembly", {"steps": list(pre)})
    return ctx_of(cad=cad)


FRAME = [{"action": "new_assembly"}, {"action": "place", "part": "Plate"}]
TWO_GEARS = FRAME + [{"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                     {"action": "place", "part": "Gear 45", "at": [45, 5, 0], "turns": True}]
CAD_BUILD_ROWS = [
    Case("cad_build-new_project", "cad_build", {"action": "new_project", "name": "Gearbox"},
         lambda t: cad_ctx(t, None), 'Started the project Gearbox in Documents, Jarvis CAD, sir.', True),
    Case("cad_build-new_part", "cad_build", {"action": "new_part"}, lambda t: cad_ctx(t, None), 'Started a new part, sir.', True),
    Case("cad_build-sketch", "cad_build", {"action": "sketch", "plane": "top",
                                            "shapes": [{"type": "circle", "diameter": 8}]}, part(), 'Sketched 1 shape on the top plane (Sketch1), sir.', True),
    Case("cad_build-sketch_rectangle", "cad_build",
         {"action": "sketch_rectangle", "plane": "top", "width": 100, "height": 60}, part(), 'Sketched a 100 by 60 mm rectangle on the top plane (Sketch1), sir.', True),
    Case("cad_build-sketch_circle", "cad_build", {"action": "sketch_circle", "diameter": 8.4, "x": 35, "y": 15},
         part(), 'Sketched a 8.4 mm circle on the top plane (Sketch1), sir.', True),
    Case("cad_build-extrude", "cad_build", {"action": "extrude", "depth": 20}, part(), 'Extruded 20 mm, sir.', True),
    Case("cad_build-extrude-both", "cad_build", {"action": "extrude", "depth": 20, "direction": "both"}, part(),
         'Extruded 20 mm both ways, sir.', True),
    Case("cad_build-extrude-through-refused", "cad_build", {"action": "extrude", "direction": "through"}, part(),
         'Through everything is for cuts, sir; an extrusion needs a depth.', False),
    Case("cad_build-cut", "cad_build", {"action": "cut", "depth": 5}, part(), 'Cut 5 mm deep, sir.', True),
    Case("cad_build-cut-through", "cad_build", {"action": "cut", "through": True}, part(), 'Cut through everything, sir.', True),
    Case("cad_build-revolve", "cad_build", {"action": "revolve"}, part(), 'Revolved the sketch all the way round, sir.', True),
    Case("cad_build-revolve-angle", "cad_build", {"action": "revolve", "angle": 90}, part(), 'Revolved the sketch 90 degrees, sir.', True),
    Case("cad_build-revolve-cut", "cad_build", {"action": "revolve", "angle": 360, "cut": True}, part(), 'Cut the sketch all the way round, sir.', True),
    Case("cad_build-hole", "cad_build",
         {"action": "hole", "diameter": 8.4, "positions": [[10, 5], [-10, 5]], "through": True}, part(), 'Cut 2 holes of 8.4 mm, through, sir.', True),
    Case("cad_build-hole-depth-standard-note", "cad_build",
         {"action": "hole", "diameter": 8.7, "positions": [[0, 0]], "depth": 10}, part(), 'Cut 1 hole of 8.7 mm, 10 mm deep, sir. Note that 8.7 mm is not a standard size; M8 clearance is 8.4 mm.', True),
    Case("cad_build-fillet", "cad_build", {"action": "fillet", "radius": 3, "edges": "all vertical edges"}, part(),
         'Rounded 4 edges with a 3 mm radius, sir.', True),
    Case("cad_build-chamfer", "cad_build", {"action": "chamfer", "distance": 2, "edges": "top edges"}, part(),
         'Chamfered 4 edges by 2 mm, sir.', True),
    Case("cad_build-shell", "cad_build", {"action": "shell", "thickness": 2, "open_face": "top"}, part(), 'Shelled to a 2 mm wall with the top open, sir.', True),
    Case("cad_build-plane", "cad_build", {"action": "plane", "plane": "top", "offset": 30}, part(), 'Made Plane1, 30 mm from the top plane, sir.', True),
    Case("cad_build-plane-other-side", "cad_build", {"action": "plane", "plane": "top", "offset": -20}, part(),
         'Made Plane1, 20 mm from the top plane, on the other side, sir.', True),
    Case("cad_build-plane-at-zero", "cad_build", {"action": "plane", "plane": "top", "offset": 0}, part(), 'The top plane itself is at 0 mm, sir; the next sketch goes on it.', False),
    Case("cad_build-plane-through-points", "cad_build",
         {"action": "plane", "points": [[0, 0, 0], [10, 0, 0], [0, 10, 10]]}, part(), 'Made Plane1 through the three points, sir.', True),
    Case("cad_build-plane-angle", "cad_build", {"action": "plane", "plane": "top", "angle": 30, "around": "Axis1"},
         part(), 'Made Plane1, 30 degrees to the top plane about Axis1, sir.', True),
    Case("cad_build-axis", "cad_build", {"action": "axis", "points": [[0, 0, 0], [0, 50, 0]]}, part(), 'Made Axis1, sir.', True),
    Case("cad_build-axis-near", "cad_build", {"action": "axis", "near": [10, 5, 0]}, part(), 'Made Axis1, sir.', True),
    Case("cad_build-helix", "cad_build", {"action": "helix", "sketch": "Sketch1", "pitch": 1.25, "turns": 8},
         part(features=[("Sketch1", "ProfileFeature")]), 'Made Helix/Spiral1, 8 turns at 1.25 mm pitch, sir.', True),
    Case("cad_build-helix-one-turn", "cad_build", {"action": "helix", "sketch": "Sketch1", "pitch": 1, "turns": 1},
         part(features=[("Sketch1", "ProfileFeature")]), 'Made Helix/Spiral1, 1 turn at 1 mm pitch, sir.', True),
    Case("cad_build-sweep", "cad_build", {"action": "sweep", "profile": "Sketch2", "path": "Helix/Spiral1"},
         part(features=[("Sketch1", "ProfileFeature"), ("Helix/Spiral1", "Helix"), ("Sketch2", "ProfileFeature")]),
         'Swept Sketch2 along Helix/Spiral1, sir.', True),
    Case("cad_build-sweep-cut", "cad_build", {"action": "sweep", "profile": "Sketch2", "path": "Sketch1", "cut": True},
         part(features=[("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature")]), 'Swept a cut of Sketch2 along Sketch1, sir.', True),
    Case("cad_build-loft", "cad_build", {"action": "loft", "profiles": ["Sketch1", "Sketch2"]},
         part(features=[("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature")]), 'Lofted between Sketch1 and Sketch2, sir.', True),
    Case("cad_build-loft-cut", "cad_build", {"action": "loft", "profiles": ["Sketch1", "Sketch2"], "cut": True},
         part(features=[("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature")]), 'Lofted a cut between Sketch1 and Sketch2, sir.', True),
    Case("cad_build-hole_wizard", "cad_build",
         {"action": "hole_wizard", "kind": "counterbore", "size": "m4", "through": True,
          "positions": [[-30, -10], [30, 10]]}, part(box=((-0.04, 0.0, -0.02), (0.04, 0.01, 0.02))), 'Made 2 M4 counterbore holes through, sir.', True),
    Case("cad_build-hole_wizard-one", "cad_build",
         {"action": "hole_wizard", "kind": "tapped", "size": "M5", "depth": 8, "positions": [[0, 0]]},
         part(box=((-0.04, 0.0, -0.02), (0.04, 0.01, 0.02))), 'Made 1 M5 tapped hole 8 mm deep, sir.', True),
    Case("cad_build-thread", "cad_build", {"action": "thread", "size": "M8", "length": 20},
         lambda t: cad_ctx(t, FakePart(**BOLT)), 'Threaded the 8 mm shank M8 for 20 mm, sir.', True),
    Case("cad_build-thread-hole", "cad_build", {"action": "thread", "size": "M10", "full": True},
         lambda t: cad_ctx(t, FakePart(box=((0, 0, 0), (0.04, 0.02, 0.04)), holes=((0.0085, 0.02, 0.02),))),
         'Threaded the hole M10 all the way, sir.', True),
    Case("cad_build-cosmetic_thread", "cad_build", {"action": "cosmetic_thread", "size": "M8", "length": 20},
         lambda t: cad_ctx(t, FakePart(**BOLT)), 'Marked an M8 cosmetic thread, 20 mm, sir.', True),
    Case("cad_build-cosmetic_thread-all-the-way", "cad_build", {"action": "cosmetic_thread", "size": "M8"},
         lambda t: cad_ctx(t, FakePart(**BOLT)), 'Marked an M8 cosmetic thread, all the way, sir.', True),
    Case("cad_build-rib", "cad_build", {"action": "rib", "thickness": 3}, part(**RIBBED), 'Added a 3 mm rib from Sketch2, sir.', True),
    Case("cad_build-draft", "cad_build", {"action": "draft", "faces": "sides", "angle": 2}, part(), 'Drafted 4 faces 2 degrees from the bottom face, sir.', True),
    Case("cad_build-dome", "cad_build", {"action": "dome", "face": "top", "height": 5}, part(), 'Domed the top face 5 mm, sir.', True),
    Case("cad_build-text-engrave", "cad_build", {"action": "text", "text": "JARVIS", "plane": "top face",
                                                  "depth": 1}, part(), 'Engraved "JARVIS" 1 mm deep, sir.', True),
    Case("cad_build-text-emboss", "cad_build", {"action": "text", "text": "V2", "plane": "top face", "depth": 0.5,
                                                 "emboss": True}, part(), 'Raised "V2" 0.5 mm, sir.', True),
    Case("cad_build-pattern-around", "cad_build", {"action": "pattern", "features": ["Boss-Extrude1"], "count": 6,
                                                    "around": "y"}, part(features=list(SOLID)), 'Patterned Boss-Extrude1 into 6 around the Y axis, sir.', True),
    Case("cad_build-pattern-around-angle", "cad_build",
         {"action": "pattern", "features": ["Boss-Extrude1"], "count": 3, "around": "Y axis", "angle": 90},
         part(features=list(SOLID)), 'Patterned Boss-Extrude1 into 3 over 90 degrees around the Y axis, sir.', True),
    Case("cad_build-pattern-linear", "cad_build",
         {"action": "pattern", "features": ["Boss-Extrude1"], "count": 3, "step": [8, 0, -6]},
         part(features=list(SOLID)), 'Patterned Boss-Extrude1 into 3, 10 mm apart, sir.', True),
    Case("cad_build-mirror", "cad_build", {"action": "mirror", "features": ["Boss-Extrude1"], "plane": "right plane"},
         part(features=list(SOLID)), 'Mirrored Boss-Extrude1 about the right plane, sir.', True),
    Case("cad_build-set_dimension-D", "cad_build", {"action": "set_dimension", "name": "D1@Boss-Extrude1", "value": 35},
         part(dims=DIMS), 'Set D1@Boss-Extrude1 to 35 mm, sir.', True),
    Case("cad_build-set_dimension-angle", "cad_build", {"action": "set_dimension", "name": "D1@Revolve1", "value": 90},
         part(dims=DIMS), 'Set D1@Revolve1 to 90 degrees, sir.', True),
    Case("O5-cad_build-set_dimension-renamed", "cad_build",
         {"action": "set_dimension", "name": "Width@Sketch1", "value": 30}, part(dims=DIMS), 'Set Width@Sketch1 to 30 mm, sir.', True),
    Case("cad_build-set_dimension-unknown", "cad_build", {"action": "set_dimension", "name": "D7@Sketch9", "value": 3},
         part(dims=DIMS), 'There is no dimension called D7@Sketch9, sir. cad_status lists them.', False),
    Case("cad_build-material", "cad_build", {"action": "material", "name": "ABS"}, part(), 'The part is ABS now, sir.', True),
    Case("cad_build-save", "cad_build", {"action": "save", "name": "Wall clock"}, part(), 'Saved it as Wall clock.SLDPRT in Documents, Jarvis CAD, sir.', True),
    Case("cad_build-undo", "cad_build", {"action": "undo"},
         lambda t: cad_ctx(t, FakePart(box=BOX), {"action": "extrude", "depth": 5}), 'Undid the extrusion, sir.', True),
    Case("cad_build-undo-last-step", "cad_build", {"action": "undo"}, part(features=list(SOLID)), 'Undid the last step, sir.', True),
    Case("cad_build-undo-nothing", "cad_build", {"action": "undo"}, part(), "There's nothing to undo, sir.", False),
    Case("cad_build-no-document", "cad_build", {"action": "extrude", "depth": 5}, lambda t: cad_ctx(t, None),
         'Started a new part, sir. Extruded 5 mm, sir.', True),
    Case("cad_build-single-failure", "cad_build", {"action": "hole", "diameter": 8, "positions": [[0, 0]],
                                                    "through": True}, part(fail={"cut": "SolidWorks wouldn't cut that, sir."}), "SolidWorks wouldn't cut that, sir.", False),
    Case("cad_build-unknown-action", "cad_build", {"action": "dance"}, part(), 'I can do these steps, sir: new project, new part, sketch, sketch rectangle, sketch circle, extrude, cut, revolve, hole, fillet, chamfer, shell, plane, axis, helix, sweep, loft, thread, cosmetic thread, hole wizard, rib, draft, dome, text, pattern, mirror, set dimension, material, save, undo, delete.', False),
    Case("cad_build-solidworks-error", "cad_build", {"action": "extrude", "depth": 5},
         lambda t: cad_ctx(t, type("Boom", (FakePart,), {"extrude": lambda self, *a, **k: 1 / 0})(box=BOX)),
         "SolidWorks didn't accept that, sir.", False),
    Case("cad_build-steps-all-built", "cad_build",
         {"steps": [{"action": "new_part"}, {"action": "sketch_rectangle", "plane": "top", "width": 40, "height": 20},
                    {"action": "extrude", "depth": 8}]}, lambda t: cad_ctx(t, None), 'Started a new part, sir. Sketched a 40 by 20 mm rectangle on the top plane (Sketch1), sir. Extruded 8 mm, sir. All 3 steps are built, sir.', True),
    Case("cad_build-steps-first-failed", "cad_build",
         {"steps": [{"action": "extrude", "direction": "through"}, {"action": "extrude", "depth": 8}]}, part(),
         "Step 1 (extrude) didn't work: Through everything is for cuts, sir; an extrusion needs a depth. I stopped there; nothing of it is built.", False),
    Case("cad_build-steps-third-failed", "cad_build",
         {"steps": [{"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 8},
                    {"action": "extrude", "direction": "through"}]}, part(), "Sketched a 10 mm circle on the top plane (Sketch1), sir. Extruded 8 mm, sir. Step 3 (extrude) didn't work: Through everything is for cuts, sir; an extrusion needs a depth. I stopped there; 2 of 3 steps are built.", True),
    Case("O6-cad_build-steps-plane-at-zero-first", "cad_build",
         {"steps": [{"action": "plane", "plane": "top", "offset": 0},
                    {"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 8}]}, part(),
         'The top plane itself is at 0 mm, sir; the next sketch goes on it. Sketched a 10 mm circle on the top plane (Sketch1), sir. Extruded 8 mm, sir. All 3 steps are built, sir.', True),
    Case("cad_build-steps-unreadable", "cad_build", {"steps": ["extrude"]}, part(), "I couldn't read those steps, sir; each one needs an action and its sizes.", False),
    Case("cad_build-steps-too-many", "cad_build", {"steps": [{"action": "extrude", "depth": 1}] * 81}, part(),
         "That is more than 80 steps, sir; let's build it in parts.", False),
    Case("cad_build-project-part-saved", "cad_build", {"steps": PLATE},
         lambda t: cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}), 'Started a new part, sir. Sketched a 80 by 40 mm rectangle on the top plane (Sketch1), sir. Extruded 5 mm, sir. All 3 steps are built, sir. Saved as Gearbox - Plate.SLDPRT in the project.', True),
    Case("cad_build-project-save-refused", "cad_build", {"action": "save", "name": "Plate copy"},
         lambda t: cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}, {"steps": PLATE}), 'Plate is a part of the project, sir; the project saves it itself, in Gearbox.', False),
    Case("cad_build-project-single-step-saved", "cad_build", {"action": "extrude", "depth": 9},
         lambda t: cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}, {"steps": PLATE}), 'Extruded 9 mm, sir. Saved Gearbox - Plate.SLDPRT.', True),
    Case("cad_build-project-new-part-needs-name", "cad_build", {"action": "new_part"},
         lambda t: cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}), 'What should I call this part, sir? Every part in a project needs a name.', False),
    Case("cad_build-project-failed-not-saved", "cad_build",
         {"steps": [{"action": "new_part", "name": "Plate"}, {"action": "extrude", "direction": "through"}]},
         lambda t: cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}), "Started a new part, sir. Step 2 (extrude) didn't work: Through everything is for cuts, sir; an extrusion needs a depth. I stopped there; 1 of 2 steps are built. Plate isn't saved in the project yet.", True),
    Case("cad_status", "cad_status", {}, part(features=list(SOLID)), '{"name": "Bracket", "type": "part", "units": "mm", "coordinates": "the part\'s own, in mm, Y up (the top plane\'s normal). A sketch\'s points are the two model axes of its plane: top or bottom: [x, z]; front or back: [x, y]; right or left: [z, y].", "features": [{"name": "Sketch1", "type": "ProfileFeature"}, {"name": "Boss-Extrude1", "type": "Extrusion"}], "size_mm": {"x": 100.0, "y": 20.0, "z": 60.0}, "bounding_box_mm": {"min": [-50.0, 0.0, -30.0], "max": [50.0, 20.0, 30.0]}, "holes": [], "material": "not set", "not_measured": "Wall thickness, inside corners and overhangs are not measured; judge them from the features and sizes, and say so when unsure. No simulation."}', False),
    Case("cad_status-nothing-open", "cad_status", {}, lambda t: cad_ctx(t, None), 'SolidWorks is open with no document, sir. A build starts a new part itself.', False),
    Case("cad_calc", "cad_calc", {"kind": "gear_pair", "teeth_a": 15, "teeth_b": 45}, part(), 'I can work out gear pairs, gear trains, fits, bearings, screws, motors and what prints, sir.', False),
    Case("cad_lookup-not-set-up", "cad_lookup", {"query": "InsertRib"}, part(), "SolidWorks' API help isn't set up, sir.", False),
    Case("cad_view", "cad_view", {}, part(), [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': 'QUJD'}}, {'type': 'text', 'text': 'The part open in SolidWorks, seen from the isometric view (Y up).'}], False),
    Case("cad_build-dome-refused", "cad_build", {"action": "dome", "face": "top", "height": 5},
         part(fail={"dome": "SolidWorks wouldn't dome the top face, sir."}), "SolidWorks wouldn't dome the top face, sir.", False),
    Case("cad_build-solidworks-not-running", "cad_build", {"action": "extrude", "depth": 20}, not_running,
         "SolidWorks isn't running, sir. Open it and I'll carry on.", False),
    Case("cad-unavailable", "cad_build", {"action": "extrude", "depth": 5}, lambda t: ctx_of(), "SolidWorks control isn't available right now.", False),
]

PDF_PART = dict(box=BOX, path="C:\\parts\\Bracket.SLDPRT")
CAD_EXPORT_ROWS = [
    Case("cad_export-step", "cad_export", {"format": "step"}, part(path="C:\\parts\\Bracket.SLDPRT"), 'Exported Bracket.step next to the file, sir.', True),
    Case("cad_export-stl", "cad_export", {"format": "STL"}, part(path="C:\\parts\\Bracket.SLDPRT"), 'Exported Bracket.stl next to the file, sir.', True),
    Case("cad_export-pdf", "cad_export", {"format": "pdf"},
         lambda t: cad_ctx(t, FakePart(kind="drawing", path="C:\\parts\\Sheet.SLDDRW")), 'Exported Sheet.pdf next to the file, sir.', True),
    Case("cad_export-unknown-format", "cad_export", {"format": "dwg"}, part(path="C:\\parts\\Bracket.SLDPRT"),
         'I can export STEP, STL, or a drawing as PDF, sir.', False),
    Case("cad_export-pdf-needs-a-drawing", "cad_export", {"format": "pdf"}, part(path="C:\\parts\\Bracket.SLDPRT"),
         "PDF is for a drawing, sir, and the open document isn't one.", False),
    Case("cad_export-drawing-only-pdf", "cad_export", {"format": "step"},
         lambda t: cad_ctx(t, FakePart(kind="drawing", path="C:\\parts\\Sheet.SLDDRW")), 'The open document is a drawing, sir; I can export that to PDF.', False),
    Case("cad_export-assembly-not-stl", "cad_export", {"format": "stl"},
         lambda t: cad_ctx(t, FakePart(kind="assembly", path="C:\\parts\\A.SLDASM")), 'I can export an assembly as STEP, sir, but not as STL.', False),
    Case("cad_export-not-saved", "cad_export", {"format": "step"}, part(), 'Save the file first, sir (I can: say what to call it); I export next to the saved file.', False),
]

def script_ctx(*results):
    """A Cad whose cad_script runs on a fake CadQuery runner, with SolidWorks not running; the folder is shown as
    C:\\Jarvis\\cad_parts (the realpath the user would see)."""
    def setup(tmp):
        from jarvis.cad.geometry import CadError
        from jarvis.cad.solidworks import NOT_RUNNING
        from jarvis.tools.cad_script import CadScript
        from test_cad_script_tool import FakeRunner

        def connect():
            raise CadError(NOT_RUNNING)
        root = tmp / "cad_parts"
        shown = lambda p: str(Path("C:/Jarvis/cad_parts") / Path(p).relative_to(root))  # noqa: E731
        script = CadScript(folder=lambda: root, python=Path("p.exe"), runner=FakeRunner(*results, picture=False),
                           realpath=shown)
        return ctx_of(cad=Cad(connect=connect, script=script))
    return setup


PLATE_80 = {"solids": 1, "valid": True, "bbox": [80.0, 50.0, 5.0], "volume": 20000.0, "holes": []}
CAD_SCRIPT_ARGS = {"name": "Plate", "script": "import cadquery as cq\nresult = cq.Workplane().box(80, 50, 5)",
                   "size_mm": [80, 50, 5]}
CAD_SCRIPT_ROWS = [
    Case("cad_script-built", "cad_script", CAD_SCRIPT_ARGS, script_ctx({"ok": True, "metrics": PLATE_80}),
         "Built Plate: 80 x 50 x 5 mm, one solid. Saved as STEP and STL in C:\\Jarvis\\cad_parts\\Plate. Say the size "
         "as: 80 by 50 by 5 millimetres. SolidWorks isn't running, so the part is only in the files. Tell the user in a sentence what you built and its size, and "
         "that it is saved as files only: it is NOT open in SolidWorks. Don't read out the folder.", True),
    Case("cad_script-wrong-size", "cad_script", CAD_SCRIPT_ARGS,
         script_ctx({"ok": True, "metrics": dict(PLATE_80, bbox=[80.0, 50.0, 8.0])}),
         "The part measured 80 x 50 x 8 mm, not 80 x 50 x 5. Run 1 of 4. Fix the script and call cad_script again "
         "with the whole corrected script. The closest attempt so far is kept in "
         "C:\\Jarvis\\cad_parts\\Plate - not accepted.\nMeasured on your part:\n- overall size X 80 x Y 50 x Z 8 mm\n- 1 solid(s), "
         "volume 20000 mm3\n- round holes: none\nCheck every size against the request (and size_mm and holes too).",
         False),
]

CAD_ASSEMBLY_ROWS = [
    Case("cad_assembly-needs-a-project", "cad_assembly", {"action": "new_assembly"}, lambda t: cad_ctx(t, None),
         'Start a project first, sir, with new_project.', False),
    Case("cad_assembly-new_assembly", "cad_assembly", {"action": "new_assembly"}, lambda t: assembly(t), 'Started an assembly, sir.', True),
    Case("cad_assembly-place", "cad_assembly", {"action": "place", "part": "Plate", "at": [0, 0, 0]},
         lambda t: assembly(t, {"action": "new_assembly"}), 'Placed Plate at 0, 0, 0 mm, fixed, sir.', True),
    Case("cad_assembly-place-turns", "cad_assembly", {"action": "place", "part": "Wheel", "at": [20, 6, 0],
                                                       "turns": True}, lambda t: assembly(t, *FRAME), 'Placed Wheel at 20, 6, 0 mm on an axis; it turns, sir.', True),
    Case("cad_assembly-place-flipped", "cad_assembly", {"action": "place", "part": "Plate", "flip": True},
         lambda t: assembly(t, {"action": "new_assembly"}), 'Placed Plate at 0, 0, 0 mm, upside down, fixed, sir.', True),
    Case("cad_assembly-place-turns-flipped", "cad_assembly",
         {"action": "place", "part": "Wheel", "at": [20, 6, 0], "turns": True, "flip": True},
         lambda t: assembly(t, *FRAME), 'Placed Wheel at 20, 6, 0 mm, upside down, on an axis; it turns, sir.', True),
    Case("cad_assembly-place-first-must-be-fixed", "cad_assembly", {"action": "place", "part": "Wheel", "turns": True},
         lambda t: assembly(t, {"action": "new_assembly"}), 'The first part placed stays fixed, sir: put the frame in first.', False),
    Case("cad_assembly-place-unknown-part", "cad_assembly", {"action": "place", "part": "Gizmo"},
         lambda t: assembly(t, {"action": "new_assembly"}), 'The project Gearbox has no part called Gizmo, sir. Its parts: Plate, Wheel, Gear 15, Gear 45.', False),
    Case("cad_assembly-place-no-assembly", "cad_assembly", {"action": "place", "part": "Plate"},
         lambda t: assembly(t), 'Start the assembly first, sir, with new_assembly.', False),
    Case("cad_assembly-standard-bearing", "cad_assembly",
         {"action": "standard", "kind": "bearing", "name": "625", "at": [20, 5, 0]},
         lambda t: assembly(t, *FRAME), 'Placed 625 bearing at 20, 5, 0 mm, fixed, sir.', True),
    Case("cad_assembly-standard-bad-kind", "cad_assembly", {"action": "standard", "kind": "washer"},
         lambda t: assembly(t, *FRAME), 'A stand-in is a bearing or a motor, sir.', False),
    Case("O12-cad_assembly-standard-built-then-placing-fails", "cad_assembly",
         {"action": "standard", "kind": "bearing", "name": "625", "at": [20, 5, 0]},
         lambda t: assembly(t, *FRAME, fail={"fix": "SolidWorks couldn't line up that bearing, sir."}), "SolidWorks couldn't line up that bearing, sir. I took 625 bearing out again.", False),
    Case("cad_assembly-on_shaft", "cad_assembly", {"action": "on_shaft", "part": "Gear 45", "shaft": "Gear 15"},
         lambda t: assembly(t, *FRAME, {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                            {"action": "place", "part": "Gear 45", "at": [0, 11, 0], "turns": True}), 'Gear 45 now turns with Gear 15, sir.', True),
    Case("cad_assembly-on_shaft-not-on-axis", "cad_assembly",
         {"action": "on_shaft", "part": "Gear 45", "shaft": "Gear 15"}, lambda t: assembly(t, *TWO_GEARS), "Gear 45 isn't on Gear 15's axis, sir; place it at the same x and z (0, 0 mm) to turn with it.", False),
    Case("O3-cad_assembly-on_shaft-echoes-the-name", "cad_assembly",
         {"action": "on_shaft", "part": "Gear now turns with a shaft", "shaft": "Gear 15"},
         lambda t: assembly(t, *TWO_GEARS), 'Nothing called Gear now turns with a shaft is placed, sir. Placed: Plate, Gear 15, Gear 45.', False),
    Case("cad_assembly-mesh", "cad_assembly", {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Gear 45"},
         lambda t: assembly(t, *TWO_GEARS), 'Gear 15 and Gear 45 mesh, 3 to 1, sir.', True),
    Case("cad_assembly-mesh-wrong-distance", "cad_assembly", {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Gear 45"},
         lambda t: assembly(t, *FRAME, {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                            {"action": "place", "part": "Gear 45", "at": [40, 5, 0], "turns": True}), 'Gear 15 and Gear 45 are 40 mm apart, sir; they mesh at 45 mm (cad_calc gear_pair). Place them that far apart.', False),
    Case("cad_assembly-mesh-not-a-gear", "cad_assembly", {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Wheel"},
         lambda t: assembly(t, *TWO_GEARS, {"action": "place", "part": "Wheel", "at": [90, 5, 0], "turns": True}),
         "Wheel isn't a gear I built, sir; only parts made with the gear shape mesh.", False),
    Case("O3-cad_assembly-mesh-echoes-the-name", "cad_assembly",
         {"action": "mesh", "gear_a": "a mesh, b", "gear_b": "Gear 45"}, lambda t: assembly(t, *TWO_GEARS),
         'Nothing called a mesh, b is placed, sir. Placed: Plate, Gear 15, Gear 45.', False),
    Case("O4-cad_assembly-check-clean", "cad_assembly", {"action": "check"}, lambda t: assembly(t, *FRAME), 'No clashes, sir.', False),
    Case("cad_assembly-check-clashes", "cad_assembly", {"action": "check"},
         lambda t: assembly(t, *FRAME, clashes=[("Gearbox - Plate-1", "Gearbox - Wheel-1", 7.465e-7)]), 'Plate and Wheel overlap by 746.5 mm³, sir.', False),
    Case("cad_assembly-save", "cad_assembly", {"action": "save"}, lambda t: assembly(t, *FRAME), 'Saved the assembly as Gearbox.SLDASM, sir.', True),
    Case("O11-cad_assembly-export_stl", "cad_assembly", {"action": "export_stl"}, lambda t: assembly(t, *FRAME),
         'Exported 4 STL files to Gearbox, sir.', True),
    Case("O3-cad_assembly-unknown-action-lists-mesh", "cad_assembly", {"action": "dance"}, lambda t: assembly(t, *FRAME), 'I can do these assembly steps, sir: new assembly, place, standard, on shaft, mesh, check, save, export stl.', False),
    Case("cad_assembly-steps-all-done", "cad_assembly", {"steps": FRAME}, lambda t: assembly(t), 'Started an assembly, sir. Placed Plate at 0, 0, 0 mm, fixed, sir. All 2 steps are done, sir.', True),
    Case("cad_assembly-steps-first-failed", "cad_assembly",
         {"steps": [{"action": "place", "part": "Plate"}, {"action": "new_assembly"}]}, lambda t: assembly(t),
         "Step 1 (place) didn't work: Start the assembly first, sir, with new_assembly. I stopped there; nothing of it is done.", False),
    Case("cad_assembly-steps-third-failed", "cad_assembly",
         {"steps": FRAME + [{"action": "place", "part": "Wheel", "turns": True}, {"action": "check"}]},
         lambda t: assembly(t, fail={"turn_on_axis": "SolidWorks couldn't line up that wheel, sir."}), "Started an assembly, sir. Placed Plate at 0, 0, 0 mm, fixed, sir. Step 3 (place) didn't work: SolidWorks couldn't line up that wheel, sir. I took Wheel out again. I stopped there; 2 of 4 steps are done.", True),
    Case("O6-cad_assembly-steps-check-with-clashes-first", "cad_assembly",
         {"steps": [{"action": "check"}, {"action": "place", "part": "Wheel", "at": [20, 6, 0]}]},
         lambda t: assembly(t, *FRAME, clashes=[("Gearbox - Plate-1", "Gearbox - Wheel-1", 7.465e-7)]), 'Plate and Wheel overlap by 746.5 mm³, sir. Placed Wheel at 20, 6, 0 mm, fixed, sir. All 2 steps are done, sir.', True),
    Case("O6-cad_assembly-steps-check-clean-first", "cad_assembly",
         {"steps": [{"action": "check"}, {"action": "place", "part": "Wheel", "at": [20, 6, 0]}]},
         lambda t: assembly(t, *FRAME), 'No clashes, sir. Placed Wheel at 20, 6, 0 mm, fixed, sir. All 2 steps are done, sir.', True),
    Case("cad_assembly-steps-unreadable", "cad_assembly", {"steps": ["place"]}, lambda t: assembly(t), "I couldn't read those steps, sir; each one needs an action.", False),
]


class _Gate:
    """Stands in for the cad_api gate: `part.gate` says what the batch does (a function of the part) and returns the
    results the real gate would."""

    def __init__(self, roots, types, interface_of, pick, log=None, tree=None):
        self.roots = roots

    def run(self, calls):
        return self.roots(calls)


def api_ctx(tmp, effect, *, features=SOLID, errors=(), fail=None, project=False):
    """cad_api over a fake part: `effect(part, calls)` changes the part like the batch would and returns the gate's
    results, or raises (StepFailed or anything else)."""
    new = FakePart(box=BOX, features=list(features))
    new.roots = lambda calls: effect(new, calls)
    new.errors = list(errors)
    new.fail.update(fail or {})
    app = FakeApp(None if project else new, new=new)
    cad = Cad(connect=lambda: app, save_dir=lambda: tmp / "Jarvis CAD", api_types=lambda: object(),
              interface_of=lambda o: "")
    if project:
        cad.run("cad_build", {"action": "new_project", "name": "Gearbox"})
        cad.run("cad_build", {"action": "new_part", "name": "Plate"})
        new._features = list(features)
        new.calls.clear()
    return ctx_of(cad=cad)


def make_rib(part, calls):
    part._features.append(("Rib1", "Rib"))
    return [{"step": i, "value": None, "out": []} for i, _ in enumerate(calls, 1)]


def remove_sketch(part, calls):
    part._features.remove(("Sketch1", "ProfileFeature"))
    return [{"step": i, "value": None, "out": []} for i, _ in enumerate(calls, 1)]


def read_only(part, calls):
    return [{"step": 1, "value": 0.004, "out": []}]


def make_and_read(part, calls):
    part._features.append(("Rib1", "Rib"))
    return [{"step": 1, "value": "Boss-Extrude1", "out": []}]


def fails_after_rib(part, calls):
    from jarvis.cad.api_gate import StepFailed
    part._features.append(("Rib1", "Rib"))
    raise StepFailed(2, "InsertRib", "InsertRib made nothing")


def refused(part, calls):
    from jarvis.cad.api_gate import StepFailed
    raise StepFailed(1, "InsertRibb", "IFeatureManager has no InsertRibb", refused=True)


def breaks(part, calls):
    part._features.append(("Rib1", "Rib"))
    raise RuntimeError("the server fell over")


def removes_then_fails(part, calls):
    from jarvis.cad.api_gate import StepFailed
    part._features.remove(("Sketch1", "ProfileFeature"))
    raise StepFailed(2, "CreateLine", "SolidWorks raised an error")


API_CALLS = {"calls": [{"on": "features", "method": "InsertRib", "args": []}]}


def fake_gate(mp):
    mp.setattr("jarvis.tools.cad_api.Gate", _Gate)


CAD_API_ROWS = [
    Case("cad_api-made", "cad_api", API_CALLS, lambda t: api_ctx(t, make_rib), 'Done, sir: made Rib1.', True, fake_gate),
    Case("cad_api-made-and-value", "cad_api", API_CALLS, lambda t: api_ctx(t, make_and_read), 'Done, sir: made Rib1.', True, fake_gate),
    Case("cad_api-made-in-a-project-saves", "cad_api", API_CALLS, lambda t: api_ctx(t, make_rib, project=True),
         'Done, sir: made Rib1. Saved Gearbox - Plate.SLDPRT.', True, fake_gate),
    Case("O7-cad_api-removed-only", "cad_api", API_CALLS, lambda t: api_ctx(t, remove_sketch), 'Done, sir: removed Sketch1.', True, fake_gate),
    Case("O8-cad_api-nothing-new", "cad_api", API_CALLS, lambda t: api_ctx(t, read_only), 'Done, sir; nothing new in the tree.', False, fake_gate),
    Case("O8-cad_api-nothing-new-with-a-value", "cad_api", {"calls": [{"on": "part", "get": "Volume"}]},
         lambda t: api_ctx(t, read_only), 'Done, sir; nothing new in the tree. Values: step 1 = 0.004.', False, fake_gate),
    Case("cad_api-step-failed", "cad_api", API_CALLS, lambda t: api_ctx(t, fails_after_rib), 'Step 2 (InsertRib) failed: InsertRib made nothing. I undid this batch, sir.', False, fake_gate),
    Case("cad_api-step-refused", "cad_api", API_CALLS, lambda t: api_ctx(t, refused), 'Step 1 (InsertRibb) was refused: IFeatureManager has no InsertRibb. Nothing was changed, sir.', False, fake_gate),
    Case("cad_api-batch-broke", "cad_api", API_CALLS, lambda t: api_ctx(t, breaks), 'The batch broke: the server fell over. I undid this batch, sir.', False, fake_gate),
    Case("O9-cad_api-could-not-undo-all", "cad_api", API_CALLS,
         lambda t: api_ctx(t, removes_then_fails, fail={"delete": "no", "undo": "no"}), "Step 2 (CreateLine) failed: SolidWorks raised an error. I couldn't undo all of it, sir: Sketch1 is gone.", False, fake_gate),
    Case("cad_api-rebuild-error", "cad_api", API_CALLS,
         lambda t: api_ctx(t, make_rib, errors=[("Rib1", 31)]), 'After the last step, Rib1 has a rebuild error (code 31). I undid this batch, sir.', False, fake_gate),
    Case("cad_api-no-calls", "cad_api", {"calls": "InsertRib"}, lambda t: api_ctx(t, make_rib), 'I need the calls as a list of steps, sir: each with on and method (or get), or a select.', False, fake_gate),
    Case("cad_api-not-set-up", "cad_api", API_CALLS, part(), "SolidWorks commands aren't set up, sir.", False),
]


# --- a crash (a COM error, not a CadError) part-way: what was built is still said, and still marked --------------
def raises(*_a, **_k):
    raise RuntimeError("COM error 0x80010108")


def crashing(method):
    """A part (the 100 x 20 x 60 block) whose `method` raises what SolidWorks' COM layer raises: not a CadError."""
    def setup(t):
        fp = FakePart(box=BOX)
        setattr(fp, method, raises)
        return cad_ctx(t, fp)
    return setup


def save_crashing(method, *pre):
    """The project Gearbox after the cad_build calls `pre`; then its part raises in `method` when it is saved."""
    def setup(t):
        fp = FakePart(title="Part1")
        ctx = cad_ctx(t, None, {"action": "new_project", "name": "Gearbox"}, *pre, new=fp)
        setattr(fp, method, raises)
        return ctx
    return setup


def api_save_crashing(t):
    ctx = api_ctx(t, make_rib, project=True)
    ctx.cad._connect().new.save = raises  # Plate was saved as it was started: this is its next save
    return ctx


def asm_crashing(method, *pre):
    """The gearbox project after the cad_assembly steps `pre`; then the assembly raises in `method`."""
    def setup(t):
        ctx = assembly(t, *pre)
        setattr(ctx.cad._connect().asm, method, raises)
        return ctx
    return setup


def asm_project_save_crashing(t):
    ctx = assembly(t, *FRAME)
    ctx.cad.project.save = raises  # the assembly file is saved; the project's own file is not
    return ctx


CRASH_ROWS = [
    Case("cad_build-steps-second-crashed", "cad_build",
         {"steps": [{"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 5}]},
         crashing("extrude"), "Sketched a 10 mm circle on the top plane (Sketch1), sir. Step 2 (extrude) didn't work: SolidWorks didn't accept that, sir. I stopped there; 1 of 2 steps are built.", True),
    Case("cad_build-steps-first-crashed", "cad_build",
         {"steps": [{"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 5}]},
         crashing("sketch"), "Step 1 (sketch circle) didn't work: SolidWorks didn't accept that, sir. I stopped there; nothing of it is built.", False),
    Case("cad_build-single-step-crashed", "cad_build", {"action": "extrude", "depth": 5}, crashing("extrude"),
         "SolidWorks didn't accept that, sir.", False),
    Case("cad_build-project-single-step-save-crashed", "cad_build", {"action": "extrude", "depth": 9},
         save_crashing("save", {"steps": PLATE}), "Extruded 9 mm, sir. But I couldn't save it in the project, sir.", True),
    Case("cad_build-project-steps-save-crashed", "cad_build", {"steps": PLATE}, save_crashing("save_as"),
         "Started a new part, sir. Sketched a 80 by 40 mm rectangle on the top plane (Sketch1), sir. Extruded 5 mm, sir. All 3 steps are built, sir. But I couldn't save it in the project, sir.", True),
    Case("cad_api-made-in-a-project-save-crashed", "cad_api", API_CALLS, api_save_crashing,
         "Done, sir: made Rib1. But I couldn't save it in the project, sir.", True, fake_gate),
    Case("cad_assembly-steps-second-crashed", "cad_assembly", {"steps": FRAME}, asm_crashing("insert"),
         "Started an assembly, sir. Step 2 (place) didn't work: SolidWorks didn't accept that, sir. I stopped there; 1 of 2 steps are done.", True),
    Case("cad_assembly-steps-first-crashed", "cad_assembly",
         {"steps": [{"action": "place", "part": "Wheel", "at": [20, 6, 0]}]}, asm_crashing("insert", *FRAME),
         "Step 1 (place) didn't work: SolidWorks didn't accept that, sir. I stopped there; nothing of it is done.", False),
    Case("cad_assembly-single-step-crashed", "cad_assembly", {"action": "place", "part": "Wheel", "at": [20, 6, 0]},
         asm_crashing("insert", *FRAME), "SolidWorks didn't accept that, sir.", False),
    Case("cad_assembly-save-project-crashed", "cad_assembly", {"action": "save"}, asm_project_save_crashing,
         "Saved the assembly as Gearbox.SLDASM. But I couldn't save it in the project, sir.", True),
]


def stand_ins_only(tmp):
    """A project whose only part is a stand-in (bought: never exported for printing), in an assembly."""
    app = FakeApp(None)
    app.asm = FakeAssembly()
    cad = Cad(connect=lambda: app, save_dir=lambda: tmp / "Jarvis CAD")
    cad.run("cad_build", {"action": "new_project", "name": "Gearbox"})
    cad.run("cad_assembly", {"steps": [{"action": "new_assembly"},
                                       {"action": "standard", "kind": "bearing", "name": "625"}]})
    return ctx_of(cad=cad)


NOTHING_EXPORTED_ROWS = [
    Case("cad_assembly-export_stl-only-stand-ins", "cad_assembly", {"action": "export_stl"}, stand_ins_only,
         'Exported 0 STL files to Gearbox, sir.', False),
]


@pytest.mark.parametrize("tool, args, setup", [
    ("cad_build", {"steps": [{"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 5}]},
     "build"),
    ("cad_assembly", {"steps": FRAME}, "assembly"),
])
def test_a_crash_never_swallows_keyboard_interrupt(tool, args, setup, tmp_path):
    def stop(*_a, **_k):
        raise KeyboardInterrupt
    if setup == "build":
        fp = FakePart(box=BOX)
        fp.extrude = stop
        cad = cad_ctx(tmp_path, fp).cad
    else:
        cad = assembly(tmp_path).cad
        cad._connect().asm.insert = stop
    with pytest.raises(KeyboardInterrupt):
        cad.run(tool, args)


# --- lookups and the registry's own lines -----------------------------------------------------------------------
def weather_says_added(mp):
    mp.setattr("jarvis.tools.registry.get_weather", lambda *a, **k: {"condition": "Added to the forecast"})


def briefing_says(mp):
    mp.setattr("jarvis.tools.registry.briefing.today", lambda *a, **k: ["Good morning, sir.", "Set for nine."])


class Mornings:
    def __init__(self):
        self.asked = 0

    def given(self):
        self.asked += 1


class ExplodingMornings:
    def given(self):
        raise RuntimeError("boom")


class FakeSimulate:
    """What the registry hands cad_simulate to: it answers with a fixed reply."""

    def __init__(self, reply):
        self.reply = reply

    def run(self, args, last_part=None):
        return self.reply


OTHER_ROWS = [
    Case("get_weather-never-changes", "get_weather", {"location": "Tartu", "when": "now"}, lambda t: ctx_of(),
         '{"condition": "Added to the forecast"}', False, weather_says_added),
    Case("get_weather-no-city", "get_weather", {"location": None, "when": "now"},
         lambda t: ctx_of(config=Config(home_city="")), "I don't know the user's home city yet; ask which city they mean.", False),
    Case("O13-morning_briefing", "morning_briefing", {}, lambda t: ctx_of(mornings=Mornings()), 'Good morning, sir. Set for nine.', False,
         briefing_says),
    Case("morning_briefing-tool-failed", "morning_briefing", {}, lambda t: ctx_of(mornings=ExplodingMornings()),
         'The morning_briefing tool failed: boom', False, briefing_says),
    Case("cad_simulate-started", "cad_simulate", {"action": "start"}, lambda t: ctx_of(simulate=FakeSimulate(Changed("Testing the Bracket's strength now, sir."))),
         "Testing the Bracket's strength now, sir.", True),
    Case("cad_simulate-status", "cad_simulate", {"action": "status"}, lambda t: ctx_of(simulate=FakeSimulate("No test is running, sir.")),
         "No test is running, sir.", False),
    Case("cad_simulate-not-set-up", "cad_simulate", {"action": "start"}, lambda t: ctx_of(),
         "Simulations aren't set up on this PC, sir.", False),
    Case("escalate", "escalate", {"question": "why?"}, lambda t: ctx_of(), 'Handing over to the senior model.', False),
    Case("unknown-tool", "frobnicate", {}, lambda t: ctx_of(), 'Unknown tool: frobnicate', False),
    Case("web_search-is-not-a-client-tool", "web_search", {"query": "x"}, lambda t: ctx_of(), 'Unknown tool: web_search', False),
]

# --- drafts of own tools and skills (the store in tmp_path; nothing runs) -------------------------------------------
def addons_ctx(tmp: Path) -> ToolContext:
    return ctx_of(addons=Addons(tmp / "data"))


EXAM_DESCRIPTION = ("Use when the user wants to revise for an exam or be quizzed on a subject, such as statics or "
                    "thermodynamics.")

ADDON_ROWS = [
    Case("draft_tool-saved", "draft_tool", {"name": "inches_to_mm", "source": TOOL_TEMPLATE}, addons_ctx,
         "Saved the draft tool inches_to_mm, switched off. Tell the user in one sentence that it waits under Tools & "
         "skills for them to read, test and switch on in Jarvis's window on the PC.", True),
    Case("draft_tool-bad-name", "draft_tool", {"name": "Inches", "source": TOOL_TEMPLATE}, addons_ctx,
         "That name won't do: use lowercase letters, digits and underscores, 2 to 40 long, starting with a letter.",
         False),
    Case("draft_skill-saved", "draft_skill",
         {"name": "exam_revision", "description": EXAM_DESCRIPTION, "instructions": "Ask one question at a time."},
         addons_ctx,
         "Saved the draft skill exam_revision, switched off. Tell the user in one sentence that it waits under Tools "
         "& skills for them to read and switch on.", True),
    Case("draft_skill-long-description", "draft_skill",
         {"name": "exam_revision", "description": "Use when " + "x" * 200, "instructions": "x"}, addons_ctx,
         "The description must be one line of at most 200 characters. Fix it and call draft_skill again.", False),
]

CASES: list[Case] = [*CAD_SCRIPT_ROWS, *TIMER_ROWS, *MEMORY_ROWS, *PC_ROWS, *CAL_ROWS, *NOTE_ROWS, *PROJECT_ROWS, *SPOTIFY_ROWS,
                     *CAD_BUILD_ROWS, *CAD_EXPORT_ROWS, *CAD_ASSEMBLY_ROWS, *CAD_API_ROWS, *CRASH_ROWS,
                     *NOTHING_EXPORTED_ROWS, *OTHER_ROWS, *ADDON_ROWS]
IDS = [c.id for c in CASES]


def _run(case: Case, tmp_path, monkeypatch):
    if case.prep:
        case.prep(monkeypatch)
    ctx = case.setup(tmp_path)
    return ctx, dispatch(case.tool, case.args, ctx)


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_reply_text_is_pinned(case, tmp_path, monkeypatch):
    _, reply = _run(case, tmp_path, monkeypatch)
    assert reply == case.text


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_changed_is_stated_by_the_tool(case, tmp_path, monkeypatch):
    if case.prep:
        case.prep(monkeypatch)
    outcome = run_tool(case.tool, case.args, case.setup(tmp_path))
    assert outcome.content == case.text and outcome.changed is case.changed


def test_the_case_ids_are_unique():
    assert len(set(IDS)) == len(IDS)


def test_every_changing_tool_has_a_yes_and_a_no_row():
    for name in sorted(CHANGING_TOOLS):
        answers = {c.changed for c in CASES if c.tool == name}
        assert answers == {True, False}, f"{name} needs a changed and an unchanged row, has {answers or 'none'}"


def test_the_oddity_rows_exist():
    found = {c.id.split("-")[0] for c in CASES if c.id.startswith("O")}
    for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13):
        assert f"O{n}" in found, f"no row pins oddity O{n}"


def test_the_lookup_tools_never_change_anything():
    for name in ("list_reminders", "calendar_events", "calendar_next", "calendar_remove", "cad_status", "cad_calc",
                 "cad_lookup", "cad_view", "project_picture", "spotify_now_playing", "morning_briefing",
                 "get_weather"):
        assert [c.id for c in CASES if c.tool == name and c.changed] == [], name
        assert any(c.tool == name for c in CASES), f"no row for {name}"


# --- the brain keeps a turn whose tool changed something, when the next model call fails --------------------------
REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")


def conn_error():
    return anthropic.APIConnectionError(request=REQ)


def brain_for(mode, *turns, tmp_path):
    """(brain, the fake client that is asked, ctx) for Claude ('api'), Ollama or llama-server."""
    config = Config(home_city="Tallinn", **({} if mode == "api" else {"brain_mode": "local"}),
                    **(LLAMA if mode == "llama" else {}))
    ctx = ToolContext(spotify=MagicMock(), config=config, reminders=Reminders(tmp_path / "r.json"))
    asked = FakeClient(*turns)
    if mode == "api":
        return Brain(asked, config, ctx, clock=lambda: 0.0), asked, ctx
    return Brain(FakeClient(), config, ctx, clock=lambda: 0.0, local_client=asked), asked, ctx


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_change_survives_a_failed_model_call(mode, tmp_path):
    b, asked, ctx = brain_for(mode, Turn(content=[tool_use("set_timer", {"minutes": 10, "label": "pasta"})],
                                         stop_reason="tool_use"), Turn(raise_exc=conn_error()), tmp_path=tmp_path)
    assert list(b.respond("sort that out for me")) == [DONE_MSG]
    assert len(ctx.reminders.items()) == 1
    assert b.messages[-1] == {"role": "assistant", "content": DONE_MSG}


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_no_change_is_rolled_back(mode, tmp_path):
    b, asked, ctx = brain_for(mode, Turn(content=[tool_use("set_timer", {"minutes": 0, "label": None})],
                                         stop_reason="tool_use"), Turn(raise_exc=conn_error()), tmp_path=tmp_path)
    said = list(b.respond("sort that out for me"))
    assert said and said != [DONE_MSG]
    assert b.messages == [] and ctx.reminders.items() == []


# --- printing today's answers for new rows -------------------------------------------------------------------------
def _fill_in() -> None:
    """Print `Case(...)` tails for every row still written with `"?", None`."""
    import tempfile
    for case in CASES:
        if case.text != "?":
            continue
        mp = pytest.MonkeyPatch()
        try:
            with tempfile.TemporaryDirectory() as d:
                if case.prep:
                    case.prep(mp)
                outcome = run_tool(case.tool, case.args, case.setup(Path(d)))
                print(f"{case.id}\t{outcome.content!r}\t{outcome.changed}")
        finally:
            mp.undo()


if __name__ == "__main__":
    _fill_in()
# --- a batch that stopped part-way: kept, but "Some of that is done", never "That's done" ----------------------------
def row(case_id: str) -> Case:
    return next(c for c in CASES if c.id == case_id)


STOPPED = row("cad_build-steps-third-failed")  # two steps built, the third refused
FINISHED = row("cad_build-steps-all-built")
TIMER = tool_use("set_timer", {"minutes": 10, "label": "pasta"})


def cad_brain(mode, case, *turns, tmp_path):
    """brain_for, with the CAD tools of the pinned row `case` (its fake SolidWorks) in the context too."""
    b, asked, ctx = brain_for(mode, *turns, tmp_path=tmp_path)
    ctx.cad = case.setup(tmp_path).cad
    return b, asked, ctx


# Rows whose reply changed something but did not all get done: a batch that stopped on a failed step after an
# earlier one built something, and a build whose save then failed.
PARTIAL_IDS = {"cad_build-steps-third-failed", "cad_build-project-failed-not-saved", "cad_assembly-steps-third-failed",
               "cad_build-steps-second-crashed", "cad_build-project-single-step-save-crashed",
               "cad_build-project-steps-save-crashed", "cad_api-made-in-a-project-save-crashed",
               "cad_assembly-steps-second-crashed", "cad_assembly-save-project-crashed"}


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_partial_is_stated_by_the_tool(case, tmp_path, monkeypatch):
    if case.prep:
        case.prep(monkeypatch)
    outcome = run_tool(case.tool, case.args, case.setup(tmp_path))
    assert outcome.partial is (case.id in PARTIAL_IDS)
    assert not outcome.partial or outcome.changed  # only a change can be partly done


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_partial_change_survives_a_failed_model_call_as_partly_done(mode, tmp_path):
    from jarvis.brain import PARTLY_DONE_MSG
    b, asked, ctx = cad_brain(mode, STOPPED, Turn(content=[tool_use("cad_build", STOPPED.args)], stop_reason="tool_use"),
                              Turn(raise_exc=conn_error()), tmp_path=tmp_path)
    assert list(b.respond("build me that")) == [PARTLY_DONE_MSG]
    assert b.messages[-1] == {"role": "assistant", "content": PARTLY_DONE_MSG}
    assert b.messages[-2]["content"][0]["content"] == STOPPED.text  # the tool result is kept before it


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_finished_batch_still_says_done(mode, tmp_path):
    b, asked, ctx = cad_brain(mode, FINISHED, Turn(content=[tool_use("cad_build", FINISHED.args)],
                                                   stop_reason="tool_use"),
                              Turn(raise_exc=conn_error()), tmp_path=tmp_path)
    assert list(b.respond("build me that")) == [DONE_MSG]
    assert b.messages[-1] == {"role": "assistant", "content": DONE_MSG}


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
@pytest.mark.parametrize("order", ["partial first", "full first"])
def test_one_full_and_one_partial_change_say_partly_done(mode, order, tmp_path):
    from jarvis.brain import PARTLY_DONE_MSG
    build = tool_use("cad_build", STOPPED.args)
    first, second = (build, TIMER) if order == "partial first" else (TIMER, build)
    b, asked, ctx = cad_brain(mode, STOPPED, Turn(content=[first], stop_reason="tool_use"),
                              Turn(content=[second], stop_reason="tool_use"), Turn(raise_exc=conn_error()),
                              tmp_path=tmp_path)
    assert list(b.respond("build me that and set a pasta timer")) == [PARTLY_DONE_MSG]
    assert len(ctx.reminders.items()) == 1


def test_partly_done_is_a_spoken_line_of_its_own():
    from jarvis.brain import PARTLY_DONE_MSG
    assert PARTLY_DONE_MSG == "Some of that is done, sir, but I lost the connection before I could confirm it."


# --- a CAD turn that ends with a failed or unverified build says so itself, whatever the model wrote ---------------
COULDNT = "I couldn't finish the part, sir: "
SINGLE_FAILED = row("cad_build-single-failure")  # nothing built: SolidWorks refused the cut


def cad_turn(mode, case, *turns, tmp_path):
    b, asked, ctx = cad_brain(mode, case, *turns, tmp_path=tmp_path)
    return list(b.respond("build me that")), b


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_batch_that_stopped_is_never_said_to_be_built(mode, tmp_path):
    said, b = cad_turn(mode, STOPPED, Turn(content=[tool_use("cad_build", STOPPED.args)], stop_reason="tool_use"),
                       Turn(["I built the part, sir."]), tmp_path=tmp_path)
    assert said == ["I built the part, sir.", COULDNT + "step 3 (extrude) didn't work."]
    last = b.messages[-1]["content"]
    assert last[-1] == {"type": "text", "text": COULDNT + "step 3 (extrude) didn't work."}  # the model reads it later


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_build_that_made_nothing_says_why(mode, tmp_path):
    said, _ = cad_turn(mode, SINGLE_FAILED, Turn(content=[tool_use("cad_build", SINGLE_FAILED.args)],
                                                 stop_reason="tool_use"),
                       Turn(["There you are, sir."]), tmp_path=tmp_path)
    assert said == ["There you are, sir.", COULDNT + "SolidWorks wouldn't cut that."]


@pytest.mark.parametrize("mode", ["api", "ollama", "llama"])
def test_a_finished_build_adds_nothing(mode, tmp_path):
    said, _ = cad_turn(mode, FINISHED, Turn(content=[tool_use("cad_build", FINISHED.args)], stop_reason="tool_use"),
                       Turn(["Built it, sir."]), tmp_path=tmp_path)
    assert said == ["Built it, sir."]


def test_a_failed_build_fixed_later_in_the_turn_adds_nothing(tmp_path):
    said, _ = cad_turn("api", STOPPED,
                       Turn(content=[tool_use("cad_build", STOPPED.args, id="a")], stop_reason="tool_use"),
                       Turn(content=[tool_use("cad_build", {"action": "extrude", "depth": 5}, id="b")],
                            stop_reason="tool_use"),
                       Turn(["Built it, sir."]), tmp_path=tmp_path)
    assert said == ["Built it, sir."]


def _mock_cad_brain(mode, replies, *turns, tmp_path):
    b, asked, ctx = brain_for(mode, *turns, tmp_path=tmp_path)
    ctx.cad = MagicMock()
    ctx.cad.run.side_effect = lambda name, args: replies[name]
    return b


def test_a_build_whose_check_shows_no_solid_says_so(tmp_path):
    from jarvis.tools.outcome import Changed
    replies = {"cad_build": Changed("Sketched a 10 mm circle on the top plane (Sketch1), sir. All 1 steps are built, "
                                    "sir."),
               "cad_status": json.dumps({"name": "Part1", "note": "The part has no solid yet."})}
    b = _mock_cad_brain("api", replies,
                        Turn(content=[tool_use("cad_build", {"steps": []}, id="a")], stop_reason="tool_use"),
                        Turn(content=[tool_use("cad_status", {}, id="b")], stop_reason="tool_use"),
                        Turn(["The part is built, sir."]), tmp_path=tmp_path)
    assert list(b.respond("build me a disc")) == ["The part is built, sir.", COULDNT + "the part has no solid body."]


def test_looking_at_an_empty_part_without_building_adds_nothing(tmp_path):
    replies = {"cad_status": json.dumps({"name": "Part1", "note": "The part has no solid yet."})}
    b = _mock_cad_brain("api", replies, Turn(content=[tool_use("cad_status", {})], stop_reason="tool_use"),
                        Turn(["It's empty so far, sir."]), tmp_path=tmp_path)
    assert list(b.respond("what's open")) == ["It's empty so far, sir."]


@pytest.mark.parametrize("mode", ["api", "llama"])
def test_a_cad_turn_that_hits_the_round_limit_says_it_isnt_finished(mode, tmp_path):
    from jarvis.brain import MAX_LOOPS_CAD
    from jarvis.tools.outcome import Changed
    turns = [Turn(content=[tool_use("cad_build", {"action": "extrude", "depth": 5}, id=f"c{i}")],
                  stop_reason="tool_use") for i in range(MAX_LOOPS_CAD + 2)]
    b = _mock_cad_brain(mode, {"cad_build": Changed("Extruded 5 mm, sir.")}, *turns, Turn(["Never said."]),
                        tmp_path=tmp_path)
    assert list(b.respond("build the gearbox")) == [COULDNT + "I ran out of tool rounds before it was done."]
