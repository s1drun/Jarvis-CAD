"""Finding FreeCAD's command-line program, reading its version, running one job in it."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from jarvis import jobs
from jarvis.cad.script_run import child_env, kill_tree
from jarvis.sim.fc_pure import read_result

POPEN = subprocess.Popen  # tests replace this: no real FreeCAD outside the real_freecad tests

FC_JOB = Path(__file__).resolve().with_name("fc_job.py")
SRC_ROOT = Path(__file__).resolve().parents[2]

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)

NOT_SET_UP = "Simulations aren't set up on this PC, sir."


def find_freecad(config) -> Path | None:
    """FreeCADCmd as the setting names it, or None when unset or missing."""
    if not config.freecad_cmd:
        return None
    path = Path(config.freecad_cmd)
    return path if path.is_file() else None


def boot_argv(cmd: Path, job_dir_real: str) -> list[str]:
    """FreeCADCmd's command line: run fc_job.py with the job folder as its one argument. Every path is written
    with ascii(), never repr(): one non-ASCII character in -c stops freecadcmd before it runs (Ledger L1)."""
    code = (f"import sys, runpy; sys.argv = ['fc_job', {ascii(job_dir_real)}]; "
            f"sys.path.insert(0, {ascii(str(SRC_ROOT))}); "
            f"runpy.run_path({ascii(str(FC_JOB))}, run_name='__main__')")
    return [str(cmd), "-c", code]


def freecad_version(cmd: Path, *, popen: Callable | None = None, timeout: float = 60.0,
                    kill_tree: Callable[[int], None] = kill_tree) -> str | None:
    """FreeCAD's version as FreeCADCmd reports it ("26.3.0"), or None on any failure."""
    popen = popen if popen is not None else POPEN
    code = "import FreeCAD;print('.'.join(FreeCAD.Version()[:3]))"
    proc = None
    try:
        proc = popen([str(cmd), "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                     creationflags=_NO_WINDOW)
        out, _ = proc.communicate(timeout=timeout)
    except Exception:  # noqa: BLE001 - any failure means "unknown"
        if proc is not None:  # a timed-out read leaves the child running: end it
            kill_tree(proc.pid)
        return None
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    return lines[-1] if lines else None


def _log_tail(log: Path, n: int = 8) -> str:
    try:
        return "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def run_job(job_dir: Path, *, cmd: Path, timeout_s: float, stop: threading.Event | None = None,
            popen: Callable | None = None, kill_tree: Callable[[int], None] = kill_tree,
            tie: Callable = jobs.kill_with_jarvis, poll_s: float = 0.5) -> dict:
    """Run fc_job.py on the job folder in FreeCADCmd: the result dict, or {"ok": False, "error": "timeout" |
    "stopped" | "setup" | "crashed", "message": ...}."""
    popen = popen if popen is not None else POPEN
    job_real = os.path.realpath(job_dir)
    log = Path(job_real) / "fc.log"
    try:
        (Path(job_real) / "result.json").unlink()  # an earlier run's result must not pass for this run's
    except FileNotFoundError:
        pass
    except OSError as e:  # held open by another program: an old result could pass for this run's
        return {"ok": False, "error": "setup", "message": f"The last run's result couldn't be removed: {e}"}
    try:
        with open(log, "ab") as log_file:
            proc = popen(boot_argv(cmd, job_real), cwd=job_real, env=child_env(), stdin=subprocess.DEVNULL,
                         stdout=log_file, stderr=log_file, creationflags=_NO_WINDOW | _BELOW_NORMAL)
    except OSError as e:
        return {"ok": False, "error": "setup", "message": f"FreeCADCmd couldn't be started ({cmd}): {e}"}
    tie(proc)
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            proc.wait(timeout=poll_s)
            break
        except subprocess.TimeoutExpired:
            pass
        if stop is not None and stop.is_set():
            why, message = "stopped", "The simulation was stopped."
        elif time.monotonic() >= deadline:
            why, message = "timeout", f"The simulation ran past its {timeout_s / 60:g} minute limit and was stopped."
        else:
            continue
        kill_tree(proc.pid)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        return {"ok": False, "error": why, "message": message}
    result = read_result(Path(job_real))
    if result.get("error") == "crashed" and "message" not in result:
        result["message"] = _log_tail(log) or "FreeCAD ended without writing a result."
    return result
