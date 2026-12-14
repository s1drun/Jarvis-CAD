"""The timer and reminder tools: what the AI (or a keyword command) asks for, answered in speakable sentences."""

from __future__ import annotations

import re

from jarvis.reminders import Item, Reminders, resolve_due, say_clock, say_duration, say_when
from jarvis.tools.outcome import Changed

LIST_MAX = 5  # say at most this many; the interface shows them all
_JUST_THAT = {"the", "my", "that", "this", "it", "one", "timer", "reminder"}
NAMES = ("set_timer", "set_reminder", "list_reminders", "cancel_reminder", "snooze_reminder")
_AMOUNT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*$", re.I)


def run(r: Reminders, name: str, args: dict) -> str:
    """Call a timer tool with what the AI sent. A small local model isn't held to the schema (Ollama doesn't
    enforce it): missing and extra keys, and numbers written as text, are taken in their stride."""
    a = args if isinstance(args, dict) else {}
    if name == "set_timer":
        minutes = _minutes(a.get("minutes"))
        if minutes is None:
            raise ValueError("How long should the timer run? Ask the user.")
        return set_timer(r, minutes, _text(a.get("label")))
    if name == "set_reminder":
        at = _text(a.get("at"))
        in_minutes = _minutes(a.get("in_minutes"))
        if at and not in_minutes:
            in_minutes = None  # "in_minutes": 0 next to a time means "not given"
        return set_reminder(r, _text(a.get("text")) or "", in_minutes, at, _text(a.get("period")),
                            _text(a.get("date")))
    if name == "list_reminders":
        return list_reminders(r)
    if name == "cancel_reminder":
        return cancel_reminder(r, _text(a.get("which")) or "")
    if name == "snooze_reminder":
        return snooze(r, _minutes(a.get("minutes")))
    raise KeyError(name)


def _minutes(value) -> float | None:
    """Minutes from 10, "10", "10 minutes", "90 seconds" or "2 hours"; None if not given."""
    if value is None or isinstance(value, bool) or _text(value) is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = _AMOUNT.match(str(value))
    unit = m.group(2).lower() if m else ""
    scale = {"": 1.0, "m": 1.0, "s": 1 / 60, "h": 60.0}.get(unit[:1])
    if not m or scale is None:
        raise ValueError(f"Couldn't read the minutes {value!r}: pass a number.")
    return float(m.group(1)) * scale


def _text(value) -> str | None:
    """A string argument, or None for nothing ("", "null" and "none" included: small models write those)."""
    if value is None:
        return None
    text = str(value).strip()
    return None if text.lower() in ("", "null", "none") else text


def set_timer(r: Reminders, minutes: float, label: str | None) -> str:
    item = r.add_timer(float(minutes) * 60, label)
    what = f"{_capital(name(item))}" if item.text else "Timer"
    return Changed(f"{what} set for {say_duration(item.seconds)}")


def set_reminder(r: Reminders, text: str, in_minutes: float | None = None, at: str | None = None,
                 period: str | None = None, date: str | None = None) -> str:
    now = r.clock()
    item = r.add_reminder(text, resolve_due(now, in_minutes=in_minutes, at=at, period=period, date=date))
    return Changed(f"Reminder set for {say_when(item.due, now)}, in {say_duration(item.due - now)}: {item.text}")


def list_reminders(r: Reminders) -> str:
    now = r.clock()
    items = r.items()
    if not items:
        return f"No timers or reminders are running. It's {say_clock(now)}."
    lines = [f"It's {say_clock(now)}."]
    for item in items[:LIST_MAX]:
        if item.kind == "timer":
            lines.append(f"{_capital(name(item))}: {say_duration(max(0.0, item.due - now))} left.")
        else:
            lines.append(f"Reminder at {say_when(item.due, now)} to {item.text}.")
    if len(items) > LIST_MAX:
        lines.append(f"And {len(items) - LIST_MAX} more.")
    return " ".join(lines)


def cancel_reminder(r: Reminders, which: str) -> str:
    words = re.findall(r"[a-z]+", which.lower())
    if set(words) <= _JUST_THAT:  # "stop the timer" just after one went off: that one, not another
        kind = next((k for k in ("timer", "reminder") if k in words), None)
        fired = r.just_fired(kind)
        if fired:
            line = f"{_capital(name(fired[-1], the=True))} has already gone off"
            still = [i for i in r.items() if kind is None or i.kind == kind]
            if still:
                line += f". {_capital(_list(still, 'and'))} {'is' if len(still) == 1 else 'are'} still running"
            return line
    running = r.items()
    if not running:
        return "There's nothing to cancel"
    found, everything = r.find(which)
    if not found:
        return f"There's no timer or reminder like that. Running: {_list(running, 'and')}."
    if len(found) > 1 and not everything:
        return f"Which one: {_list(found, 'or')}?"
    for item in found:
        r.cancel(item.id)
    if len(found) == 1:
        return Changed(f"Cancelled {name(found[0], the=True)}")
    counts = [_count(sum(i.kind == kind for i in found), kind) for kind in ("timer", "reminder")]
    return Changed("Cancelled " + " and ".join(c for c in counts if c))


def snooze(r: Reminders, minutes: float | None = None) -> str:
    minutes = minutes or 10
    if not r.snooze(minutes):
        return "There's nothing to snooze"
    return Changed(f"Snoozed for {say_duration(minutes * 60)}")


def name(item: Item, the: bool = False) -> str:
    """'pasta timer', 'timer for 5 minutes', 'reminder to call mum' (with `the` in front if asked)."""
    if item.kind == "timer":
        label = item.text.removesuffix(" timer").removesuffix(" Timer")
        text = f"{label} timer" if label else f"timer for {say_duration(item.seconds)}"
    else:
        text = f"reminder to {item.text}"
    return f"the {text}" if the else text


def _list(items: list[Item], joiner: str) -> str:
    names = [name(i, the=True) for i in items[:LIST_MAX]]
    if len(items) > LIST_MAX:
        names.append(f"{len(items) - LIST_MAX} more")
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])}, {joiner} {names[-1]}"


def _count(n: int, kind: str) -> str:
    return "" if n == 0 else f"1 {kind}" if n == 1 else f"{n} {kind}s"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
