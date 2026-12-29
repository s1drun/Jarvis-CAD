"""Private chats and the log: while a private chat is open, or a turn that began in one is still running, a log line
keeps its fixed wording and loses everything else. What was said can sit in any line's values ("request: %s", a
tool's failure, an error's own text), so none of them is written: numbers stay (a count or a time says nothing of the
chat), every other value becomes PLACEHOLDER, and an error keeps its kind and the lines of code it passed through,
never its message.

`Scrub` is the filter on the log file's handler (see `__main__.setup_logging`); the chat store is added to SOURCES
when Jarvis starts, and a turn holds the scrub on with `hold()` until it is over, however the chat ended meanwhile.
Standard library only."""
from __future__ import annotations

import copy
import logging
import threading
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager

PLACEHOLDER = "[private chat]"

SOURCES: list[Callable[[], bool]] = []  # each says whether a private chat is open now (the running Jarvis's store)
_holds = 0
_lock = threading.Lock()


def watch(source: Callable[[], bool]) -> None:
    """The running Jarvis's chat store: `source()` says whether its private chat is open. One Jarvis per process."""
    SOURCES[:] = [source]


@contextmanager
def hold() -> Iterator[None]:
    """Keep the scrub on inside the block: a turn that began in a private chat, until its last line is logged."""
    global _holds
    with _lock:
        _holds += 1
    try:
        yield
    finally:
        with _lock:
            _holds -= 1


def held() -> bool:
    return _holds > 0


def _safe(value):
    """A value as it may be logged while a chat is private: numbers and None as they are, anything else hidden."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return PLACEHOLDER


class Scrub(logging.Filter):
    """On a handler: while a private chat is open or held, the handler gets a copy of the record with its values
    hidden. The record itself is left alone, so another handler (a test's, a console's) sees it as it was."""

    def __init__(self, sources: list[Callable[[], bool]] | None = None):
        super().__init__()
        self.sources = SOURCES if sources is None else sources

    def active(self) -> bool:
        if held():
            return True
        for source in list(self.sources):
            try:
                if source():
                    return True
            except Exception:  # noqa: BLE001 - a source that cannot answer must not hide the log for good, or break it
                continue
        return False

    def filter(self, record: logging.LogRecord):
        if not self.active():
            return True
        clean = copy.copy(record)
        if not isinstance(record.msg, str):  # an object logged as it is: its text is a value too
            clean.msg, clean.args = PLACEHOLDER, None
            args = None
        else:
            args = record.args
        if isinstance(args, dict):
            clean.args = {k: _safe(v) for k, v in args.items()}
        elif isinstance(args, tuple):
            clean.args = tuple(_safe(v) for v in args)
        elif args:
            clean.args = (_safe(args),)
        try:
            clean.getMessage()
        except Exception:  # noqa: BLE001 - a "%d" given the placeholder: the wording alone
            clean.args = None
        if record.exc_info:
            kind, _, tb = record.exc_info if isinstance(record.exc_info, tuple) else (None, None, None)
            where = "".join(traceback.format_tb(tb)) if tb is not None else ""
            name = getattr(kind, "__name__", "Exception")
            clean.exc_info = None
            clean.exc_text = f"{where}{name}: {PLACEHOLDER}".rstrip()
        elif record.exc_text:
            clean.exc_text = PLACEHOLDER
        if record.stack_info:
            clean.stack_info = None
        return clean
