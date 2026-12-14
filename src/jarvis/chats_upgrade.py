"""One-time upgrade of the old logs: the general `history.jsonl` and each project's `history.jsonl` +
`exchanges.jsonl` become one "Earlier chat" each. The originals are renamed to a backup, never deleted, and are
renamed only after the chat is complete on disk, so a start killed half-way is finished by the next start and never
makes a second chat."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import uuid
from pathlib import Path

from jarvis.chats import EARLIER_TITLE, MARKS, Chats, new_id
from jarvis.projects import _read_lines, _write_atomic

log = logging.getLogger(__name__)

BACKUP_SUFFIX = ".pre-chats"


def pairs_from_log(items: list[dict]) -> list[dict]:
    """Model exchanges rebuilt from page-log entries: a user line followed by the reply lines that came after it
    (joined with a space). A question with no reply, and a reply with no question, are skipped."""
    out: list[dict] = []
    user: dict | None = None
    replies: list[str] = []
    last_time = 0.0

    def close() -> None:
        if user is not None and replies:
            out.append({"id": uuid.uuid4().hex[:8], "user": user["text"], "jarvis": " ".join(replies),
                        "time": last_time})

    for item in items:
        role, text = item.get("role"), item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        if role == "user":
            close()
            user, replies = item, []
            last_time = item.get("time") if isinstance(item.get("time"), (int, float)) else 0.0
        elif role == "jarvis" and user is not None:
            replies.append(text.strip())
            if isinstance(item.get("time"), (int, float)):
                last_time = item["time"]
    close()
    return out


def _bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        log.warning("Unreadable %s: %s", path, exc)
        return None


def _backup(path: Path) -> None:
    target = path.with_name(path.name + BACKUP_SUFFIX)
    n = 1
    while target.exists():
        n += 1
        target = path.with_name(f"{path.name}{BACKUP_SUFFIX}.{n}")
    os.replace(path, target)


def _digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _times(items: list[dict], fallback: float) -> tuple[float, float]:
    times = [e["time"] for e in items if isinstance(e.get("time"), (int, float))]
    return (times[0], times[-1]) if times else (fallback, fallback)


def _upgrade_one(key: str, project: str | None, parent: Path, history: Path, exchanges: Path | None,
                 existing: dict[str, tuple[Path, dict]]) -> int:
    h_bytes = _bytes(history)
    x_bytes = _bytes(exchanges) if exchanges else None
    h_items = _read_lines(history) if h_bytes else []
    x_items = [e for e in _read_lines(exchanges) if isinstance(e.get("id"), str)] if x_bytes else []
    files = [(p, b, p.name) for p, b in ((history, h_bytes), (exchanges, x_bytes)) if p is not None and b]

    if key in existing:
        # the chat is complete on disk; finish the renames that a kill left undone (only of files that are still
        # exactly what the chat was made from)
        done = existing[key][1].get("upgraded_digests")
        done = done if isinstance(done, dict) else {}
        for path, blob, name in files:
            if done.get(name) == _digest(blob):
                _backup(path)
            else:
                log.info("%s changed after it was upgraded; left where it is", path)
        return 0

    if not h_items and not x_items:
        return 0
    rebuilt = x_items if project is not None else pairs_from_log(h_items)
    try:
        mtime = history.stat().st_mtime
    except OSError:
        mtime = 0.0
    created, updated = _times(h_items or x_items, mtime)
    chat_id = new_id(created or mtime)
    while (parent / chat_id).exists():
        chat_id = new_id(created or mtime)
    staging = parent / f".upgrade-{chat_id}"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    meta = {"id": chat_id, "title": EARLIER_TITLE, "created": created, "updated": updated, "project": project,
            **{m: 0 for m in MARKS}, "upgraded_from": key,
            "upgraded_digests": {name: _digest(blob) for _p, blob, name in files}}
    meta["memory_done_upto"] = len(rebuilt)  # old talk is not mass-saved to memory; only new chats are passed
    parent.mkdir(parents=True, exist_ok=True)
    staging.mkdir()
    if h_bytes:
        _write_atomic(staging / "history.jsonl", h_bytes)
    if project is not None and x_bytes:
        _write_atomic(staging / "exchanges.jsonl", x_bytes)
    elif rebuilt:
        data = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rebuilt)
        _write_atomic(staging / "exchanges.jsonl", data.encode("utf-8"))
    _write_atomic(staging / "chat.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
    os.replace(staging, parent / chat_id)
    for path, _blob, _name in files:
        _backup(path)
    return 1


def upgrade(data_dir: Path, chats: Chats, projects) -> int:
    """Make the chats from the old logs; returns how many were made. Never raises."""
    data_dir = Path(data_dir)
    made = 0
    existing: dict[str, tuple[Path, dict]] = {}
    try:
        for folder, _project, _archived in chats.all_folders():
            try:
                meta = chats.meta(folder.name)
            except LookupError:
                continue
            raw = meta.get("upgraded_from")
            if isinstance(raw, str):
                existing[raw] = (folder, meta)
    except Exception:  # noqa: BLE001
        log.exception("could not list the chats before the upgrade")
    jobs: list[tuple[str, str | None, Path, Path, Path | None]] = [
        ("history.jsonl", None, chats.root, data_dir / "history.jsonl", None)]
    if projects is not None:
        try:
            for name in projects.names():
                folder = projects.folder(name)
                history, exchanges = folder / "history.jsonl", folder / "exchanges.jsonl"
                jobs.append((f"projects/{name}/history.jsonl", name, folder / "chats", history, exchanges))
        except Exception:  # noqa: BLE001
            log.exception("could not list the projects for the upgrade")
    for key, project, parent, history, exchanges in jobs:
        try:
            made += _upgrade_one(key, project, parent, history, exchanges, existing)
        except Exception:  # noqa: BLE001 - one source failing must not stop the others
            log.exception("could not upgrade %s", key)
    return made
