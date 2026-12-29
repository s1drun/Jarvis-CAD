"""Event hub: everything the interface shows flows through here, from any thread, to every open page."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

from jarvis.chats import from_page, made_by_page  # noqa: F401 - from_page is re-exported

log = logging.getLogger(__name__)

SHOWN = 100  # exchanges the page is sent (the log itself is never trimmed)



class _Where:
    """One chat log: the file, the project it belongs to and the chat it is. A private chat has no file (`path` is
    None): its lines are only ever in the hub's memory, and it is told apart by its chat id."""

    def __init__(self, path: Path | None, project: str | None, chat: str | None = None, private: bool = False):
        self.path, self.project, self.chat, self.private = path, project, chat, private


class _Unfinished:
    """A reply that is still being written, and the log it belongs to (the log its question was asked in)."""

    def __init__(self, entry: dict, where: _Where):
        self.entry, self.where = entry, where

class Hub:
    def __init__(self, history_path: Path | None, project: str | None = None, chat: str | None = None,
                 private: bool = False):
        self.path = Path(history_path) if history_path else None
        self._project = project  # the project whose chat this is, or None for a general chat
        self._chat = chat  # the id of the chat whose log this is
        self._private = bool(private)  # a private chat is on show: nothing of it is written (it has no path)
        self.private_left: Callable[[], float | None] = lambda: None  # set by the wiring: seconds left of it
        self.title_of: Callable[[str], str] = lambda _chat: ""  # set by the wiring: a chat's title
        self._lock = threading.Lock()
        # One save at a time (they share the temporary file). Always taken before `_lock`. Re-entrant: a finished
        # reply holds it from choosing its log until that log is written, and the save inside takes it again.
        self._save_lock = threading.RLock()
        self._clients: list[Callable[[dict], None]] = []
        self._items: list[dict] = self._load()
        self._open: dict[str, _Unfinished] = {}  # replies still being written, by id
        self._asked: _Where | None = None  # where the latest question was asked, until its first reply comes
        # Where each ordinary question was asked, by its line's id: a turn names its question with its replies, so
        # they go there however many questions wait and whatever chat is open by then.
        self._questions: dict[str, _Where] = {}
        self.switching = threading.RLock()  # whoever picks the log to show holds this: two switches take turns
        self._state: str | None = None
        self._startup = {"type": "startup", "ready": True, "loading": None, "error": None}
        # Called (with the project's name, on the writing thread, after the locks are released) whenever a project's
        # page log was written: the service republishes the project counts.
        self.on_logged: Callable[[str], None] | None = None
        # Called (no arguments, on the writing thread) after a user line is saved and sent: a chat's first line is
        # the moment it gets a row in the chat list.
        self.on_user: Callable[[], None] | None = None

    @property
    def project(self) -> str | None:
        return self._project

    @property
    def chat(self) -> str | None:
        return self._chat

    # --- clients --------------------------------------------------------------
    def add_client(self, callback: Callable[[dict], None]) -> Callable[[], None]:
        with self._lock:
            self._clients.append(callback)

        def remove() -> None:
            with self._lock:
                if callback in self._clients:
                    self._clients.remove(callback)
        return remove

    def publish(self, event: dict) -> None:
        """Send an event to every client. Never blocks on, or raises from, a client."""
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client(event)
            except Exception:  # noqa: BLE001 - a dead page must not stop Jarvis
                log.info("dropping an interface client that failed")
                with self._lock:
                    if client in self._clients:
                        self._clients.remove(client)

    # --- events ---------------------------------------------------------------
    def state(self, name: str) -> None:
        with self._lock:
            if name == self._state:
                return
            self._state = name
        self.publish({"type": "state", "state": name})

    def current_state(self) -> str:
        return self._state or "idle"

    def startup(self, loading: str | None = None, *, ready: bool = False, error: str | None = None) -> None:
        """Where Jarvis is in starting up: loading a model (`loading`), failed (`error`) or `ready`."""
        event = {"type": "startup", "ready": ready, "loading": loading, "error": error}
        with self._lock:
            self._startup = event
        self.publish(dict(event))

    def current_startup(self) -> dict:
        with self._lock:
            return dict(self._startup)

    def user(self, text: str, source: str, picture: bool = False, chat: str | None = None) -> str | None:
        """`picture`: the user sent a picture with it (only the mark is kept, never the picture).

        `chat`: the private chat the line was written for. If another chat is on show (the private one has just
        ended), the line is dropped and None is returned: it must never land in a log that is saved."""
        entry = {"id": uuid4().hex[:12], "role": "user", "text": _clean(text), "source": source,
                 "time": time.time()}
        if picture:
            entry["picture"] = True
        with self._lock:
            if chat is not None and chat != self._chat:
                return None
            self._items.append(entry)
            if not self._private:
                # Only an ordinary chat's question waits here for its first reply. A private chat's replies name
                # their chat, so its question takes no part in the guess, and one still waiting in an ordinary
                # chat keeps its place.
                self._asked = self._questions[entry["id"]] = self._here()
                while len(self._questions) > 50:  # the oldest: long answered
                    del self._questions[next(iter(self._questions))]
        self._save()
        self.publish({"type": "user", **entry})
        hook = self.on_user
        if hook is not None:
            try:
                hook()
            except Exception:  # noqa: BLE001 - the chat list must never break a question
                log.exception("on_user failed")
        return entry["id"]

    def reply(self, text: str, links: list[dict], done: bool, reply_id: str | None = None,
              chat: str | None = None, question: str | None = None, unasked: bool = False) -> str:
        """A reply goes into the log its question was asked in: if the page shows another log by now (the user picked
        a project meanwhile), it is kept for that log and finished into its file, and the page is told nothing.
        A finished reply holds the save lock from choosing its log until it is written: a project folder renamed or
        deleted meanwhile (`relocate`, `forget_dir`) is moved before the choice or after the write, never between.

        `chat`: the private chat the reply belongs to (every reply of a turn that was asked in one says so). It is
        shown only while that chat is on show and is never written anywhere: which log it goes to is not guessed
        from the question asked last, which may by now be another chat's.

        `question`: the id `user` gave for the ordinary question this answers: the reply goes to that question's log.
        `unasked`: nobody asked (a reminder, a test's result): it goes to the chat on show, and a question still
        waiting for its first reply keeps waiting."""
        logged = None
        with self._save_lock if done else nullcontext():
            entry, here, event, where = self._take_reply(text, links, done, reply_id, chat, question, unasked)
            if done:
                logged = self._save_unlogged() if here else self._file_away(entry, where)
        if done:
            self._logged(logged)
        if event is not None:
            self.publish(event)
        return entry["id"]

    def _take_reply(self, text: str, links: list[dict], done: bool, reply_id: str | None, chat: str | None = None,
                    question: str | None = None, unasked: bool = False):
        """`reply`'s bookkeeping under the hub's lock: (the entry, whether its log is on show, the event for the
        page or None, the log it belongs to)."""
        with self._lock:
            owner = self._open.get(reply_id) if reply_id else None
            asked = self._asked
            if owner is not None:
                where = owner.where
            elif chat is not None:
                # A private chat's reply: its own chat while that is on show, else nowhere (a log with no file that
                # is not on show). Never the log of the question asked last, never simply the chat on show.
                where = self._here() if (self._private and self._chat == chat) else _Where(None, None, chat, True)
            elif question in self._questions:
                where = self._questions[question]
                if asked is where:
                    self._asked = None
            elif reply_id is None and asked is not None and not unasked:
                where = asked  # the first reply of the (ordinary) turn that was just asked
                self._asked = None
            else:
                # An announcement nobody asked for (a reminder), or a reply whose question is not known any more:
                # the chat on show.
                where = self._here()
            here = self._shows(where)
            entry = next((e for e in reversed(self._items) if reply_id and e["id"] == reply_id), None) if here \
                else (owner.entry if owner is not None else None)
            if entry is None:
                entry = {"id": reply_id or uuid4().hex[:12], "role": "jarvis", "time": time.time()}
                if here:
                    self._items.append(entry)
            entry.update(text=_clean(text), links=[_clean_link(link) for link in links])
            if done:
                self._open.pop(entry["id"], None)
            else:
                self._open[entry["id"]] = _Unfinished(entry, where)
                while len(self._open) > 50:  # a reply that never finished must not be kept for ever
                    del self._open[next(iter(self._open))]
            event = {"type": "reply", **entry, "done": done} if here else None
        return entry, here, event, where

    # --- history --------------------------------------------------------------
    def history(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self._items[-2 * SHOWN:]]

    def more(self) -> bool:
        """The log holds entries older than what `history()` gives."""
        with self._lock:
            return len(self._items) > 2 * SHOWN

    def earlier_private(self, chat: str, before: str | None, count: int) -> tuple[list[dict], bool] | None:
        """Up to `count` lines of the private chat on show before the line `before`, and whether there are older
        ones: they are only here, never in a file. None when `chat` is not the private chat on show."""
        with self._lock:
            if not self._private or chat != self._chat:
                return None
            end = next((i for i, e in enumerate(self._items) if e["id"] == before), len(self._items))
            start = max(0, end - count)
            return [dict(e) for e in self._items[start:end]], start > 0

    def _history_event(self) -> dict:
        with self._lock:
            chat = self._chat
        try:
            title = self.title_of(chat) if chat else ""
        except Exception:  # noqa: BLE001 - a title the store cannot give must not stop the page
            title = ""
        event = {"type": "history", "items": self.history(), "chat": chat, "title": title, "more": self.more()}
        if self._project:
            event["project"] = self._project
        if self._private:
            event["private"] = True
            try:
                event["private_left"] = self.private_left()  # seconds until it is erased, for the page's count-down
            except Exception:  # noqa: BLE001 - the page then waits for the next `private` event
                event["private_left"] = None
        return event

    def switch(self, path: Path | None, project: str | None, chat: str | None = None, turn: bool = True,
               private: bool = False) -> None:
        """Show another chat's log. `private`: it is a private chat (no `path`: its lines stay in memory).

        `turn`: the switch was made by the turn that is being answered (Jarvis opened or closed a project because
        he was asked to). That turn (the log's last user entry and whatever of its reply is already there) leaves
        the old log and goes on the end of the new one, and its reply is finished there. Without it (a click on
        the page's list) nothing moves: a reply still being written stays with the log its question was asked
        in, and is finished into that log's file."""
        with self._save_lock:  # a running save of the old log is done first, and the new path is never its
            with self._lock:
                old = _Where(self.path, self._project, self._chat, self._private)
                moved = self._turn() if turn else []
                if moved:
                    self._items = [e for e in self._items if not any(e is m for m in moved)]
                kept = list(self._items)
                new = _Where(Path(path) if path else None, project, chat, bool(private))
                self.path, self._project, self._chat = new.path, new.project, new.chat
                self._private = bool(private)
                self._items = self._load()
                for unfinished in self._open.values():  # coming back to a log whose reply is still being written
                    if self._shows(unfinished.where) and not any(e["id"] == unfinished.entry["id"]
                                                                 for e in self._items):
                        self._items.append(unfinished.entry)
                for entry in moved:
                    self._items.append(entry)
                    if entry["id"] in self._open:
                        self._open[entry["id"]].where = new
                    if entry["id"] in self._questions:
                        self._questions[entry["id"]] = new
                if moved and self._asked is not None and self._asked.path == old.path:
                    self._asked = new
                shown = list(self._items)
            if moved:
                self._write(old.path, kept)  # the old file, without that turn
                self._write(new.path, shown)
        if moved:
            self._logged(old.project or new.project)
        self.publish(self._history_event())

    def add_note(self, path: Path, project: str | None, entry: dict) -> None:
        """A note (a line in a chat that is not a message: "Remembered: ...") goes into the page log at `path`. On
        show: appended, saved and published to the page. Not on show: appended to that file, under the save lock
        (a log whose folder is gone is not made again)."""
        path = Path(path)
        with self._save_lock:
            with self._lock:
                here = path == self.path
                if here:
                    self._items.append(entry)
                    items = list(self._items)
            if here:
                self._write(path, items)
            elif path.parent.is_dir():
                items = self._load_from(path)
                items.append(entry)
                self._write(path, items)
            else:
                return
        if here:
            self.publish({"type": "note", **entry})
        self._logged(project)

    def note(self, path: Path, note_id: str) -> dict | None:
        """The note `note_id` in the page log at `path` (a copy), or None."""
        path = Path(path)
        with self._lock:
            items = list(self._items) if path == self.path else None
        if items is None:
            items = self._load_from(path)
        found = next((e for e in items if e.get("id") == note_id and e.get("role") == "note"), None)
        return dict(found) if found is not None else None

    def update_note(self, path: Path, note_id: str, changes: dict) -> dict | None:
        """Change fields of a note, on show or in its file; the changed entry, or None if there is no such note.
        On show it is published to the page."""
        path = Path(path)
        with self._save_lock:
            with self._lock:
                here = path == self.path
                items = self._items if here else self._load_from(path)
                entry = next((e for e in items if e.get("id") == note_id and e.get("role") == "note"), None)
                if entry is None:
                    return None
                entry.update(changes)
                changed, saved = dict(entry), list(items)
            self._write(path, saved)
        if here:
            self.publish({"type": "note", **changed})
        return changed

    def relocate(self, old_dir: Path, new_dir: Path, project: str, move: Callable[[], None]) -> None:
        """A project folder is renamed: `move()` renames it, and every log the hub would write inside `old_dir` (the
        log on show, unfinished replies, the log the latest question was asked in) is pointed at the same place
        inside `new_dir`, belonging to `project`. Both happen while no save can run, so nothing is ever written into
        the old folder. If `move` raises, nothing is changed and the exception goes up."""
        old_dir, new_dir = Path(old_dir), Path(new_dir)
        with self.switching, self._save_lock:
            move()
            with self._lock:
                shown = _inside(self.path, old_dir)
                if shown:
                    self.path = _moved(self.path, old_dir, new_dir)
                    self._project = project
                wheres = self._wheres()
                seen: set[int] = set()
                for where in wheres:
                    if id(where) in seen or not _inside(where.path, old_dir):
                        continue
                    seen.add(id(where))
                    where.path, where.project = _moved(where.path, old_dir, new_dir), project
        if shown:
            self.publish(self._history_event())

    def forget_dir(self, folder: Path, general: Path, chat: str | None = None) -> None:
        """A project folder is about to be moved away: unfinished replies and the asked-in log that would be written
        inside `folder` go to the general chat's log `general` instead, so nothing the hub writes can re-create it.
        Moves nothing. RuntimeError if the log on show is inside `folder` (close the project first)."""
        folder = Path(folder)
        with self.switching, self._save_lock, self._lock:
            if _inside(self.path, folder):
                raise RuntimeError("the log on show is inside the folder")
            wheres = self._wheres()
            for where in wheres:  # in place, as relocate does: whoever holds one of them sees the change
                if _inside(where.path, folder):  # (`general` None: a private chat is open, and it has no file)
                    where.path, where.project, where.chat = Path(general) if general else None, None, chat
                    where.private = general is None

    def _wheres(self) -> list[_Where]:
        """Every log a reply may still go to (hub lock held)."""
        return [*(u.where for u in self._open.values()), *self._questions.values(),
                *([self._asked] if self._asked else [])]

    def _turn(self) -> list[dict]:
        """The turn being answered: the last user entry and what follows it, if that turn is not finished."""
        last = next((i for i in range(len(self._items) - 1, -1, -1) if self._items[i].get("role") == "user"), None)
        if last is None:
            return []
        group = self._items[last:]
        unfinished = len(group) == 1 or any(e.get("id") in self._open for e in group[1:])
        return group if unfinished else []

    def _here(self) -> _Where:
        return _Where(self.path, self._project, self._chat, self._private)

    def _shows(self, where: _Where) -> bool:
        """`where` is the log on show (hub lock held). Logs with a file are told apart by it; a private chat has
        none, so by its id: what is left over from one private chat never shows in the next."""
        return where.path == self.path and (where.path is not None or where.chat == self._chat)

    def _load(self) -> list[dict]:
        return self._load_from(self.path)

    @staticmethod
    def _load_from(path: Path | None) -> list[dict]:
        if not path or not path.exists():
            return []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, ValueError) as e:  # unreadable or not UTF-8: start fresh rather than not start
            log.warning("ignoring unreadable interface history: %s", e)
            return []
        items = []
        for line in lines:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and "text" in item:
                items.append(item)
        return items

    def _save(self) -> None:
        """Written to a temporary file and flushed to the disk before it replaces the old one, so neither a crash
        nor a power cut leaves half a file."""
        self._logged(self._save_unlogged())

    def _save_unlogged(self) -> str | None:
        """`_save` without telling `on_logged` (the caller does, once the save lock is let go): the project whose log
        was written, or None."""
        with self._save_lock:
            if not self.path:
                return None
            with self._lock:
                items = list(self._items)
                project = self._project
            self._write(self.path, items)
            return project

    def _logged(self, project: str | None) -> None:
        """A project's page log was written: tell `on_logged` (never raises; the general chat's log tells nothing)."""
        hook = self.on_logged
        if project is None or hook is None:
            return
        try:
            hook(project)
        except Exception:  # noqa: BLE001 - the counts on the page must never break a save
            log.exception("on_logged failed")

    def _file_away(self, entry: dict, where: _Where) -> str | None:
        """A reply that finished while another log is shown: into its own log's file (the same entry, if the file
        has its half already), never into the one on the page. Returns the project whose log was written (or None)
        for `on_logged`, which the caller tells once the save lock is let go."""
        with self._save_lock:
            with self._lock:
                back = self._shows(where)  # the page went back to that log meanwhile
                if back:
                    if not any(e["id"] == entry["id"] for e in self._items):
                        self._items.append(entry)
                    items = list(self._items)
            if back:
                self._write(self.path, items)
                self.publish(self._history_event())
            elif where.path is None:
                return None
            else:
                items = self._load_from(where.path)
                for i, e in enumerate(items):
                    if e["id"] == entry["id"]:
                        items[i] = entry
                        break
                else:
                    items.append(entry)
                self._write(where.path, items)
            return where.project

    @staticmethod
    def _write(path: Path | None, items: list[dict]) -> None:
        """Whole-file write, atomic. Only with the save lock held."""
        if not path:
            return
        lines = [json.dumps(e, ensure_ascii=False) for e in items]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8", newline="\n") as out:
                out.write("".join(line + "\n" for line in lines))
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, path)
        except (OSError, ValueError) as e:  # ValueError: something in it can't be written as UTF-8
            log.warning("could not save interface history: %s", e)


def _inside(path: Path | None, folder: Path) -> bool:
    """`path` is `folder` or inside it (Windows paths compare case-blind)."""
    return path is not None and (path == folder or folder in path.parents)


def _moved(path: Path, old_dir: Path, new_dir: Path) -> Path:
    """`path`, inside `old_dir`, as the same relative path inside `new_dir`."""
    return new_dir.joinpath(*path.parts[len(old_dir.parts):])


def _clean(text: str) -> str:
    """`text` as it can be saved and sent to a page: half an emoji (a lone surrogate from a bad paste) becomes "?"."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _clean_link(link: dict) -> dict:
    """A link with every piece of text in it cleaned the same way."""
    return {k: _clean(v) if isinstance(v, str) else v for k, v in link.items()}


def follow_chats(hub: Hub, chats) -> None:
    """Make the hub show the log of whichever chat is open. The log shown is what the store says is open when the
    listener runs, not the chat it was called with: two switches at once (a voice command and a click) can be
    announced in either order, and the page must end on the one that is open. A switch a turn made takes that turn
    along (the question being answered goes with it)."""
    def changed(_old, _new, by_turn: bool) -> None:
        with hub.switching:
            now = chats.current()
            wanted = chats.history_path(now.id)  # None for a private chat: it has no file
            if hub.path == (Path(wanted) if wanted else None) and hub.chat == now.id:
                return
            hub.switch(wanted, now.project, now.id, turn=by_turn, private=getattr(now, "private", False) is True)

    chats.add_listener(changed)
