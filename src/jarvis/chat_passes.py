"""Background passes over chats: when a chat goes quiet (3 minutes with new exchanges) or is left, what it holds is
folded into its project's record, and what it shows about the user is remembered. One worker thread, one chat at a time.

A private chat is never read by the memory pass or folded into a record; only its own summary is made (local mode),
and that is kept in memory with the chat.

A pass only ever marks exchanges (`record_done_upto`, `memory_done_upto`); nothing is deleted. A pass that gave way
(a turn is being answered, another background call is running) is tried again at the next tick; one that failed
waits RETRY_S. Chats left unprocessed when Jarvis was closed are done after the next start (`catch_up`)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from jarvis.brain import AsideFailed
from jarvis.memory_pass import MAX_EXCHANGES, PROMPT, apply_ops, parse_ops, pass_input

log = logging.getLogger(__name__)

QUIET_S = 180
TICK_S = 30
RETRY_S = 600
MEMORY_TOKENS = 1024  # the most a memory pass may answer with
FOLD_BATCH = 30  # exchanges folded into the record in one call
MEMORY_BATCH_LOCAL = 40  # exchanges one local memory call reads (llama-server reads the whole prompt first)


class Passes:
    def __init__(self, brain, chats, projects=None, memory=None, remember_on: Callable[[], bool] = lambda: True,
                 on_remembered: Callable[[str, list], None] | None = None, clock=time.time):
        self.brain, self.chats, self.projects, self.memory = brain, chats, projects, memory
        self.remember_on, self.on_remembered, self.clock = remember_on, on_remembered, clock
        chats.memory_on = remember_on  # Chats.unprocessed() counts a memory pass as due only while the setting is on
        self._queue: list[str] = []
        self._again: set[str] = set()  # gave way: queued again at the next tick
        self._not_before: dict[str, float] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- what makes a chat due ------------------------------------------
    def _enqueue(self, chat_id: str) -> None:
        with self._lock:
            if chat_id not in self._queue and self.clock() >= self._not_before.get(chat_id, 0.0):
                self._queue.append(chat_id)

    def left(self, chat_id: str) -> None:
        """The user left the chat (a new chat, another chat, a project opened or closed)."""
        self._enqueue(chat_id)
        self._wake.set()

    def on_switch(self, old, new, by_turn: bool) -> None:
        if old is not None and old.saved and old.id != new.id:
            self.left(old.id)

    def catch_up(self) -> None:
        if not self.remember_on():  # made while the setting was off: never mined later, all at once
            self.chats.skip_memory()
        for chat_id in self.chats.unprocessed():
            self._enqueue(chat_id)
        self._wake.set()

    def _needs(self, chat_id: str) -> bool:
        try:
            meta = self.chats.meta(chat_id)
            count = len(self.chats.exchanges(chat_id))
        except LookupError:
            return False
        if self._private(chat_id):
            return self._summary_due(chat_id)
        project = meta.get("project")
        if project is not None and count > meta["record_done_upto"]:
            return True
        if self._summary_due(chat_id):
            return True
        return self.remember_on() and self.memory is not None and count > meta["memory_done_upto"]

    def _private(self, chat_id: str) -> bool:
        return getattr(self.chats.info(chat_id), "private", False) is True

    def _summary_due(self, chat_id: str) -> bool:
        wanted = getattr(self.brain, "summary_wanted", None)
        try:
            return bool(wanted is not None and wanted(chat_id))
        except Exception:  # noqa: BLE001 - a summary question never stops the passes
            log.exception("could not ask whether chat %s is due a summary", chat_id)
            return False

    def tick(self) -> None:
        now = self.clock()
        for chat_id in self.chats.dirty():
            try:
                if not self.remember_on() and now - self.chats.meta(chat_id)["updated"] >= QUIET_S:
                    self.chats.skip_memory(chat_id)
                if not self._needs(chat_id):
                    self.chats.settled(chat_id)
                elif now - self.chats.meta(chat_id)["updated"] >= QUIET_S:
                    self._enqueue(chat_id)
            except LookupError:
                self.chats.settled(chat_id)
        with self._lock:
            again, self._again = self._again, set()
        for chat_id in again:
            self._enqueue(chat_id)

    # --- the jobs -------------------------------------------------------
    def run_pending(self) -> int:
        """Run what is queued now, one chat at a time; the number of chats a job was done for."""
        with self._lock:
            todo, self._queue = self._queue, []
        done = 0
        for chat_id in todo:
            try:
                result = self._run_chat(chat_id)
            except AsideFailed:
                log.warning("a pass over chat %s failed; trying again later", chat_id, exc_info=True)
                self._not_before[chat_id] = self.clock() + RETRY_S
                continue
            except Exception:  # noqa: BLE001 - a pass never ends the worker
                log.exception("a pass over chat %s broke", chat_id)
                self._not_before[chat_id] = self.clock() + RETRY_S
                continue
            if result == "again":
                with self._lock:
                    self._again.add(chat_id)
            elif result == "done":
                done += 1
        return done

    def _run_chat(self, chat_id: str) -> str:
        """"done", "again" (gave way), or "none" (nothing to do, or the chat or its project is gone)."""
        info = self.chats.info(chat_id)
        if getattr(info, "private", False) is True:
            return self._summarise(chat_id, False)  # never the memory pass, never a record: only its own summary
        if not info.saved:
            return "none"
        did = False
        project = info.project
        if not self.remember_on():
            self.chats.skip_memory(chat_id)  # the setting is off: what was said is not for the memory pass, ever
        if self.memory is not None and self.remember_on():
            ex = self.chats.exchanges(chat_id)
            upto = self.chats.meta(chat_id)["memory_done_upto"]
            local = getattr(getattr(self.brain, "config", None), "brain_mode", "api") == "local"
            while len(ex) > upto:
                # Claude reads the newest 200 and marks them all; a local model reads 40 at a time, oldest first,
                # so one call stays short and gives way to a question
                batch = ex[upto:upto + MEMORY_BATCH_LOCAL] if local else ex[upto:][-MAX_EXCHANGES:]
                text = self.brain.aside(PROMPT, pass_input(self.memory.items(), batch, project),
                                        max_tokens=MEMORY_TOKENS)
                if text is None:
                    return "again"
                try:
                    ops = parse_ops(text)
                except ValueError as e:
                    raise AsideFailed(str(e)) from None
                saved = apply_ops(self.memory, ops)  # the chat is marked only after a usable answer
                upto = upto + len(batch) if local else len(ex)
                self.chats.mark(chat_id, "memory_done_upto", upto)
                did = True
                if saved and self.on_remembered is not None:
                    try:
                        self.on_remembered(chat_id, saved)
                    except Exception:  # noqa: BLE001 - the facts are kept; only their notes in the chat are lost
                        log.exception("could not show what was remembered from chat %s", chat_id)
        if project is not None and self.projects is not None and self.projects.folder(project).is_dir():
            while True:
                meta = self.chats.meta(chat_id)
                exchanges = self.chats.exchanges(chat_id)
                upto = meta["record_done_upto"]
                if len(exchanges) <= upto:
                    break
                batch = exchanges[upto:upto + FOLD_BATCH]
                record = self.brain.fold_record(project, batch)
                if record is None:
                    return "again"
                if self.projects.apply_fold(project, record) is False:  # not written: not folded
                    return "none"
                self.chats.mark(chat_id, "record_done_upto", upto + len(batch))
                did = True
        return self._summarise(chat_id, did)

    def _summarise(self, chat_id: str, did: bool) -> str:
        """The last job for a chat: a local chat's summary, when one is due. `did`: an earlier job was done."""
        summarise = getattr(self.brain, "summarise_now", None)
        if summarise is not None and self._summary_due(chat_id):
            # a local chat's summary: only here, once the chat is quiet or left, never right after a turn
            outcome = summarise(chat_id)
            if outcome == "again":
                return "again"
            did = did or outcome == "done"
        return "done" if did else "none"

    # --- the worker -----------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._work, name="chat-passes", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _work(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(TICK_S)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self.tick()
                self.run_pending()
            except Exception:  # noqa: BLE001
                log.exception("the chat passes stumbled")
