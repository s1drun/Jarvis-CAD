"""Notes: Jarvis writes, adds to and reads plain-text notes on the user's Desktop (never types into a window)."""
from __future__ import annotations

import logging
import re
import subprocess
import unicodedata
from collections.abc import Callable
from pathlib import Path

from jarvis.tools.outcome import Changed

NAMES = ("note",)
READ_CHARS = 1500

# Characters Windows refuses in a file name, plus every control character.
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# A run of dots, collapsed so that ".." can never survive into a name.
_DOTS = re.compile(r"\.{2,}")

# Words speech recognition puts in front of a name ("the document called the model boat").
_FILLER = {"the", "a", "an", "my", "our", "note", "notes", "document", "file", "called", "named"}


def _key(name: str) -> tuple[str, list[str]]:
    """Return (letters, digit runs) of a name. The digit runs are taken BEFORE punctuation goes, so 'v1.2' is
    ['1', '2'] and 'v12' is ['12']. The letters have case, accents, spaces, punctuation, digits and leading
    filler words removed, and a plural 's' dropped from words longer than three letters ('model boats' ->
    'modelboat'). A name of only filler or digits has no letters."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c))
    digits = re.findall(r"\d+", plain)
    words = re.findall(r"[^\W\d_]+", plain)
    while words and words[0] in _FILLER:
        words.pop(0)
    return "".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words), digits


def _notepad(path: Path) -> None:
    """Open the file in Notepad and hand straight back; we never wait for the window."""
    logging.getLogger(__name__).debug("Opening %s in Notepad", path)
    subprocess.Popen(["notepad.exe", str(path)])


def _desktop() -> Path:
    """Return the user's Desktop folder; asked for every time, because it can move."""
    from jarvis import winapi

    return winapi.desktop_folder()


def _clean(value: object) -> str:
    """Return a spoken value as a stripped string; a missing or None value becomes ""."""
    return "" if value is None else str(value).strip()


def safe_title(title: str | None) -> str:
    """Make a spoken title safe to use inside a file name; "Note" when nothing is left."""
    if not title:
        return "Note"
    name = _DOTS.sub(".", _UNSAFE.sub("", title)).strip(" .")
    name = name[:60].rstrip(" .")
    return name or "Note"


class Notes:
    """Makes new notes, adds lines to them and reads them back, all as plain text."""

    def __init__(
        self,
        folder: Callable[[], Path] = _desktop,
        open_file: Callable[[Path], None] = _notepad,
        place: Callable[[], str] = lambda: "on the desktop",
    ) -> None:
        self.folder = folder
        self.open_file = open_file
        self.place = place  # where the notes are, in words: asked for every time, like the folder
        self.last: Path | None = None  # the note made or added to last
        self.on_change: Callable[[], None] | None = None  # told after a note was written (the page's Notes view)

    def _changed(self) -> None:
        """Tell the listener a note was written; whatever it does, the order carries on."""
        if self.on_change is None:
            return
        try:
            self.on_change()
        except Exception:  # noqa: BLE001 - a broken listener must never spoil a note
            logging.getLogger(__name__).exception("the notes change listener failed")

    def run(self, args: dict) -> str:
        """Carry out the order in `args` (new, add or read) and return what Jarvis says."""
        action = _clean(args.get("action")).lower()
        title = _clean(args.get("title"))
        text = _clean(args.get("text"))
        folder = self.folder()  # the Desktop can move between two orders

        if action == "new":
            return self._new(folder, title, text)
        if action == "add":
            return self._add(folder, title, text)
        if action == "read":
            return self._read(folder, title)
        raise ValueError(
            "I can make a new note, add to one or read one, sir: new, add or read."
        )

    def _new(self, folder: Path, title: str, text: str) -> str:
        """Write a fresh note file, open it and report the name given to it."""
        if not text:
            raise ValueError("What should the note say, sir?")
        name = safe_title(title)
        path = folder / f"{name}.txt"
        spare = 2
        while path.exists():  # the user may already keep a note of that name
            path = folder / f"{name} ({spare}).txt"
            spare += 1
        with path.open("w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        self._changed()
        self.open_file(path)
        self.last = path
        return Changed(f"Made the note {path.stem} {self.place()} and opened it in Notepad.")

    def _add(self, folder: Path, title: str, text: str) -> str:
        """Put one more line at the end of a note and open it again. Only to plain UTF-8 text: adding UTF-8 to a
        UTF-16 or ANSI file would spoil the user's own file."""
        if not text:
            raise ValueError("What should the note say, sir?")
        path = self._find(folder, title)
        raw = path.read_bytes()
        try:
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                raise UnicodeDecodeError("utf-16", raw, 0, 2, "not UTF-8")
            body = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"I can't add to {path.stem}, sir: it's saved in a format I'd spoil. "
                             "Open it in Notepad and save it as UTF-8 first.") from None
        with path.open("a", encoding="utf-8") as handle:
            if body and not body.endswith("\n"):
                handle.write("\n")
            handle.write(text + "\n")
        self._changed()
        self.open_file(path)
        self.last = path
        return Changed(f"Added it to {path.stem}.")

    def _read(self, folder: Path, title: str) -> str:
        """Return a note's text, cut short with a count when it is very long."""
        path = self._find(folder, title)
        raw = path.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        text = raw.decode(encoding, errors="replace").strip()
        if len(text) <= READ_CHARS:
            return text
        head = text[:READ_CHARS]
        left = len(text) - len(head)
        return f"{head} … and {left} more characters."

    def _find(self, folder: Path, title: str) -> Path:
        """Return the note an order is about: by name, or the last one we touched."""
        if title:
            notes = [p for p in sorted(folder.glob("*.txt")) if p.is_file()]
            wanted = {title.casefold(), safe_title(title).casefold()}
            for path in notes:
                if path.stem.casefold() in wanted:
                    return path
            letters, digits = _key(title)
            if letters:  # a title of nothing but filler words or digits must never match everything
                same: list[Path] = []
                numbered: list[Path] = []  # said without a number, but kept with one
                for p in notes:
                    kept_letters, kept_digits = _key(p.stem)
                    if kept_letters != letters:
                        continue
                    if kept_digits == digits:
                        same.append(p)
                    elif not digits:
                        numbered.append(p)
                # Loose matching never lets one number stand for another ("part 2" is not "part 3", "v1.2" is not
                # "v12"), and a spelling that is merely close is not enough: "plan a" / "plan b" are two notes.
                # A name with no number only ever gets a question, never a guess, when numbered notes fit it.
                if len(same) == 1:
                    return same[0]
                if same:
                    raise ValueError(self._which(same))
                if len(numbered) > 1:
                    raise ValueError(self._which(numbered))
            raise ValueError(f"There's no note called {title} {self.place()}, sir.")
        if self.last is not None and self.last.parent == folder and self.last.exists():
            return self.last
        raise ValueError("Which note, sir? I haven't made one yet.")

    @staticmethod
    def _which(paths: list[Path]) -> str:
        """The reply when several notes fit the name equally well: name them, never guess."""
        names = [p.stem for p in paths[:4]]
        return f"Which note, sir: {' or '.join(names)}?"
