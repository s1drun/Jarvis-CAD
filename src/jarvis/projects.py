"""Projects: named folders under <data_dir>/projects that Jarvis keeps a record in.

One file store owns everything: which project is open, each project's record,
its exchanges, its chat log path, pictures, notes folder and CAD folder.
Whole-file writes go through a temp file and os.replace; unreadable files read
as empty and nothing here raises on a bad file.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

BAD_NAME = "A project name can have letters, digits, spaces and dashes, up to 40 characters, sir."
NO_NAME = "Which project, sir?"
LEAVING = "{name} is on its way to the Recycle Bin, sir; try again in a moment."


class ProjectExists(Exception):
    """A rename to a name another project has: `str()` is that project's stored name."""


class ProjectGone(LookupError):
    """A rename of a project that is not there: `str()` is the name asked for."""

# Words that name no project ("open my last project", "the SolidWorks project", "project settings").
_FILLER = {"the", "my", "this", "a", "next", "last", "previous", "current", "new", "cad", "solidworks", "settings",
           "file", "folder"}
_NAME_RE = re.compile(r"[^\W_][\w \-]{0,39}")
_DEVICES = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def check_name(name: str | None) -> str:
    """Return the cleaned project name, or raise ValueError with a plain sentence."""
    cleaned = " ".join((name or "").split()).strip(" .,!?").strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned or cleaned.lower() in _FILLER:
        raise ValueError(NO_NAME)
    if not _NAME_RE.fullmatch(cleaned) or cleaned.lower() in _DEVICES:
        raise ValueError(BAD_NAME)
    return cleaned


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("Unreadable %s: %s", path, exc)
        return None
    return data if isinstance(data, dict) else None


def _read_lines(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as exc:
        log.warning("Unreadable %s: %s", path, exc)
        return []
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            log.warning("Skipping an unreadable line in %s", path)
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


_CAD_FOLDER = re.compile(r'"cad_folder"\s*:\s*("(?:[^"\\]|\\.)*")')


def _recover_cad_folder(path: Path) -> str | None:
    """The CAD folder written in a damaged project.json, if that much of it can still be read."""
    try:
        m = _CAD_FOLDER.search(path.read_text(encoding="utf-8", errors="replace"))
        value = json.loads(m.group(1)) if m else None
    except (OSError, ValueError):
        return None
    return value if isinstance(value, str) and value else None


def _append_line(path: Path, item: dict) -> None:
    """One JSON line at the end; on a line of its own even after a kill cut the last one off mid-write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as f:
        start = b""
        if f.seek(0, os.SEEK_END) > 0:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                start = b"\n"
        f.write(start + (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def _count_lines(path: Path) -> int:
    """Non-blank lines in a text file; 0 if it is missing or unreadable."""
    try:
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    except (OSError, ValueError):
        return 0


def _count_chat_lines(folder: Path) -> int:
    """Non-blank lines of every sub-chat's page log (`chats/*/history.jsonl`); 0 if there are none."""
    try:
        subs = [p for p in (folder / "chats").iterdir() if p.is_dir()]
    except OSError:
        return 0
    return sum(_count_lines(p / "history.jsonl") for p in subs)


def _count_notes(folder: Path) -> int:
    """The .txt files directly in `folder`; 0 if it is missing or unreadable."""
    try:
        return sum(1 for p in folder.iterdir() if p.suffix.lower() == ".txt" and p.is_file())
    except OSError:
        return 0


class Projects:
    def __init__(self, data_dir: Path, clock: Callable[[], float] = time.time):
        self._dir = Path(data_dir)
        self._clock = clock
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str | None], None]] = []
        self._leaving: set[str] = set()  # case-folded names on their way to the Recycle Bin (guarded by _lock)
        self._listed: dict[str, dict] = {}  # the last listing's items by name, without `open` (see `listing`)
        self._listed_lock = threading.Lock()
        self.version = 0
        self._open = self._read_open()

    def _read_open(self) -> str | None:
        """The name in open_project.json, if it is a safe project name; anything else is no project open (one
        warning: an unreadable file is warned about by _read_json, a bad name here)."""
        path = self._dir / "open_project.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            log.warning("Unreadable %s: %s; no project is open", path, exc)
            return None
        name = data.get("name") if isinstance(data, dict) else None
        try:
            if not isinstance(name, str) or check_name(name) != name:
                raise ValueError(name)
        except ValueError:
            log.warning("%s names no usable project (%r); no project is open", path, name)
            return None
        return name

    # --- paths -------------------------------------------------------
    @property
    def _root(self) -> Path:
        return self._dir / "projects"

    def folder(self, name: str) -> Path:
        return self._root / name

    def history_path(self, name: str) -> Path:
        return self.folder(name) / "history.jsonl"

    def _meta(self, name: str) -> dict | None:
        return _read_json(self.folder(name) / "project.json")

    def _meta_or_rebuilt(self, name: str) -> dict | None:
        """The project's metadata; when its project.json is damaged or gone, a new one rebuilt from what can be
        known (the CAD folder if the old file still shows it, else untied) and written. None if no such folder."""
        meta = self._meta(name)
        if meta is not None or not self.folder(name).is_dir():
            return meta
        path = self.folder(name) / "project.json"
        now = self._clock()
        meta = {"name": name, "created": now, "used": now, "cad_folder": _recover_cad_folder(path)}
        log.warning("Rebuilt the damaged or missing project.json of %s (CAD folder %s)", name,
                    "kept" if meta["cad_folder"] else "untied")
        _write_atomic(path, json.dumps(meta, ensure_ascii=False).encode("utf-8"))
        return meta

    def _touch(self, name: str) -> None:
        meta = self._meta_or_rebuilt(name)
        if meta is None:
            return
        meta["used"] = self._clock()
        _write_atomic(self.folder(name) / "project.json",
                      json.dumps(meta, ensure_ascii=False).encode("utf-8"))

    # --- open and close ----------------------------------------------
    def current(self) -> str | None:
        with self._lock:
            if self._open and self.folder(self._open).is_dir():
                return self._open
            return None

    def find(self, name: str) -> str | None:
        wanted = " ".join((name or "").split()).casefold()
        for stored in self.names():
            if stored.casefold() == wanted:
                return stored
        return None

    def names(self) -> list[str]:
        return [item["name"] for item in self.snapshot()["items"]]

    def snapshot(self) -> dict:
        with self._lock:
            items = []
            try:
                folders = sorted(p for p in self._root.iterdir() if p.is_dir())
            except OSError:
                folders = []
            for folder in folders:
                try:
                    if check_name(folder.name) != folder.name:
                        continue
                except ValueError:
                    continue
                if folder.name.casefold() in self._leaving:
                    continue
                # a damaged project.json still lists the project (last); opening it rebuilds the file
                meta = _read_json(folder / "project.json") or {}
                used = meta.get("used")
                items.append({"name": folder.name,
                              "used": float(used) if isinstance(used, (int, float)) else 0.0})
            items.sort(key=lambda i: -i["used"])
            return {"open": self.current(), "items": items}

    def listing(self, only: str | None = None) -> dict:
        """What the page's project list shows: `snapshot()`, each item with `created` (or None), `open`, and the
        counts of `messages` (the page log's entries), `notes` (the .txt files in its notes folder) and `pictures`.
        A missing or unreadable file counts 0. Never raises.

        `only`: just that project's page log was written. Only its files are read again; every other project is as
        the last listing found it (a project now leaving is left out). Every other change (a project made, renamed
        or deleted, a note) is followed by a whole listing, which reads everything again."""
        if only is not None:
            with self._listed_lock:
                known = dict(self._listed)
            if any(name.casefold() == only.casefold() for name in known):
                return self._listing_of(known, only)
        snap = self.snapshot()
        items = [self._counted(item["name"], item["used"]) for item in snap["items"]]
        with self._listed_lock:
            self._listed = {item["name"]: item for item in items}
        return {"open": snap["open"], "items": [{**item, "open": item["name"] == snap["open"]} for item in items]}

    def _listing_of(self, known: dict[str, dict], only: str) -> dict:
        """`listing(only=...)` from the last listing's items `known`, `only` (which is among them) read again."""
        with self._lock:
            leaving = set(self._leaving)
        items = []
        for name, item in known.items():
            if name.casefold() in leaving:
                continue
            if name.casefold() == only.casefold():
                if not self.folder(name).is_dir():
                    continue
                used = (_read_json(self.folder(name) / "project.json") or {}).get("used")
                item = self._counted(name, float(used) if isinstance(used, (int, float)) else 0.0)
                with self._listed_lock:
                    if name in self._listed:
                        self._listed[name] = item
            items.append(item)
        items.sort(key=lambda i: -i["used"])
        current = self.current()
        return {"open": current, "items": [{**item, "open": item["name"] == current} for item in items]}

    def _counted(self, name: str, used: float) -> dict:
        """One project's item of `listing`, without `open`, read from its files."""
        folder = self.folder(name)
        created = (_read_json(folder / "project.json") or {}).get("created")
        return {"name": name, "used": used,
                "created": float(created) if isinstance(created, (int, float))
                and not isinstance(created, bool) else None,
                "messages": _count_chat_lines(folder),
                "notes": _count_notes(folder / "notes"),
                "pictures": self._count_pictures(name)}

    def _count_pictures(self, name: str) -> int:
        try:
            return len(self.pictures(name))
        except Exception:  # noqa: BLE001 - a count on the page never breaks the list
            log.warning("Could not count the pictures of %s", name, exc_info=True)
            return 0

    # --- the leaving mark: a project on its way to the Recycle Bin ------
    def hide(self, name: str) -> None:
        """Leave `name` out of every list and refuse to open it (or make it again) until `unhide`."""
        with self._lock:
            self._leaving.add(name.casefold())

    def unhide(self, name: str) -> None:
        with self._lock:
            self._leaving.discard(name.casefold())

    # --- rename ------------------------------------------------------------
    def rename(self, old: str, new: str) -> str:
        """Rename the project `old` to `new` (its folder, and the name in project.json and open_project.json).
        Returns the new stored name. ProjectGone: no project `old`; ValueError: a bad new name; ProjectExists:
        another project has that name; OSError: Windows would not rename the folder (nothing changed). Calls no
        listener: the caller has moved the hub already."""
        with self._lock:
            stored = self.find(old)
            if stored is None:
                raise ProjectGone(old)
            cleaned = check_name(new)
            if cleaned == stored:
                return stored
            other = self.find(cleaned)
            if other is not None and other != stored:
                raise ProjectExists(other)
            os.rename(self.folder(stored), self.folder(cleaned))  # a case-only rename works on NTFS
            self._rename_in_meta(cleaned)
            if self._open == stored:
                self._open = cleaned
                try:
                    _write_atomic(self._dir / "open_project.json",
                                  json.dumps({"name": cleaned}, ensure_ascii=False).encode("utf-8"))
                except OSError:
                    self._open = stored
                    os.rename(self.folder(cleaned), self.folder(stored))
                    self._rename_in_meta(stored)
                    raise
            return cleaned

    def _rename_in_meta(self, name: str) -> None:
        """Write `name` into the project.json of the folder `name` (the folder name is the identity: a failure is
        only logged)."""
        meta = self._meta(name)
        if meta is None:
            return
        meta["name"] = name
        try:
            _write_atomic(self.folder(name) / "project.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
        except OSError:
            log.warning("Could not write the new name into the project.json of %s", name, exc_info=True)

    def open(self, name: str) -> tuple[str, bool, str | None]:
        cleaned = check_name(name)
        with self._lock:
            if cleaned.casefold() in self._leaving:
                raise ValueError(LEAVING.format(name=cleaned))
            stored = self.find(cleaned)
            created = stored is None
            if created:
                stored = cleaned
                now = self._clock()
                self.folder(stored).mkdir(parents=True, exist_ok=True)
                meta = {"name": stored, "created": now, "used": now, "cad_folder": None}
                _write_atomic(self.folder(stored) / "project.json",
                              json.dumps(meta, ensure_ascii=False).encode("utf-8"))
            else:
                self._touch(stored)
            before = self.current()
            if before == stored:
                before = None
            self._open = stored
            _write_atomic(self._dir / "open_project.json",
                          json.dumps({"name": stored}, ensure_ascii=False).encode("utf-8"))
        self._notify(stored)
        return stored, created, before

    def close(self) -> str | None:
        with self._lock:
            was = self.current()
            self._open = None
            try:
                (self._dir / "open_project.json").unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                log.warning("Could not remove open_project.json: %s", exc)
        if was is not None:
            self._notify(None)
        return was

    def add_listener(self, cb: Callable[[str | None], None]) -> None:
        self._listeners.append(cb)

    def _notify(self, name: str | None) -> None:
        for cb in list(self._listeners):
            try:
                cb(name)
            except Exception:
                log.exception("A project listener failed")

    # --- record and exchanges ----------------------------------------
    def record(self, name: str) -> str:
        try:
            return (self.folder(name) / "record.txt").read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""
        except OSError as exc:
            log.warning("Unreadable record of %s: %s", name, exc)
            return ""

    def exchanges(self, name: str) -> list[dict]:
        with self._lock:
            return [e for e in _read_lines(self.folder(name) / "exchanges.jsonl")
                    if isinstance(e.get("id"), str)]

    def _gone(self, name: str) -> bool:
        """`name` is on its way to the Recycle Bin, or its folder is not there: nothing may be written into it (a
        write would make the folder again). Only with `_lock` held."""
        if name.casefold() in self._leaving or not self.folder(name).is_dir():
            log.info("Not writing into project %s: it is being deleted or is gone", name)
            return True
        return False

    def add_exchange(self, name: str, user: str, jarvis: str) -> None:
        with self._lock:
            if self._gone(name):
                return
            _append_line(self.folder(name) / "exchanges.jsonl", {
                "id": uuid.uuid4().hex[:8], "user": user, "jarvis": jarvis, "time": self._clock()})
            self._touch(name)

    def apply_fold(self, name: str, record: str) -> bool:
        """Write a new record; False when the project is leaving or gone (nothing written, so nothing may be marked
        folded). Exchanges are never touched: a sub-chat marks what it folded (`record_done_upto`)."""
        with self._lock:
            if self._gone(name):
                return False
            _write_atomic(self.folder(name) / "record.txt", record.encode("utf-8"))
            self.version += 1
            return True

    # --- pictures ----------------------------------------------------
    def pictures(self, name: str) -> list[dict]:
        return [p for p in _read_lines(self.folder(name) / "pictures" / "pictures.jsonl")
                if isinstance(p.get("n"), int) and isinstance(p.get("file"), str)]

    def add_picture(self, name: str, jpeg: bytes, question: str) -> int | None:
        """The number the picture was kept as; None when the project is leaving or gone (nothing written)."""
        with self._lock:
            if self._gone(name):
                return None
            pics = self.pictures(name)
            n = max((p["n"] for p in pics), default=0) + 1
            folder = self.folder(name) / "pictures"
            fname = f"{n:03d}.jpg"
            _write_atomic(folder / fname, jpeg)
            _append_line(folder / "pictures.jsonl", {
                "n": n, "file": fname, "time": self._clock(), "question": question})
            self._touch(name)
            return n

    def picture_bytes(self, name: str, n: int) -> bytes:
        for p in self.pictures(name):
            if p["n"] == n:
                try:
                    return (self.folder(name) / "pictures" / p["file"]).read_bytes()
                except OSError as exc:
                    raise ValueError(f"Picture {n} cannot be read, sir.") from exc
        raise ValueError(f"There is no picture {n} in this project, sir.")

    # --- notes and CAD -----------------------------------------------
    def notes_folder(self) -> Path | None:
        with self._lock:
            name = self.current()
            if name is None:
                return None
            folder = self.folder(name) / "notes"
            folder.mkdir(parents=True, exist_ok=True)
            return folder

    def cad_folder(self, name: str) -> Path | None:
        meta = self._meta(name)
        if meta is not None:
            value = meta.get("cad_folder")
        else:
            value = _recover_cad_folder(self.folder(name) / "project.json")
        return Path(value) if isinstance(value, str) and value else None

    def set_cad_folder(self, name: str, folder: Path) -> None:
        with self._lock:
            meta = self._meta_or_rebuilt(name)
            if meta is None:
                return
            meta["cad_folder"] = str(folder)
            _write_atomic(self.folder(name) / "project.json",
                          json.dumps(meta, ensure_ascii=False).encode("utf-8"))
