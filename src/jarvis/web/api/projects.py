"""Make, rename and delete projects from the page (area B; spec PART 1, sections 2.2 and 5).

Every function here takes `service.project_lock` for its whole run, so two page project actions never overlap.
Rename and delete also hold the brain still (`held_still`): they are refused while Jarvis is answering instead of
racing the turn. A delete holds the brain and the hub only while it closes, hides and repoints; the move to the
Recycle Bin itself (which may wait for a question Windows asks on the PC) holds neither."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Request, Response

from jarvis.projects import ProjectExists, ProjectGone, check_name
from jarvis.web.api import BUSY, FOLDING, held_still, read_json  # noqa: F401 - the tests name them here
from jarvis.web.errors import PROJECT_TROUBLE, Conflict, Trouble
from jarvis.web.hub import from_page
from jarvis.web.service import NO_PROJECT, NoSuchProject

log = logging.getLogger(__name__)

PROJECTS_OFF = "Projects aren't available right now."
EXISTS = "There is already a project called {name}, sir."
RENAME_LOCKED = "Windows wouldn't rename {name}; a file in it may be open in another program. Nothing was changed."
DELETE_LOCKED = ("Windows wouldn't move {name} to the Recycle Bin; a file in it may be open in another program. "
                 "The project is still there.")
DELETE_LOCKED_CLOSED = DELETE_LOCKED + " It is closed now."


def _store(service):
    store = service.project_store
    if store is None:
        raise ValueError(PROJECTS_OFF)
    return store


def new_project(service, name: str) -> dict:
    """Make the project `name` and open it, as the voice command does. Not refused while a turn runs: opening from
    the page is allowed then, and `from_page()` keeps a reply being written with its own log."""
    with service.project_lock:
        store, tools = service.project_store, service.project_tools
        if store is None or tools is None:
            raise ValueError(PROJECTS_OFF)
        cleaned = check_name(name)
        found = store.find(cleaned)
        if found is not None:
            raise Conflict(EXISTS.format(name=found))
        with from_page():
            said = tools.open(cleaned)
        return {"name": store.current(), "said": str(said)}


def rename_project(service, hub, name: str, to: str) -> str:
    """Rename the project `name` to `to`; returns the new stored name (section 5.3)."""
    store = _store(service)
    with service.project_lock:
        with held_still(service):
            stored = store.find(name)
            if stored is None:
                raise NoSuchProject(NO_PROJECT.format(name=name))
            cleaned = check_name(to)
            if cleaned == stored:
                return stored
            try:
                hub.relocate(store.folder(stored), store.folder(cleaned), cleaned,
                             lambda: store.rename(stored, cleaned))
                if getattr(service, "chats", None) is not None:
                    service.chats.project_renamed(stored, cleaned)
            except ProjectExists as exc:
                raise Conflict(EXISTS.format(name=str(exc))) from None
            except ProjectGone:
                raise NoSuchProject(NO_PROJECT.format(name=name)) from None
            except OSError:
                log.exception("could not rename the project %r to %r", stored, cleaned)
                raise Conflict(RENAME_LOCKED.format(name=stored)) from None
    service.publish_notes()
    return cleaned


def delete_project(service, hub, name: str) -> None:
    """Move the project `name` to the Recycle Bin, closing it first if it is open (section 5.4). Only its folder
    inside `<data_dir>/projects` moves; its CAD folder in Documents is never read or touched."""
    store = _store(service)
    with service.project_lock:
        hidden = None
        try:
            with held_still(service), hub.switching:
                stored = store.find(name)
                if stored is None:
                    raise NoSuchProject(NO_PROJECT.format(name=name))
                folder = store.folder(stored)
                if folder.resolve().parent != folder.parent.resolve():
                    raise RuntimeError(f"the project folder {stored!r} leads out of the projects folder")
                was_open = store.current() == stored
                if was_open:
                    with from_page():
                        if service.project_tools is not None:
                            service.project_tools.close()  # also unties CAD
                        else:
                            store.close()
                hidden = stored
                store.hide(stored)
                service.publish_projects()  # the page shows it gone while it moves
                hub.forget_dir(folder, service.new_general_log())
            # The brain and the hub are free again: Windows may take its time (or ask the owner on the PC).
            try:
                service.to_recycle_bin(folder)
            except OSError:  # RecycleError included
                log.exception("could not move the project %r to the Recycle Bin", stored)
                raise Conflict((DELETE_LOCKED_CLOSED if was_open else DELETE_LOCKED).format(name=stored)) from None
        finally:
            if hidden is not None:
                store.unhide(hidden)  # after a failure it is listed again; after success its folder is gone
                service.publish_notes()


def _string(data: dict, field: str):
    value = data.get(field)
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    return value


def router(service, hub) -> APIRouter:
    r = APIRouter()

    @r.post("/api/projects/new")
    async def new(request: Request):
        name = _string(await read_json(request), "name")
        try:
            return await asyncio.to_thread(new_project, service, name)
        except OSError:
            log.exception("could not make the project %r", name)
            raise Trouble(PROJECT_TROUBLE) from None

    @r.post("/api/projects/rename")
    async def rename(request: Request):
        data = await read_json(request)
        name, to = _string(data, "name"), _string(data, "to")
        return {"name": await asyncio.to_thread(rename_project, service, hub, name, to)}

    @r.post("/api/projects/delete")
    async def delete(request: Request):
        name = _string(await read_json(request), "name")
        await asyncio.to_thread(delete_project, service, hub, name)
        return Response(status_code=204)

    return r
