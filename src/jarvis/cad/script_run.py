"""Run one CadQuery script in the CadQuery venv's Python (never Jarvis's own: CadQuery isn't installed there).

The child (script_child.py) runs the script, measures the part, exports part.step and part.stl and draws part.png
into the work folder, and writes result.json there. This side starts it with a time limit and reads that file.
The venv's python.exe is a launcher that starts the real interpreter as its own child, so a script that runs too
long is ended with its whole process tree."""

from __future__ import annotations

import json
import logging
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

CHILD_PY = Path(__file__).resolve().with_name("script_child.py")
POPEN = subprocess.Popen  # looked up at call time; tests refuse it (tests/conftest.py)
DEFAULT_TIMEOUT_S = 60.0
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def child_env() -> dict[str, str]:
    """Only Windows' own variables, each read with a literal key: no PYTHONPATH or anything else of Jarvis's reaches
    the child."""
    values = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT"),
        "WINDIR": os.environ.get("WINDIR"),
        "PATH": os.environ.get("PATH"),
        "TEMP": os.environ.get("TEMP"),
        "TMP": os.environ.get("TMP"),
        "USERPROFILE": os.environ.get("USERPROFILE"),
        "LOCALAPPDATA": os.environ.get("LOCALAPPDATA"),
        "APPDATA": os.environ.get("APPDATA"),
        "HOMEDRIVE": os.environ.get("HOMEDRIVE"),
        "HOMEPATH": os.environ.get("HOMEPATH"),
        "USERNAME": os.environ.get("USERNAME"),
        "COMPUTERNAME": os.environ.get("COMPUTERNAME"),
        "PROGRAMFILES": os.environ.get("PROGRAMFILES"),
        "PROGRAMDATA": os.environ.get("PROGRAMDATA"),
    }
    return {name: value for name, value in values.items() if value is not None}


def kill_tree(pid: int) -> None:
    """End a process and everything it started (taskkill /T /F). Never raises."""
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=15,
                       creationflags=_NO_WINDOW)
    except Exception:  # noqa: BLE001 - the process may be gone already
        log.warning("couldn't end the CadQuery process %s", pid, exc_info=True)


def run_script(src: str, workdir: Path, *, python: Path, timeout: float = DEFAULT_TIMEOUT_S,
               popen: Callable | None = None, kill_tree: Callable[[int], None] = kill_tree) -> dict:
    """Run `src` in `workdir` (made if missing): the child's {"ok": True, "metrics": {...}} or {"ok": False,
    "error": "..."}; with "setup": True when the CadQuery Python itself is missing (not the script's fault)."""
    workdir.mkdir(parents=True, exist_ok=True)
    script = workdir / "part.py"
    script.write_text(src, encoding="utf-8")
    out_file = workdir / "result.json"
    popen = popen if popen is not None else POPEN
    try:
        proc = popen([str(python), "-I", str(CHILD_PY), str(script), str(workdir)], cwd=str(workdir),
                     env=child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                     text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    except OSError as e:
        log.warning("couldn't start the CadQuery Python %s: %s", python, e)
        return {"ok": False, "setup": True,
                "error": f"The CadQuery Python isn't there ({python}): cad_python in config.toml must point at the "
                         "python.exe of a venv with CadQuery."}
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc.pid)
        try:
            proc.communicate(timeout=10)
        except Exception:  # noqa: BLE001 - it is ended; its pipes may still be held a moment
            pass
        return {"ok": False, "error": f"The script ran for more than {timeout:.0f} s and was stopped. Make it "
                                      "simpler (fewer booleans, no huge loops)."}
    if not out_file.exists():  # the process died: a crash inside OpenCascade, out of memory, CadQuery missing
        tail = (err or "").strip().splitlines()[-8:]
        return {"ok": False, "error": f"The script crashed the Python process (exit code {proc.returncode}).\n"
                                      + "\n".join(tail)}
    try:
        return json.loads(out_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error": "The script's process left an unreadable result."}
