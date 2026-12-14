"""PC control: open and close programs, open websites, the PC's volume, media keys, lock the screen.

The rules (which program a name means, what is never closed, which addresses are allowed, what Jarvis says) live
here; the Windows calls live in jarvis.winapi, so everything here is tested with a stand-in."""

from __future__ import annotations

import difflib
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from urllib.parse import urlsplit

from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

APPS_TTL_S = 600  # the Start menu list is looked up again after this, or when a name isn't in it
VOLUME_STEP = 10
NOT_WINDOWS = "PC control works on Windows only"
# Never closed: the taskbar and desktop, and the processes Windows itself needs.
PROTECTED_EXES = {"explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "svchost.exe", "lsass.exe",
                  "services.exe", "smss.exe", "sihost.exe", "fontdrvhost.exe", "taskhostw.exe", "python.exe",
                  "pythonw.exe"}
# Windows that host a console: never closed while Jarvis runs in one (Windows Terminal may not be its parent).
TERMINAL_EXES = {"windowsterminal.exe", "openconsole.exe", "conhost.exe"}
# Closing one of these by a tab's title would close every tab in that window.
BROWSERS = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "firefox.exe": "Firefox",
            "brave.exe": "Brave", "opera.exe": "Opera", "vivaldi.exe": "Vivaldi"}
_DROP = {"the", "a", "an", "my", "app", "application", "program", "window"}
_PROGRAM, _TITLE_PART, _PROGRAM_START, _TITLE_WORDS, _PROGRAM_SPELLING = range(5)  # best first
_MEDIA = {"play_pause": "Pressed play/pause", "next": "Skipped ahead", "previous": "Went back", "stop": "Pressed stop"}


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    title: str
    exe: str  # file name, e.g. "chrome.exe"


def _guard(method):
    """No backend (not Windows): one sentence. A Windows call that fails: a sentence, not a crash."""
    @wraps(method)
    def run(self, *args, **kwargs):
        if self.win is None:
            return NOT_WINDOWS
        try:
            return method(self, *args, **kwargs)
        except OSError as e:
            log.warning("PC control failed: %s", e)
            return f"Windows didn't let me do that ({e.strerror or e})"
    return run


class PC:
    def __init__(self, win, clock: Callable[[], float] = time.monotonic, own_pid: int | None = None):
        self.win = win  # jarvis.winapi.WindowsBackend, or None off Windows
        self.clock = clock
        self.own_pid = os.getpid() if own_pid is None else own_pid
        self._apps: list[tuple[str, str]] | None = None
        self._apps_at = 0.0
        self._host_info: tuple[set[int], set[int], set[str]] | None = None

    # --- programs -----------------------------------------------------------------------------
    @_guard
    def open_app(self, name: str) -> str:
        if not _words(name):
            raise ValueError("Which program? Ask the user.")
        fetched = self._apps is None or self.clock() - self._apps_at > APPS_TTL_S
        found = self._find_app(name, self._app_list(fresh=fetched))
        if not found and not fetched:  # installed since the list was made?
            found = self._find_app(name, self._app_list(fresh=True))
        if not found:
            return f"I can't find a program called {name.strip()} on this PC"
        if len(found) > 1:
            return _which([n for n, _ in found])
        app_name, app_id = found[0]
        self.win.launch(app_id)
        return Changed(f"Opening {app_name}")

    @_guard
    def close_app(self, name: str) -> str:
        """Only the best kind of match counts: the program's own name, then a title part that is exactly the
        name ('YouTube', 'Word'), then a program whose name starts with it, then title words, then spelling."""
        q = _words(name)
        if not q:
            raise ValueError("Which program? Ask the user.")
        windows = self.win.windows()
        ranked = [(r, w) for w in windows if (r := _rank(w, q)) is not None]
        if not ranked:
            return f"Nothing called {name.strip()} is open"
        best = min(r for r, _ in ranked)
        group = [w for r, w in ranked if r == best]
        if any(self._protected(w) for w in group):
            return "I'd rather not close that, sir"
        exes = sorted({w.exe.lower() for w in group})
        if best in (_PROGRAM, _PROGRAM_START, _PROGRAM_SPELLING):  # the program itself: every window it has open
            if len(exes) > 1:
                return _which(sorted({_program_name(w.exe) for w in group}))
            targets = [w for w in windows if w.exe.lower() in exes and not self._protected(w)]
            said = " ".join(x.capitalize() for x in name.split() if x.lower() not in _DROP)
        else:  # a window's title: just those windows
            if len(exes) > 1:
                return _which([w.title for w in group])
            said = _title_part(group[0].title, q)
            browser = BROWSERS.get(exes[0])
            if browser and not set(q) <= set(_words(browser)):
                return (f"{said} is a tab in {browser}. I can only close the whole window, with all its tabs; "
                        f'say "close {browser.split()[-1]}" for that')
            targets = group
        for w in targets:
            self.win.close_window(w.hwnd)
        return Changed(f"Closing {said}")

    # --- websites -----------------------------------------------------------------------------
    @_guard
    def open_website(self, url: str) -> str:
        address = (url or "").strip()
        if not address or " " in address:
            raise ValueError("Give me a web address, like youtube.com")
        if "://" not in address:
            if re.fullmatch(r"[A-Za-z0-9-]+", address) and address.lower() != "localhost":  # "youtube"
                address = f"https://www.{address.lower()}.com"
            elif re.match(r"^[A-Za-z][\w+.-]*:(?!\d)", address):  # "javascript:...", "ms-settings:..."
                raise ValueError("I only open web addresses (http or https)")
            else:
                where = urlsplit("//" + address)
                # This PC, an IP address, a port: a local server or a device, which seldom answers https.
                plain = where.hostname == "localhost" or re.fullmatch(r"[\d.]+", where.hostname or "") or \
                    re.search(r":\d+$", where.netloc)
                address = ("http://" if plain else "https://") + address
        parts = urlsplit(address)
        host = (parts.hostname or "").lower()
        if parts.scheme.lower() not in ("http", "https") or not ("." in host or host == "localhost"):
            raise ValueError("I only open web addresses (http or https)")
        self.win.open_url(address)
        return Changed(f"Opening {host.removeprefix('www.')}")

    # --- sound, media keys, lock -----------------------------------------------------------------
    @_guard
    def volume(self, level: int | None = None, step: str | None = None, mute: bool | None = None) -> str:
        if mute is True:
            self.win.set_mute(True)
            return Changed("PC sound muted")
        if level is None and step is None and mute is None:
            now = round(self.win.get_volume() * 100)
            return f"PC volume is at {now} percent" + (", muted" if self.win.get_mute() else "")
        current = round(self.win.get_volume() * 100)
        if level is not None:
            target = level
        elif step in ("up", "down"):
            target = current + (VOLUME_STEP if step == "up" else -VOLUME_STEP)
        else:
            target = current
        target = max(0, min(100, round(target)))
        if target != current or level is not None:
            self.win.set_volume(target / 100)
        if self.win.get_mute():  # a level, or "unmute": sound on
            self.win.set_mute(False)
            if mute is False:
                return Changed(f"PC sound on, at {target} percent")
        return Changed(f"PC volume at {target} percent")

    @_guard
    def media(self, action: str) -> str:
        if action not in _MEDIA:
            raise ValueError("A media key is play_pause, next, previous or stop.")
        self.win.media_key(action)
        return Changed(_MEDIA[action])

    @_guard
    def lock(self) -> str:
        self.win.lock()
        return Changed("Locking the PC")

    # --- inside -------------------------------------------------------------------------------
    def _app_list(self, fresh: bool = False) -> list[tuple[str, str]]:
        if fresh or self._apps is None:
            seen, apps = set(), []
            for app_name, app_id in self.win.start_apps():
                low = app_name.lower()
                risky = "uninstall" in low or re.search(r"\breset\b", low) or "unins" in app_id.lower()
                if app_name not in seen and not risky:  # "open VLC preferences" mustn't reset VLC
                    seen.add(app_name)
                    apps.append((app_name, app_id))
            self._apps, self._apps_at = apps, self.clock()
        return self._apps

    @staticmethod
    def _find_app(name: str, apps: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """The name as spelt ("Notepad" is not "Notepad++"); else the same letters and digits; else the apps whose
        names contain every word, those it covers most of; else close spelling."""
        for drop in ((), _DROP):  # as said, then without "the" and "app"
            spelt = [a for a in apps if _spelt(a[0]) == _spelt(name, drop)]
            if spelt:
                return spelt
        q = _words(name)
        joined = "".join(q)
        exact = [a for a in apps if "".join(_words(a[0])) == joined]
        if exact:
            return exact
        covering = [(len(q) / len(_words(a[0])), a) for a in apps if set(q) <= set(_words(a[0]))]
        if covering:
            best = max(c for c, _ in covering)
            return sorted((a for c, a in covering if c == best), key=lambda a: a[0])
        close = difflib.get_close_matches(joined, ["".join(_words(a[0])) for a in apps], n=1, cutoff=0.8)
        return [a for a in apps if close and "".join(_words(a[0])) == close[0]]

    def _protected(self, w: Window) -> bool:
        pids, hwnds, terminals = self._hosts()
        exe = w.exe.lower()
        return w.pid in pids or w.hwnd in hwnds or exe in PROTECTED_EXES or exe in terminals

    def _hosts(self) -> tuple[set[int], set[int], set[str]]:
        """What Jarvis runs in: itself and the processes that started it (the shell, a terminal), its console
        window, and while it has a console, every terminal window."""
        if self._host_info is None:
            try:
                pids = {self.own_pid, *self.win.ancestors(self.own_pid)}
                hwnds = set(self.win.console_windows()) - {0}
                terminals = TERMINAL_EXES if hwnds else set()
            except OSError as e:
                log.warning("couldn't tell what Jarvis runs in: %s", e)
                pids, hwnds, terminals = {self.own_pid}, set(), TERMINAL_EXES
            self._host_info = (pids, hwnds, terminals)
        return self._host_info


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _DROP]


def _spelt(text: str, drop=()) -> str:
    """A name with its symbols kept: "Notepad++" (said "notepad plus plus") stays apart from "Notepad"."""
    words = [w for w in re.findall(r"[^\s_.-]+", (text or "").lower()) if w not in drop]
    return "".join("+" if w == "plus" else w for w in words)


def _rank(w: Window, q: list[str]) -> int | None:
    joined = "".join(q)
    exe = w.exe.lower().removesuffix(".exe")
    raw = re.sub(r"[\s_.-]", "", exe)  # keeps "notepad++" apart from "notepad"
    stem = re.sub(r"[^a-z0-9]", "", exe)
    if raw == joined:
        return _PROGRAM
    if any(_words(part) == q for part in re.split(r"\s+[-–—|]\s+", w.title)):
        return _TITLE_PART
    if len(joined) >= 4 and stem.startswith(joined):
        return _PROGRAM_START
    if set(q) <= set(_words(w.title)):
        return _TITLE_WORDS
    if stem and difflib.SequenceMatcher(None, stem, joined).ratio() >= 0.85:
        return _PROGRAM_SPELLING
    return None


def _program_name(exe: str) -> str:
    return exe.lower().removesuffix(".exe").capitalize()


def _which(names: list[str]) -> str:
    names = names[:3]
    return f"Which one: {', '.join(names[:-1])}, or {names[-1]}?"


def _title_part(title: str, q: list[str]) -> str:
    """The part of 'YouTube - Google Chrome' the user named: 'YouTube'."""
    for part in re.split(r"\s+[-–—|]\s+", title):
        if set(q) <= set(_words(part)):
            return part
    return title
