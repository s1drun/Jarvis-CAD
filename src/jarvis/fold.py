"""Folding a project's older exchanges into its written record.

The record is bounded text under fixed headings. A fold asks the model of the turn's mode for a new record from the
old one and the oldest exchanges; `fit_record` then drops plain credential lines and fits it to the size limit by
dropping whole oldest lines, never cutting one in the middle.

The record is mostly measurements (CAD), so the credential rule is far narrower than `memory.is_secret` (which
`remember` uses): no digit-run or "code word plus digits" guess, only a credential word with its value or a key
that looks like one. "hinge pin 6 mm" or "frames at 100 200 300 400 500 600 mm" always stay.
"""

from __future__ import annotations

import re

RECORD_CHARS = 4000
SUMMARY_CHARS = 6000
FOLD_MAX_TOKENS = 2048
# A credential word, then its value: "the Wi-Fi password is hunter2", "API key: ...", "the alarm code is 4521".
_VALUE = r"(?:\s+(?:for|to|of)\s+[^:=]{1,40}?)?\s*(?:\bis\b|\bwas\b|:|=)\s*\S"
_CREDENTIAL = re.compile(
    r"\b(?:passwords?|passwd|passphrases?|passcodes?"
    r"|(?:api|secret|private|access|licen[cs]e)[ _-]?keys?"
    r"|(?:api|access|auth|bearer|refresh)[ _-]?tokens?"
    r"|(?:door|alarm|gate|garage|shed|safe|lock|locker|entry|access|security|wi-?fi|pin) codes?"
    r"|pin numbers?|cvv|cvc)\b" + _VALUE, re.I)
_PIN = re.compile(r"\bPINs?\b" + _VALUE)  # the acronym only: "the hinge pin is 6 mm" is a part
# Keys that look like keys, whatever the words around them.
_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b"
                  r"|\bxox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def is_credential(line: str) -> bool:
    """A line that plainly holds a credential: never written into a record. Measurements never count."""
    return bool(_CREDENTIAL.search(line) or _PIN.search(line) or _KEY.search(line))


HEADINGS = ("What it is:", "Decided:", "Measurements:", "Built:", "Open:")

FOLD_PROMPT = (
    'You keep the written record of the user\'s project "{name}" for Jarvis, their voice assistant. You get the '
    "record so far and some older exchanges between the user and Jarvis. Write the new record: everything in the old "
    "record that still holds, plus what the exchanges add. Keep what the project is, what was decided and why, "
    "measurements and numbers with their units, what was built or made, and what is still open. Leave out small talk "
    "and greetings. When something was changed later, keep only the newer value. Use exactly these headings, each on "
    'its own line, with short lines starting "- " under them, newest last: What it is: / Decided: / Measurements: / '
    "Built: / Open:. Never write passwords, PIN numbers, door or alarm codes, keys or tokens; always keep every "
    "measurement, count and part number. Stay under {limit} characters: when it would be longer, "
    "condense the oldest detail into fewer words; never stop in the middle of a sentence. Answer with the record only."
)


def fold_input(record: str, exchanges: list[dict]) -> str:
    """The one user message of a fold: the record so far, then the exchanges to fold in, oldest first."""
    pairs = "\n".join(f"User: {e.get('user', '')}\nJarvis: {e.get('jarvis', '')}" for e in exchanges)
    return ("The record so far:\n" + (record.strip() or "(empty: the project is new)")
            + "\n\nOlder exchanges to fold in, oldest first:\n" + pairs)


def _heading(line: str) -> bool:
    return line.strip().strip("*#").strip() in HEADINGS


def fit_record(text: str, limit: int = RECORD_CHARS) -> str:
    """The record as it may be kept: no credential lines, at most `limit` characters, only whole lines."""
    lines = [line for line in (text or "").strip().splitlines() if not is_credential(line)]

    def size() -> int:
        return len("\n".join(lines))

    while size() > limit:
        # the heading with the most detail under it gives up its oldest (first) line
        best, best_count, i = None, 0, 0
        while i < len(lines):
            if _heading(lines[i]):
                j = i + 1
                while j < len(lines) and not _heading(lines[j]):
                    j += 1
                if j - i - 1 > best_count:
                    best, best_count = i + 1, j - i - 1
                i = j
            else:
                i += 1
        if best is not None:
            del lines[best]
            continue
        loose = next((k for k, line in enumerate(lines) if not _heading(line)), None)
        if loose is not None:
            del lines[loose]
            continue
        break
    while size() > limit and lines:  # only empty headings are left
        del lines[0]
    return "\n".join(lines).strip()


SUMMARY_PROMPT = (
    "You keep a running summary of one conversation between the user and Jarvis, their voice assistant. You get the "
    "summary so far and the next older exchanges. Write the new summary: what was asked, decided, found out and "
    'promised, with names, numbers and dates, newest last, as short lines starting "- ". Leave out greetings and '
    "small talk. Never write passwords, PIN numbers, codes, keys or tokens. Stay under {limit} characters; never stop "
    "in the middle of a sentence. Answer with the summary only."
)


def summary_input(summary: str, exchanges: list[dict]) -> str:
    """The one user message of a chat summary: the summary so far, then the exchanges to add, oldest first."""
    pairs = "\n".join(f"User: {e.get('user', '')}\nJarvis: {e.get('jarvis', '')}" for e in exchanges)
    return ("The summary so far:\n" + (summary.strip() or "(empty: this is the start of the chat)")
            + "\n\nNext older exchanges to add, oldest first:\n" + pairs)


def fit_summary(text: str, limit: int = SUMMARY_CHARS) -> str:
    """The summary as it may be kept: no credential lines, at most `limit` characters, only whole lines (the oldest,
    at the top, go first)."""
    lines = [line for line in (text or "").strip().splitlines() if line.strip() and not is_credential(line)]
    while lines and len("\n".join(lines)) > limit:
        del lines[0]
    return "\n".join(lines).strip()
