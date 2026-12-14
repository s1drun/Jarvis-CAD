"""Splits streamed text into complete, speakable sentences."""

from __future__ import annotations

import re


class SentenceSplitter:
    """Buffers streamed text and emits complete, speakable sentences."""

    _ABBREV = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|e\.g|i\.e)\.)$", re.I)

    _CLAUSE_MIN_WORDS = 4

    def __init__(self, clause_first: bool = False) -> None:
        """`clause_first`: the first chunk this splitter emits may end at a clause (a comma, semicolon or colon
        followed by a space and a whole next word that is not "sir", after at least four words), so the voice starts sooner. Every later chunk is a whole
        sentence. The caller sets it only for the first chunk spoken in a turn."""
        self.buf = ""
        self._clause_first = clause_first

    @staticmethod
    def _clean(s: str) -> str:
        s = re.sub(r"[*_`#>]+", "", s)
        return re.sub(r"\s+", " ", s).strip()

    def feed(self, text: str) -> list[str]:
        self.buf += text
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
            if sentence:
                out.append(sentence)
                self._clause_first = False
            start = m.end()
        self.buf = self.buf[start:]
        return out

    def flush(self) -> list[str]:
        sentence = self._clean(self.buf)
        self.buf = ""
        if sentence:
            self._clause_first = False
        return [sentence] if sentence else []
