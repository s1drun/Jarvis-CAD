"""A Windows message box, for the moments Jarvis has no console to say what went wrong."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

MB_ICONERROR = 0x10
MB_SETFOREGROUND = 0x10000


def _user32():
    import ctypes

    return ctypes.windll.user32


def show(text: str, title: str = "Jarvis", user32=None) -> None:
    """Show `text` in an error box. Never raises: the log has the details anyway."""
    try:
        (user32 or _user32()).MessageBoxW(None, text, title, MB_ICONERROR | MB_SETFOREGROUND)
    except Exception:  # noqa: BLE001
        log.debug("could not show a message box", exc_info=True)
