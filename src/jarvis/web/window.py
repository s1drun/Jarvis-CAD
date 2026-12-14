"""The Jarvis window on the PC: the interface page in Edge WebView2 (pywebview).

Closing it only hides it (Jarvis keeps running in the tray). At start it opens minimized on the taskbar, so it
can't pop up over a game. (Not focus=False: on Windows that makes the window unable to take keyboard input.)"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

ICON_PATH = Path(__file__).parent / "static" / "jarvis.ico"  # made from tray.make_icon_image
APP_ID = "Jarvis.Assistant"  # its own taskbar button, not grouped under Python's


class WindowHandle:
    """What the tray needs: show the window, and close it for good on Quit."""

    def __init__(self, window):
        self.window = window
        self.quitting = False

    def show(self) -> None:
        try:
            self.window.show()
            self.window.restore()
        except Exception:  # noqa: BLE001
            log.exception("could not show the window")

    def session_ending(self, *args) -> None:
        """Windows is signing out or shutting down: let the window close."""
        self.quitting = True

    def quit(self) -> None:
        self.quitting = True
        try:
            self.window.destroy()
        except Exception:  # noqa: BLE001
            log.exception("could not close the window")


def open_window_loop(url: str, start_visible: bool, on_ready: Callable[[WindowHandle], None],
                     minimized: bool = True) -> bool:
    """Run the window on this (main) thread until Quit. `on_ready` gets the handle (start the tray there).

    False if there is no window toolkit; the caller then runs the tray alone."""
    try:
        import webview
    except ImportError:
        log.warning("pywebview not installed: no Jarvis window (the tray opens the browser instead)")
        return False
    try:
        _set_app_id()
    except Exception:  # noqa: BLE001 - only the taskbar icon is lost
        log.debug("could not set the taskbar identity", exc_info=True)
    try:
        window = webview.create_window("Jarvis", url, width=1100, height=760, min_size=(380, 520),
                                       background_color="#05080d", hidden=not start_visible,
                                       minimized=start_visible and minimized, focus=True,
                                       text_select=True)
    except Exception:  # noqa: BLE001
        log.exception("could not create the Jarvis window")
        return False
    handle = WindowHandle(window)

    def closing():
        if handle.quitting:
            return True
        window.hide()  # closing the window just hides it; Quit is in the tray
        return False

    window.events.closing += closing

    def shown():
        try:
            _set_window_identity(window.native.Handle.ToInt64())
        except Exception:  # noqa: BLE001 - only the taskbar icon is lost
            log.debug("could not set the window's taskbar identity", exc_info=True)

    window.events.shown += shown
    _on_windows_session_end(handle.session_ending)
    started = []

    def ready():
        started.append(True)
        on_ready(handle)

    try:
        webview.start(ready, icon=str(ICON_PATH) if ICON_PATH.exists() else None)
    except Exception:  # noqa: BLE001
        log.exception("Jarvis window failed")
        return bool(started)  # if it never started, let the caller fall back to the tray
    return True


def _set_app_id() -> None:
    """Without this Windows shows the window under python.exe, with Python's logo."""
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def _set_window_identity(hwnd: int) -> None:
    """Jarvis's app id and icon on the window itself. The Microsoft Store Python gives the process a package
    identity that overrides _set_app_id, so without this the taskbar still shows Python's logo."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                    ("value", ctypes.c_void_p), ("extra", ctypes.c_void_p)]

    def guid(a, b, c, d):
        return GUID(a, b, c, (ctypes.c_ubyte * 8)(*d))

    iid_store = guid(0x886D8EEB, 0x8CF2, 0x4446, [0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99])
    app_model = guid(0x9F4C2855, 0x9F79, 0x4B39, [0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3])  # PKEY_AppUserModel_*
    get_store = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    get_store.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    store = ctypes.c_void_p()
    if get_store(hwnd, ctypes.byref(iid_store), ctypes.byref(store)) != 0 or not store:
        raise OSError("no property store for the window")
    table = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
                                   ctypes.POINTER(PROPVARIANT))(table[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(table[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    try:
        for pid, text in ((5, APP_ID), (3, f"{ICON_PATH},0")):  # 5 = ID, 3 = RelaunchIconResource
            buf = ctypes.create_unicode_buffer(text)
            value = PROPVARIANT(31, 0, 0, 0, ctypes.cast(buf, ctypes.c_void_p), None)  # VT_LPWSTR
            set_value(store, ctypes.byref(PROPERTYKEY(app_model, pid)), ctypes.byref(value))
        commit(store)
    finally:
        release(store)


def _on_windows_session_end(callback: Callable) -> None:
    """Closing is cancelled to hide the window, which would also block sign-out/shutdown; let those through."""
    try:
        import clr  # noqa: F401 - pythonnet, which pywebview uses on Windows
        from Microsoft.Win32 import SystemEvents

        SystemEvents.SessionEnding += lambda sender, e: callback()
    except Exception:  # noqa: BLE001 - not Windows / no pythonnet: nothing to hook
        log.debug("no session-end hook", exc_info=True)
