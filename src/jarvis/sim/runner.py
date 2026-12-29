"""One background job at a time: start returns at once, the result goes to a callback.

Generic on purpose: nothing here knows about FreeCAD, so later phases (airflow
runs of hours) reuse it.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)


class Busy(Exception):
    """A job is already running; carries the running job's label, part and kind."""

    def __init__(self, label: str, part: str = "", kind: str = ""):
        super().__init__(label)
        self.label = label
        self.part = part
        self.kind = kind


@dataclass(frozen=True)
class Running:
    label: str
    started: float
    part: str = ""
    kind: str = ""


class _Job:
    def __init__(self, info: Running):
        self.info = info
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None


class Runner:
    FAILED = "The test of {label} failed on my side, sir."

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._job: _Job | None = None      # the job holding the slot
        self._last: threading.Thread | None = None  # newest worker, for wait()

    def start(self, label: str, work: Callable[[threading.Event], str],
              on_done: Callable[[str], None], *, part: str = "", kind: str = "") -> None:
        with self._lock:
            if self._job is not None:
                i = self._job.info
                raise Busy(i.label, i.part, i.kind)
            job = _Job(Running(label, self._clock(), part, kind))
            job.thread = threading.Thread(target=self._run, args=(job, work, on_done),
                                          name="sim-run", daemon=True)
            self._job = job
            self._last = job.thread
            job.thread.start()

    def status(self) -> Running | None:
        with self._lock:
            return self._job.info if self._job else None

    def is_running(self) -> bool:
        return self.status() is not None

    def wait(self, timeout: float) -> bool:
        """Block until the newest worker, on_done included, has finished."""
        t = self._last
        if t is None or t is threading.current_thread():
            return True
        t.join(timeout)
        return not t.is_alive()

    def stop(self, wait_s: float = 15.0, only: Running | None = None) -> str | None:
        """Ask the running job to stop; the stopped label, or None if nothing ran. `only`: the job as `status`
        gave it; a different (newer) job running now is left alone (None).

        Waits up to wait_s for the worker to end so no second job can start
        beside a worker that is still winding down; the slot is free after.
        """
        with self._lock:
            job = self._job
            if job is None or (only is not None and job.info is not only):
                return None
            job.stop.set()
            self._job = None
        if job.thread is not threading.current_thread():
            job.thread.join(wait_s)
            if job.thread.is_alive():
                log.warning("simulation job %s is still winding down %.0f s after the stop", job.info.label, wait_s)
        return job.info.label

    def request_stop(self, only: Running | None = None) -> bool:
        """Set the running job's stop event and nothing else (the slot stays held until `stop` or the worker's
        end); False if nothing runs, or (`only`, the job as `status` gave it) a different job runs now. For a caller
        that must set it under a lock of its own."""
        with self._lock:
            if self._job is None or (only is not None and self._job.info is not only):
                return False
            self._job.stop.set()
            return True

    def _run(self, job: _Job, work, on_done) -> None:
        try:
            text = work(job.stop)
        except BaseException:  # noqa: BLE001  (anything, so the slot is never left held by a dead worker)
            log.exception("simulation job %s failed", job.info.label)
            text = self.FAILED.format(label=job.info.label)
        with self._lock:
            if self._job is job:
                self._job = None            # free the slot before on_done
            if job.stop.is_set() or not text:
                return                      # stopped (or nothing to say): never announced
        try:
            on_done(text)
        except Exception:
            log.exception("simulation result of %s could not be handed on", job.info.label)
