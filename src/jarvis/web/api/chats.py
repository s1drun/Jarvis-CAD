"""The chat list's routes: list, open, new, rename, delete, search, "older" and paging back through a chat.

Every store call runs in a worker thread (`asyncio.to_thread`: they read and write files); an id is checked against
`ID` before any path is built from it. Opening a chat of another project opens that project first through the
project tools, and opening a general chat while a project is open closes the project, so the projects and the chats
never disagree about what is open. Deleting the open chat holds the brain still (refused while Jarvis answers)."""

from __future__ import annotations

import asyncio
import logging
import re

from fastapi import APIRouter, Request, Response

from jarvis.chats import ALL, CHAT_ID, PAGE_ENTRIES, from_page
from jarvis.web.api import held_still, read_json
from jarvis.web.errors import Conflict
from jarvis.web.service import NO_PROJECT, NoSuchProject

log = logging.getLogger(__name__)

ID = CHAT_ID
CHATS_OFF = "Chats aren't available right now."
GONE = "That chat is gone, sir."
DELETE_LOCKED = "Windows wouldn't move that chat to the Recycle Bin; a file in it may be open in another program."


def _id(value) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("That isn't a chat.")
    return value


def _chats(service):
    if service.chats is None:
        raise ValueError(CHATS_OFF)
    return service.chats


def listing(service, project: str | None) -> dict:
    """`project`: "all", "general", a project's name, or None (the open project's sub-chats if one is open)."""
    chats = _chats(service)
    if project is None:
        project = chats.current().project
        return chats.listing(project if project else ALL)
    if project == "all":
        return chats.listing(ALL)
    if project == "general":
        return chats.listing(None)
    return chats.listing(project)


def new_chat(service) -> dict:
    chats = _chats(service)
    with from_page():
        info = chats.start_new(chats.current().project)
    return {"id": info.id}


def open_chat(service, chat_id: str) -> dict:
    chats = _chats(service)
    with service.project_lock:
        found = chats.folder(chat_id)
        if found is None:
            raise LookupError(GONE)
        wanted = chats.meta(chat_id).get("project") or None
        store, tools = service.project_store, service.project_tools
        with from_page():
            if store is not None and store.current() != wanted:
                if wanted is not None:
                    if tools is None:
                        raise ValueError("Projects aren't available right now.")
                    if store.find(wanted) is None:
                        raise NoSuchProject(NO_PROJECT.format(name=wanted))
                    tools.open(wanted)
                elif tools is not None:
                    tools.close()
                else:
                    store.close()
            info = chats.open(chat_id)
    return {"id": info.id, "project": info.project}


def delete_chat(service, hub, chat_id: str) -> None:
    chats = _chats(service)
    with service.project_lock:
        found = chats.folder(chat_id)
        if found is None:
            raise LookupError(GONE)
        if chats.current().id == chat_id:  # the open chat: no turn may be writing into it
            with held_still(service), hub.switching:
                with from_page():
                    now = chats.start_new(chats.info(chat_id).project)
                hub.forget_dir(found, chats.history_path(now.id), now.id)
        else:  # a reply still being written for it goes to the open chat instead of re-creating the folder
            with hub.switching:
                now = chats.current()
                hub.forget_dir(found, chats.history_path(now.id), now.id)
    try:
        chats.delete(chat_id, service.to_recycle_bin)
    except LookupError:
        pass  # an empty chat that was dropped when it was left: gone is gone
    except OSError:
        log.exception("could not move chat %s to the Recycle Bin", chat_id)
        raise Conflict(DELETE_LOCKED) from None
    service.publish_chats()


def router(service, hub) -> APIRouter:
    r = APIRouter()

    @r.get("/api/chats")
    async def chat_list(project: str | None = None):
        return await asyncio.to_thread(listing, service, project)

    @r.get("/api/chats/older")
    async def older():
        return await asyncio.to_thread(_chats(service).older)

    @r.get("/api/chats/search")
    async def search(q: str = ""):
        return {"items": await asyncio.to_thread(_chats(service).search, q)}

    @r.get("/api/chats/{chat_id}/history")
    async def history(chat_id: str, before: str | None = None):
        chats = _chats(service)
        _id(chat_id)
        kept = hub.earlier_private(chat_id, before, PAGE_ENTRIES)  # a private chat's lines are in no file
        items, more = kept if kept is not None else await asyncio.to_thread(chats.page, chat_id, before)
        return {"items": items, "more": more}

    @r.post("/api/chats/new")
    async def new():
        return await asyncio.to_thread(new_chat, service)

    @r.post("/api/chats/private")
    async def private(request: Request):
        """The page's Private toggle. on: a new private chat (nothing of it is saved, and it is erased after ten
        minutes without activity). off: the open private chat is erased now."""
        on = (await read_json(request)).get("on")
        if not isinstance(on, bool):
            raise ValueError("on must be true or false")
        return await asyncio.to_thread(service.start_private if on else service.end_private)

    @r.post("/api/chats/private/touch")
    async def private_touch(request: Request):
        """Typing in the private chat is activity: its ten minutes start again."""
        chat_id = _id((await read_json(request)).get("id"))
        await asyncio.to_thread(service.touch_private, chat_id)
        return Response(status_code=204)

    @r.post("/api/chats/open")
    async def open_(request: Request):
        chat_id = _id((await read_json(request)).get("id"))
        return await asyncio.to_thread(open_chat, service, chat_id)

    @r.post("/api/chats/rename")
    async def rename(request: Request):
        data = await read_json(request)
        chat_id, title = _id(data.get("id")), data.get("title")
        if not isinstance(title, str):
            raise ValueError("title must be a string")
        cleaned = await asyncio.to_thread(_chats(service).rename, chat_id, title)
        service.publish_chats()
        return {"title": cleaned}

    @r.post("/api/chats/delete")
    async def delete(request: Request):
        chat_id = _id((await read_json(request)).get("id"))
        await asyncio.to_thread(delete_chat, service, hub, chat_id)
        return Response(status_code=204)

    return r
