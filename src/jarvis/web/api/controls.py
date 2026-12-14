"""Mute, Pause and Stop from the page (area A)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from jarvis.web.api import read_json

NOT_BOOL = "muted and paused must be true or false"
NOTHING = "Nothing to change"


def controls_change(data: dict) -> dict:
    """The change asked for: `muted` and `paused` as given (None: not given). ValueError when a given one is not
    true or false, or neither is given. Other fields are ignored."""
    change = {}
    for key in ("muted", "paused"):
        if key in data:
            if not isinstance(data[key], bool):
                raise ValueError(NOT_BOOL)
            change[key] = data[key]
    if not change:
        raise ValueError(NOTHING)
    return {"muted": change.get("muted"), "paused": change.get("paused")}


def router(service, hub) -> APIRouter:
    r = APIRouter()

    @r.post("/api/controls")
    async def set_controls(request: Request):
        change = controls_change(await read_json(request))
        return service.set_controls(**change)  # two flags in memory: on the loop

    @r.post("/api/stop")
    async def stop():
        stopped = await asyncio.to_thread(service.stop)  # it may finish a reply, which saves the log
        return {"stopped": bool(stopped)}

    return r
