"""How many mesh nodes fit in the memory free right now.

From the 2026-12-18 live check (a steel beam, Netgen second order, CalculiX): free RAM dropped ~3.9 GB for a
146,852-node run and ~8.9 GB for 262,857 nodes, growing as nodes^1.42 between them; on top of that every FreeCADCmd
or ccx commits ~2.6 GB however small the mesh. A study's cap leaves KEEP_FREE_GB free for everything else. Standard
library only (ctypes); every reading is injectable for tests."""

from __future__ import annotations

import ctypes
import math

MEASURED = ((146_852, 3.9), (262_857, 8.9))  # (nodes, GB the run used): the live check
EXPONENT = math.log(MEASURED[1][1] / MEASURED[0][1]) / math.log(MEASURED[1][0] / MEASURED[0][0])
FIXED_GB = 2.6  # what a FreeCADCmd or ccx commits even for a tiny mesh
KEEP_FREE_GB = 4.0  # always left free for Windows and the programs already running
GB = 2 ** 30


def need_gb(nodes: float) -> float:
    """The memory a run of `nodes` nodes takes, in GB."""
    n0, gb0 = MEASURED[0]
    return FIXED_GB + gb0 * (max(0.0, float(nodes)) / n0) ** EXPONENT


def node_cap(free_gb: float) -> int:
    """The most nodes whose run leaves KEEP_FREE_GB of `free_gb` free (0 when even a tiny run wouldn't)."""
    spare = float(free_gb) - KEEP_FREE_GB - FIXED_GB
    if spare <= 0:
        return 0
    n0, gb0 = MEASURED[0]
    return int(n0 * (spare / gb0) ** (1 / EXPONENT))


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def free_ram_gb(kernel32=None) -> float | None:
    """The physical memory free now, in GB (Windows' GlobalMemoryStatusEx); None when it can't be read."""
    try:
        k = kernel32 if kernel32 is not None else ctypes.windll.kernel32  # type: ignore[attr-defined]
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if not k.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return status.ullAvailPhys / GB
    except (AttributeError, OSError):
        return None
