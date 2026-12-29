"""Test helpers for the JARVIS FEA simulation flow.

Stdlib only (json, struct, zlib, subprocess, pathlib); no pytest import needed.
"""

from __future__ import annotations

import json
import struct
import subprocess
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    """Build one PNG chunk (length + tag + data + CRC32)."""
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _build_png() -> bytes:
    """Build a minimal valid 1x1 RGB PNG at import time."""
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)  # 1x1, 8 bit, truecolor
    raw = b"\x00\xff\x00\x00"  # filter byte + one red pixel
    idat = zlib.compress(raw)
    return signature + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


PNG_BYTES: bytes = _build_png()


class FakeFcProc:
    """Stand-in for ``subprocess.Popen`` of freecadcmd."""

    pid = 5151

    def __init__(self, code: int = 0, hang: bool = False, stdout: str = "") -> None:
        self.code = code
        self.hang = hang
        self.stdout = stdout
        self.killed = False
        self.returncode: int | None = None if hang else code

    def wait(self, timeout: float | None = None) -> int:
        """Return the exit code; raise immediately while the process 'hangs'."""
        if self.hang and not self.killed:
            raise subprocess.TimeoutExpired("fake freecadcmd", timeout)
        self.returncode = -9 if self.killed else self.code
        return self.returncode

    def poll(self) -> int | None:
        """Return the exit code, or None while the process 'hangs'."""
        if self.hang and not self.killed:
            return None
        self.returncode = -9 if self.killed else self.code
        return self.returncode

    def kill(self) -> None:
        """Mark the process as killed with exit code -9."""
        self.killed = True
        self.returncode = -9

    terminate = kill

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        """Return (stdout, stderr); honour the hang like wait() does."""
        if self.hang and not self.killed:
            raise subprocess.TimeoutExpired("fake freecadcmd", timeout)
        self.returncode = -9 if self.killed else self.code
        return self.stdout, ""


def result(mesh_mm: float, nodes: int, **values: Any) -> dict:
    """Build a finished-run result dict; ``values`` override or extend it."""
    data: dict[str, Any] = {
        "ok": True,
        "schema": 1,
        "freecad_version": "26.3.0",
        "mesh_mm": mesh_mm,
        "nodes": nodes,
        "elements": nodes // 2,
        "faces": [],
        "max_stress_mpa": 10.0,
        "max_disp_mm": 0.5,
        "peak_near_edge": False,
        "zone_max_stress_mpa": None,
        "zone_basis": "edges",  # fc_job always says what its zone value means
        "max_temp_c": 50.0,
        "frequencies_hz": [100.0],
        "buckling_factors": [5.0],
    }
    data.update(values)
    return data


def _picture_from_job(job_dir: Path) -> str | None:
    """Read the picture name from ``job.json``; None when missing or unreadable."""
    path = job_dir / "job.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    name = data.get("picture")
    return name if isinstance(name, str) and name else None


def fake_fc_popen(script: list, seen: list) -> Callable[..., FakeFcProc]:
    """Return a ``subprocess.Popen`` stand-in that replays ``script`` in order."""
    items = list(script)
    index = 0

    def popen(argv: list, **kwargs: Any) -> FakeFcProc:
        nonlocal index
        seen.append((argv, kwargs))
        if index >= len(items):
            raise AssertionError("the fake FreeCADCmd was started more often than scripted")
        item = items[index]
        index += 1
        job_dir = Path(kwargs["cwd"])
        if isinstance(item, dict):
            # like fc_job: the picture job.json names is drawn and named in the result; a scripted "picture"
            # (None: the drawing failed) is used as it is
            if "picture" not in item:
                item = {**item, "picture": _picture_from_job(job_dir)}
            (job_dir / "result.json").write_text(json.dumps(item), encoding="utf-8")
            if item["picture"]:
                (job_dir / item["picture"]).write_bytes(PNG_BYTES)
            return FakeFcProc()
        if item is None:
            return FakeFcProc(code=3)
        if item == "hang":
            return FakeFcProc(hang=True)
        raise ValueError("unknown script item")

    return popen
