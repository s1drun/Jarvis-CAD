"""Start Jarvis at Windows login via a script in the Startup folder."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _startup_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def set_autostart(enabled: bool, startup_dir: Path | None = None) -> None:
    target = (startup_dir or _startup_dir()) / "Jarvis.cmd"
    if not enabled:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as f:  # newline="": the CRLFs stay exactly as written
        f.write(cmd_text())


def _pythonw(root: Path) -> Path:
    return root / ".venv" / "Scripts" / "pythonw.exe"


def cmd_text(root: Path | None = None) -> str:
    """The Startup script: Jarvis starts minimized at login (a batch file, so CRLF)."""
    root = root or PROJECT_ROOT
    pythonw = _pythonw(root)
    return ("@echo off\r\n"
            f'cd /d "{root}"\r\n'
            f'start "" "{pythonw}" -m jarvis --minimized\r\n')


def refresh_autostart(startup_dir: Path | None = None, root: Path | None = None) -> bool:
    """Bring a script written by an older Jarvis up to date. Autostart that is off stays off. True if rewritten.
    Only this folder's own script is touched, and only when this folder has its pythonw.exe: Jarvis started from
    another checkout (a git worktree, a copy without .venv) leaves the login start pointing where it was."""
    root = root or PROJECT_ROOT
    target = (startup_dir or _startup_dir()) / "Jarvis.cmd"
    if not target.exists():
        return False
    with open(target, encoding="utf-8", newline="") as f:
        text = f.read()
    if text == cmd_text(root):
        return False
    if f'cd /d "{root}"'.casefold() not in text.casefold() or not _pythonw(root).exists():
        return False
    with open(target, "w", encoding="utf-8", newline="") as f:
        f.write(cmd_text(root))
    return True
