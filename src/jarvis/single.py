"""Only one Jarvis at a time. A second start (another double-click on the shortcut) asks the running Jarvis to
show its window and quits, instead of starting a second, invisible Jarvis that also listens to the mic."""

from __future__ import annotations

import logging
import time

log = logging.getLogger(__name__)

MUTEX_NAME = r"Local\Jarvis.Assistant"
ERROR_ALREADY_EXISTS = 183
_held = []  # (kernel, handle): the marker lives as long as this process, or until release()


def claim(kernel=None) -> bool:
    """True if this is the only Jarvis. Without the Windows API there is no guard (True)."""
    try:
        if kernel is None:
            import ctypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=False)
        handle = kernel.CreateMutexW(None, False, MUTEX_NAME)
        _held.append((kernel, handle))
        return kernel.GetLastError() != ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001 - never stop Jarvis starting over this
        log.debug("no single-Jarvis guard", exc_info=True)
        return True


def release() -> None:
    """Quit: give up the marker, so that a Jarvis started right now is the one that runs (this one is only
    finishing up). Call it once the interface is stopped, so the new one can have the port. Never raises."""
    while _held:
        kernel, handle = _held.pop()
        try:
            kernel.CloseHandle(handle)  # the mutex is never owned, only held open: the last handle closed ends it
        except Exception:  # noqa: BLE001 - quitting goes on regardless
            log.debug("could not give up the single-Jarvis guard", exc_info=True)


def show_running(port: int, post=None, tries: int = 4, wait_s: float = 1.0, sleep=time.sleep) -> bool:
    """Ask the running Jarvis to show its window. The first Jarvis may still be starting (its server is not up
    yet), so a failed ask is tried again a few times before giving up. False if it never answers."""
    if post is None:
        import httpx

        post = httpx.post
    local = f"http://127.0.0.1:{port}"
    for attempt in range(tries):
        try:
            r = post(f"{local}/api/window/show", headers={"origin": local}, timeout=3)
            if r.status_code == 204:
                return True
        except Exception:  # noqa: BLE001
            log.debug("the running Jarvis didn't answer", exc_info=True)
        if attempt < tries - 1:
            sleep(wait_s)
    return False
