"""The memory tools: remember and forget (for the AI), and list_memories (a keyword command)."""

from __future__ import annotations

import re

from jarvis.memory import Memory
from jarvis.tools.outcome import Changed

NAMES = ("remember", "forget", "list_memories")
LIST_MAX = 5  # say at most this many; the page shows them all
PAGE = "under Memory in the page's settings"
_EVERYTHING = re.compile(r"^(?:all|everything|every ?thing|all of (?:it|them))\b", re.I)
# "Everything about my sister" names one subject, not everything. It starts like _EVERYTHING and its first
# "about" leads to something other than the user himself ("everything about me" is still everything).
_ABOUT = re.compile(r"^(?:all|everything|every ?thing)\b(?:(?!\babout\b).)*\babout\s+"
                    r"(?!(?:me|myself|us|it|that|this|them|all|everything)\b)(?P<subject>.+)", re.I)


def run(m: Memory, name: str, args: dict) -> str:
    """Call a memory tool with what the AI sent (a small local model may send extra or missing keys)."""
    a = args if isinstance(args, dict) else {}
    if name == "remember":
        return remember(m, str(a.get("fact") or ""))
    if name == "forget":
        return forget(m, str(a.get("which") or ""))
    if name == "list_memories":
        return list_memories(m)
    raise KeyError(name)


def remember(m: Memory, fact: str) -> str:
    before = len(m.items())
    m.add(fact)
    return Changed("I'll remember that") if len(m.items()) > before else "I already remember that"


def forget(m: Memory, which: str) -> str:
    if not m.items():
        return "There's nothing in my memory"
    which = which.strip()
    about = _ABOUT.match(which)
    if about:
        which = about.group("subject")
    elif _EVERYTHING.match(which):
        return f"To forget everything, use Forget everything {PAGE}"  # a misheard phrase must not wipe it all
    found = m.find(which) or _said_outright(m, which)
    if not found:
        return "I don't remember anything like that"
    if len(found) > 1:
        names = [f"'{f.text}'" for f in sorted(found, key=lambda f: f.text)[:3]]
        return f"Which one: {', '.join(names[:-1])}, or {names[-1]}?"
    m.forget(found[0].id)
    return Changed(f"Forgotten: {found[0].text}")


def _said_outright(m: Memory, which: str) -> list:
    """The memories with the phrase `which` (two words or more) in them word for word. This is for "my name":
    Memory.find takes each of its words for filler and finds nothing, yet 'my name is Alex' says it outright."""
    words = re.findall(r"[\w']+", which)
    if len(words) < 2:
        return []
    phrase = re.compile(r"(?<!\w)" + r"\W+".join(re.escape(w) for w in words) + r"(?!\w)", re.I)
    return [f for f in m.items() if phrase.search(f.text)]


def list_memories(m: Memory) -> str:
    facts = m.items()
    if not facts:
        return "I don't remember anything about you yet. Say 'remember that' and tell me something"
    if len(facts) == 1:
        return f"I remember one thing: {facts[0].text}"
    latest = [f.text for f in facts[:LIST_MAX]]
    line = f"I remember {len(facts)} things. The latest: {'; '.join(latest[:-1])}; and {latest[-1]}"
    return line + (f". The rest are {PAGE}" if len(facts) > LIST_MAX else "")
