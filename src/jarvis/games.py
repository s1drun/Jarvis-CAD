"""Game mode: when a game starts Jarvis moves to Claude by himself (freeing the graphics card), and when the game
closes he goes back to the local model if that is where he was. Games are found by their install folders
(Steam, Epic, GOG) and by `game_processes` in config.toml. Nothing here touches a game: it only reads the list of
running programs."""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

REFRESH_S = 600  # install folders are re-read this often
QUIET_S = 30  # no game for this long before going back
EVERY_S = 10
DEFAULT_STEAM = "C:\\Program Files (x86)\\Steam"
EPIC_MANIFESTS = "C:\\ProgramData\\Epic\\EpicGamesLauncher\\Data\\Manifests"

# Launchers, helpers, redistributables, anti-cheat, crash reporters: never a game, even inside a game folder.
IGNORED_NAMES = ("steam.exe", "steamwebhelper.exe", "steamservice.exe", "epicgameslauncher.exe",
                 "epicwebhelper.exe", "galaxyclient*.exe", "unitycrashhandler*.exe", "crashreport*.exe",
                 "vc_redist*", "dxsetup.exe", "*setup*.exe", "easyanticheat*", "beservice*",
                 "crashpad_handler*.exe", "cefprocess.exe", "bpreport.exe")
IGNORED_FOLDERS = ("steamworks shared", "_commonredist")
# Tools Steam installs beside games: not games unless the owner lists them in game_processes.
TOOL_NAMES = ("blender*.exe", "wallpaper32.exe", "wallpaper64.exe", "vrserver.exe", "vrmonitor.exe",
              "vrcompositor.exe", "vrstartup.exe")
_VDF_PATH = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"', re.IGNORECASE)


def _norm(path: str) -> str:
    return str(path).replace("/", "\\").lower().rstrip("\\")


def _exe(path: str) -> str:
    return str(path).replace("/", "\\").rsplit("\\", 1)[-1]


# --- where games are installed (best effort: never raises) ----------------------------------------
def steam_dir() -> str:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Valve\\Steam") as key:
            return str(winreg.QueryValueEx(key, "SteamPath")[0]).replace("/", "\\")
    except Exception:  # noqa: BLE001
        return DEFAULT_STEAM


def steam_folders(steam: str | Path | None = None) -> list[str]:
    steam = Path(steam if steam is not None else steam_dir())
    found = [str(steam / "steamapps" / "common")]
    try:
        text = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        for raw in _VDF_PATH.findall(text):
            found.append(raw.replace("\\\\", "\\").replace("/", "\\") + "\\steamapps\\common")
    except Exception:  # noqa: BLE001
        pass
    return found


def epic_folders(manifests: str | Path = EPIC_MANIFESTS) -> list[str]:
    found = []
    try:
        for item in Path(manifests).glob("*.item"):
            try:
                where = json.loads(item.read_text(encoding="utf-8", errors="replace")).get("InstallLocation")
            except Exception:  # noqa: BLE001
                continue
            if isinstance(where, str) and where.strip():
                found.append(where)
    except Exception:  # noqa: BLE001
        pass
    return found


def _gog_registry() -> list[str]:
    import winreg

    paths = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\GOG.com\\Games") as games:
        for i in range(winreg.QueryInfoKey(games)[0]):
            try:
                with winreg.OpenKey(games, winreg.EnumKey(games, i)) as game:
                    paths.append(str(winreg.QueryValueEx(game, "path")[0]))
            except OSError:
                continue
    return paths


def gog_folders(read: Callable[[], list[str]] = _gog_registry) -> list[str]:
    try:
        return [p for p in read() if isinstance(p, str) and p.strip()]
    except Exception:  # noqa: BLE001
        return []


def all_folders() -> list[str]:
    return steam_folders() + epic_folders() + gog_folders()


# --- what the install folders hold -------------------------------------------------------------------
def folder_programs(folders: list[str], depth: int = 4) -> dict[str, str]:
    """Lower-case name of every exe under the game folders -> the game's title. First game found wins."""

    def scan(folder: str, title: str) -> None:
        base = _norm(folder)
        for root, dirs, files in os.walk(folder, onerror=lambda *_: None):
            low = _norm(root)
            rel = low[len(base):].strip("\\") if low.startswith(base) else ""
            if (rel.count("\\") + 1 if rel else 0) >= depth:
                dirs[:] = []
            for name in files:
                if name.lower().endswith(".exe"):
                    programs.setdefault(name.lower(), title)

    programs: dict[str, str] = {}
    for folder in folders:
        base = _norm(folder)
        if not base:
            continue
        if base.endswith("\\steamapps\\common"):  # a Steam library: every child is a game
            try:
                children = sorted(Path(folder).iterdir(), key=lambda p: p.name.lower())
            except Exception:  # noqa: BLE001
                continue
            for child in children:
                if child.is_dir() and child.name.lower() not in IGNORED_FOLDERS:
                    scan(str(child), child.name)
        else:
            scan(folder, Path(folder).name)
    return programs


class GameFolders:
    """The install folders, read once and refreshed every ten minutes; a failed refresh keeps the old list."""

    def __init__(self, read: Callable[[], list[str]] = all_folders, clock=time.monotonic, refresh_s=REFRESH_S):
        self._read, self._clock, self._refresh_s = read, clock, refresh_s
        self._folders: list[str] = []
        self._programs: dict[str, str] = {}
        self._at: float | None = None

    def get(self) -> list[str]:
        now = self._clock()
        if self._at is None or now - self._at >= self._refresh_s:
            self._at = now
            try:
                self._folders = list(self._read())
            except Exception:  # noqa: BLE001
                log.exception("reading the game folders failed")
            else:
                try:
                    self._programs = folder_programs(self._folders)
                except Exception:  # noqa: BLE001
                    log.exception("scanning the game folders for programs failed")
        return self._folders

    def programs(self) -> dict[str, str]:
        """Exe name (lower case) -> game title, for the games hidden behind an anti-cheat."""
        self.get()
        return self._programs


# --- what counts as a game -------------------------------------------------------------------------
def game_name(path: str, folders: list[str], names: list[str],
              programs: dict[str, str] | None = None) -> str | None:
    """The program's file name when `path` is a game: inside an install folder, listed in `names`, or a bare
    name known from `programs` (an anti-cheat hides the full path of the game)."""
    exe = _exe(path)
    low = _norm(path)
    if any(fnmatch.fnmatch(exe.lower(), pattern) for pattern in IGNORED_NAMES):
        return None
    parts = low.split("\\")[:-1]
    if any(part in IGNORED_FOLDERS for part in parts):
        return None
    if exe.lower() in {n.lower() for n in names}:
        return exe
    if any(fnmatch.fnmatch(exe.lower(), pattern) for pattern in TOOL_NAMES):
        return None
    if "\\" not in path and "/" not in path:
        return exe if programs and exe.lower() in programs else None
    for folder in folders:
        base = _norm(folder)
        if base and low.startswith(base + "\\"):
            return exe
    return None


def game_title(path: str, folders: list[str], names: list[str],
               programs: dict[str, str] | None = None) -> str | None:
    """A human title for the game ("War Thunder"), or None when `path` is not a game."""
    exe = game_name(path, folders, names, programs)
    if exe is None:
        return None
    if "\\" not in path and "/" not in path:  # a bare name (anti-cheat): the scan's map is all there is
        return (programs or {}).get(exe.lower()) or (exe[:-4] if exe.lower().endswith(".exe") else exe)
    raw = str(path).replace("/", "\\")
    low = _norm(path)
    for folder in folders:
        base = _norm(folder)
        if not base or not low.startswith(base + "\\"):
            continue
        if base.endswith("\\steamapps\\common"):  # a library: the game is the first part below it
            head = str(folder).replace("/", "\\").rstrip("\\")
            game = raw[len(head) + 1:].split("\\", 1)[0]
            if game:
                return game
            continue
        return Path(folder).name
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def running_titles(paths: list[str], folders: list[str], names: list[str],
                   programs: dict[str, str] | None = None) -> list[str]:
    """The titles of the running games, in the order of `paths`, without duplicates."""
    found: list[str] = []
    for path in paths:
        title = game_title(path, folders, names, programs)
        if title and title not in found:
            found.append(title)
    return found


# --- the watcher -----------------------------------------------------------------------------------
class GameMode:
    """Poll for games. `running()` -> exe names of running games; `get_mode()` -> "api"/"local";
    `switch(mode)` changes the brain without saving it to config.toml."""

    def __init__(self, running: Callable[[], list[str]], get_mode: Callable[[], str],
                 switch: Callable[[str], object], enabled: Callable[[], bool] = lambda: True,
                 clock=time.monotonic, quiet_s: float = QUIET_S, hold: Callable[[], bool] = lambda: False):
        self.running, self.get_mode, self.switch, self.enabled = running, get_mode, switch, enabled
        self._clock, self._quiet_s = clock, quiet_s
        self.hold = hold  # True while a private chat is open: what was said on this PC is not sent to Claude
        self._lock = threading.Lock()
        self._ours = False  # we moved him to Claude and owe him a trip back
        self._ignore = False  # the owner chose during this game: hands off until it is over
        self._gone_since: float | None = None
        self._last = ""
        self._playing: str | None = None  # the first running game at the latest check
        self._stop = threading.Event()

    def playing(self) -> str | None:
        """The game running at the latest check (its title when `running()` gives titles), or None. Never waits:
        the brain asks it at the start of every turn, while a check may be scanning the game folders."""
        return self._playing

    def owner_switched(self) -> None:
        """The owner changed the brain (voice or drawer): forget what we remembered; leave this game alone."""
        with self._lock:
            if self._ours:
                log.info("game mode: owner switched the brain; not switching back")
            self._ours, self._ignore, self._gone_since = False, True, None

    def tick(self) -> None:
        try:
            # Looked up outside the lock: it may scan the game folders for seconds, and the owner's own switch
            # (owner_switched) must never wait for that.
            names = self.running() if self._ours or self.enabled() else None
            with self._lock:
                self._tick(names)
        except Exception:  # noqa: BLE001
            log.exception("game mode check failed")

    def _tick(self, names: list[str] | None) -> None:
        if names is None or (not self._ours and not self.enabled()):
            self._playing = None  # game mode is off: the brain shouldn't say a game is running
            return
        if self._playing not in names:  # keep the title while that game runs, even with two games open
            self._playing = names[0] if names else None
        if names:
            self._gone_since, self._last = None, names[0]
            if self._ours or self._ignore or not self.enabled() or self.get_mode() != "local":
                return
            if self.hold():
                return  # asked again at every check: the move comes once the private chat is over
            self.switch("api")
            self._ours = True
            log.info("game mode: %s started, switched to Claude", self._last)
            return
        self._ignore = False
        if not self._ours:
            return
        now = self._clock()
        if self._gone_since is None:
            self._gone_since = now
        if now - self._gone_since < self._quiet_s:
            return
        if self.get_mode() == "api":
            self.switch("local")
            log.info("game mode: %s closed, switched back to the local model", self._last)
        self._ours, self._gone_since = False, None

    def stop(self) -> None:
        """End the watcher thread started by start()."""
        self._stop.set()

    def start(self, every_s: float = EVERY_S) -> threading.Thread:
        def loop() -> None:
            while not self._stop.is_set():
                self.tick()
                self._stop.wait(every_s)

        thread = threading.Thread(target=loop, name="game-mode", daemon=True)
        thread.start()
        return thread
