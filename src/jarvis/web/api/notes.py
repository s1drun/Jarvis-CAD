"""The notes from the page: list, read, new, add a line, delete (area C).

The page's routes never open Notepad and never leave a note's folder: every path comes from `_note_path`.
The functions take the service, so the tests can call them or go through the routes."""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import logging
import os
from pathlib import Path

from fastapi import APIRouter, Request, Response

from jarvis.recycle import RecycleError
from jarvis.tools.notes import safe_title
from jarvis.web.api import read_json
from jarvis.web.errors import Conflict, Trouble
from jarvis.web.service import NO_PROJECT, NoSuchProject

log = logging.getLogger(__name__)

READ_CAP = 20_000
NEW_CAP = 20_000
LINE_CAP = 2_000
LIST_CAP = 500
BIG_BYTES = 1_048_576  # the most a read loads; a longer note is cut with `chars: null`
PREVIEW_CHARS = 120
PREVIEW_BYTES = 65_536  # the most the list reads of a note; a longer one is listed with `lines: null`
SNIFF_BYTES = 4_096  # what adding a line reads of each end of a note

NOTE_NAME = 'A note name can be up to 60 characters, without \\ / : * ? " < > | and not ending in a dot.'
NO_NOTE = "There's no note called {name} there any more."
NO_TEXT = "Write something for the note."
TOO_LONG_NOTE = "A new note can be up to 20,000 characters."
TOO_LONG_LINE = "A line can be up to 2,000 characters."
NOT_UTF8 = ("Jarvis can't add to {name}: it's saved in a format he'd spoil. "
            "Open it in Notepad and save it as UTF-8 first.")
NOT_RECYCLED = "Windows wouldn't move {name} to the Recycle Bin; it may be open in another program."
NOTE_TROUBLE = "Something went wrong with the note, sir; the details are in the log."
# The same sentence as `jarvis.web.api.projects.PROJECTS_OFF` (area B owns that module; this one stands alone).
PROJECTS_OFF = "Projects aren't available right now."

_DEVICES = {"con", "prn", "aux", "nul", "conin$", "conout$"}
_DEVICES |= {f"{base}{n}" for base in ("com", "lpt") for n in "123456789¹²³"}
_BOMS = (b"\xff\xfe", b"\xfe\xff")
# The Windows ANSI code page, which old Notepad saved in ("mbcs" is the PC's own; the tests set a fixed one).
ANSI = "mbcs" if os.name == "nt" else "cp1252"


# --- names, folders, paths --------------------------------------------------------

def _store(service):
    """The project store; ValueError (400) when a project is named and there is none."""
    store = service.project_store
    if store is None:
        raise ValueError(PROJECTS_OFF)
    return store


def _stored_project(service, project: str) -> str:
    """The stored name of a project (any case), or NoSuchProject (404)."""
    stored = _store(service).find(project)
    if stored is None:
        raise NoSuchProject(NO_PROJECT.format(name=project))
    return stored


def _folder(service, project: str | None) -> Path:
    """The Desktop, or the project's `notes` folder. Never creates anything."""
    if project is None:
        return Path(service.desktop_folder())
    return _store(service).folder(_stored_project(service, project)) / "notes"


def _check_name(name: str) -> str:
    """The note's name, trimmed, or ValueError(NOTE_NAME)."""
    if any(ord(c) < 32 for c in name):
        raise ValueError(NOTE_NAME)
    name = name.strip()
    if not name or safe_title(name) != name or name.endswith(" "):
        raise ValueError(NOTE_NAME)
    if name.split(".", 1)[0].strip().casefold() in _DEVICES:
        raise ValueError(NOTE_NAME)
    return name


_UNSAFE = set('\\/:*?"<>|')


def _existing_name(name: str) -> str:
    """The name of a note that may already be there: whatever the voice tool can reach (over 60 characters, a
    leading dot, '..', a space at either end), but never a path, a control character or a device name. Never
    trimmed: 'shopping ' is the file 'shopping .txt', not 'shopping.txt'."""
    if (not name.strip() or any(ord(c) < 32 or c in _UNSAFE for c in name)
            or name.split(".", 1)[0].strip().casefold() in _DEVICES):
        raise ValueError(NOTE_NAME)
    return name


def _known_name(folder: Path, name: str) -> str:
    """A name for read, add and delete: a normal one, or an odd one only when that very file is there. A name with
    a space at either end is the name the list gave for that very file: never trimmed onto another note (when it
    is not there, `_note_path` answers that there is no such note)."""
    if name != name.strip():
        return _existing_name(name)
    try:
        return _check_name(name)
    except ValueError:
        name = _existing_name(name)
        if not (folder / f"{name}.txt").is_file():
            raise ValueError(NOTE_NAME) from None
        return name


def _note_path(folder: Path, name: str, must_exist: bool) -> Path:
    """`folder/<name>.txt`, which must stay directly inside `folder`; with `must_exist` it must also be a regular
    file and not a link (LookupError otherwise). A link is never a note: it is "no such note", or, for a new
    note, a name already taken."""
    path = folder / f"{name}.txt"
    if path.suffix.lower() != ".txt":
        raise ValueError(NOTE_NAME)
    if path.is_symlink():
        if must_exist:
            raise LookupError(NO_NOTE.format(name=name))
        return path
    if path.resolve().parent != folder.resolve():
        raise ValueError(NOTE_NAME)
    if must_exist and (path.is_symlink() or not path.is_file()):
        raise LookupError(NO_NOTE.format(name=name))
    return path


def _encoding(raw: bytes, whole: bool = True) -> str:
    """The encoding of a file that starts with `raw` (`whole`: `raw` is all of it): UTF-8 with or without a BOM,
    UTF-16 when it has a BOM, otherwise the Windows ANSI code page. A cut-off letter at the end of a part is not
    taken as a sign of ANSI."""
    if raw.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw.startswith(codecs.BOM_UTF16_LE):
        return "utf-16-le"
    if raw.startswith(codecs.BOM_UTF16_BE):
        return "utf-16-be"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(raw, final=whole)
    except UnicodeDecodeError:
        return ANSI
    return "utf-8"


def _decode(raw: bytes, whole: bool = True) -> str:
    """The text of a file that starts with `raw`, in the encoding `_encoding` finds (a BOM dropped); never fails.
    With `whole` false, a letter cut off at the end is left out."""
    encoding = _encoding(raw, whole)
    if encoding.startswith("utf-16"):
        raw = raw[2:]
    return codecs.getincrementaldecoder(encoding)(errors="replace").decode(raw, final=whole)


def _head(path: Path, limit: int) -> tuple[bytes, bool]:
    """At most `limit` bytes from the start of a file, and whether that was all of it."""
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    return raw[:limit], len(raw) <= limit


def _utf8_end(end: bytes) -> bool:
    """Whether the last part of a file is UTF-8 (a letter cut off at its start is skipped)."""
    skip = 0
    while skip < min(3, len(end)) and end[skip] & 0xC0 == 0x80:
        skip += 1
    try:
        end[skip:].decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _shape(path: Path) -> tuple[str, str, bool]:
    """How to add to a note without reading all of it: (its encoding, its line ending, whether it needs a line
    ending first). Only the first and the last SNIFF_BYTES are read."""
    with path.open("rb") as handle:
        head = handle.read(SNIFF_BYTES + 1)
        whole = len(head) <= SNIFF_BYTES
        head = head[:SNIFF_BYTES]
        end = head
        if not whole:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(size - SNIFF_BYTES, SNIFF_BYTES))
            end = handle.read(SNIFF_BYTES)
    encoding = _encoding(head, whole)
    if encoding == "utf-8" and not whole and not _utf8_end(end):
        encoding = ANSI  # ANSI letters only further on
    newline = "\r\n" if "\r\n" in _decode(head, whole) else "\n"
    bom = {"utf-8-sig": 3, "utf-16-le": 2, "utf-16-be": 2}.get(encoding, 0)
    has_text = not whole or len(head) > bom
    return encoding, newline, has_text and not end.endswith("\n".encode(encoding.replace("-sig", "")))


def _guard(service, project: str | None):
    """Writes (and the lookups before them) inside a project run under the service's project lock."""
    return service.project_lock if project is not None else contextlib.nullcontext()


def _clean_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _trouble(what: str, name: str) -> Trouble:
    log.exception("could not %s the note %r", what, name)
    return Trouble(NOTE_TROUBLE)


# --- the functions -----------------------------------------------------------------

def _group(folder: Path, project: str | None, title: str) -> dict:
    found = []
    try:
        candidates = sorted(folder.glob("*.txt"))
    except OSError:
        candidates = []
    for path in candidates:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            _existing_name(path.stem)
            stat = path.stat()
        except (OSError, ValueError):
            continue  # not a file the page could open again by name
        found.append((stat.st_mtime, path, stat.st_size))
    found.sort(key=lambda item: (-item[0], item[1].name.casefold()))
    notes = []
    for modified, path, size in found[:LIST_CAP]:
        lines, preview = None, ""
        try:
            raw, whole = _head(path, PREVIEW_BYTES)  # lines are counted only for a note read whole
            text = _decode(raw, whole)
            if whole:
                lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
            preview = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:PREVIEW_CHARS]
        except OSError:
            lines, preview = None, ""
        notes.append({"name": path.stem, "modified": modified, "size": size, "lines": lines, "preview": preview})
    return {"project": project, "title": title, "path": os.path.realpath(folder), "notes": notes}


def list_notes(service) -> dict:
    """Every group of notes: the Desktop, then each project (most recently used first)."""
    groups = [_group(Path(service.desktop_folder()), None, "Desktop")]
    store = service.project_store
    if store is not None:
        for item in store.snapshot()["items"]:
            name = item["name"]
            groups.append(_group(store.folder(name) / "notes", name, name))
    return {"groups": groups}


def read_note(service, project: str | None, name: str) -> dict:
    folder = _folder(service, project)
    name = _known_name(folder, name)
    path = _note_path(folder, name, True)
    try:
        raw, whole = _head(path, BIG_BYTES)  # a longer note is cut, and its length is not known (`chars: null`)
    except OSError:
        raise _trouble("read", name) from None
    text = _decode(raw, whole)
    shown = _stored_project(service, project) if project is not None else None
    return {"project": shown, "name": name, "path": os.path.realpath(path), "text": text[:READ_CAP],
            "cut": not whole or len(text) > READ_CAP, "chars": len(text) if whole else None}


def new_note(service, project: str | None, name: str, text: str) -> dict:
    name = _check_name(name)
    text = _clean_text(text)
    if not text:
        raise ValueError(NO_TEXT)
    if len(text) > NEW_CAP:
        raise ValueError(TOO_LONG_NOTE)
    with _guard(service, project):
        folder = _folder(service, project)
        shown = _stored_project(service, project) if project is not None else None
        try:
            if project is not None and folder.parent.is_dir():
                folder.mkdir(exist_ok=True)  # never parents=True: a deleted project's folder stays deleted
            data = (text + "\n").encode("utf-8")
            for spare in range(1, 10_000):
                used = name if spare == 1 else f"{name} ({spare})"
                path = _note_path(folder, used, False)
                if path.exists() or path.is_symlink():
                    continue
                try:
                    with path.open("xb") as handle:
                        handle.write(data)
                except FileExistsError:
                    continue
                return {"project": shown, "name": used}
        except OSError:
            raise _trouble("write", name) from None
    raise _trouble("find a free name for", name)


def append_note(service, project: str | None, name: str, text: str) -> None:
    text = _clean_text(text)
    if not text:
        raise ValueError(NO_TEXT)
    if len(text) > LINE_CAP:
        raise ValueError(TOO_LONG_LINE)
    with _guard(service, project):
        folder = _folder(service, project)
        name = _known_name(folder, name)
        path = _note_path(folder, name, True)
        try:
            encoding, newline, needs_end = _shape(path)
            lead = newline if needs_end else ""
            try:
                data = (lead + (text + "\n").replace("\n", newline)).encode(encoding.replace("-sig", ""))
            except UnicodeEncodeError:  # a letter the note's ANSI code page cannot hold
                raise ValueError(NOT_UTF8.format(name=name)) from None
            with path.open("ab") as handle:
                handle.write(data)
        except OSError:
            raise _trouble("add to", name) from None


def delete_note(service, project: str | None, name: str) -> None:
    with _guard(service, project):
        folder = _folder(service, project)
        name = _known_name(folder, name)
        path = _note_path(folder, name, True)
        try:
            service.to_recycle_bin(path)
        except (RecycleError, OSError):
            log.exception("the Recycle Bin would not take the note %r", name)
            raise Conflict(NOT_RECYCLED.format(name=name)) from None


# --- the routes ---------------------------------------------------------------------

def _project_of(value) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError("project must be a name or null")
    return value


def _string(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def router(service, hub) -> APIRouter:
    api = APIRouter()

    def changed(work, *args):
        result = work(service, *args)
        service.publish_notes()
        return result

    @api.get("/api/notes")
    async def notes_list() -> dict:
        return await asyncio.to_thread(list_notes, service)

    @api.get("/api/notes/read")
    async def notes_read(request: Request) -> dict:
        project = request.query_params.get("project")
        name = request.query_params.get("name", "")
        return await asyncio.to_thread(read_note, service, project, name)

    @api.post("/api/notes/new")
    async def notes_new(request: Request) -> dict:
        data = await read_json(request)
        project = _project_of(data.get("project"))
        name, text = _string(data, "name"), _string(data, "text")
        return await asyncio.to_thread(changed, new_note, project, name, text)

    @api.post("/api/notes/append")
    async def notes_append(request: Request) -> Response:
        data = await read_json(request)
        project = _project_of(data.get("project"))
        name, text = _string(data, "name"), _string(data, "text")
        await asyncio.to_thread(changed, append_note, project, name, text)
        return Response(status_code=204)

    @api.post("/api/notes/delete")
    async def notes_delete(request: Request) -> Response:
        data = await read_json(request)
        project = _project_of(data.get("project"))
        name = _string(data, "name")
        await asyncio.to_thread(changed, delete_note, project, name)
        return Response(status_code=204)

    return api
