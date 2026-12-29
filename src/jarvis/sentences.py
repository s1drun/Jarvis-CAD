"""Splits streamed text into complete, speakable sentences, and a guide's body into text for the page."""

from __future__ import annotations

import re
from collections.abc import Iterable

# What the model writes on a line of its own between the sentence it says and a guide: everything after it is shown
# on the page and never spoken (see the guide rule in jarvis.persona).
PAGE_MARK = "[page]"
# The mark as a model may write it ("[ page ]", "[**page**]", "\\[page\\]") with the signs it may put round it; it
# counts once what follows it has come (the end of its line, or the guide's first character), so signs cut off by
# the stream are never taken for the guide.
_TAG = r"\\?\[[ \t*_]*/?[ \t]*page[ \t*_]*\\?\]"
_BEFORE, _AFTER = r"""[ \t*_"'(<-]*""", r"""[ \t*_"')>.:]*"""
_MARK = re.compile(_BEFORE + _TAG + _AFTER + r"""(?:\n|(?=[^ \t*_"')>.:\n]))""", re.I)
_MARK_LAST = re.compile(_BEFORE + _TAG + _AFTER + "$", re.I)  # ... or the reply ended with it
_MARK_LINE = re.compile(r"\W*" + _TAG + r"\W*$", re.I)  # a second or closing mark on a line of the guide
_FENCE = re.compile(r"\s*(?:```|~~~)[\w+-]*\s*$")  # a code fence's line: the command inside it stays
_RULE = re.compile(r"\s*(?:[-*_=]\s*){3,}$")  # a line of only dashes or stars


class PageText(str):
    """A piece of an answer that is shown and kept but never spoken: whole lines of a guide, line ends included."""


def shown(parts: Iterable[str], mark: bool = False) -> str:
    """An answer as it is read: the spoken sentences in a row, page text with its own lines, a blank line between
    the two. `mark`: as the model wrote it, with the mark's line in place of that blank line (what a chat keeps, so
    the model reads its own format back)."""
    text, page = "", False
    for part in parts:
        if isinstance(part, PageText):
            if not page:
                text = text.rstrip() + (f"\n{PAGE_MARK}\n" if mark else "\n\n" if text else "")
            text += part
            page = True
        else:
            text = (text.rstrip() + "\n\n" if page else text + " " if text else "") + part
            page = False
    return text.strip()


def _speakable(sentence: str) -> bool:
    """Not empty, and not only signs (a "---" line before the mark, a bracket left of it): nothing to say."""
    return bool(sentence) and (any(c.isalnum() for c in sentence) or not set(sentence) & set("-=~()<>[]\"'|\\/"))


class SentenceSplitter:
    """Buffers streamed text and emits complete, speakable sentences; after the page mark, whole lines as PageText."""

    _ABBREV = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|e\.g|i\.e)\.)$", re.I)

    _CLAUSE_MIN_WORDS = 4

    def __init__(self, clause_first: bool = False) -> None:
        """`clause_first`: the first chunk this splitter emits may end at a clause (a comma, semicolon or colon
        followed by a space and a whole next word that is not "sir", after at least four words), so the voice starts sooner. Every later chunk is a whole
        sentence. The caller sets it only for the first chunk spoken in a turn."""
        self.buf = ""
        self._clause_first = clause_first
        self.page = False  # the page mark has come: the rest of this reply is page text
        self._page_begun = False  # ... and its first line with words has been emitted
        self._blank = False  # the last page line emitted was a blank one

    @staticmethod
    def _clean(s: str) -> str:
        s = re.sub(r"[*_`#>]+", "", s)
        return re.sub(r"\s+", " ", s).strip()

    @staticmethod
    def _clean_line(line: str) -> str | None:
        """A guide's line as plain text (the page shows no markdown); None for a line that held only signs."""
        if _MARK_LINE.match(line) or _FENCE.match(line) or _RULE.match(line):
            return None
        if line.strip() and not line.strip("*_#` \t\r"):
            return None
        clean = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"\1", line.rstrip())  # bold; a lone * or __ is left (a command)
        clean = re.sub(r"`([^`\n]+)`", r"\1", clean)
        clean = re.sub(r"^(\s*)#{1,6}\s+(?=\S)", r"\1", clean)  # a heading's signs; "#!/bin/bash" has no space
        clean = re.sub(r"^(\s*)[*\u2022]\s+", r"\1- ", clean)
        return clean.rstrip()

    def _page_lines(self, last: bool = False) -> list[str]:
        """The whole lines waiting in the buffer (`last`: and what is left of the final one) as one PageText."""
        lines = self.buf.split("\n")
        self.buf = "" if last else lines.pop()
        out = ""
        for i, line in enumerate(lines):
            clean = self._clean_line(line)
            if clean is None or (not clean and (self._blank or not self._page_begun)):
                continue  # only signs, a second blank line in a row, or a blank line before the guide begins
            self._blank, self._page_begun = not clean, True
            out += clean + ("" if last and i == len(lines) - 1 else "\n")
        return [PageText(out)] if out else []

    def feed(self, text: str) -> list[str]:
        self.buf += text
        if self.page:
            return self._page_lines()
        mark = _MARK.search(self.buf)
        if mark:
            rest = self.buf[mark.end():]
            self.buf = self.buf[:mark.start()]
            out = self._sentences() + self.flush()
            self.page, self.buf = True, rest
            return out + self._page_lines()
        return self._sentences()

    def _sentences(self) -> list[str]:
        out: list[str] = []
        start = 0
        for m in re.finditer(r"[.!?]+(?=\s)|\n+|[,;:](?=\s+(?!sir\b)\S+\s)", self.buf):
            candidate = self.buf[start:m.end()]
            if m.group()[0] in ",;:":
                # a clause end only counts for the very first chunk, and only once it is long enough to sound right
                if not self._clause_first or len(self._clean(candidate).split()) < self._CLAUSE_MIN_WORDS:
                    continue
            elif self._ABBREV.search(candidate.rstrip()):
                continue
            sentence = self._clean(candidate)
            if _speakable(sentence):
                out.append(sentence)
                self._clause_first = False
            start = m.end()
        self.buf = self.buf[start:]
        return out

    def flush(self) -> list[str]:
        if self.page:
            return self._page_lines(last=True)
        sentence = self._clean(_MARK_LAST.sub("", self.buf))
        self.buf = ""
        if not _speakable(sentence):
            return []
        self._clause_first = False
        return [sentence]
