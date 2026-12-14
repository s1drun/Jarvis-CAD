"""Running one own-tool call in its own Python process, inside a job object (section 8 of the design).

Not a sandbox: the child can do what the owner's account can. What this module makes sure of is that nothing of the
tool runs inside Jarvis, that the child sees no secret from Jarvis's environment, and that every process the tool
starts ends with the call (time limit, output limit, stop)."""

from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import sys
import sysconfig
import threading
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from jarvis import jobs
from jarvis.addons.files import (CALL_S, JOB_MEMORY_BYTES, OWN_PREFIX, PRINTED_CHARS, START_WAIT_S, STDERR_BYTES,
                                 STDOUT_BYTES, VALUE_CHARS, Param)
from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

SPAWN = jobs.start_suspended  # looked up at call time; tests refuse it (tests/conftest.py)
TOOL_ENV = ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "HOMEDRIVE",
            "HOMEPATH", "USERNAME", "COMPUTERNAME", "PROGRAMFILES", "PROGRAMDATA")
# The base interpreter, never the venv's python.exe/pythonw.exe (launchers a kill would miss). On this PC it is the
# Microsoft Store's App Execution Alias; CreateProcessW on it gives the interpreter's own pid (PC probe 2026-12-13).
BASE_PYTHON = Path(sys._base_executable).with_name("python.exe")
CHILD_PY = Path(__file__).resolve().with_name("child.py")

STRING_CHARS = 2000
_EMPTY = ("", "null", "none")
_TRUE = ("true", "yes", "1", "on")
_FALSE = ("false", "no", "0", "off")


def tool_env() -> dict[str, str]:
    """A fresh environment for the child: only Windows' own variables, each read with a literal key."""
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


def interpreter() -> Path | None:
    """BASE_PYTHON if it exists; else this Python when it is no venv (so no launcher); else None."""
    if BASE_PYTHON.exists():
        return BASE_PYTHON
    if sys.prefix == sys.base_prefix:
        return Path(sys.executable)
    return None


def command(python: Path) -> list[str]:
    return [str(python), "-I", "-S", "-B", "-X", "utf8", str(CHILD_PY)]


def _not_given(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip().lower() in _EMPTY)


def _one(param: Param, value, called: str):
    must = f"The {called} tool's {param.name} must be "
    if param.type == "string":
        text = str(value).strip()[:STRING_CHARS]
        if param.enum is None:
            return text
        for choice in param.enum:
            if choice.lower() == text.lower():
                return choice
        raise ValueError(must + "one of: " + ", ".join(param.enum) + ".")
    if param.type == "integer":
        if isinstance(value, bool):
            raise ValueError(must + "a whole number.")
        if isinstance(value, int):
            return value
        try:
            number = float(value.strip()) if isinstance(value, str) else float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(must + "a whole number.") from None
        if not math.isfinite(number) or not number.is_integer():
            raise ValueError(must + "a whole number.")
        return int(number)
    if param.type == "number":
        if isinstance(value, bool):
            raise ValueError(must + "a number.")
        try:
            number = float(value.strip().replace(",", ".")) if isinstance(value, str) else float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(must + "a number.") from None
        if not math.isfinite(number):
            raise ValueError(must + "a number.")
        return number
    if param.type == "boolean":
        if isinstance(value, bool):
            return value
        word = str(value).strip().lower()
        if word in _TRUE:
            return True
        if word in _FALSE:
            return False
        raise ValueError(must + "true or false.")
    raise ValueError(f"The {called} tool's {param.name} has an unknown type.")


def coerce(params: Sequence[Param], args: dict, called: str) -> dict:
    """The arguments as `run` gets them (section 8.2): unknown keys dropped, empty optional ones left out, each value
    of its declared type. ValueError with the refusal sentence the model gets."""
    out = {}
    for param in params:
        value = args.get(param.name) if isinstance(args, dict) else None
        if value is None or (not param.required and _not_given(value)):
            if param.required:
                raise ValueError(f"The {called} tool needs {param.name} ({param.type}): {param.description}")
            continue
        out[param.name] = _one(param, value, called)
    return out


# ---- running one call (section 8.3) ----

STEP_S = 0.1  # how often a waiting phase looks at stop and its deadline
JOIN_S = 1.0  # how long each pipe thread is waited for after the job is terminated
READY = "JARVIS-READY"
RESULT = "JARVIS-RESULT:"
STDERR_LOG_CHARS = 2000


@dataclass(frozen=True)
class RunResult:
    text: str  # what the model gets; a Changed where section 8.4 marks it
    ok: bool  # True only for the three value rows
    printed: str
    error: str | None  # the sentence of any non-value row
    traceback: str | None
    seconds: float


class _Pipes:
    """The child's three pipes, each served by a daemon thread: stdin gets the request, stdout is read line by line up
    to STDOUT_BYTES, stderr keeps STDERR_BYTES and drains the rest."""

    def __init__(self, proc, request: bytes):
        self.proc = proc
        self.changed = threading.Event()  # set whenever ready, eof or flood changes
        self.ready_pid: str | None = None  # the text after "JARVIS-READY", "" when there was none
        self.result: str | None = None  # the last JARVIS-RESULT: line, without the prefix
        self.eof = self.flood = False
        self.stderr = bytearray()
        self._request = request
        self.threads = [threading.Thread(target=self._read_out, name="own-tool-stdout", daemon=True),
                        threading.Thread(target=self._read_err, name="own-tool-stderr", daemon=True)]
        self.writer = threading.Thread(target=self._write_in, name="own-tool-stdin", daemon=True)

    def start_reading(self) -> None:
        for thread in self.threads:
            thread.start()

    def write_request(self) -> None:
        self.threads.append(self.writer)
        self.writer.start()

    def _write_in(self) -> None:
        try:
            self.proc.stdin.write(self._request)
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass  # the child is gone; its outcome says so
        finally:
            try:
                self.proc.stdin.close()
            except (OSError, ValueError):
                pass

    def _line(self, raw: bytes) -> None:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if self.ready_pid is None:
            if line == READY or line.startswith(READY + " "):
                self.ready_pid = line[len(READY):].strip()
                self.changed.set()
            return
        if line.startswith(RESULT):
            self.result = line[len(RESULT):]

    def _read_out(self) -> None:
        total, pending = 0, b""
        try:
            while True:
                chunk = self.proc.stdout.read1(65536)
                if not chunk:
                    break
                total += len(chunk)
                if self.flood:
                    continue  # drained until the job is ended, so the child never blocks on a full pipe
                if total > STDOUT_BYTES:
                    self.flood = True
                    self.changed.set()
                    continue
                pending += chunk
                *lines, pending = pending.split(b"\n")
                for raw in lines:
                    self._line(raw)
            if pending:
                self._line(pending)
        except (OSError, ValueError):
            pass
        self.eof = True
        self.changed.set()

    def _read_err(self) -> None:
        try:
            while True:
                chunk = self.proc.stderr.read1(65536)
                if not chunk:
                    return
                room = STDERR_BYTES - len(self.stderr)
                if room > 0:
                    self.stderr += chunk[:room]
        except (OSError, ValueError):
            pass

    def wait(self, limit_s: float, stop, done) -> str:
        """Wait up to `limit_s` in steps of STEP_S: "done" when done() is true, else "stop", "flood" or "time"."""
        end = time.monotonic() + max(0.0, limit_s)
        while True:
            self.changed.clear()
            if self.flood:
                return "flood"
            if done():
                return "done"
            if stop is not None and stop.is_set():
                return "stop"
            left = end - time.monotonic()
            if left <= 0:
                return "time"
            self.changed.wait(min(STEP_S, left))

    def join(self, name: str) -> bool:
        """Join every started thread for at most JOIN_S each; True when all have ended."""
        alive = []
        for thread in self.threads:
            if thread.ident is None:
                continue
            thread.join(JOIN_S)
            if thread.is_alive():
                alive.append(thread.name)
        if alive:
            log.warning("own tool %s: pipe thread %s did not end; left running", name, ", ".join(alive))
        return not alive


def _clean(text: str) -> str:
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")


def _cut(text: str, full: int, cap: int) -> str:
    if len(text) <= cap and full <= cap:
        return text
    return text[:cap] + f"\n[Cut: the tool returned {max(full, len(text)):,} characters; only the first {cap:,} are here.]"


def _from_envelope(envelope: dict, called: str, reply_chars: int) -> tuple[str, bool, str, str | None]:
    """(text, ok, printed, traceback) for one JARVIS-RESULT envelope."""
    if envelope.get("ok") is True:
        printed = _clean(str(envelope.get("printed") or ""))
        value = envelope.get("value")
        if value is not None:
            value = _clean(str(value))
            length = envelope.get("length")
            full = length if isinstance(length, int) and not isinstance(length, bool) else len(value)
            return _cut(value, full, reply_chars), True, printed, None
        if printed:
            return _cut(printed, len(printed), reply_chars), True, printed, None
        return f"The {called} tool finished and said nothing.", True, printed, None
    kind = envelope.get("kind")
    printed = _clean(str(envelope.get("printed") or ""))  # what it printed before it failed, for the test run
    if kind == "said":
        return _clean(str(envelope.get("message", ""))), False, printed, None
    if kind == "missing":
        return f"The {called} tool needs the Python module {envelope.get('module')}, which isn't installed.", False, \
            printed, None
    if kind == "input":
        return (f"The {called} tool asked for typed input, which tools can't get. Tell the user it needs fixing.",
                False, printed, None)
    line = envelope.get("line")
    where = f" (line {line})" if isinstance(line, int) and not isinstance(line, bool) else ""
    text = _clean(f"The {called} tool failed: {envelope.get('type')}: {envelope.get('message')}{where}.")
    traceback = envelope.get("traceback")
    return text, False, printed, (str(traceback) if traceback is not None else None)


def run_call(tool, args: dict, *, work: Path, stop: threading.Event | None, deadline_s: float, reply_chars: int,
             spawn=None, job=None) -> RunResult:
    """Run one call of an own tool (`tool`: name, source, path, changes_things) in a fresh Python process inside its
    own job object, and give the model's answer (sections 8.3 and 8.4). Never raises for anything the child does."""
    spawn = spawn or SPAWN
    job = job or jobs.call_job
    called = OWN_PREFIX + tool.name
    started = time.monotonic()

    def done(text: str, *, ok: bool = False, mark: str | None = None, printed: str = "",
             traceback: str | None = None) -> RunResult:
        if tool.changes_things and mark == "changed":
            text = Changed(text)
        elif tool.changes_things and mark == "partial":
            text = Changed(text, partial=True)
        return RunResult(text, ok, printed, None if ok else str(text), traceback, time.monotonic() - started)

    def not_started(reason) -> RunResult:
        return done(f"The {called} tool couldn't be started: {reason}")

    python = interpreter()
    if python is None:
        return not_started("no Python interpreter outside the venv was found")
    # Built before the spawn, so nothing between the spawn and the try below can raise. ASCII-escaped JSON: a lone
    # surrogate in an argument (half an emoji from a model) goes as \udXXX, which UTF-8 could not encode.
    request = {"protocol": 1, "file": str(tool.path), "source": tool.source, "args": args,
               "site": sysconfig.get_paths()["purelib"], "max_value": VALUE_CHARS, "max_printed": PRINTED_CHARS}
    request = (json.dumps(request) + "\n").encode("ascii")
    work.mkdir(parents=True, exist_ok=True)
    try:
        proc = spawn(command(python), cwd=work, env=tool_env())
    except OSError as e:
        return not_started(e)
    try:
        call = job(proc, memory_bytes=JOB_MEMORY_BYTES)
    except OSError as e:
        log.warning("own tool %s: no job object: %s", called, e)
        try:
            proc.kill()  # still suspended: none of it has run
            proc.wait(timeout=JOIN_S)  # reaps it, which also lets go of its handle
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("own tool %s: the suspended process did not end: %s", called, e)
        finally:
            _close_pipes(proc)
        return done(f"The {called} tool wasn't run: Windows wouldn't let Jarvis stop it safely.")

    pipes = _Pipes(proc, request)
    try:
        try:
            proc.resume()
        except OSError as e:
            return not_started(e)
        pipes.start_reading()
        result = _phases(proc, call, pipes, called, tool.changes_things, stop, deadline_s, started,
                         reply_chars, done)
    finally:
        call.terminate()
        call.close()
        try:
            proc.wait(timeout=JOIN_S)  # reaps it, which also lets go of its handle
        except subprocess.TimeoutExpired:
            log.warning("own tool %s: the process did not end after its job was terminated", called)
        except OSError:
            pass
        if pipes.join(called):
            _close_pipes(proc)
    if pipes.stderr:
        log.debug("own tool %s stderr: %s", called,
                  pipes.stderr.decode("utf-8", errors="replace")[-STDERR_LOG_CHARS:])
    return result


def _close_pipes(proc) -> None:
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        try:
            stream.close()
        except (OSError, ValueError, AttributeError):
            pass


def _phases(proc, call, pipes: _Pipes, called: str, changes_things: bool, stop, deadline_s: float, started: float,
            reply_chars: int, done) -> RunResult:
    """Phase 1 waits for the ready line, phase 2 for stdout's end; the job is terminated by the caller after."""
    def stopped(how: str) -> RunResult | None:
        if how == "stop":
            return done("Stopped by the user.", mark="partial")
        if how == "flood":
            return done(f"The {called} tool printed more than 1 MB and was stopped.", mark="partial")
        return None

    def no_answer() -> RunResult:
        try:
            code = proc.wait(timeout=JOIN_S)
        except subprocess.TimeoutExpired:  # stdout closed, process still there
            call.terminate()
            code = proc.wait()
        return done(f"The {called} tool stopped without an answer (exit code {code}).", mark="partial")

    how = pipes.wait(min(START_WAIT_S, deadline_s), stop, lambda: pipes.ready_pid is not None or pipes.eof)
    if how != "done":
        if how == "time":
            return done(f"Python took too long to start for the {called} tool; it didn't run. Try again in a moment.")
        return stopped(how)
    if pipes.ready_pid is None:  # stdout ended before the ready line
        return no_answer()
    if pipes.ready_pid != str(proc.pid):  # not the interpreter that is in the job
        log.warning("own tool %s: the ready line named another process", called)
        return done(f"The {called} tool wasn't run: Windows wouldn't let Jarvis stop it safely.")
    pipes.write_request()

    limit = min(CALL_S, deadline_s - (time.monotonic() - started))
    how = pipes.wait(limit, stop, lambda: pipes.eof or proc.poll() is not None)
    if how == "done" and not pipes.eof:
        # The child has ended, but something it started still holds stdout open: ending the job closes it, and
        # everything the child wrote before it ended is then read to EOF.
        call.terminate()
        pipes.wait(JOIN_S, None, lambda: pipes.eof)
    if how == "time":
        seconds = max(1, math.ceil(limit))
        text = f"The {called} tool took longer than {seconds} seconds and was stopped."
        return done(text + (" It may have done part of its job." if changes_things else ""), mark="partial")
    if how != "done":
        return stopped(how)
    if pipes.result is None:
        return no_answer()
    try:
        envelope = json.loads(pipes.result)
    except ValueError:
        envelope = None
    if not isinstance(envelope, dict):
        return no_answer()
    text, ok, printed, traceback = _from_envelope(envelope, called, reply_chars)
    return done(_clean(text), ok=ok, mark="changed" if ok else None, printed=printed, traceback=traceback)
