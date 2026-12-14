"""The Windows layer, with Windows itself swapped out: these tests never press keys, lock or launch anything."""

import json
import subprocess

import pytest

from jarvis import winapi
from jarvis.winapi import WindowsBackend


class Ran:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.returncode = stdout, returncode


class FakeUser32:
    def __init__(self, ok=1):
        self.calls, self.ok = [], ok

    def keybd_event(self, vk, scan, flags, extra):
        self.calls.append(("key", vk, flags))

    def LockWorkStation(self):
        self.calls.append(("lock",))
        return self.ok

    def PostMessageW(self, hwnd, msg, wparam, lparam):
        self.calls.append(("post", hwnd, msg))
        return self.ok


def make(stdout="", returncode=0, user32=None):
    runs, opened, started = [], [], []

    def run(cmd, **kw):
        runs.append((cmd, kw))
        return Ran(stdout, returncode)

    b = WindowsBackend(user32=user32 or FakeUser32(), run=run, popen=lambda cmd, **kw: opened.append(cmd),
                       startfile=started.append)
    return b, runs, opened, started


def test_start_apps_reads_the_start_menu_list():
    apps = [{"Name": "Steam", "AppID": "C:\\Program Files (x86)\\Steam\\steam.exe"},
            {"Name": "Notepad", "AppID": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}]
    b, runs, _, _ = make(json.dumps(apps))
    assert b.start_apps() == [("Steam", "C:\\Program Files (x86)\\Steam\\steam.exe"),
                              ("Notepad", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App")]
    cmd, kw = runs[0]
    assert cmd[0] == "powershell.exe" and "Get-StartApps" in cmd[-1]
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW and kw["timeout"] > 0  # no window over a game


def test_start_apps_with_one_program_or_none():
    b, *_ = make(json.dumps({"Name": "Steam", "AppID": "Steam"}))  # PowerShell writes one item without a list
    assert b.start_apps() == [("Steam", "Steam")]
    b, *_ = make("")
    assert b.start_apps() == []


@pytest.mark.parametrize("stdout, returncode", [("not json", 0), ("", 1)])
def test_start_apps_failing_is_an_os_error(stdout, returncode):
    b, *_ = make(stdout, returncode)
    with pytest.raises(OSError, match="Start menu"):
        b.start_apps()


def test_launch_goes_through_the_apps_folder():
    b, _, opened, _ = make()
    b.launch("Microsoft.WindowsNotepad_8wekyb3d8bbwe!App")
    assert opened == [["explorer.exe", "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"]]


def test_open_url_uses_the_default_browser():
    b, _, _, started = make()
    b.open_url("https://youtube.com")
    assert started == ["https://youtube.com"]


@pytest.mark.parametrize("action, vk", [("play_pause", 0xB3), ("next", 0xB0), ("previous", 0xB1), ("stop", 0xB2)])
def test_media_key_is_pressed_and_released(action, vk):
    user32 = FakeUser32()
    b, *_ = make(user32=user32)
    b.media_key(action)
    assert user32.calls == [("key", vk, 1), ("key", vk, 3)]


def test_lock_and_close():
    user32 = FakeUser32()
    b, *_ = make(user32=user32)
    b.lock()
    b.close_window(42)
    assert user32.calls == [("lock",), ("post", 42, 0x0010)]  # WM_CLOSE: like clicking X, never a forced kill


def test_windows_refusing_is_an_os_error():
    b, *_ = make(user32=FakeUser32(ok=0))
    with pytest.raises(OSError):
        b.lock()
    with pytest.raises(OSError):
        b.close_window(42)


def test_no_backend_off_windows(monkeypatch):
    monkeypatch.setattr(winapi.sys, "platform", "linux")
    assert winapi.backend() is None


def test_ancestors_walk_up_the_parent_processes():
    b, *_ = make()
    b.processes = lambda: {5: 4, 4: 1, 1: 0, 9: 5}  # pid -> parent pid
    assert b.ancestors(5) == {4, 1}
    assert b.ancestors(77) == set()


def test_ancestors_stop_at_a_loop():
    b, *_ = make()
    b.processes = lambda: {5: 4, 4: 3, 3: 4}  # a parent's pid reused by a later process
    assert b.ancestors(5) == {4, 3}


def test_idle_time_counts_from_the_last_key_or_mouse_touch(monkeypatch):
    monkeypatch.setattr(winapi.sys, "platform", "win32")
    assert winapi.idle_seconds(last_input=lambda: 1_000, ticks=lambda: 6_500) == 5.5
    # Windows' millisecond tick count wraps around after 49.7 days
    assert winapi.idle_seconds(last_input=lambda: 0xFFFF_FF00, ticks=lambda: 0x100) == 0.512


def test_no_idle_time_off_windows(monkeypatch):
    monkeypatch.setattr(winapi.sys, "platform", "linux")
    assert winapi.idle_seconds() is None


# --- running_programs: a path when Windows tells it, else the bare program name -------------------
def test_running_programs_falls_back_to_the_name_when_the_path_is_unreadable():
    table = [(1, 0, "System"), (10, 1, "chrome.exe"), (20, 1, "ProtectedGame.exe")]
    paths = {10: r"C:\Program Files\Google\Chrome\chrome.exe"}  # the protected one cannot be opened
    found = winapi.running_programs(exe_path=lambda pid: paths.get(pid, ""), snapshot=lambda: table)
    assert r"C:\Program Files\Google\Chrome\chrome.exe" in found
    assert "ProtectedGame.exe" in found and "chrome.exe" not in found


def test_a_protected_game_is_found_by_name_through_game_processes():
    from jarvis import games

    table = [(20, 1, "ProtectedGame.exe"), (21, 1, "notepad.exe")]
    programs = winapi.running_programs(exe_path=lambda pid: "", snapshot=lambda: table)
    assert games.running_titles(programs, [r"C:\Games"], ["protectedgame.exe"]) == ["ProtectedGame"]
    assert games.running_titles(programs, [r"C:\Games"], []) == []  # a bare name is never a folder match


def test_running_programs_never_raises():
    def boom():
        raise OSError("no snapshot")

    assert winapi.running_programs(exe_path=lambda pid: "", snapshot=boom) == []

    def bad_path(pid):
        raise OSError("nope")

    assert winapi.running_programs(exe_path=bad_path, snapshot=lambda: [(5, 0, "a.exe")]) == ["a.exe"]


def test_desktop_folder_asks_windows_and_falls_back_to_home(monkeypatch, tmp_path):
    from pathlib import Path
    from jarvis import winapi
    assert winapi.desktop_folder(lambda: str(tmp_path / "OneDrive" / "Desktop")) == tmp_path / "OneDrive" / "Desktop"

    def refused():
        raise OSError("no known folder")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert winapi.desktop_folder(refused) == tmp_path / "Desktop"
    assert winapi.desktop_folder(lambda: "") == tmp_path / "Desktop"

