"""Reading the millimetres the model sends, and saying them back."""

from __future__ import annotations

import re

from jarvis.cad.geometry import CadError

MAX_MM = 5000.0  # nothing a student builds is longer than five metres; more is a misheard number
_NONE = {"", "null", "none"}


def present(value) -> bool:
    return value is not None and str(value).strip().lower() not in _NONE


def number(args: dict, key: str, label: str, positive: bool = True, default: float | None = None) -> float:
    """A millimetre value from the model: a number or a numeric string. Above zero unless positive is False."""
    value = args.get(key)
    if not present(value):
        if default is not None:
            return default
        raise CadError(f"How big is the {label}, sir?")
    if isinstance(value, bool):
        raise CadError(f"The {label} needs to be a number, sir.")
    if isinstance(value, str):
        m = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*(?:mm|millimet\w+)?\s*", value, re.I)
        if not m:
            raise CadError(f"I couldn't read the {label} as a number of millimetres, sir.")
        value = float(m.group(1).replace(",", "."))
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise CadError(f"I couldn't read the {label} as a number of millimetres, sir.") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise CadError(f"The {label} needs to be a real number, sir.")
    if positive and v <= 0:
        raise CadError(f"The {label} has to be more than zero, sir.")
    if abs(v) > MAX_MM:
        raise CadError(f"A {label} of {mm_text(v)} mm is more than I'll build, sir; "
                       f"the limit is {mm_text(MAX_MM)} mm.")
    return v


def mm_text(v: float) -> str:
    return f"{round(v, 3):g}"


def to_m(mm: float) -> float:
    return round(mm / 1000.0, 9)  # no 0.008400000000000001 m
