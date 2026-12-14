"""A fake own-tool child for the runner's tests: real pipes (so reads block for real), no real process.

`FakeSpawn(script)` is called as the runner calls `jobs.start_suspended`; the `FakeProc` it returns starts
`script(proc)` on a daemon thread only on `resume()`, as a suspended child runs nothing before it. `FakeJob` stands for
`jobs.call_job` and `CallJob`. Both write to the proc's shared `events` list: "job", "resume", "stdin", "terminate",
"close" (and "kill")."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time


class FakeStdin:
    def __init__(self, proc):
        self.proc, self.data, self.closed = proc, b"", False

    def write(self, data: bytes) -> int:
        if not self.data:
            self.proc.events.append("stdin")
        self.data += data
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class FakeProc:
    def __init__(self, script, pid=42, ready_pid=None, resume_error=None, keep_open=False):
        self.pid, self._handle, self.ready_pid = pid, 9000 + pid, ready_pid
        self.script, self.resume_error, self.keep_open = script, resume_error, keep_open
        self.events: list[str] = []
        self.stdin = FakeStdin(self)
        out_r, self._out_w = os.pipe()
        err_r, self._err_w = os.pipe()
        self.stdout, self.stderr = os.fdopen(out_r, "rb"), os.fdopen(err_r, "rb")
        self.returncode: int | None = None
        self.killed = False
        self.stderr_written = False
        self.ended = threading.Event()  # terminated or killed: a script stops at its next step
        self._lock = threading.Lock()
        self._out_open = self._err_open = True
        self.thread: threading.Thread | None = None

    # what the runner uses
    def resume(self) -> None:
        self.events.append("resume")
        if self.resume_error is not None:
            raise self.resume_error
        self.thread = threading.Thread(target=self.script, args=(self,), daemon=True)
        self.thread.start()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.returncode is None:
            if end is not None and time.monotonic() >= end:
                raise subprocess.TimeoutExpired("fake", timeout)
            time.sleep(0.01)
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.events.append("kill")
        self.end(-9)

    # what scripts and FakeJob use
    def write_out(self, data: bytes) -> bool:
        with self._lock:
            if not self._out_open:
                return False
            fd = self._out_w
        try:
            os.write(fd, data)
            return True
        except OSError:
            return False

    def write_err(self, data: bytes) -> bool:
        with self._lock:
            if not self._err_open:
                return False
            fd = self._err_w
        try:
            os.write(fd, data)
            return True
        except OSError:
            return False

    def ready(self) -> None:
        self.write_out(f"JARVIS-READY {self.ready_pid if self.ready_pid is not None else self.pid}\n".encode())

    def result(self, envelope: dict) -> None:
        self.write_out(("JARVIS-RESULT:" + json.dumps(envelope, ensure_ascii=False) + "\n").encode("utf-8"))

    def close_out(self, stdout=True) -> None:
        with self._lock:
            if stdout and self._out_open:
                self._out_open = False
                os.close(self._out_w)
            if self._err_open:
                self._err_open = False
                os.close(self._err_w)

    def end(self, code: int) -> None:
        """The process ends: its pipes close (unless told to keep stdout open), the exit code is set."""
        self.ended.set()
        self.close_out(stdout=not self.keep_open)
        if self.returncode is None:
            self.returncode = code

    def sleep(self, seconds: float) -> bool:
        """Wait, unless the process ends first. True when it may go on."""
        return not self.ended.wait(seconds)

    def release(self) -> None:
        """Test clean-up: close whatever is still open."""
        self.ended.set()
        self.close_out()


class FakeSpawn:
    def __init__(self, script, pid=42, error=None, **proc_kwargs):
        self.script, self.pid, self.error, self.proc_kwargs = script, pid, error, proc_kwargs
        self.calls: list[tuple[list, dict]] = []
        self.proc: FakeProc | None = None

    @property
    def argv(self):
        return self.calls[-1][0]

    @property
    def kwargs(self):
        return self.calls[-1][1]

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.error is not None:
            raise self.error
        self.proc = FakeProc(self.script, pid=self.pid, **self.proc_kwargs)
        return self.proc


class FakeJob:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls: list[str] = []
        self.memory_bytes = None
        self.proc: FakeProc | None = None

    def __call__(self, proc, memory_bytes):
        self.proc, self.memory_bytes = proc, memory_bytes
        proc.events.append("job")
        self.calls.append("job")
        if self.fail:
            raise OSError("AssignProcessToJobObject failed")
        return self

    def terminate(self) -> None:
        self.calls.append("terminate")
        self.proc.events.append("terminate")
        self.proc.end(1)

    def close(self) -> None:
        self.calls.append("close")
        self.proc.events.append("close")


# scripts: each a function of the proc, run on its own thread after resume()

def answer(envelope: dict, ready_after: float = 0, answer_after: float = 0, code: int = 0):
    def script(proc):
        if not proc.sleep(ready_after):
            return
        proc.ready()
        if not proc.sleep(answer_after):
            return
        proc.result(envelope)
        proc.end(code)
    return script


def never_ready():
    def script(proc):
        proc.ended.wait(30)
    return script


def hang():
    def script(proc):
        proc.ready()
        proc.ended.wait(30)
    return script


def flood(nbytes: int):
    def script(proc):
        proc.ready()
        chunk = b"x" * 65536
        sent = 0
        while sent < nbytes and not proc.ended.is_set():
            if not proc.write_out(chunk):
                return
            sent += len(chunk)
        proc.ended.wait(30)
    return script


def exit_without_answer(code: int):
    def script(proc):
        proc.ready()
        proc.returncode = code
        proc.end(code)
    return script


def exit_before_ready(code: int):
    def script(proc):
        proc.returncode = code
        proc.end(code)
    return script


def stderr_flood(nbytes: int, envelope: dict | None = None):
    def script(proc):
        chunk = b"e" * 4096
        sent = 0
        while sent < nbytes:
            if not proc.write_err(chunk[: nbytes - sent]):
                return
            sent += min(len(chunk), nbytes - sent)
        proc.stderr_written = True
        proc.ready()
        proc.result(envelope or {"ok": True, "value": "fine", "length": 4, "printed": ""})
        proc.end(0)
    return script


def two_results(first: dict, second: dict):
    def script(proc):
        proc.ready()
        proc.result(first)
        proc.result(second)
        proc.end(0)
    return script
