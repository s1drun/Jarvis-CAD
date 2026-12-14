"""The chat store: one folder per chat, the chat that is open, and the marks that say how far each background job
(the record fold, the memory pass, the summary) has got. Nothing here ever deletes an exchange: folds and passes
only mark how many leading exchanges they have dealt with."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from jarvis.projects import _append_line, _read_json, _read_lines, _write_atomic

log = logging.getLogger(__name__)

TITLE_CHARS = 60
QUIET_NEW_CHAT_S = 3 * 3600
PAGE_ENTRIES = 200  # page-log entries = 100 exchanges
EARLIER_TITLE = "Earlier chat"
NEW_CHAT_SAID = "New chat, sir."
CHAT_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")  # what new_id() makes: the only shape a route may take as a chat
MARKS = ("memory_done_upto", "summary_done_upto", "record_done_upto")
RECENT = 50
ALL = object()  # listing(project=ALL): general chats and every project's sub-chats

_origin = threading.local()


@contextmanager
def from_page() -> Iterator[None]:
    """A switch made inside this block comes from the page (a click on the list, a route), not from a turn of
    Jarvis's own: no question or reply that is still being written goes along with it."""
    _origin.page = True
    try:
        yield
    finally:
        _origin.page = False


def made_by_page() -> bool:
    return bool(getattr(_origin, "page", False))


@dataclass(frozen=True)
class ChatInfo:
    id: str
    project: str | None
    title: str
    created: float
    updated: float
    archived: bool
    saved: bool


def new_id(now: float) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + "-" + secrets.token_hex(2)


_PHRASE = re.compile(r"(?:jarvis )?(?:(?:please )?start (?:a )?|(?:please )?)?new chat(?: please)?")


def is_new_chat_phrase(text: str) -> bool:
    said = re.sub(r"[.,!?;:\"']+", " ", (text or "").casefold())
    said = " ".join(said.split())
    return bool(_PHRASE.fullmatch(said))


_SURROGATE = re.compile("[\ud800-\udfff]")


def title_from(text: str) -> str:
    cleaned = " ".join(_SURROGATE.sub("?", text or "").split())
    if len(cleaned) > TITLE_CHARS:
        cleaned = cleaned[:TITLE_CHARS - 1].rstrip() + "…"
    return cleaned


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or path.is_junction()
    except OSError:
        return True


def _real_chats_root(data_dir: Path) -> Path:
    """The folder the chats really live in (see the Store Python redirect): the real path of the existing, non-link
    `<data_dir>/chats` folder, else the data folder's own real path plus `chats`."""
    path = Path(data_dir) / "chats"
    path.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not _is_link(path):
        return Path(os.path.realpath(path))
    return Path(os.path.realpath(data_dir)) / "chats"


class Chats:
    def __init__(self, data_dir: Path, clock: Callable[[], float] = time.time, projects=None):
        self._dir = Path(data_dir)
        self._clock = clock
        self._projects = projects
        self.root = _real_chats_root(self._dir)
        self.version = 0
        self._lock = threading.RLock()
        self._listeners: list[Callable[[ChatInfo | None, ChatInfo, bool], None]] = []
        self._dirty: set[str] = set()
        self.memory_on: Callable[[], bool] = lambda: True  # the automatic-memory setting (the app sets it)
        self._archived_once = False
        self._landed: dict[str, str] = {}
        self._cur_id = ""
        self._cur_project: str | None = None
        self._cur_created = 0.0
        self._cur_saved = False
        self._opened_at = 0.0  # when the page or a turn last opened the open chat: its quiet time counts from here
        self._new_current(None)

    # --- places --------------------------------------------------------
    def _sub_root(self, project: str) -> Path | None:
        if self._projects is None:
            return None
        return self._projects.folder(project) / "chats"

    def all_folders(self) -> Iterator[tuple[Path, str | None, bool]]:
        """Every saved chat folder: (folder, project, archived)."""
        def dirs(parent: Path) -> list[Path]:
            try:
                return sorted(p for p in parent.iterdir() if p.is_dir() and not p.name.startswith("."))
            except OSError:
                return []
        for p in dirs(self.root):
            if p.name != "archive":
                yield p, None, False
        for month in dirs(self.root / "archive"):
            for p in dirs(month):
                yield p, None, True
        if self._projects is not None:
            try:
                names = self._projects.names()
            except Exception:  # noqa: BLE001 - a listing problem must not hide the general chats
                log.exception("could not list the projects for their chats")
                names = []
            for name in names:
                sub = self._sub_root(name)
                if sub is not None:
                    for p in dirs(sub):
                        yield p, name, False

    def _locate(self, chat_id: str) -> tuple[Path, str | None, bool] | None:
        if not chat_id or "/" in chat_id or "\\" in chat_id or chat_id.startswith("."):
            return None
        plain = self.root / chat_id
        if plain.is_dir():
            return plain, None, False
        archive = self.root / "archive"
        try:
            for month in archive.iterdir():
                if (month / chat_id).is_dir():
                    return month / chat_id, None, True
        except OSError:
            pass
        if self._projects is not None:
            for name in self._projects.names():
                sub = self._sub_root(name)
                if sub is not None and (sub / chat_id).is_dir():
                    return sub / chat_id, name, False
        return None

    def folder(self, chat_id: str) -> Path | None:
        with self._lock:
            found = self._locate(chat_id)
            return found[0] if found else None

    def history_path(self, chat_id: str) -> Path:
        """Where the chat's page log is (or will be, for a chat not saved yet)."""
        with self._lock:
            return self._folder_or_planned(chat_id) / "history.jsonl"

    def _planned(self) -> Path:
        sub = self._sub_root(self._cur_project) if self._cur_project else None
        return (sub if sub is not None else self.root) / self._cur_id

    def _folder_or_planned(self, chat_id: str) -> Path:
        found = self._locate(chat_id)
        if found:
            return found[0]
        if chat_id == self._cur_id:
            return self._planned()
        return self.root / chat_id

    # --- meta ----------------------------------------------------------
    def _rebuild(self, folder: Path, chat_id: str, project: str | None) -> dict:
        log_items = _read_lines(folder / "history.jsonl")
        first_user = next((e for e in log_items if e.get("role") == "user" and isinstance(e.get("text"), str)
                           and e["text"].strip()), None)
        title = title_from(first_user["text"]) if first_user else ""
        if not title:
            ex = next((e for e in _read_lines(folder / "exchanges.jsonl") if isinstance(e.get("user"), str)
                       and e["user"].strip()), None)
            title = title_from(ex["user"]) if ex else "Chat"
        times = [e["time"] for e in log_items if isinstance(e.get("time"), (int, float))]
        try:
            mtime = folder.stat().st_mtime
        except OSError:
            mtime = self._clock()
        meta = {"id": chat_id, "title": title, "created": times[0] if times else mtime,
                "updated": times[-1] if times else mtime, "project": project,
                **{m: 0 for m in MARKS}}
        log.warning("Rebuilt the damaged or missing chat.json of %s", chat_id)
        try:
            _write_atomic(folder / "chat.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
        except OSError:
            log.exception("could not write the rebuilt chat.json of %s", chat_id)
        return meta

    def _meta_at(self, folder: Path, chat_id: str, project: str | None) -> dict:
        meta = _read_json(folder / "chat.json")
        if (meta is None or not isinstance(meta.get("title"), str)
                or not isinstance(meta.get("created"), (int, float))):
            meta = self._rebuild(folder, chat_id, project)
        meta.setdefault("id", chat_id)
        meta["project"] = project
        if not isinstance(meta.get("updated"), (int, float)):
            meta["updated"] = meta["created"]
        for m in MARKS:
            if not isinstance(meta.get(m), int):
                meta[m] = 0
        return meta

    def meta(self, chat_id: str) -> dict:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                if chat_id == self._cur_id:
                    return {"id": chat_id, "title": "", "created": self._cur_created, "updated": self._cur_created,
                            "project": self._cur_project, **{m: 0 for m in MARKS}}
                raise LookupError(chat_id)
            return self._meta_at(found[0], chat_id, found[1])

    def _write_meta(self, folder: Path, meta: dict) -> None:
        keep = {k: v for k, v in meta.items()}
        _write_atomic(folder / "chat.json", json.dumps(keep, ensure_ascii=False).encode("utf-8"))

    def _info(self, chat_id: str) -> ChatInfo:
        found = self._locate(chat_id)
        if found is None:
            return ChatInfo(chat_id, self._cur_project if chat_id == self._cur_id else None, "",
                            self._cur_created, self._cur_created, False, False)
        meta = self._meta_at(found[0], chat_id, found[1])
        return ChatInfo(chat_id, found[1], meta["title"], meta["created"], meta["updated"], found[2], True)

    # --- the open chat -------------------------------------------------
    def _new_current(self, project: str | None) -> None:
        if self._projects is None:
            project = None
        now = self._clock()
        self._cur_id = new_id(now)
        self._cur_project = project
        self._cur_created = now
        self._cur_saved = False
        self._opened_at = 0.0

    def current(self) -> ChatInfo:
        with self._lock:
            return self._info(self._cur_id)

    def info(self, chat_id: str) -> ChatInfo:
        with self._lock:
            return self._info(chat_id)

    def add_listener(self, cb: Callable[[ChatInfo | None, ChatInfo, bool], None]) -> None:
        self._listeners.append(cb)

    def _notify(self, old: ChatInfo | None, new: ChatInfo, by_turn: bool) -> None:
        for cb in list(self._listeners):
            try:
                cb(old, new, by_turn)
            except Exception:  # noqa: BLE001 - a listener must never break a switch
                log.exception("a chat listener failed")

    def _switch_locked(self, by_turn: bool) -> tuple[ChatInfo, bool]:
        old = self._info(self._cur_id)
        return old, bool(by_turn) and not made_by_page()

    def start_new(self, project: str | None, *, by_turn: bool = False) -> ChatInfo:
        with self._lock:
            old, by_turn = self._switch_locked(by_turn)
            self._new_current(project)
            new = self._info(self._cur_id)
            if by_turn:
                self._landed[old.id] = new.id
        self._notify(old, new, by_turn)
        self._drop_if_empty(old.id)
        self._archive_quietly()
        return new

    def open(self, chat_id: str, *, by_turn: bool = False) -> ChatInfo:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                raise LookupError(chat_id)
            old, by_turn = self._switch_locked(by_turn)
            if found[2]:
                found = self._unarchive(found, chat_id)
            self._cur_id, self._cur_project = chat_id, found[1]
            self._cur_saved = True
            self._opened_at = self._clock()
            new = self._info(chat_id)
            if by_turn and old.id != new.id:
                self._landed[old.id] = new.id
        self._notify(old, new, by_turn)
        if old.id != new.id:
            self._drop_if_empty(old.id)
        self._archive_quietly()
        return new

    def open_latest(self, project: str, *, by_turn: bool = False) -> ChatInfo:
        """Open the newest sub-chat of `project`, or a new one when it has none (nothing is saved until something
        is said in it)."""
        with self._lock:
            sub = self._sub_root(project)
            best: tuple[float, str] | None = None
            if sub is not None and sub.is_dir():
                for folder in sorted(p for p in sub.iterdir() if p.is_dir() and not p.name.startswith(".")):
                    try:
                        if self._is_empty(folder):
                            continue
                        updated = self._meta_at(folder, folder.name, project)["updated"]
                    except OSError:
                        continue
                    if best is None or (updated, folder.name) > best:
                        best = (updated, folder.name)
        if best is None:
            return self.start_new(project, by_turn=by_turn)
        return self.open(best[1], by_turn=by_turn)

    def follow_projects(self, projects) -> None:
        """Opening a project opens its newest sub-chat; closing it opens a new general chat. A page action
        (made inside `from_page()`) takes no question or reply along."""
        def changed(name: str | None) -> None:
            if name is None:
                self.start_new(None, by_turn=True)
            else:
                self.open_latest(name, by_turn=True)

        projects.add_listener(changed)

    @staticmethod
    def _is_empty(folder: Path) -> bool:
        """Nothing was ever said in it: no exchange, no page-log entry, no summary."""
        for name in ("exchanges.jsonl", "history.jsonl", "summary.txt"):
            try:
                if (folder / name).stat().st_size > 2:  # more than a stray newline: no need to open it
                    return False
            except FileNotFoundError:
                continue
            except OSError:
                return False
            try:
                if (folder / name).read_text(encoding="utf-8", errors="replace").strip():
                    return False
            except FileNotFoundError:
                continue
            except OSError:
                return False
        return True

    def _drop_if_empty(self, chat_id: str) -> None:
        """A chat that was saved for a question and then left with nothing in it (the turn that asked opened another
        chat) is not a chat: its folder goes (only the files this store makes, never anything else)."""
        with self._lock:
            if chat_id == self._cur_id:
                return
            found = self._locate(chat_id)
            if found is None or found[2] or not self._is_empty(found[0]):
                return
            folder = found[0]
            try:
                for name in ("chat.json", "exchanges.jsonl", "history.jsonl", "summary.txt"):
                    (folder / name).unlink(missing_ok=True)
                folder.rmdir()
            except OSError:
                log.warning("could not remove the empty chat %s", chat_id, exc_info=True)
            self._dirty.discard(chat_id)

    def settled(self, chat_id: str) -> None:
        with self._lock:
            self._dirty.discard(chat_id)

    def landed(self, chat_id: str) -> str:
        with self._lock:
            seen = {chat_id}
            while chat_id in self._landed:
                chat_id = self._landed[chat_id]
                if chat_id in seen:
                    break
                seen.add(chat_id)
            return chat_id

    def _save_current(self, title: str) -> None:
        folder = self._planned()
        project = self._cur_project
        if project is not None and not (self._projects and self._projects.folder(project).is_dir()):
            log.warning("Project %s is gone; keeping chat %s as a general chat", project, self._cur_id)
            self._cur_project, project = None, None
            folder = self._planned()
        now = self._clock()
        meta = {"id": self._cur_id, "title": title, "created": now, "updated": now, "project": project,
                **{m: 0 for m in MARKS}}
        folder.mkdir(parents=True, exist_ok=True)
        self._write_meta(folder, meta)
        self._cur_saved = True

    def before_user(self, text: str) -> bool:
        """Called with what the user said or typed, before it is answered. True: it was only the new-chat phrase
        (a new chat is open, nothing is logged). Otherwise the open chat is the one to log into: a new one after
        3 hours of quiet, and a chat not saved yet is saved now."""
        pending = None
        with self._lock:
            if is_new_chat_phrase(text):
                old = self._info(self._cur_id)
                self._new_current(self._cur_project)
                pending = (old, self._info(self._cur_id), False)
                result = True
            else:
                if self._cur_saved and self._locate(self._cur_id) is not None:
                    quiet = self._clock() - max(self.meta(self._cur_id)["updated"], self._opened_at)
                    if quiet > QUIET_NEW_CHAT_S:
                        old = self._info(self._cur_id)
                        self._new_current(self._cur_project)
                        pending = (old, self._info(self._cur_id), False)
                found = self._locate(self._cur_id)
                if found is None:
                    self._save_current(title_from(text) or "Picture")
                else:  # continuing a chat (an archived one too) puts it at the top of the recent list again
                    meta = self._meta_at(found[0], self._cur_id, found[1])
                    meta["updated"] = max(meta["updated"], self._clock())
                    try:
                        self._write_meta(found[0], meta)
                    except OSError:
                        log.exception("could not update chat.json of %s", self._cur_id)
                result = False
        if pending:
            self._notify(*pending)
            self._drop_if_empty(pending[0].id)
        return result

    # --- exchanges and marks -------------------------------------------
    def meta_path(self, chat_id: str) -> Path | None:
        f = self.folder(chat_id)
        return f / "chat.json" if f else None

    def exchanges(self, chat_id: str) -> list[dict]:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                return []
            return [e for e in _read_lines(found[0] / "exchanges.jsonl") if isinstance(e.get("id"), str)]

    @staticmethod
    def _count(folder: Path) -> int:
        return len([e for e in _read_lines(folder / "exchanges.jsonl") if isinstance(e.get("id"), str)])

    def _exchange_count(self, folder: Path, meta: dict) -> int:
        """How many exchanges the chat holds: kept in chat.json (`exchanges`), read from the file once for a chat
        that has no count yet."""
        n = meta.get("exchanges")
        if isinstance(n, int) and not isinstance(n, bool):
            return n
        n = self._count(folder)
        meta["exchanges"] = n
        try:
            self._write_meta(folder, meta)
        except OSError:
            log.warning("could not keep the exchange count of %s", folder.name, exc_info=True)
        return n

    def _gone(self, project: str | None) -> bool:
        if project is None or self._projects is None:
            return False
        leaving = getattr(self._projects, "_leaving", set())
        return project.casefold() in leaving or not self._projects.folder(project).is_dir()

    def add_exchange(self, chat_id: str, user: str, jarvis: str) -> int:
        with self._lock:
            found = self._locate(chat_id)
            if found is None or self._gone(found[1]):
                log.info("Not writing into chat %s: it is gone", chat_id)
                return 0
            folder = found[0]
            _append_line(folder / "exchanges.jsonl", {
                "id": uuid.uuid4().hex[:8], "user": user, "jarvis": jarvis, "time": self._clock()})
            meta = self._meta_at(folder, chat_id, found[1])
            meta["updated"] = self._clock()
            prev = meta.get("exchanges")
            meta["exchanges"] = prev + 1 if isinstance(prev, int) and not isinstance(prev, bool) else self._count(folder)
            try:
                self._write_meta(folder, meta)
            except OSError:
                log.exception("could not update chat.json of %s", chat_id)
            self._dirty.add(chat_id)
            return meta["exchanges"]

    def mark(self, chat_id: str, field: str, upto: int) -> None:
        if field not in MARKS:
            raise ValueError(field)
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                return
            meta = self._meta_at(found[0], chat_id, found[1])
            if upto > meta[field]:
                meta[field] = int(upto)
                self._write_meta(found[0], meta)

    def summary(self, chat_id: str) -> str:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                return ""
            try:
                return (found[0] / "summary.txt").read_text(encoding="utf-8")
            except (OSError, ValueError):
                return ""

    def apply_summary(self, chat_id: str, text: str, upto: int) -> None:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                return
            _write_atomic(found[0] / "summary.txt", text.encode("utf-8"))
            self.mark(chat_id, "summary_done_upto", upto)
            self.version += 1

    def dirty(self) -> set[str]:
        with self._lock:
            return set(self._dirty)

    def unprocessed(self, memory: bool | None = None) -> list[str]:
        """Chats with a pass still due: the memory pass only while the setting is on (`memory` overrides), the
        record fold for a sub-chat. Archived chats are done by definition (a chat with a pass due is never archived)."""
        out = []
        memory_wanted = self.memory_on() if memory is None else memory
        with self._lock:
            for folder, project, archived in list(self.all_folders()):
                if archived:
                    continue
                chat_id = folder.name
                try:
                    meta = self._meta_at(folder, chat_id, project)
                    count = self._exchange_count(folder, meta)
                except OSError:
                    continue
                if (memory_wanted and count > meta["memory_done_upto"]) or (
                        project is not None and count > meta["record_done_upto"]):
                    out.append(chat_id)
        return out

    def skip_memory(self, chat_id: str | None = None) -> None:
        """The memory pass will not run for what the chat holds now (the setting is off): mark it done, for one chat
        or, with no id, for every saved chat, so turning the setting on later does not mine them all at once."""
        with self._lock:
            for folder, project, archived in list(self.all_folders()):
                if archived or (chat_id is not None and folder.name != chat_id):
                    continue
                try:
                    meta = self._meta_at(folder, folder.name, project)
                    count = self._exchange_count(folder, meta)
                except OSError:
                    continue
                if count > meta["memory_done_upto"]:
                    self.mark(folder.name, "memory_done_upto", count)

    # --- the page log --------------------------------------------------
    def page(self, chat_id: str, before: str | None, count: int = PAGE_ENTRIES) -> tuple[list[dict], bool]:
        with self._lock:
            found = self._locate(chat_id)
            items = _read_lines(found[0] / "history.jsonl") if found else []
        end = len(items)
        if before is not None:
            for i, e in enumerate(items):
                if e.get("id") == before:
                    end = i
                    break
        start = max(0, end - count)
        return items[start:end], start > 0

    # --- the list, the archive, search, rename, delete -------------------
    def _row(self, folder: Path, project: str | None, archived: bool) -> dict | None:
        try:
            meta = self._meta_at(folder, folder.name, project)
        except OSError:
            return None
        if self._is_empty(folder):
            return None
        return {"id": folder.name, "title": meta["title"], "project": project, "created": meta["created"],
                "updated": meta["updated"], "archived": archived}

    def _rows(self) -> list[dict]:
        """Every saved chat, newest `updated` first."""
        with self._lock:
            rows = [r for r in (self._row(*t) for t in self.all_folders()) if r is not None]
        rows.sort(key=lambda r: (r["updated"], r["id"]), reverse=True)
        return rows

    def _recent_ids(self, rows: list[dict]) -> set[str]:
        return {r["id"] for r in [r for r in rows if not r["archived"]][:RECENT]}

    def listing(self, project=ALL) -> dict:
        rows = [r for r in self._rows() if not r["archived"]]
        if project is not ALL:
            rows = [r for r in rows if (r["project"] or None) == project]
        recent = rows[:RECENT]
        return {"open": self._cur_id, "project": None if project is ALL else project, "items": recent}

    def older(self) -> dict:
        rows = self._rows()
        recent = self._recent_ids(rows)
        months: dict[str, list[dict]] = {}
        for r in rows:
            if r["id"] in recent:
                continue
            months.setdefault(time.strftime("%Y-%m", time.localtime(r["updated"])), []).append(r)
        out = []
        for month in sorted(months, reverse=True):
            label = time.strftime("%B %Y", time.localtime(months[month][0]["updated"]))
            out.append({"month": month, "label": label, "items": months[month]})
        return {"months": out}

    def _archive_quietly(self) -> None:
        """Archiving reads every chat, so it runs once per start and then only when more than RECENT general chats
        sit in the chat folder, not at every switch."""
        try:
            if self._archived_once and self._general_count() <= RECENT:
                return
            self._archived_once = True
            self.archive_old()
        except Exception:  # noqa: BLE001 - housekeeping must never break a switch
            log.exception("could not archive old chats")

    def _general_count(self) -> int:
        try:
            return sum(1 for p in self.root.iterdir() if p.is_dir() and p.name != "archive" and not p.name.startswith("."))
        except OSError:
            return 0

    def archive_old(self) -> int:
        """Move general chats beyond the newest 50 into `archive/YYYY-MM/`; never the open chat, never one whose
        memory pass is still due. Sub-chats stay in their project."""
        moved = 0
        with self._lock:
            rows = self._rows()
            recent = self._recent_ids(rows)
            waiting = set(self.unprocessed())
            for r in rows:
                if r["archived"] or r["project"] is not None or r["id"] in recent:
                    continue
                if r["id"] == self._cur_id or r["id"] in waiting:
                    continue
                src = self.root / r["id"]
                dst_parent = self.root / "archive" / time.strftime("%Y-%m", time.localtime(r["updated"]))
                if not src.is_dir():
                    continue
                try:
                    dst_parent.mkdir(parents=True, exist_ok=True)
                    os.replace(src, dst_parent / r["id"])
                    moved += 1
                except OSError:
                    log.exception("could not archive chat %s", r["id"])
        return moved

    def _unarchive(self, found: tuple[Path, str | None, bool], chat_id: str) -> tuple[Path, str | None, bool]:
        dst = self.root / chat_id
        try:
            os.replace(found[0], dst)
        except OSError:
            log.exception("could not move chat %s back from the archive", chat_id)
            return found
        return dst, None, False

    def search(self, q: str, limit: int = 50) -> list[dict]:
        needle = (q or "").strip().casefold()
        if not needle:
            return []
        out: list[dict] = []
        for row in self._rows():
            snippet = self._match(row, needle)
            if snippet is not None:
                out.append({**row, "snippet": snippet})
                if len(out) >= limit:
                    break
        return out

    def _match(self, row: dict, needle: str) -> str | None:
        if needle in row["title"].casefold():
            return row["title"]
        found = self.folder(row["id"])
        if found is None:
            return None
        texts = [e["text"] for e in _read_lines(found / "history.jsonl") if isinstance(e.get("text"), str)]
        if not texts:
            texts = [t for e in _read_lines(found / "exchanges.jsonl") for t in (e.get("user"), e.get("jarvis"))
                     if isinstance(t, str)]
        for text in texts:
            at = text.casefold().find(needle)
            if at >= 0:
                at = min(at, max(0, len(text) - 1))
                start, end = max(0, at - 40), min(len(text), at + len(needle) + 40)
                return ("…" if start else "") + " ".join(text[start:end].split()) + ("…" if end < len(text) else "")
        return None

    def rename(self, chat_id: str, title: str) -> str:
        cleaned = title_from(title)
        if not cleaned:
            raise ValueError("A chat needs a name.")
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                raise LookupError(chat_id)
            meta = self._meta_at(found[0], chat_id, found[1])
            meta["title"] = cleaned
            self._write_meta(found[0], meta)
        return cleaned

    def delete(self, chat_id: str, recycle: Callable[[Path], None]) -> None:
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                raise LookupError(chat_id)
            project = found[1]
            is_open = chat_id == self._cur_id
        if is_open:
            self.start_new(project)
        with self._lock:
            found = self._locate(chat_id)
            if found is None:
                return
            recycle(found[0])
            self._dirty.discard(chat_id)

    def project_renamed(self, old: str, new: str) -> None:
        with self._lock:
            if self._cur_project and self._cur_project.casefold() == old.casefold():
                self._cur_project = new
            sub = self._sub_root(new)
            if sub is None or not sub.is_dir():
                return
            for folder in sorted(p for p in sub.iterdir() if p.is_dir() and not p.name.startswith(".")):
                try:
                    meta = self._meta_at(folder, folder.name, new)
                    self._write_meta(folder, meta)
                except OSError:
                    log.exception("could not update the project of chat %s", folder.name)
