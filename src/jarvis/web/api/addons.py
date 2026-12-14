"""Own tools and skills from the page (spec 12.2): list, read, save, switch on and off, delete, test-run, open a folder.

Who may do what is decided before any route runs: the server's guard (`_Guard`) lets an acting
`/api/addons/` request through only from an owner device and an `/api/pc/` request only from Jarvis's own window,
and the service refuses the PC-only actions again unless the request was `here`. A route only checks the kind and
the name, reads a capped body and hands over to the service, off the event loop."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Request, Response

from jarvis.addons.files import KINDS, MAX_ADDON_BYTES, WORD, name_ok
from jarvis.addons.store import Conflict as StoreConflict
from jarvis.addons.store import NoSuchItem
from jarvis.web.api import capped
from jarvis.web.errors import Conflict, TooBig, Trouble

log = logging.getLogger(__name__)

TOO_BIG_TO_SAVE = "That is too big to save, sir."
NOT_MOVED = "Windows wouldn't let Jarvis move {name}, sir; nothing was deleted."
NOT_WRITTEN = "Windows wouldn't let Jarvis write {name}, sir; nothing was changed."
NOT_OPENED = "Windows wouldn't open that folder, sir."


def _checked(kind: str, name: str) -> None:
    """NoSuchItem (404) for a kind that is not tools or skills, or a name its rule does not fully match, before the
    service is asked (an unknown kind is spoken of as a tool)."""
    if kind not in KINDS:
        raise NoSuchItem(f"There is no tool called {name}, sir.")
    if not name_ok(kind, name):
        raise NoSuchItem(f"There is no {WORD[kind]} called {name}, sir.")


async def _body(request: Request) -> dict:
    """The JSON object of at most MAX_ADDON_BYTES (TooBig, 413, otherwise), with the rules of `read_json`."""
    try:
        raw = await capped(request, MAX_ADDON_BYTES)
    except TooBig:
        raise TooBig(TOO_BIG_TO_SAVE) from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("Expected a JSON body") from None
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _flags(request: Request) -> tuple[bool, bool]:
    """What the guard found: (`here`, `owner_device`)."""
    return request.scope.get("jarvis_here", False) is True, request.scope.get("jarvis_owner_device", False) is True


async def _call(work, *args, written: str | None = None, **kwargs):
    """`work` off the loop; the store's Conflict answered 409, and a write Windows refused (`written`: the item's
    name) 500 with a sentence."""
    try:
        return await asyncio.to_thread(work, *args, **kwargs)
    except StoreConflict as e:
        raise Conflict(str(e)) from None
    except OSError:
        if written is None:
            raise
        log.exception("could not write the own tool or skill %r", written)
        raise Trouble(NOT_WRITTEN.format(name=written)) from None


def router(service, hub) -> APIRouter:
    api = APIRouter()

    @api.get("/api/addons")
    async def addons_view(request: Request) -> dict:
        here, owner_device = _flags(request)
        return await _call(service.addons_view, here, owner_device)

    @api.get("/api/addons/{kind}/{name}")
    async def addons_item(kind: str, name: str) -> dict:
        _checked(kind, name)
        return await _call(service.addons_item, kind, name)

    @api.post("/api/addons/reload")
    async def addons_reload(request: Request) -> dict:
        here, owner_device = _flags(request)
        return {**(await _call(service.addons_reload)), "here": here, "owner_device": owner_device}

    @api.post("/api/addons/{kind}/{name}/save")
    async def addons_save(kind: str, name: str, request: Request) -> dict:
        _checked(kind, name)
        data = await _body(request)
        here, _ = _flags(request)
        return await _call(service.addons_save, kind, name, data, here=here, written=name)

    @api.post("/api/addons/skills/{name}/on")
    async def skill_on(name: str, request: Request) -> dict:
        _checked("skills", name)
        data = await _body(request)
        here, _ = _flags(request)
        return await _call(service.addons_on, "skills", name, data.get("sha256"), here=here, written=name)

    @api.post("/api/pc/addons/tools/{name}/on")
    async def tool_on(name: str, request: Request) -> dict:
        _checked("tools", name)
        data = await _body(request)
        here, _ = _flags(request)
        return await _call(service.addons_on, "tools", name, data.get("sha256"), here=here, written=name)

    @api.post("/api/addons/{kind}/{name}/off")
    async def addons_off(kind: str, name: str) -> dict:
        _checked(kind, name)
        return await _call(service.addons_off, kind, name, written=name)

    @api.post("/api/addons/{kind}/{name}/delete")
    async def addons_delete(kind: str, name: str) -> dict:
        _checked(kind, name)
        try:
            return await _call(service.addons_delete, kind, name)
        except OSError:
            log.exception("could not move the own tool or skill %r", name)
            raise Trouble(NOT_MOVED.format(name=name)) from None

    @api.post("/api/pc/addons/tools/{name}/test")
    async def tool_test(name: str, request: Request) -> dict:
        _checked("tools", name)
        data = await _body(request)
        here, _ = _flags(request)
        return await _call(service.addons_test, name, data.get("sha256"), data.get("args"), here=here)

    @api.post("/api/pc/addons/open")
    async def open_folder(request: Request) -> Response:
        data = await _body(request)
        kind = data.get("kind")
        if kind not in ("tools", "skills", "removed"):
            raise ValueError("kind must be tools, skills or removed")
        here, _ = _flags(request)
        try:
            await _call(service.addons_open, kind, here=here)
        except OSError:
            log.exception("could not open the %s folder", kind)
            raise Trouble(NOT_OPENED) from None
        return Response(status_code=204)

    return api
