"""The built-in tools grouped into areas, for the read-only list on the page's Tools & skills view."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

AREAS: dict[str, tuple[str, ...]] = {
    "Music": ("spotify_play", "spotify_play_playlist", "spotify_play_liked", "spotify_pause", "spotify_resume",
              "spotify_next", "spotify_previous", "spotify_volume", "spotify_now_playing", "spotify_device"),
    "Weather": ("get_weather",),
    "Timers and reminders": ("set_timer", "set_reminder", "list_reminders", "cancel_reminder"),
    "Memory": ("remember", "forget"),
    "PC": ("open_app", "close_app", "open_website", "pc_volume", "media_key", "lock_pc"),
    "Screen": ("look_at_screen",),
    "Calendar": ("calendar_events", "calendar_next", "calendar_add", "calendar_remove"),
    "SolidWorks": ("cad_status", "cad_build", "cad_export", "cad_api", "cad_view", "cad_lookup", "cad_calc",
                   "cad_assembly", "cad_simulate"),
    "Notes and projects": ("note", "project", "project_picture"),
    "Briefing": ("morning_briefing",),
    "Drafting tools and skills": ("draft_tool", "draft_skill"),
    "Claude only": ("escalate", "web_search"),
}

WEB_SEARCH_SUMMARY = "Searches the web for current information; Anthropic runs it."

_MAX = 160
_warned: set[str] = set()


def summary(description: str) -> str:
    """The first sentence of a tool's description (up to 160 characters, cut with an ellipsis)."""
    text = (description or "").strip()
    end = len(text)
    for i, ch in enumerate(text):
        if ch in ".!?" and (i + 1 == len(text) or text[i + 1].isspace()):
            end = i + 1
            break
    text = text[:end].strip()
    if len(text) > _MAX:
        text = text[:_MAX - 1] + "…"
    return text


def builtin() -> list[dict]:
    """[{"area", "tools": [{"name", "summary", "local"}]}]. Never raises: on trouble the list is what could be made."""
    result: list[dict] = []
    try:
        from jarvis.brain import _NOT_LOCAL
        from jarvis.tools.registry import TOOLS

        by_name = {t["name"]: t for t in TOOLS}
        used: set[str] = set()
        for area, names in AREAS.items():
            tools = []
            for name in names:
                if name == "web_search":
                    tools.append({"name": name, "summary": WEB_SEARCH_SUMMARY, "local": False})
                    used.add(name)
                elif name in by_name:
                    tools.append({"name": name, "summary": summary(by_name[name].get("description", "")),
                                  "local": name not in _NOT_LOCAL})
                    used.add(name)
                elif name not in _warned:
                    _warned.add(name)
                    log.warning("tool_areas lists %s, which is not a built-in tool", name)
            result.append({"area": area, "tools": tools})
        other = [{"name": n, "summary": summary(t.get("description", "")), "local": n not in _NOT_LOCAL}
                 for n, t in by_name.items() if n not in used]
        if other:
            result.append({"area": "Other", "tools": other})
    except Exception:  # noqa: BLE001 - the list is only information
        log.exception("could not list the built-in tools")
    return result
