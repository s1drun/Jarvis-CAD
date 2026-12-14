"""What Claude mode has used: tokens and web searches per local day and model, kept 13 months in usage.json.

Only integers are stored; money is worked out from prices.py when the page is drawn. A record takes the request's
numbers on the caller's thread (cheap) and leaves the file to the store's own worker thread, so a turn never waits
for the disk. The worker re-reads the file, adds the numbers and writes it back through a temporary file, so a
second Jarvis process (--setup, --text) adds to the rows instead of overwriting them; numbers it could not write yet
wait in memory for the next try. Nothing here may break a turn: every public record function swallows and logs its
errors. Standard library only."""
from __future__ import annotations

import json
import logging
import os
import queue
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from . import prices

log = logging.getLogger(__name__)

FILE_VERSION = 1
KEEP_MONTHS = 13
LONG_PROMPT = prices.LONG_PROMPT
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
NOTE = (f"An estimate at Anthropic's list prices of {prices.PRICES_CHECKED.day} "
        f"{_MONTHS[prices.PRICES_CHECKED.month - 1]} {prices.PRICES_CHECKED.year}. "
        "Your Anthropic bill is the real figure.")
_COUNT_FIELDS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h", "web_searches")
_INT_FIELDS = ("requests",) + _COUNT_FIELDS
FLUSH_WAIT_S = 5.0  # rows() and summary() wait this long at most for records still being written


@dataclass
class Row:
    day: str  # ISO local date the request ended
    model: str
    long: bool  # a Haiku 5.5 style "long prompt" request
    requests: int = 0
    input: int = 0  # uncached input only: cache reads and writes are separate fields
    output: int = 0
    cache_read: int = 0
    cache_write_5m: int = 0
    cache_write_1h: int = 0
    web_searches: int = 0


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _int(v) -> int:
    """A real, non-negative int, else 0 (None, bool, float, a mock, a string are all 0)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def counts(u) -> dict[str, int]:
    """The numbers of one request out of an SDK `usage` object, a namespace or a dict."""
    writes = _int(_get(u, "cache_creation_input_tokens"))
    one_hour = min(_int(_get(_get(u, "cache_creation"), "ephemeral_1h_input_tokens")), writes)
    return {
        "input": _int(_get(u, "input_tokens")),
        "output": _int(_get(u, "output_tokens")),
        "cache_read": _int(_get(u, "cache_read_input_tokens")),
        "cache_write_5m": writes - one_hour,
        "cache_write_1h": one_hour,
        "web_searches": _int(_get(_get(u, "server_tool_use"), "web_search_requests")),
    }


def _row_from_json(e) -> Row:
    day, model, long = e["day"], e["model"], e["long"]
    if not isinstance(day, str) or not isinstance(model, str) or not model or not isinstance(long, bool):
        raise ValueError("bad fields")
    date.fromisoformat(day)
    nums = {}
    for k in _INT_FIELDS:
        v = e[k]
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError("bad number")
        nums[k] = v
    return Row(day, model, long, **nums)


def _cutoff(today: date) -> date:
    """First day of the month 12 months before this one: that month and the 12 after it are kept."""
    return date(today.year - 1, today.month, 1)


class Usage:
    def __init__(self, path: Path, today: Callable[[], date] = date.today):
        self.path = Path(path)
        self._today = today
        self._lock = threading.Lock()
        self._rows: list[Row] = []  # what was last read from (or written to) the disk
        self._pending: dict[tuple[str, str, bool], Row] = {}  # counted, not yet on disk
        self._read_warned = False
        self._warned = False
        self._listeners: list[Callable[[], None]] = []
        self._queue: queue.Queue = queue.Queue()  # (key, counts) for the worker
        self._done = threading.Condition()  # guards _waiting and _worker
        self._waiting = 0  # records queued or being worked on
        self._worker: threading.Thread | None = None

    # ---- reading and writing the file (call with the lock held) ----

    def _load(self) -> list[Row] | None:
        """The rows on disk; None when the disk can't be trusted right now (unreadable, or damaged and stuck):
        then nothing may be written over it."""
        if not self.path.exists():
            return []
        try:
            text = self.path.read_text(encoding="utf-8-sig")
        except OSError as e:
            self._warn_read("could not read the usage file (counting in memory until it can be): %s", e)
            return None
        except ValueError as e:  # not text at all
            return self._damaged(e)
        if not text.strip():
            return []
        try:
            data = json.loads(text)
            entries = data.get("rows") if isinstance(data, dict) else None
            if not isinstance(entries, list):
                raise ValueError("no row list")
        except ValueError as e:  # not JSON, or not ours
            return self._damaged(e)
        rows = []
        for e in entries:
            try:
                rows.append(_row_from_json(e))
            except (TypeError, KeyError, ValueError, AttributeError):
                log.warning("skipping a bad usage row: %r", e)
        return rows

    def _damaged(self, why) -> list[Row] | None:
        """Keep a damaged file under a name not used yet and start again; if it can't be moved, leave it alone."""
        aside = self.path.with_name(self.path.name + ".bad")
        n = 1
        while aside.exists():
            n += 1
            aside = self.path.with_name(f"{self.path.name}.{n}.bad")
        try:
            os.rename(self.path, aside)  # on Windows rename never overwrites
        except OSError as e:
            self._warn_read("usage file can't be read (%s) or moved aside (%s): counting in memory", why, e)
            return None
        log.warning("usage file can't be read (%s); moved it to %s", why, aside)
        return []

    def _warn_read(self, msg: str, *args) -> None:
        if not self._read_warned:
            self._read_warned = True
            log.warning(msg, *args)

    def _save(self, rows: list[Row]) -> bool:
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(tmp, "w", encoding="utf-8", newline="\n") as out:
                json.dump({"version": FILE_VERSION, "rows": [asdict(r) for r in rows]}, out, indent=1)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, self.path)
            return True
        except OSError as e:
            try:
                tmp.unlink()
            except OSError:
                pass
            if not self._warned:
                self._warned = True
                log.warning("could not write the usage file %s (the page still counts): %s", self.path, e)
            return False

    def _merged(self, rows: list[Row]) -> list[Row]:
        """`rows` plus the pending counts, old days dropped, in file order. Copies: neither input is changed."""
        out = {(r.day, r.model, r.long): Row(**asdict(r)) for r in rows}
        for key, p in self._pending.items():
            r = out.setdefault(key, Row(*key))
            for k in _INT_FIELDS:
                setattr(r, k, getattr(r, k) + getattr(p, k))
        cutoff = _cutoff(self._today()).isoformat()
        return sorted((r for r in out.values() if r.day >= cutoff), key=lambda x: (x.day, x.model, x.long))

    def _sync(self) -> None:
        """Read the disk; if it answered, write the pending counts into it. A failed read or write keeps them
        pending for the next try, so nothing is lost, written over, or counted twice."""
        disk = self._load()
        if disk is None:
            return
        self._rows = disk
        if self._pending:
            rows = self._merged(disk)
            if self._save(rows):
                self._rows = rows
                self._pending.clear()

    # ---- public ----

    def record(self, model: str, u) -> None:
        """Add one request. Never raises."""
        try:
            self._add(model, counts(u))
        except Exception:  # noqa: BLE001
            log.exception("could not count a request")

    def _add(self, model: str, c: dict[str, int]) -> None:
        """Hand one request's numbers to the worker; the day is the day it ended, taken now."""
        prompt = c["input"] + c["cache_read"] + c["cache_write_5m"] + c["cache_write_1h"]
        key = (self._today().isoformat(), model, prompt > LONG_PROMPT)
        with self._done:
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name="usage", daemon=True)
                self._worker.start()
            self._waiting += 1
        self._queue.put((key, dict(c)))

    def _work(self) -> None:
        while True:
            key, c = self._queue.get()
            try:
                with self._lock:
                    r = self._pending.setdefault(key, Row(*key))
                    r.requests += 1
                    for k in _COUNT_FIELDS:
                        setattr(r, k, getattr(r, k) + c[k])
                    self._sync()
                for cb in list(self._listeners):
                    try:
                        cb()
                    except Exception:  # noqa: BLE001
                        log.exception("usage listener failed")
            except Exception:  # noqa: BLE001 - the numbers stay pending; the worker goes on
                log.exception("could not write a request's usage down")
            finally:
                with self._done:
                    self._waiting -= 1
                    self._done.notify_all()

    def flush(self, timeout: float = FLUSH_WAIT_S) -> bool:
        """Wait (at most `timeout` seconds) until every record so far has been worked on; True if they have.
        From the worker itself (a listener reading the store) it doesn't wait. Never raises."""
        try:
            if threading.current_thread() is self._worker:
                return False
            with self._done:
                return self._done.wait_for(lambda: self._waiting == 0, timeout)
        except Exception:  # noqa: BLE001
            log.exception("could not wait for the usage file")
            return False

    def rows(self) -> list[Row]:
        """What was last read from the disk plus anything still waiting to be written there. Records already
        made are worked on first (for at most FLUSH_WAIT_S)."""
        self.flush()
        with self._lock:
            self._sync()
            return self._merged(self._rows)

    def add_listener(self, cb: Callable[[], None]) -> None:
        self._listeners.append(cb)

    def summary(self) -> dict:
        today = self._today()
        rows = self.rows()
        this = (today.year, today.month)
        last = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)

        def ym(r: Row) -> tuple[int, int]:
            return int(r.day[:4]), int(r.day[5:7])
        return {"lines": [
            _line("Today", [r for r in rows if r.day == today.isoformat()]),
            _line("This month", [r for r in rows if ym(r) == this]),
            _line("Last month", [r for r in rows if ym(r) == last]),
        ], "note": NOTE}


def _requests(n: int) -> str:
    return f"{n:,} request" if n == 1 else f"{n:,} requests"


def _line(label: str, rows: list[Row]) -> str:
    known = unknown = 0
    dollars = 0.0
    for r in rows:
        c = prices.cost(r)
        if c is None:
            unknown += r.requests
        else:
            known += r.requests
            dollars += c
    if known == 0 and unknown == 0:
        return f"{label}: no requests"
    if known == 0:
        return f"{label}: {_requests(unknown)} at an unknown price"
    amount = "under $0.01" if dollars < 0.005 else f"about ${dollars:,.2f}"
    text = f"{label}: {amount} ({_requests(known)})"
    if unknown:
        text += f", plus {unknown:,} at an unknown price"
    return text


def drain(store, timeout: float = FLUSH_WAIT_S) -> None:
    """Before the process ends: give a store's worker `timeout` seconds to write what it has. Anything that isn't
    a Usage (None in local mode, a test's mock brain) is skipped. Never raises."""
    if isinstance(store, Usage):
        store.flush(timeout)


# ---- from an SDK message or stream ----

def _record_message(store: Usage, requested_model: str, message) -> None:
    u = _get(message, "usage")
    if u is None:
        return
    answered = _get(message, "model")
    default = answered if isinstance(answered, str) and answered else requested_model
    iterations = _get(u, "iterations")
    attempts = []
    if isinstance(iterations, (list, tuple)):
        attempts = [i for i in iterations if _get(i, "type") in ("message", "fallback_message")]
    if any(_get(i, "type") == "fallback_message" for i in attempts):
        top_searches = counts(u)["web_searches"]
        for n, i in enumerate(attempts):
            c = counts(i)
            if n == len(attempts) - 1:  # the attempt that answered did the searching
                c["web_searches"] = max(c["web_searches"], top_searches)
            m = _get(i, "model")
            store._add(m if isinstance(m, str) and m else default, c)
        return
    store._add(default, counts(u))


def record_message(store: Usage | None, requested_model: str, message) -> None:
    """Count a finished (non-streamed) message. Never raises; no store means nothing is counted."""
    if store is None:
        return
    try:
        _record_message(store, requested_model, message)
    except Exception:  # noqa: BLE001
        log.exception("could not count a request")


def record_stream(store: Usage | None, requested_model: str, stream) -> None:
    """Count a stream however it ended: its snapshot has the full input and as much output as was reported."""
    if store is None:
        return
    try:
        snapshot = stream.current_message_snapshot
    except (AttributeError, AssertionError):
        return  # it failed before message_start: nothing was billed that we know of
    except Exception:  # noqa: BLE001
        log.exception("could not read a stream snapshot")
        return
    record_message(store, requested_model, snapshot)
