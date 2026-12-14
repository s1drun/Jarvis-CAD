"""Windows' own functions, through ctypes (no extra packages): the Start menu list, open windows, the master
volume, media keys and the lock screen. Thin calls only; the rules are in jarvis.pc."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

from jarvis.pc import Window

log = logging.getLogger(__name__)

START_APPS_TIMEOUT_S = 20
WM_CLOSE = 0x0010
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2
MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
GW_OWNER, GWL_EXSTYLE, WS_EX_TOOLWINDOW = 4, -20, 0x80
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CLSCTX_ALL = 0x17
E_RENDER, E_MULTIMEDIA = 0, 1
_START_APPS = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
               "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")


def backend() -> WindowsBackend | None:
    """The real Windows, or None elsewhere (then every PC tool says it works on Windows only)."""
    return WindowsBackend() if sys.platform == "win32" else None


class WindowsBackend:
    def __init__(self, user32=None, run=subprocess.run, popen=subprocess.Popen, startfile=None):
        self.user32 = user32 if user32 is not None else _user32()
        self.run, self.popen = run, popen
        self.startfile = startfile or getattr(os, "startfile", None)

    # --- what Jarvis runs in -----------------------------------------------------------------------
    def processes(self) -> dict[int, int]:
        return _parent_pids()

    def ancestors(self, pid: int) -> set[int]:
        """The process that started `pid`, the one that started that, and so on: the shell, the terminal."""
        parents, found, current = self.processes(), set(), pid
        while current in parents:
            current = parents[current]
            if current in (0, pid) or current in found:  # pid 0 is the idle process; a loop is a reused pid
                break
            found.add(current)
        return found

    def console_windows(self) -> set[int]:
        """The console window Jarvis prints to, and the window that owns it (Windows Terminal's), if any."""
        k = ctypes.WinDLL("kernel32")
        k.GetConsoleWindow.restype = ctypes.c_void_p
        hwnd = k.GetConsoleWindow()
        if not hwnd:
            return set()
        u = ctypes.WinDLL("user32")
        u.GetAncestor.argtypes, u.GetAncestor.restype = [ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p
        owner = u.GetAncestor(hwnd, 3)  # GA_ROOTOWNER
        return {hwnd, owner} - {None, 0}

    # --- programs ---------------------------------------------------------------------------------
    def start_apps(self) -> list[tuple[str, str]]:
        """(name, AppID) for every program in the Start menu, from PowerShell's Get-StartApps (~1-2 s)."""
        try:
            done = self.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _START_APPS],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=START_APPS_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            raise OSError(f"the Start menu list didn't load: {e}") from e
        if done.returncode != 0:
            raise OSError("the Start menu list didn't load")
        out = (done.stdout or "").strip()
        if not out:
            return []
        try:
            items = json.loads(out)
        except ValueError as e:
            raise OSError("the Start menu list didn't load") from e
        if isinstance(items, dict):  # PowerShell writes a single item without a list
            items = [items]
        return [(str(i["Name"]), str(i["AppID"])) for i in items
                if isinstance(i, dict) and i.get("Name") and i.get("AppID")]

    def launch(self, app_id: str) -> None:
        """Start a program the way the Start menu does (works for Store apps and ordinary programs alike)."""
        self.popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])

    def windows(self) -> list[Window]:
        """The windows on the taskbar: visible, titled, not owned by another window, not hidden by Windows."""
        u = self.user32
        found: list[Window] = []
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def each(hwnd, _):
            try:
                window = self._window(hwnd)
                if window:
                    found.append(window)
            except Exception:  # noqa: BLE001 - one odd window must not hide the rest
                log.debug("skipped window %s", hwnd, exc_info=True)
            return True

        _check(u.EnumWindows(proc(each), None), "Listing the windows")
        return found

    def close_window(self, hwnd: int) -> None:
        """WM_CLOSE: the same as clicking the window's X; the program may still ask to save."""
        _check(self.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0), "Closing the window")

    # --- websites ---------------------------------------------------------------------------------
    def open_url(self, url: str) -> None:
        self.startfile(url)

    # --- sound, media keys, lock --------------------------------------------------------------------
    def get_volume(self) -> float:
        with _endpoint_volume() as ev:
            level = ctypes.c_float()
            _com(ev, 9, ctypes.POINTER(ctypes.c_float))(ctypes.byref(level))  # GetMasterVolumeLevelScalar
            return level.value

    def set_volume(self, level: float) -> None:
        with _endpoint_volume() as ev:
            _com(ev, 7, ctypes.c_float, ctypes.c_void_p)(max(0.0, min(1.0, level)), None)  # SetMasterVolumeLevelScalar

    def get_mute(self) -> bool:
        with _endpoint_volume() as ev:
            muted = ctypes.c_int()
            _com(ev, 15, ctypes.POINTER(ctypes.c_int))(ctypes.byref(muted))  # GetMute
            return bool(muted.value)

    def set_mute(self, mute: bool) -> None:
        with _endpoint_volume() as ev:
            _com(ev, 14, ctypes.c_int, ctypes.c_void_p)(1 if mute else 0, None)  # SetMute

    def media_key(self, action: str) -> None:
        vk = MEDIA_KEYS[action]
        self.user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY, 0)
        self.user32.keybd_event(vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)

    def lock(self) -> None:
        _check(self.user32.LockWorkStation(), "Locking the PC")

    # --- inside -----------------------------------------------------------------------------------
    def _window(self, hwnd) -> Window | None:
        u = self.user32
        if not u.IsWindowVisible(hwnd) or u.GetWindow(hwnd, GW_OWNER):
            return None
        if u.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return None
        cloaked = ctypes.c_int()  # Store apps keep hidden ("cloaked") windows around
        if _dwmapi().DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
            return None
        length = u.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return None
        title = ctypes.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, title, length + 1)
        pid = ctypes.c_ulong()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return Window(hwnd=hwnd, pid=pid.value, title=title.value, exe=_exe_name(pid.value))


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


def active_monitor() -> tuple[str, tuple[int, int, int, int]]:
    """The active window's title, and the rectangle of the monitor it is on in real pixels (not scaled by the
    Windows display scale), for a screenshot of that monitor."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = ctypes.c_void_p
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_void_p
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
    u.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    u.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    dpi = getattr(u, "SetThreadDpiAwarenessContext", None)  # Windows 10 1607 and later
    if dpi is not None:
        dpi.argtypes, dpi.restype = [ctypes.c_void_p], ctypes.c_void_p
    before = dpi(ctypes.c_void_p(-4)) if dpi is not None else None  # per-monitor aware: real pixels
    try:
        hwnd = u.GetForegroundWindow()
        monitor = u.MonitorFromWindow(hwnd, 2 if hwnd else 1)  # nearest monitor; the main one if no window
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        _check(u.GetMonitorInfoW(monitor, ctypes.byref(info)), "Finding the screen")
        title = ""
        length = u.GetWindowTextLengthW(hwnd) if hwnd else 0
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            u.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
    finally:
        if dpi is not None and before:
            dpi(before)
    r = info.rcMonitor
    return title, (r.left, r.top, r.right, r.bottom)


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]


def idle_seconds(last_input=None, ticks=None) -> float | None:
    """Seconds since the last key press or mouse move anywhere on this PC, or None off Windows."""
    if sys.platform != "win32":
        return None
    last = (last_input or _last_input_tick)()
    now = (ticks or _tick_count)()
    return ((now - last) & 0xFFFF_FFFF) / 1000  # the millisecond tick count wraps after 49.7 days


def _last_input_tick() -> int:
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    _check(u.GetLastInputInfo(ctypes.byref(info)), "Reading the last input time")
    return info.dwTime


def _tick_count() -> int:
    k = ctypes.WinDLL("kernel32")
    k.GetTickCount.restype = ctypes.c_ulong
    return k.GetTickCount()


def _check(ok, what: str) -> None:
    if not ok:
        code = ctypes.get_last_error() if sys.platform == "win32" else 0
        raise OSError(code, ctypes.FormatError(code).strip() if code else f"{what} was refused")


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong), ("th32ProcessID", ctypes.c_ulong),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", ctypes.c_ulong),
                ("cntThreads", ctypes.c_ulong), ("th32ParentProcessID", ctypes.c_ulong),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", ctypes.c_ulong), ("szExeFile", ctypes.c_wchar * 260)]


def _process_entries() -> list[tuple[int, int, str]]:
    """Every running process, without opening any of them: (pid, parent pid, exe file name)."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes, k.CreateToolhelp32Snapshot.restype = [ctypes.c_ulong, ctypes.c_ulong], \
        ctypes.c_void_p
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    _check(snap and snap != ctypes.c_void_p(-1).value, "Listing the processes")
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        found = []
        more = k.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            found.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile))
            more = k.Process32NextW(snap, ctypes.byref(entry))
        return found
    finally:
        k.CloseHandle(snap)


def _parent_pids() -> dict[int, int]:
    """Every running process's parent: {pid: parent pid}."""
    return {pid: parent for pid, parent, _ in _process_entries()}


def _user32():
    u = ctypes.WinDLL("user32", use_last_error=True)
    hwnd = ctypes.c_void_p
    u.EnumWindows.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.IsWindowVisible.argtypes = [hwnd]
    u.GetWindow.argtypes, u.GetWindow.restype = [hwnd, ctypes.c_uint], hwnd
    u.GetWindowLongW.argtypes = [hwnd, ctypes.c_int]
    u.GetWindowTextLengthW.argtypes = [hwnd]
    u.GetWindowTextW.argtypes = [hwnd, ctypes.c_wchar_p, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [hwnd, ctypes.POINTER(ctypes.c_ulong)]
    u.PostMessageW.argtypes = [hwnd, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    u.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ulong, ctypes.c_size_t]
    return u


def _dwmapi():
    d = ctypes.WinDLL("dwmapi")
    d.DwmGetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong]
    return d


def _exe_name(pid: int) -> str:
    """'chrome.exe' for a process id, or '' when Windows won't say (a process running as admin, say)."""
    path = _exe_path(pid)
    return PureWindowsPath(path).name if path else ""


def _exe_path(pid: int) -> str:
    """The full path of a process's program, or '' when Windows won't say."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [ctypes.c_ulong, ctypes.c_bool, ctypes.c_ulong], ctypes.c_void_p
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p,
                                             ctypes.POINTER(ctypes.c_ulong)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        if not k.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value
    finally:
        k.CloseHandle(handle)


_FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"


def _known_desktop() -> str:
    """The Desktop folder Windows uses for this user (OneDrive may have moved it)."""
    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]
    u = uuid.UUID(_FOLDERID_DESKTOP)
    guid = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
    try:
        if hr != 0:
            raise OSError(f"SHGetKnownFolderPath failed: {hr:#x}")
        return out.value or ""
    finally:
        ole32.CoTaskMemFree(out)


def desktop_folder(known=_known_desktop) -> Path:
    """Where notes go: the user's real Desktop; the home folder's Desktop if Windows won't say."""
    try:
        path = known()
    except Exception:  # noqa: BLE001
        log.warning("couldn't ask Windows for the Desktop folder", exc_info=True)
        path = ""
    return Path(path) if path else Path.home() / "Desktop"


def running_programs(exe_path=_exe_path, snapshot=_process_entries) -> list[str]:
    """Every running program: its full path when Windows tells us, else (an elevated or anti-cheat protected
    process) just its exe name from the process list. Best effort, never raises, may be empty."""
    try:
        entries = snapshot()
    except Exception:  # noqa: BLE001
        log.exception("listing the running programs failed")
        return []
    found = []
    for pid, _parent, name in entries:
        try:
            path = exe_path(pid)
        except Exception:  # noqa: BLE001
            path = ""
        if path or name:
            found.append(path or name)
    return found


# --- Core Audio: the default speakers' master volume, by plain COM calls ---------------------------
class _GUID(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_ulong), ("data2", ctypes.c_ushort), ("data3", ctypes.c_ushort),
                ("data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


CLSID_MMDEVICE_ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDEVICE_ENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
IID_IAUDIO_ENDPOINT_VOLUME = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")


def _com(obj: ctypes.c_void_p, index: int, *argtypes):
    """Method `index` of a COM object's table, bound to it; a failing HRESULT raises OSError."""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])
    return lambda *args: method(obj, *args)


def _release(obj: ctypes.c_void_p) -> None:
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(obj)  # IUnknown::Release


@contextmanager
def _endpoint_volume():
    """IAudioEndpointVolume of the default speakers, released afterwards."""
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes, ole32.CoInitializeEx.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
                                       ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.HRESULT
    started = ole32.CoInitializeEx(None, 0x2) in (0, 1)  # S_OK / S_FALSE; else COM is already set up otherwise
    enumerator, device, volume = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(CLSID_MMDEVICE_ENUMERATOR), None, CLSCTX_ALL,
                               ctypes.byref(IID_IMMDEVICE_ENUMERATOR), ctypes.byref(enumerator))
        _com(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(  # GetDefaultAudioEndpoint
            E_RENDER, E_MULTIMEDIA, ctypes.byref(device))
        _com(device, 3, ctypes.POINTER(_GUID), ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            ctypes.byref(IID_IAUDIO_ENDPOINT_VOLUME), CLSCTX_ALL, None, ctypes.byref(volume))  # IMMDevice::Activate
        yield volume
    finally:
        for obj in (volume, device, enumerator):
            if obj.value:
                _release(obj)
        if started:
            ole32.CoUninitialize()
