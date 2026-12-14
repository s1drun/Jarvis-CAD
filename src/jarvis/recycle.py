"""Moving a file or folder to the Windows Recycle Bin (never deleting it for good)."""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)

FO_DELETE = 3
FOF_SILENT = 0x4
FOF_NOCONFIRMATION = 0x10
FOF_ALLOWUNDO = 0x40
FOF_NOERRORUI = 0x400
FOF_WANTNUKEWARNING = 0x4000  # ask on the PC rather than destroy what the bin cannot take
FLAGS = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING


class RecycleError(OSError):
    """The Recycle Bin did not take it (in use, refused, or there is none); the sentence says which."""


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_void_p)]


def _shell32():
    """Windows' shell32 (looked up at call time, so tests replace it)."""
    try:
        return ctypes.windll.shell32
    except Exception:  # noqa: BLE001 - not Windows, or no shell
        raise RecycleError("There is no Recycle Bin on this system") from None


def to_recycle_bin(path: Path) -> None:
    """Move one file or folder to the Windows Recycle Bin, where Restore brings it back. RecycleError when
    Windows did not move all of it; FileNotFoundError when nothing is there."""
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"The path must be absolute: {path}")
    if not path.exists():
        raise FileNotFoundError(str(path))
    # Microsoft Store Python redirects %LOCALAPPDATA%: Windows must get the real location, or Restore would put
    # the item where Jarvis cannot see it.
    real = os.path.realpath(path)
    shell = _shell32()
    source = ctypes.create_unicode_buffer(real + "\0")  # the buffer's own NUL makes the list end with two
    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = ctypes.addressof(source)
    op.pTo = None
    op.fFlags = FLAGS
    try:
        result = shell.SHFileOperationW(ctypes.byref(op))
    except RecycleError:
        raise
    except Exception as e:  # noqa: BLE001
        raise RecycleError(f"The Recycle Bin call failed: {e}") from e
    if result:
        raise RecycleError(f"SHFileOperationW returned {result:#x}")
    if op.fAnyOperationsAborted:
        raise RecycleError("the move to the Recycle Bin was cancelled")
    if os.path.exists(real):
        raise RecycleError("it is still there")
    log.info("moved to the Recycle Bin: %s", real)
