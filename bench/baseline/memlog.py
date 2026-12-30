"""Log RAM, graphics memory and each program's memory, once a second (Windows, standard library only).

RAM comes from Windows itself (GlobalMemoryStatusEx), a program's share from its working set (what it holds in RAM
now) and its private bytes (what it asked for), graphics memory from nvidia-smi. A working set includes pages of a
file that Windows could drop again (llama.cpp's mapped model file), which is why both numbers are kept."""
from __future__ import annotations

import csv
import ctypes
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

GB = 2 ** 30
# a program's group in the log: every process with one of these names is added up
GROUPS = {"llama": ("llama-server.exe",), "solidworks": ("sldworks.exe",), "freecad_window": ("freecad.exe",),
          "simulation": ("freecadcmd.exe", "ccx.exe", "gmsh.exe")}
FIELDS = ["time_s", "phase", "ram_total_gb", "ram_free_gb", "commit_gb", "commit_limit_gb", "vram_used_mb",
          "vram_total_mb", "gpu_percent", *(f"{g}_{k}_gb" for g in GROUPS for k in ("ws", "private"))]
_NO_WINDOW = 0x08000000


class _Status(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                *((n, ctypes.c_ulonglong) for n in ("total", "avail", "commit_limit", "commit_free", "v1", "v2", "v3"))]


class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("ppid", wintypes.DWORD), ("pri", ctypes.c_long), ("flags", wintypes.DWORD),
                ("name", ctypes.c_wchar * 260)]


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD),
                *((n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile",
                                                 "private"))]


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def ram() -> dict:
    s = _Status(dwLength=ctypes.sizeof(_Status))
    if not _k32().GlobalMemoryStatusEx(ctypes.byref(s)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"ram_total_gb": s.total / GB, "ram_free_gb": s.avail / GB, "commit_limit_gb": s.commit_limit / GB,
            "commit_gb": (s.commit_limit - s.commit_free) / GB}


def processes() -> list[tuple[int, str]]:
    k, out, e = _k32(), [], _Entry(dwSize=ctypes.sizeof(_Entry))
    snap = k.CreateToolhelp32Snapshot(2, 0)
    try:
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            out.append((e.pid, e.name.lower()))
            more = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def process_memory(pid: int) -> tuple[float, float]:
    """(working set, private bytes) in GB; zeros when the process is gone or can't be opened."""
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return 0.0, 0.0
    try:
        c = _Counters(cb=ctypes.sizeof(_Counters))
        ok = k.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.cb)
        return (c.ws / GB, c.private / GB) if ok else (0.0, 0.0)
    finally:
        k.CloseHandle(h)


def group_memory() -> dict:
    out = {f"{g}_{k}_gb": 0.0 for g in GROUPS for k in ("ws", "private")}
    for pid, name in processes():
        for g, names in GROUPS.items():
            if name in names:
                ws, private = process_memory(pid)
                out[f"{g}_ws_gb"] += ws
                out[f"{g}_private_gb"] += private
    return out


def parse_gpu(line: str) -> dict:
    used, total, percent = (int(float(x)) for x in line.split(",")[:3])
    return {"vram_used_mb": used, "vram_total_mb": total, "gpu_percent": percent}


class Logger:
    """Samples into a CSV from its own thread. `phase` is written on every row; set it as the run moves on."""

    def __init__(self, path: Path, every_s: float = 1.0):
        self.path, self.every_s, self.phase, self.rows, self.errors = Path(path), every_s, "", [], 0
        self._gpu: dict = {}
        self._stop = threading.Event()
        self._smi = None

    def _read_gpu(self) -> None:
        for line in self._smi.stdout:
            try:
                self._gpu = parse_gpu(line)
            except ValueError:
                self.errors += 1

    def _sample(self, t0: float) -> dict:
        return {"time_s": time.monotonic() - t0, "phase": self.phase, **ram(), **self._gpu, **group_memory()}

    def _run(self) -> None:
        t0 = time.monotonic()
        with open(self.path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, FIELDS, restval="")
            w.writeheader()
            while not self._stop.is_set():
                try:
                    row = self._sample(t0)
                    self.rows.append(row)
                    w.writerow({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()})
                    f.flush()
                except OSError:
                    self.errors += 1
                self._stop.wait(self.every_s)

    def __enter__(self) -> "Logger":
        try:
            self._smi = subprocess.Popen(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                                          "--format=csv,noheader,nounits", "-i", "0", "-lms", "1000"],
                                         stdout=subprocess.PIPE, text=True, creationflags=_NO_WINDOW)
            threading.Thread(target=self._read_gpu, daemon=True).start()
        except OSError:
            self._smi = None  # no NVIDIA card: those columns stay empty
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(10)
        if self._smi is not None:
            self._smi.kill()


def summarise(rows: list[dict]) -> dict:
    """Per phase, in the order they came: the least RAM free, the most graphics memory, each group's most RAM."""
    out: dict = {}
    for r in rows:
        p = out.setdefault(r["phase"], {"samples": 0, "seconds": 0.0, "_from": r["time_s"], "_free": []})
        p["samples"] += 1
        p["seconds"] = r["time_s"] - p["_from"]
        p["_free"].append(r["ram_free_gb"])
        for key in ("commit_gb", "vram_used_mb", *(f"{g}_{k}_gb" for g in GROUPS for k in ("ws", "private"))):
            if r.get(key) not in (None, ""):
                p["max_" + key] = max(p.get("max_" + key, 0), r[key])
    for p in out.values():
        free = sorted(p.pop("_free"))
        p.pop("_from")
        p["min_ram_free_gb"], p["median_ram_free_gb"] = free[0], free[len(free) // 2]
    return out
