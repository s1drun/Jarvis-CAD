"""The PC tools: programs, websites, the PC's volume, media keys and the lock screen (rules in jarvis.pc)."""

from __future__ import annotations

import re

NAMES = ("open_app", "close_app", "open_website", "pc_volume", "media_key", "lock_pc")
_NONE = {"", "null", "none"}
_MEDIA = {"play_pause": "play_pause", "play": "play_pause", "pause": "play_pause", "playpause": "play_pause",
          "toggle": "play_pause", "resume": "play_pause",
          "next": "next", "skip": "next", "forward": "next", "next_track": "next", "next_song": "next",
          "previous": "previous", "prev": "previous", "back": "previous", "previous_track": "previous",
          "previous_song": "previous", "last": "previous",
          "stop": "stop"}


def run(pc, name: str, args: dict) -> str:
    """Call a PC tool with what the AI sent (a small local model may send extra, missing or odd values)."""
    a = args if isinstance(args, dict) else {}
    if name == "open_app":
        return pc.open_app(_text(a.get("name")))
    if name == "close_app":
        return pc.close_app(_text(a.get("name")))
    if name == "open_website":
        return pc.open_website(_text(a.get("url")))
    if name == "pc_volume":
        return pc.volume(level=_level(a.get("level")), step=_step(a.get("step")), mute=_flag(a.get("mute")))
    if name == "media_key":
        return pc.media(_media(a.get("action")))
    if name == "lock_pc":
        return pc.lock()
    raise KeyError(name)


def _text(value) -> str:
    return "" if value is None else str(value)


def _level(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return round(value)
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:%|percent)?\s*", str(value), re.I)
    return round(float(m.group(1))) if m else None


def _step(value) -> str | None:
    s = _text(value).strip().lower()
    return s if s in ("up", "down") else None


def _flag(value) -> bool | None:
    if isinstance(value, bool):
        return value
    s = _text(value).strip().lower()
    return {"true": True, "yes": True, "false": False, "no": False}.get(s) if s not in _NONE else None


def _media(value) -> str:
    key = re.sub(r"[\s/-]+", "_", _text(value).strip().lower())
    return _MEDIA.get(key, _MEDIA.get(key.replace("_", ""), key))
