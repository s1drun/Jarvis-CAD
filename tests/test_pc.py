import pytest

from jarvis.pc import PC, Window

OWN_PID = 4242


class FakeWindows:
    """Stands in for Windows: records what Jarvis asked it to do."""

    def __init__(self, apps=(), windows=(), parents=(), console=()):
        self.apps = list(apps)
        self.open_windows = list(windows)
        self.parents, self.console = set(parents), set(console)  # Jarvis's parent processes, its console window
        self.done = []
        self.volume, self.muted = 0.5, False
        self.app_lists = 0

    def start_apps(self):
        self.app_lists += 1
        return list(self.apps)

    def launch(self, app_id):
        self.done.append(("launch", app_id))

    def windows(self):
        return list(self.open_windows)

    def ancestors(self, pid):
        return set(self.parents) if pid == OWN_PID else set()

    def console_windows(self):
        return set(self.console)

    def close_window(self, hwnd):
        self.done.append(("close", hwnd))

    def open_url(self, url):
        self.done.append(("url", url))

    def get_volume(self):
        return self.volume

    def set_volume(self, v):
        self.volume = v
        self.done.append(("volume", round(v, 2)))

    def get_mute(self):
        return self.muted

    def set_mute(self, m):
        self.muted = m
        self.done.append(("mute", m))

    def media_key(self, action):
        self.done.append(("media", action))

    def lock(self):
        self.done.append(("lock",))


APPS = [("Steam", "C:\\Program Files (x86)\\Steam\\steam.exe"), ("Google Chrome", "Chrome"),
        ("Chrome Remote Desktop", "CRD"), ("Spotify", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
        ("Uninstall Steam", "uninstall"), ("Notepad", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"),
        ("Microsoft Word", "Word"), ("Microsoft Excel", "Excel"), ("Word Pad Classic", "WordPad"),
        ("Cyberpunk 2077", "CP"), ("Steam", "duplicate entry")]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make(apps=APPS, windows=(), parents=(), console=()):
    win, clock = FakeWindows(apps, windows, parents, console), Clock()
    return PC(win, clock=clock, own_pid=OWN_PID), win, clock


# --- opening programs -------------------------------------------------------------------------
@pytest.mark.parametrize("name, app_id, said", [
    ("Steam", "C:\\Program Files (x86)\\Steam\\steam.exe", "Opening Steam"),
    ("steam", "C:\\Program Files (x86)\\Steam\\steam.exe", "Opening Steam"),
    ("chrome", "Chrome", "Opening Google Chrome"),  # covers more of "Google Chrome" than of "Chrome Remote Desktop"
    ("the spotify app", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Opening Spotify"),
    ("spotfy", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Opening Spotify"),  # misheard
    ("cyberpunk", "CP", "Opening Cyberpunk 2077"),
    ("word", "Word", "Opening Microsoft Word"),
])
def test_open_app(name, app_id, said):
    pc, win, _ = make()
    assert pc.open_app(name) == said
    assert win.done == [("launch", app_id)]


def test_open_app_asks_when_it_cant_tell():
    pc, win, _ = make()
    assert pc.open_app("microsoft") == "Which one: Microsoft Excel, or Microsoft Word?"
    assert win.done == []


@pytest.mark.parametrize("name, app_id, said", [
    ("notepad", "np", "Opening Notepad"),  # the name as asked wins over a longer one that contains it
    ("the notepad app", "np", "Opening Notepad"),
    ("Notepad++", "npp", "Opening Notepad++"),
    ("notepad plus plus", "npp", "Opening Notepad++"),
    ("paint", "p", "Opening Paint"),
    ("paint app", "pa", "Opening Paint App"),
])
def test_open_app_tells_a_name_from_a_longer_one_that_contains_it(name, app_id, said):
    pc, win, _ = make(apps=[("Notepad", "np"), ("Notepad++", "npp"), ("Paint", "p"), ("Paint App", "pa")])
    assert pc.open_app(name) == said
    assert win.done == [("launch", app_id)]


def test_open_app_not_found_and_empty():
    pc, win, _ = make()
    assert pc.open_app("photoshop") == "I can't find a program called photoshop on this PC"
    with pytest.raises(ValueError, match="Which program"):
        pc.open_app("  ")
    assert win.done == []


def test_app_list_is_cached_and_looked_up_again_on_a_miss():
    pc, win, clock = make()
    pc.open_app("steam")
    pc.open_app("notepad")
    assert win.app_lists == 1
    win.apps.append(("Blender", "Blender"))  # installed since
    assert pc.open_app("blender") == "Opening Blender" and win.app_lists == 2
    clock.t += 601
    pc.open_app("steam")
    assert win.app_lists == 3


# --- closing programs -------------------------------------------------------------------------
WINDOWS = [Window(1, 10, "New Tab - Google Chrome", "chrome.exe"), Window(2, 10, "YouTube - Google Chrome", "chrome.exe"),
           Window(3, 20, "Steam", "steamwebhelper.exe"), Window(4, 30, "Untitled - Notepad", "Notepad.exe"),
           Window(5, 40, "Program Manager", "explorer.exe"), Window(6, OWN_PID, "Jarvis", "python.exe"),
           Window(7, 50, "Cyberpunk 2077 (C) 2020 by CD Projekt RED", "Cyberpunk2077.exe"),
           Window(8, 60, "My youtube video - VLC media player", "vlc.exe")]


@pytest.mark.parametrize("name, closed, said", [
    ("chrome", [1, 2], "Closing Chrome"),  # the program: all its windows
    ("google chrome", [1, 2], "Closing Google Chrome"),
    ("youtube video", [8], "Closing My youtube video"),  # a window's title: just that window
    ("steam", [3], "Closing Steam"),
    ("notepad", [4], "Closing Notepad"),
    ("cyberpunk", [7], "Closing Cyberpunk"),
])
def test_close_app(name, closed, said):
    pc, win, _ = make(windows=WINDOWS)
    assert pc.close_app(name) == said
    assert win.done == [("close", h) for h in closed]


@pytest.mark.parametrize("name", ["explorer", "jarvis", "program manager", "python"])
def test_never_closes_itself_or_explorer(name):
    pc, win, _ = make(windows=WINDOWS)
    assert pc.close_app(name) == "I'd rather not close that, sir"
    assert win.done == []


def test_close_app_not_open():
    pc, win, _ = make(windows=WINDOWS)
    assert pc.close_app("photoshop") == "Nothing called photoshop is open"
    assert win.done == []


def test_close_app_asks_when_two_programs_match():
    windows = [Window(1, 10, "Notes - Obsidian", "Obsidian.exe"), Window(2, 20, "Notes", "Notepad.exe")]
    pc, win, _ = make(windows=windows)
    assert pc.close_app("notes") == "Which one: Notes - Obsidian, or Notes?"
    assert win.done == []


# --- websites ---------------------------------------------------------------------------------
@pytest.mark.parametrize("given, opened, said", [
    ("youtube.com", "https://youtube.com", "Opening youtube.com"),
    ("https://www.bbc.co.uk/news", "https://www.bbc.co.uk/news", "Opening bbc.co.uk"),
    ("youtube", "https://www.youtube.com", "Opening youtube.com"),
    ("http://192.168.1.1", "http://192.168.1.1", "Opening 192.168.1.1"),
    (" Reddit.com/r/cyberpunkgame ", "https://Reddit.com/r/cyberpunkgame", "Opening reddit.com"),
])
def test_open_website(given, opened, said):
    pc, win, _ = make()
    assert pc.open_website(given) == said
    assert win.done == [("url", opened)]


@pytest.mark.parametrize("given, opened, said", [
    ("localhost", "http://localhost", "Opening localhost"),  # not www.localhost.com
    ("localhost:8765", "http://localhost:8765", "Opening localhost"),  # a local server: no https to answer
    ("LocalHost:8765/settings", "http://LocalHost:8765/settings", "Opening localhost"),
    ("192.168.1.1", "http://192.168.1.1", "Opening 192.168.1.1"),
    ("192.168.1.1:8080/admin", "http://192.168.1.1:8080/admin", "Opening 192.168.1.1"),
    ("nas.local:5000", "http://nas.local:5000", "Opening nas.local"),
    ("https://localhost:8765", "https://localhost:8765", "Opening localhost"),  # said with https: as given
])
def test_open_website_keeps_local_addresses_on_plain_http(given, opened, said):
    pc, win, _ = make()
    assert pc.open_website(given) == said
    assert win.done == [("url", opened)]


@pytest.mark.parametrize("given", ["file:///C:/Windows/System32", "javascript:alert(1)", "ms-settings:privacy",
                                   "the bbc news site", "", "https://"])
def test_open_website_refuses_anything_but_a_web_address(given):
    pc, win, _ = make()
    with pytest.raises(ValueError, match="web address"):
        pc.open_website(given)
    assert win.done == []


# --- volume, media keys, lock -----------------------------------------------------------------
def test_volume():
    pc, win, _ = make()
    assert pc.volume() == "PC volume is at 50 percent"
    assert pc.volume(level=30) == "PC volume at 30 percent"
    assert pc.volume(step="up") == "PC volume at 40 percent"
    assert pc.volume(step="down") == "PC volume at 30 percent"
    assert pc.volume(level=150) == "PC volume at 100 percent"
    win.volume = 0.04
    assert pc.volume(step="down") == "PC volume at 0 percent"
    assert pc.volume(mute=True) == "PC sound muted"
    assert pc.volume() == "PC volume is at 0 percent, muted"
    assert pc.volume(level=20) == "PC volume at 20 percent" and win.muted is False  # setting a level unmutes
    pc.volume(mute=True)
    assert pc.volume(mute=False) == "PC sound on, at 20 percent"


@pytest.mark.parametrize("action, said", [("play_pause", "Pressed play/pause"), ("next", "Skipped ahead"),
                                          ("previous", "Went back"), ("stop", "Pressed stop")])
def test_media_keys(action, said):
    pc, win, _ = make()
    assert pc.media(action) == said and win.done == [("media", action)]


def test_unknown_media_key():
    pc, win, _ = make()
    with pytest.raises(ValueError, match="play_pause, next, previous or stop"):
        pc.media("eject")


def test_lock():
    pc, win, _ = make()
    assert pc.lock() == "Locking the PC" and win.done == [("lock",)]


def test_not_on_windows():
    pc = PC(None)
    for said in (pc.open_app("steam"), pc.close_app("chrome"), pc.open_website("youtube.com"), pc.volume(),
                 pc.media("next"), pc.lock()):
        assert said == "PC control works on Windows only"


def test_a_failing_windows_call_becomes_a_sentence():
    pc, win, _ = make()
    win.lock = lambda: (_ for _ in ()).throw(OSError("access denied"))
    assert pc.lock() == "Windows didn't let me do that (access denied)"


# --- review fixes: what a name means, and what is never closed ----------------------------------
TERMINALS = [Window(20, 100, "Windows PowerShell", "powershell.exe"),  # Jarvis was started from it
             Window(21, 300, "Windows PowerShell", "WindowsTerminal.exe"),
             Window(22, 400, "Notes - Notepad", "Notepad.exe")]


@pytest.mark.parametrize("name", ["powershell", "windows powershell", "windows terminal", "windows"])
def test_never_closes_the_terminal_jarvis_runs_in(name):
    pc, win, _ = make(windows=TERMINALS, parents={100, 4}, console={777})
    assert pc.close_app(name) == "I'd rather not close that, sir"
    assert win.done == []


def test_closes_a_terminal_when_jarvis_has_none():
    pc, win, _ = make(windows=TERMINALS[1:])  # started by itself (no console), not from that terminal
    assert pc.close_app("windows terminal") == "Closing Windows Terminal"
    assert win.done == [("close", 21)]


def test_a_protected_match_stops_the_whole_close():
    windows = [Window(6, OWN_PID, "Jarvis", "python.exe"), Window(9, 10, "Jarvis - Google Chrome", "chrome.exe")]
    pc, win, _ = make(windows=windows)
    assert pc.close_app("jarvis") == "I'd rather not close that, sir"
    assert win.done == []


@pytest.mark.parametrize("windows, name, closed, said", [
    ([Window(1, 10, "Photos", "Photos.exe"), Window(2, 20, "Untitled-1 @ 100% - Adobe Photoshop", "Photoshop.exe")],
     "photos", [1], "Closing Photos"),  # not every Photoshop window too
    ([Window(1, 10, "Document1 - Word", "WINWORD.EXE"), Window(2, 20, "Document - WordPad", "wordpad.exe")],
     "word", [1], "Closing Word"),  # Word, not WordPad
    ([Window(1, 10, "Notes - Notepad", "Notepad.exe"), Window(2, 20, "Notepad++", "notepad++.exe")],
     "notepad", [1], "Closing Notepad"),
])
def test_the_best_match_wins(windows, name, closed, said):
    pc, win, _ = make(windows=windows)
    assert pc.close_app(name) == said
    assert win.done == [("close", h) for h in closed]


def test_two_programs_equally_close_get_a_question():
    windows = [Window(1, 10, "A", "photoshop.exe"), Window(2, 20, "B", "photoscape.exe")]
    pc, win, _ = make(windows=windows)
    assert pc.close_app("photo") == "Which one: Photoscape, or Photoshop?"
    assert win.done == []


def test_a_browser_tab_is_not_closed_with_the_whole_window():
    pc, win, _ = make(windows=WINDOWS)
    said = pc.close_app("youtube")
    assert said.startswith("YouTube is a tab in Google Chrome") and '"close Chrome"' in said
    assert win.done == []


def test_reset_and_uninstall_entries_never_open():
    apps = [("Reset Settings to Default", "reset"), ("VLC media player - reset preferences and cache files", "vlcr"),
            ("VLC media player", "VLC"), ("Foo Cleaner", "C:\\Foo\\unins000.exe")]
    pc, win, _ = make(apps=apps)
    assert pc.open_app("reset").startswith("I can't find")
    assert pc.open_app("vlc preferences").startswith("I can't find")
    assert pc.open_app("foo cleaner").startswith("I can't find")
    assert pc.open_app("vlc") == "Opening VLC media player"
    assert win.done == [("launch", "VLC")]
