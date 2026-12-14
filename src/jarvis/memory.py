"""Long-term memory: what the user asked Jarvis to remember, in their own words, kept in a JSON file.

Every memory goes into the system prompt (a person's list stays short), so Jarvis knows it in every conversation,
with Claude or the local model. The web page shows the list and deletes from it."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)

MAX_ITEMS = 300
MAX_CHARS = 200
EMPTY = "What should I remember? Ask the user."
TOO_LONG = "That's too long to remember: put it in one short sentence."
SECRET = "I don't keep passwords, PINs or codes: a memory file isn't the place for them."
FULL = f"I can remember {MAX_ITEMS} things at most: forget some first."
DUPLICATE = "I already remember that."
# Never kept, whatever the AI was told: a memory file is plain text, and Claude gets it in every request.
_SECRET = re.compile(r"\b(?:passwords?(?! managers?\b)|passcodes?|passphrases?|cvv|cvc|security codes?"
                     r"|social security|ssn|wi-?fi (?:key|password))\b", re.I)
# A code word next to digits ("the alarm code is 4521"), but not a postcode or an area code.
_CODE_WORD = re.compile(r"\b(?<!zip )(?<!post )(?<!postal )(?<!area )(?<!country )(?<!promo )(?<!error )"
                        r"(?:codes?|pins?|combinations?|combos?)\b", re.I)
_CODE_DIGITS = re.compile(r"\d{3,}|\d+(?:[\s-]+\d+){2,}")  # "4521", "12 34 56"
_CARD_NUMBER = re.compile(r"(?:\d[\s-]?){15,}")
# Words that say nothing about which memory is meant ("that I like sushi" must not find "I like jazz").
_FILLER = {"the", "my", "a", "an", "is", "are", "was", "were", "be", "been", "am", "i", "me", "we", "us", "our",
           "you", "your", "he", "she", "him", "her", "his", "they", "them", "their", "it", "its", "to", "of",
           "in", "on", "at", "for", "with", "from", "by", "as", "and", "or", "but", "so", "not", "no", "don", "t",
           "s", "do", "does", "did", "have", "has", "had", "like", "likes", "called", "that", "this", "these",
           "those", "thing", "things", "stuff", "bit", "part", "fact", "about", "what", "which", "who", "one",
           "all", "remember", "remembered", "forget", "please", "name", "said", "say", "told", "tell",
           "mentioned", "just", "also", "too", "really", "very"}


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    created: float  # epoch seconds
    source: str = ""  # "auto": Jarvis saved it by himself from a chat; "": the user said or wrote it

    def to_dict(self) -> dict:
        return asdict(self)


class Memory:
    """Thread-safe; every change is saved, then listeners are told."""

    def __init__(self, path: Path | None, clock: Callable[[], float] = time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self._lock = threading.Lock()
        self._facts: list[Fact] = self._load()  # oldest first
        self._listeners: list[Callable[[], None]] = []
        self.forgotten = 0  # goes up whenever something is forgotten: the brain then starts a new conversation
        self.version = 0  # goes up with every change: the brain then rebuilds its system prompt

    # --- changes ------------------------------------------------------------------------
    def add(self, text: str, source: str = "") -> Fact:
        """Remember `text`. ValueError (a sentence for the AI or to say) if it can't or shouldn't be kept."""
        text = _cleaned(text)
        with self._lock:
            same = next((f for f in self._facts if f.text.lower() == text.lower()), None)
            if same is not None:
                return same
            if len(self._facts) >= MAX_ITEMS:
                raise ValueError(FULL)
            fact = Fact(uuid4().hex[:8], text, self.clock(), source)
            self._facts.append(fact)
            self.version += 1
            self._save()
        self._tell()
        return fact

    def edit(self, fact_id: str, text: str) -> Fact | None:
        """Change the wording of a memory, keeping its id, its day and its place. None if it is gone; ValueError
        for the same refusals as `add`, and DUPLICATE if another memory already says that."""
        text = _cleaned(text)
        with self._lock:
            index = next((i for i, f in enumerate(self._facts) if f.id == fact_id), None)
            if index is None:
                return None
            fact = self._facts[index]
            if any(f.id != fact_id and f.text.lower() == text.lower() for f in self._facts):
                raise ValueError(DUPLICATE)
            if text == fact.text:
                return fact
            fact = Fact(fact.id, text, fact.created)  # the user's own wording: no "auto" mark
            self._facts[index] = fact
            self.forgotten += 1  # the old wording must leave the conversation and the prompt, as a forget does
            self.version += 1
            self._save()
        self._tell()
        return fact

    def replace(self, fact_id: str, text: str) -> tuple[Fact, Fact] | None:
        """Jarvis updates a memory by himself: the new wording keeps the id and the day and is marked "auto".
        Returns (new, old); None if it is gone; ValueError for the refusals `edit` has."""
        text = _cleaned(text)
        with self._lock:
            index = next((i for i, f in enumerate(self._facts) if f.id == fact_id), None)
            if index is None:
                return None
            old = self._facts[index]
            if any(f.id != fact_id and f.text.lower() == text.lower() for f in self._facts):
                raise ValueError(DUPLICATE)
            if text == old.text:
                return old, old
            new = Fact(old.id, text, old.created, "auto")
            self._facts[index] = new
            self.forgotten += 1
            self.version += 1
            self._save()
        self._tell()
        return new, old

    def forget(self, fact_id: str) -> Fact | None:
        with self._lock:
            found = next((f for f in self._facts if f.id == fact_id), None)
            if found is not None:
                self._facts.remove(found)
                self.forgotten += 1
                self.version += 1
                self._save()
        if found is not None:
            self._tell()
        return found

    def clear(self) -> int:
        with self._lock:
            n = len(self._facts)
            if n:
                self._facts = []
                self.forgotten += 1
                self.version += 1
                self._save()
        if n:
            self._tell()
        return n

    # --- reading ------------------------------------------------------------------------
    def items(self) -> list[Fact]:
        """Newest first."""
        with self._lock:
            return list(reversed(self._facts))

    def find(self, which: str) -> list[Fact]:
        """The memories `which` most likely means ("my sister's name", "the coffee thing"): those sharing the most
        of its words, and only if they share more than half of them (forgetting can't be undone)."""
        words = _words(which) - _FILLER
        if not words:
            return []
        scored = [(len(words & _words(f.text)), f) for f in self.items()]
        best = max((s for s, _ in scored), default=0)
        if best * 2 <= len(words):
            return []
        return [f for s, f in scored if s == best]

    def prompt_lines(self, max_chars: int) -> list[str]:
        """The newest memories that fit in `max_chars`, in the order they were said, each with the day it was said
        ("[4 Dec 2026] my dentist appointment is tomorrow at 10")."""
        lines, used = [], 0
        for fact in self.items():
            try:
                day = datetime.fromtimestamp(fact.created)
                line = f"[{day.day} {day:%b %Y}] {fact.text}"
            except (OSError, OverflowError, ValueError):  # a hand-edited 'created' that is no date: leave the day out
                line = fact.text
            used += len(line) + 3  # "- " and a newline
            if used > max_chars:
                break
            lines.append(line)
        return lines[::-1]

    def snapshot(self) -> dict:
        """For the interface."""
        return {"items": [f.to_dict() for f in self.items()]}

    def add_listener(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    # --- inside -------------------------------------------------------------------------
    def _tell(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:  # noqa: BLE001
                log.exception("memory listener failed")

    def _load(self) -> list[Fact]:
        if not self.path or not self.path.exists():
            return []
        try:
            text = self.path.read_text(encoding="utf-8-sig")  # a byte order mark, if an editor added one
            data = json.loads(text)
            entries = data.get("items") if isinstance(data, dict) else None
            if not isinstance(entries, list):
                raise ValueError("no item list")
        except OSError as e:
            log.warning("could not read the memory file: %s", e)
            return []
        except ValueError as e:  # a hand edit with a stray comma, or not saved as UTF-8: keep it, don't overwrite it
            aside = self.path.with_name(self.path.name + ".bad")
            try:
                os.replace(self.path, aside)
                log.warning("memory file can't be read (%s); moved it to %s", e, aside)
            except OSError as e2:
                log.warning("memory file can't be read (%s) or moved aside (%s)", e, e2)
            return []
        facts = []
        for e in entries:
            try:
                text, created = e["text"], e["created"]
                if not isinstance(text, str) or not text or isinstance(created, bool) or \
                        not isinstance(created, (int, float)):
                    raise ValueError("bad fields")
                source = e.get("source", "")
                facts.append(Fact(str(e["id"]), text, float(created), source if isinstance(source, str) else ""))
            except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
                log.warning("skipping a bad memory: %r", e)
        return sorted(facts, key=lambda f: f.created)

    def _save(self) -> None:
        """Called with the lock held. Written to a temporary file and flushed to the disk before it replaces the
        old one, so neither a crash nor a power cut leaves half a file."""
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as out:
                out.write(json.dumps({"items": [f.to_dict() for f in self._facts]}, ensure_ascii=False))
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("could not save memory: %s", e)


def _cleaned(text: str) -> str:
    """`text` with its spaces collapsed and its ends trimmed; ValueError if it is empty, too long or a secret."""
    text = " ".join((text or "").split()).strip(" .!")
    if not text:
        raise ValueError(EMPTY)
    if len(text) > MAX_CHARS:
        raise ValueError(TOO_LONG)
    if _is_secret(text):
        raise ValueError(SECRET)
    return text


def is_secret(text: str) -> bool:
    """A password, PIN, code or card number: never written down (memory, a project's record)."""
    return bool(_SECRET.search(text) or _CARD_NUMBER.search(text)
                or (_CODE_WORD.search(text) and _CODE_DIGITS.search(text)))


_is_secret = is_secret  # the old private name


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))
