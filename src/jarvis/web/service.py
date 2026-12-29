"""What the interface can make Jarvis do: typed questions, Spotify, settings, voice preview."""

from __future__ import annotations

import logging
import queue
from contextlib import nullcontext
import re
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from jarvis import __version__
from jarvis.chats import ALL, CHAT_ID, PRIVATE_GONE, PRIVATE_IDLE_S
from jarvis.context_view import ContextSnapshot
from jarvis.config import EDITABLE, Config, save_settings, validate_settings
from jarvis.picture import DEFAULT_QUESTION
from jarvis.private import hold as hold_private
from jarvis.projects import check_name
from jarvis.sentences import shown
from jarvis.tools.spotify import UNKNOWN
from jarvis.usage import Usage
from jarvis.web.errors import PC_ONLY, Conflict, PcOnly
from jarvis.web.hub import from_page

log = logging.getLogger(__name__)

APOLOGY = "Sorry sir, something went wrong."
STILL_STARTING = "Jarvis is still starting, sir."
PREVIEW_LINE = "At your service, sir."
UNKNOWN_LIMIT = 12
POLL_S = 5.0
PRIVATE_WATCH_S = 1.0  # how often a private chat's ten minutes are looked at
# Kokoro's British English voices (the pipeline speaks British English). Jarvis's own first.
VOICES = ["bm_daniel", "bm_george", "bm_lewis", "bm_fable", "bf_emma", "bf_isabella", "bf_alice", "bf_lily"]
_VOICE = re.compile(r"^b[fm]_[a-z]+$")
_SPOTIFY_ACTIONS = {"pause", "resume", "next", "previous"}
LOCAL_ON = "Local mode, sir."
API_ON = "Back on Claude, sir."
ALREADY_LOCAL = "Already in local mode, sir."
ALREADY_API = "Already on Claude, sir."
FREE_ON = "Unrestricted local mode, sir."
FREE_OFF = "Back to the normal local model, sir."
ALREADY_FREE = "Already unrestricted, sir."
ALREADY_NORMAL = "Already on the normal model, sir."
NOT_SET_UP = "The unrestricted model isn't set up, sir."
NO_PROJECT = "There is no project called {name} any more, sir."
FEATURE_OFF = 'Own tools and skills are off while phone_access is "tailnet".'
_ADDONS_EVENT_KEYS = ("version", "waiting", "tools", "skills", "notice")


def _default_desktop() -> Path:
    """The real Desktop (looked up at call time: tests replace it)."""
    from jarvis import winapi
    return winapi.desktop_folder()


def _default_recycle(path: Path) -> None:
    """Move `path` to the real Recycle Bin (looked up at call time: tests replace it)."""
    from jarvis import recycle
    recycle.to_recycle_bin(path)


class _Typed:
    """A typed question being answered: Stop ends it."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.lock = threading.Lock()  # publishing this answer and stopping it take turns
        self.said: list[str] = []
        self.reply_id: str | None = None
        self.finished = False  # its final reply is published: Stop leaves it alone
        self.private: str | None = None  # the private chat it was asked in
        # What its replies name: {"chat": id} for a private chat, {"question": id} for an ordinary question
        self.shown_in: dict = {}


class NoSuchProject(LookupError):
    """The page asked to open a project that is not in the store (its folder was deleted): the answer is a 404."""


class JarvisService:
    def __init__(self, hub, brain, spotify, config: Config, config_path: Path, assistant=None, speaker=None,
                 wake=None, ollama=None, reminders=None, memory=None, projects=None, project_tools=None,
                 poll_s: float = POLL_S, starting: bool = False, desktop: Callable[[], Path] | None = None,
                 recycle: Callable[[Path], None] | None = None, notes=None, chats=None):
        """`starting`: the brain (and Spotify) are built after the window is up and handed over with `attach`;
        until then a typed question gets STILL_STARTING and the Spotify buttons say the same.

        `desktop` and `recycle`: where the Desktop is and how a path goes to the Recycle Bin (None: the real ones).
        `notes`: the notes tool (a jarvis.tools.notes.Notes) for a service whose brain has none in its `ctx`."""
        self.hub = hub
        self.chats = chats  # jarvis.chats.Chats, or None
        self._undo_lock = threading.Lock()
        self._desktop = desktop
        self._recycle = recycle
        # Every page change to the project folders takes this: open, close, new, rename, delete, and note writes
        # inside a project.
        self.project_lock = threading.Lock()
        self.notes_tool = None  # jarvis.tools.notes.Notes: its changes are announced to the page
        self.starting = starting
        self.failed: str | None = None  # the brain could not be built: the sentence that says so (see `fail`)
        self.brain = brain
        self.spotify = spotify
        self.config = config
        self.config_path = Path(config_path)
        self.assistant = assistant
        self.speaker = speaker
        self.wake = wake
        self.on_owner_switch = None  # game mode: called when the owner (not game mode) changes the brain
        self.ollama = ollama  # jarvis.ollama.Ollama: loads/unloads the local model as the brain switches
        self.reminders_store = reminders  # jarvis.reminders.Reminders, or None
        if reminders is not None:
            reminders.add_listener(self._publish_reminders)  # a timer set by voice shows up on every page
        self.memory_store = memory  # jarvis.memory.Memory, or None
        if memory is not None:
            memory.add_listener(self._publish_memories)
        self.project_store = projects  # jarvis.projects.Projects, or None
        self.project_tools = project_tools  # jarvis.tools.projects.ProjectTools, or None
        if projects is not None:
            projects.add_listener(self._publish_projects)
        self.usage_store: Usage | None = None  # jarvis.usage.Usage: what Claude mode has used (comes with the brain)
        self._take_usage(brain)
        self.addons_store = None  # jarvis.addons.store.Addons: own tools and skills (comes with the brain)
        self._addons_live: frozenset | None = None  # the live set last published: a change warms the local engine
        self._take_addons(brain)
        self.poll_s = poll_s
        self._clients = 0
        self._unknown_run = 0  # now-playing answers in a row that could not find out
        self._unknown_cleared = False  # the bar was already cleared for this run (guarded by _lock)
        self._lock = threading.Lock()
        self._typed: set[_Typed] = set()  # typed questions being answered (guarded by _lock): Stop ends them
        # Voice switches (brain thread) and drawer saves (web threads) must not interleave read-save-apply.
        self._settings_lock = threading.RLock()
        self._poll_stop = threading.Event()
        self._poll_wake = threading.Event()
        # Speech-model moves and engine start/stop that must happen in a fixed order run one after another here.
        self._speech = (config.stt_model_for(config.brain_mode), config.stt_device_for(config.brain_mode))
        self._order_jobs: queue.Queue = queue.Queue()
        self._order_cond = threading.Condition()
        self._order_pending = 0
        self._order_thread: threading.Thread | None = None
        self._owner_mode: str | None = None  # set while game mode has the brain somewhere the owner didn't choose
        self.forgotten = threading.Event()  # set once the brain has dropped the private chat that ended last
        self.forgotten.set()
        self._private_ended: str | None = None  # why the private chat that is ending ends ("expired"), for the page
        if chats is not None:
            chats.add_listener(lambda *_: self.publish_chats())  # every switch changes the list's open row
            chats.add_listener(lambda *_: self.publish_context())  # ... and shows that chat's figures
            chats.add_listener(self._chat_left)  # a private chat that is left is forgotten everywhere
            chats.on_private = self.publish_private
            hub.private_left = chats.private_left
        self._contexts: dict[str | None, ContextSnapshot] = {}  # each chat's last measured request (memory only)
        self._announced: set[str | None] = set()  # chats whose first line was looked at (the list is told once)
        hub.on_user = self._chat_has_a_line
        hub.on_logged = self._publish_logged  # the project counts follow every saved message
        self._take_notes(brain, notes)
        self._take_context(brain)

    def attach(self, brain, spotify, built_with: Config | None = None) -> None:
        """The brain and Spotify, built late: from now on questions are answered, and projects open and close.
        Settings saved meanwhile are handed to the brain too (under the settings lock, so none slips between).
        `built_with`: the config the brain was built from. If the brain mode or the local model was changed since,
        the difference is applied now the way a change after start-up is (the local engine loaded or released, the
        speech model moved), so the result is the same as changing it later."""
        with self._settings_lock:
            ctx = getattr(brain, "ctx", None)
            took_store = False
            if self.project_store is None and getattr(ctx, "projects", None) is not None:
                self.project_store = ctx.projects  # the voice app gives it at the start; this is for the rest
                self.project_store.add_listener(self._publish_projects)
                took_store = True
            self.project_tools = getattr(ctx, "project_tools", None) or self.project_tools
            if brain is not None and brain.config is not self.config:
                brain.config = self.config
                brain.ctx.config = self.config
            self.ollama = getattr(brain, "ollama", None)
            self.reminders_store = getattr(ctx, "reminders", None)
            if self.reminders_store is not None:
                self.reminders_store.add_listener(self._publish_reminders)
            self.memory_store = getattr(ctx, "memory", None)
            if self.memory_store is not None:
                self.memory_store.add_listener(self._publish_memories)
            took_usage = self._take_usage(brain)
            took_addons = self._take_addons(brain)
            self._take_notes(brain)
            self._take_context(brain)
            brain.on_switch = self.switch_brain  # voice switching ("go local") reaches the settings
            brain.on_unrestricted = self.switch_unrestricted
            self.spotify = spotify
            self.brain = brain
            self.starting = False
            if built_with is not None and built_with != self.config:
                self._follow_unrestricted(built_with, self.config)
                self._follow_brain(built_with, self.config)
        # A page that connected while Jarvis was starting was shown no reminders, memories or local models, and no
        # change will tell it: show what the brain brought now.
        self._publish_reminders()
        self._publish_memories()
        if took_usage:
            self._publish_usage()
        self.hub.publish({"type": "settings", **self.settings()})
        if took_store:
            self._publish_projects()
        if took_addons:
            self._publish_addons()
        self._poll_wake.set()  # a page that is already open starts showing the music

    def fail(self, sentence: str) -> None:
        """The brain could not be built: no longer "still starting", but a plain sentence for whatever needs it."""
        with self._settings_lock:
            self.failed = sentence
            self.starting = False

    def _take_notes(self, brain, given=None) -> None:
        """Announce the notes tool's changes to the page: `given`, else the brain's. Only a real one counts: a
        test's MagicMock brain has a fake attribute."""
        from jarvis.tools.notes import Notes
        tool = given if given is not None else getattr(getattr(brain, "ctx", None), "notes", None)
        if not isinstance(tool, Notes) or tool is self.notes_tool:
            return
        self.notes_tool = tool
        tool.on_change = self.publish_notes

    def controls(self) -> dict:
        """Muted and paused, as the assistant has them (both off without one)."""
        return {"muted": getattr(self.assistant, "muted", False) is True,
                "paused": getattr(self.assistant, "paused", False) is True}

    def set_controls(self, muted: bool | None = None, paused: bool | None = None) -> dict:
        """Mute or pause from the page (None: leave as it is). The assistant announces a change itself (the
        `controls` event); the answer is the state after it."""
        if self.assistant is None:
            raise ValueError("Jarvis can't be muted or paused right now.")
        if muted is not None:
            self.assistant.set_muted(muted)
        if paused is not None:
            self.assistant.set_paused(paused)
        return self.controls()

    def stop(self, private: str | None = None) -> bool:
        """Stop from the page: end every typed answer (its reply finished with the words so far) and the voice
        answer or announcement being thought or said. True if anything was cut short. It only sets events that
        belong to one answer: it never takes the project, settings or switching locks.

        `private`: only what was asked in that private chat (it is ending); other chats' answers go on."""
        with self._lock:
            typed = [t for t in self._typed if private is None or t.private == private]
        stopped = False
        for t in typed:
            with t.lock:
                if t.stop.is_set() or t.finished:
                    continue
                t.stop.set()
                stopped = True
                if t.said:
                    self.hub.reply(shown(t.said), [], done=True, reply_id=t.reply_id, **t.shown_in)
                    t.finished = True
        only = () if private is None else (private,)
        if self.assistant is not None and self.assistant.stop_answer(*only):
            stopped = True
        if stopped:
            self.hub.state(self._page_state())  # another chat's answer may still be on its way
        return stopped

    def desktop_folder(self) -> Path:
        return (self._desktop or _default_desktop)()

    def to_recycle_bin(self, path: Path) -> None:
        (self._recycle or _default_recycle)(path)

    def new_general_log(self) -> Path | None:
        """The page log of a general chat: the open one if it is general, else a new one is started (a project's
        chat must not be what a leaving project's unfinished replies fall back to). None while a private chat is
        open: it has no page log."""
        chats = self.chats
        if chats is None:
            return self.config.data_dir / "history.jsonl"
        if chats.current().project is not None:
            chats.start_new(None)
        return chats.history_path(chats.current().id)

    def publish_notes(self) -> None:
        """The notes changed: ping the pages, then the project counts (a note changes a project's `notes`)."""
        self.hub.publish({"type": "notes"})
        self._publish_projects()

    def publish_projects(self) -> None:
        self._publish_projects()

    def chat_listing(self) -> dict:
        """The `chats` event: the recent list over all chats, with the open one marked."""
        if self.chats is None:
            return {"type": "chats", "open": None, "project": None, "items": []}
        return {"type": "chats", **self.chats.listing(ALL)}

    def _chat_has_a_line(self) -> None:
        """A user line was saved: the open chat's first one puts the chat on the list (told once per chat)."""
        chats = self.chats
        if chats is None or self.hub.chat in self._announced:  # (the cheap check first: every question comes here)
            return
        self._announced.add(self.hub.chat)
        if chats.current().saved:
            self.publish_chats()

    def publish_chats(self) -> None:
        try:
            self.hub.publish(self.chat_listing())
        except OSError:
            log.exception("could not list the chats")

    def _not_ready(self) -> str | None:
        """Why there is no brain (and Spotify) to use yet: still starting, or it could not be built. None: there is."""
        if self.failed is not None:
            return self.failed
        return STILL_STARTING if self.starting else None

    def show_window(self) -> bool:
        """Bring up the Jarvis window (or the page in the browser when there is no window)."""
        show = getattr(self.assistant, "show_ui", None)
        if not callable(show):
            return False
        show()
        return True

    # --- the private chat -------------------------------------------------------
    def private_event(self) -> dict:
        """The `private` event: whether the open chat is a private one, and the seconds left before it is erased."""
        chats = self.chats
        left = chats.private_left() if chats is not None else None
        on = left is not None
        return {"type": "private", "on": on, "chat": chats.current().id if on else None, "left": left,
                "idle": PRIVATE_IDLE_S}

    def publish_private(self) -> None:
        """Called by the chat store when a private chat starts, ends or has activity: never raises."""
        try:
            event = self.private_event()
            if not event["on"] and self._private_ended is not None:
                event["ended"] = self._private_ended
            self.hub.publish(event)
        except Exception:  # noqa: BLE001 - a count-down must never break a chat
            log.exception("could not publish the private chat's state")

    def _private_chats(self):
        if self.chats is None:
            raise ValueError("Chats aren't available right now.")
        return self.chats

    def start_private(self) -> dict:
        """The page's toggle, on: a new, empty private chat is open (a general chat: an open project is closed
        first). With one open already, nothing changes."""
        chats = self._private_chats()
        with self.project_lock:
            with from_page():
                store, tools = self.project_store, self.project_tools
                if store is not None and store.current() is not None and not chats.current().private:
                    if tools is not None:
                        tools.close()
                    else:
                        store.close()
                info = chats.start_private()
        return {"id": info.id, "private": True}

    def end_private(self) -> dict:
        """The page's toggle, off: the private chat is erased now (an answer still being written in it is stopped)
        and a new ordinary chat is open. With none open, nothing changes."""
        chats = self._private_chats()
        private = chats.private_id()
        if private is not None:
            self.stop(private)
            with from_page():
                chats.end_private()
        return {"id": chats.current().id, "private": False}

    def touch_private(self, chat_id: str) -> None:
        """Typing in the private chat `chat_id` is activity. Conflict if that chat has ended."""
        if not self._private_chats().touch_private(chat_id):
            raise Conflict(PRIVATE_GONE)

    def check_private(self) -> bool:
        """Erase the private chat if its ten minutes are up. Never in the middle of something: not while a typed
        question is being answered, not while the voice loop listens, thinks or speaks, not while a turn holds the
        brain. True if it was erased."""
        chats = self.chats
        if chats is None:
            return False
        left = chats.private_left()
        if left is None or left > 0:
            return False
        with self._lock:
            if self._typed:
                return False
        if self._assistant_state() != "idle":
            return False
        quiet = getattr(self.brain, "quiet", None)
        self._private_ended = "expired"
        try:
            if quiet is None:
                expired = chats.expire_private()
            else:
                with quiet() as still:
                    expired = bool(still) and chats.expire_private()
        finally:
            self._private_ended = None
        if expired:
            self.publish_context()  # the new chat's figures: while the brain was held still they could not be worked out
        return expired

    def start_private_watch(self, every_s: float = PRIVATE_WATCH_S,
                            stop: threading.Event | None = None) -> threading.Thread:
        """Look at the private chat's time every `every_s` seconds, until `stop` (default: until `stop_polling`,
        so for as long as Jarvis runs)."""
        stop = stop or self._poll_stop

        def run() -> None:
            while not stop.wait(every_s):
                try:
                    self.check_private()
                except Exception:  # noqa: BLE001 - the watch must outlive anything
                    log.exception("the private chat's watch stumbled")

        thread = threading.Thread(target=run, name="private-watch", daemon=True)
        thread.start()
        return thread

    def _chat_left(self, old, new, _by_turn) -> None:
        """A chat listener: a private chat that was left is forgotten by everything that held part of it. The chat
        store and the hub have dropped theirs already; the brain's is dropped on a thread of its own, since this
        may run on the thread of the very turn that left the chat (and the brain waits for that turn to end)."""
        if old is None or getattr(old, "private", False) is not True or old.id == new.id:
            return
        self._contexts.pop(old.id, None)
        self._announced.discard(old.id)
        forget = getattr(self.brain, "forget_chat", None)
        if forget is None:
            return
        self.forgotten.clear()

        def run() -> None:
            try:
                forget(old.id)
            except Exception:  # noqa: BLE001
                log.exception("the brain could not drop the private chat")
            finally:
                self.forgotten.set()

        threading.Thread(target=run, name="private-forget", daemon=True).start()

    # --- typed questions ------------------------------------------------------

    def ask(self, text: str, picture=None, private: str | None = None) -> None:
        """Answer a typed question as text only: never spoken, never ducks the music. `picture`: a
        jarvis.picture.Picture sent with it, which the question is about (with no text: what's in it).

        `private`: the private chat the page wrote it for. Conflict(PRIVATE_GONE) if that chat has ended: what
        was meant for a private chat is never answered, shown or saved in another."""
        text = (text or "").strip()
        if not text and picture is None:
            return
        if private is not None:
            self.touch_private(private)
        threading.Thread(target=self._answer_typed, args=(text, picture, private), name="typed",
                         daemon=True).start()

    def _answer_typed(self, text: str, picture=None, private: str | None = None) -> None:
        t = _Typed()
        t.private = private
        with self._lock:
            self._typed.add(t)  # first: Stop finds it from the moment the question is shown
        try:
            self._answer_registered(t, text, picture, private)
        finally:
            with self._lock:
                self._typed.discard(t)

    def _answer_registered(self, t: _Typed, text: str, picture, private: str | None = None) -> None:
        # What was written for a private chat goes on only while that chat is the open one: the store checks it as
        # it takes the question, the hub as it shows it and its replies, the brain as its turn starts.
        if self.chats is not None:
            try:
                if self.chats.before_user(text, **({} if private is None else {"private": private})):
                    return  # "new chat": a new chat is open; nothing is logged or answered
            except LookupError:
                log.info("a question for a private chat that has ended was dropped")
                return
            if private is None:  # the page did not say (it had not heard yet): the store knows which chat took it
                took = getattr(self.chats, "asked_in_private", None)
                took = took() if callable(took) else None
                private = took if isinstance(took, str) else None
        t.private = private
        # no value of a private turn reaches the log, to this thread's last line (an error's text included)
        with hold_private() if private is not None else nullcontext():
            self._answer_taken(t, text, picture, private)

    def _answer_taken(self, t: _Typed, text: str, picture, private: str | None) -> None:
        """The question is taken (the chat store has it): show it, ask the brain, show the answer."""
        bound = {} if private is None else {"private": private}
        if private is None and self.chats is not None:
            asked_in = getattr(self.chats, "asked_in", None)
            asked_in = asked_in() if callable(asked_in) else None
            bound = {"asked_in": asked_in} if isinstance(asked_in, str) else {}
        shown_in = t.shown_in = {} if private is None else {"chat": private}
        if picture is None:
            shown_as = self.hub.user(text, "typed", **shown_in)
        else:
            shown_as = self.hub.user(text or DEFAULT_QUESTION, "typed", picture=True, **shown_in)
        if private is not None and shown_as is None:
            log.info("a question for a private chat that has ended was dropped")
            return  # its chat ended a moment ago: not shown, not answered, nothing kept
        if "asked_in" in bound:
            shown_in = t.shown_in = {"question": shown_as}
        if self.starting or self.brain is None:
            self.hub.reply(self._not_ready() or STILL_STARTING, [], done=True, **shown_in)
            self.hub.state(self._page_state(exclude=t))
            return
        self.hub.state("thinking")
        result: dict = {}  # this turn's links / silent text (a voice turn may run right after us)
        try:
            if t.stop.is_set():
                return  # stopped before the brain was asked: it never is
            turn = (self.brain.respond(text, stop=t.stop, result=result, **bound) if picture is None
                    else self.brain.respond(text, stop=t.stop, result=result, picture=picture, **bound))
            try:
                for sentence in turn:
                    with t.lock:
                        if t.stop.is_set():
                            break
                        t.said.append(sentence)
                        t.reply_id = self.hub.reply(shown(t.said), [], done=False, reply_id=t.reply_id, **shown_in)
            finally:
                close = getattr(turn, "close", None)
                if close is not None:
                    close()  # a stopped turn's brain lets go of its lock now
            with t.lock:
                if t.stop.is_set():
                    return
                final = shown(t.said) or result.get("silent_text") or ""
                if final:
                    self.hub.reply(final, list(result.get("links") or []), done=True, reply_id=t.reply_id,
                                   **shown_in)
                t.finished = True
            if result.get("silent_text"):
                self.refresh_now_playing()
        except Exception:  # noqa: BLE001 - a typed question must never take Jarvis down
            log.exception("typed question failed")
            with t.lock:
                if not t.stop.is_set():  # a stopped answer was already finished by Stop
                    self.hub.reply(APOLOGY, [], done=True, reply_id=t.reply_id, **shown_in)
                    t.finished = True
        finally:
            self.hub.state(self._page_state(exclude=t))

    def _page_state(self, exclude: _Typed | None = None) -> str:
        """The state the page should show: "thinking" while another typed answer is still being written (a
        stopped one letting go of the brain must not take the next one's Stop button away), else the assistant's."""
        with self._lock:
            typed = [t for t in self._typed if t is not exclude]
        for t in typed:
            with t.lock:
                if not t.stop.is_set() and not t.finished:
                    return "thinking"
        return self._assistant_state()

    def _assistant_state(self) -> str:
        state = getattr(self.assistant, "state", "idle")
        return state if isinstance(state, str) else "idle"

    # --- Spotify --------------------------------------------------------------
    def spotify_action(self, name: str) -> None:
        if name not in _SPOTIFY_ACTIONS:
            raise ValueError(f"Unknown Spotify action {name!r}")
        if self._not_ready():
            raise ValueError(self._not_ready())
        if self.spotify is None:
            raise ValueError("Spotify isn't set up")
        getattr(self.spotify, name)()
        self.refresh_now_playing()

    def set_volume(self, level: int) -> None:
        if self._not_ready():
            raise ValueError(self._not_ready())
        if self.spotify is None:
            raise ValueError("Spotify isn't set up")
        self.spotify.volume(level=int(level))
        self.refresh_now_playing()

    def refresh_now_playing(self) -> None:
        track = self.spotify.now_playing_info() if self.spotify is not None else None
        if track is UNKNOWN:
            # Could not find out (a dropped connection): say nothing, the page keeps the last track. But if
            # Spotify stays unreachable for UNKNOWN_LIMIT answers in a row (about a minute of polling), a
            # frozen track would be a lie: clear the bar once.
            # The poll thread and a page button can both get here: the count is read and changed under the lock
            # (never held across the Spotify call or publish), and ">=" with a "cleared" flag cannot be stepped over.
            with self._lock:
                self._unknown_run += 1
                if self._unknown_run < UNKNOWN_LIMIT or self._unknown_cleared:
                    return
                self._unknown_cleared = True
            track = None
        else:
            with self._lock:
                self._unknown_run = 0
                self._unknown_cleared = False
        self.hub.publish({"type": "nowplaying", "track": track})

    # --- timers and reminders -------------------------------------------------
    def reminders(self) -> dict:
        if self.reminders_store is None:
            return {"now": time.time(), "items": []}
        return self.reminders_store.snapshot()

    def cancel_reminder(self, item_id: str) -> None:
        if self.reminders_store is None or self.reminders_store.cancel(item_id) is None:
            raise ValueError("That one is already gone")

    def _publish_reminders(self) -> None:
        self.hub.publish({"type": "reminders", **self.reminders()})

    # --- memory ---------------------------------------------------------------
    def memories(self) -> dict:
        return self.memory_store.snapshot() if self.memory_store is not None else {"items": []}

    def forget_memory(self, fact_id: str) -> None:
        if self.memory_store is None or self.memory_store.forget(fact_id) is None:
            raise ValueError("That one is already gone")

    def remembered(self, chat_id: str, saved: list) -> None:
        """The automatic memory pass saved `saved` (a list of memory_pass.Saved) from this chat: each is a line in
        the chat, "Remembered: ...", with an Undo."""
        chats = self.chats
        if chats is None or not saved:
            return
        path, project = chats.history_path(chat_id), chats.info(chat_id).project
        if path is None:  # a private chat has no page log (and the memory pass never reads one)
            return
        for s in saved:
            self.hub.add_note(path, project, {
                "id": uuid.uuid4().hex[:12], "role": "note", "kind": "remembered", "text": f"Remembered: {s.text}",
                "fact_id": s.fact_id, "old_text": s.old_text, "new_text": s.text, "undone": False,
                "time": time.time()})

    def undo_remembered(self, chat_id: str, note_id: str) -> None:
        """Undo one "Remembered: ..." line: the fact is forgotten, or (a replacement) put back as it was."""
        chats, memory = self.chats, self.memory_store
        if chats is None or memory is None:
            raise ValueError("That one is already gone")
        if not isinstance(chat_id, str) or not CHAT_ID.fullmatch(chat_id):  # "C:" would leave the data folder
            raise ValueError("That isn't a chat.")
        path = chats.history_path(chat_id)
        if path is None:  # a private chat: nothing is ever remembered from it, so there is nothing to undo
            raise ValueError("That one is already gone")
        with self._undo_lock:
            note = self.hub.note(path, note_id)
            if note is None or note.get("kind") != "remembered":
                raise ValueError("That one is already gone")
            if note.get("undone"):
                raise ValueError("That one was already undone")
            old, fact_id = note.get("old_text"), note.get("fact_id", "")
            saved = note.get("new_text")
            if not isinstance(saved, str):  # a note from before the text was kept in it
                saved = str(note.get("text", "")).removeprefix("Remembered: ")
            current = next((f for f in memory.items() if f.id == fact_id), None)
            if current is None:
                raise ValueError("That one was already undone")
            if current.text != saved:  # the user (or a later pass) changed it: it is no longer what was saved
                raise ValueError("That memory has changed since, so I left it as it is.")
            if old is None:
                gone = memory.forget(fact_id) is not None
            else:
                gone = memory.edit(fact_id, old) is not None
            if not gone:
                raise ValueError("That one was already undone")
            self.hub.update_note(path, note_id, {"undone": True})

    def clear_memories(self) -> None:
        if self.memory_store is not None:
            self.memory_store.clear()

    def _publish_memories(self) -> None:
        self.hub.publish({"type": "memories", **self.memories()})

    # --- projects -------------------------------------------------------------
    def projects(self) -> dict:
        return self.project_store.listing() if self.project_store is not None else {"open": None, "items": []}

    def _tools(self):
        """The project tools, or a sentence: they come with the brain (they tie the CAD project)."""
        if self.project_tools is None:
            raise ValueError(self._not_ready() or "Projects aren't available right now.")
        return self.project_tools

    def open_project(self, name: str) -> str:
        """The page picked a project: not a turn of Jarvis's, so no answer being written moves with the switch."""
        with self.project_lock:
            tools = self._tools()
            if self.project_store is not None:  # the page switches between projects that exist; it never makes one
                cleaned = check_name(name)  # a bad name: ValueError, as before
                if self.project_store.find(cleaned) is None:
                    self._publish_projects()  # the page's list is out of date: show it the real one
                    raise NoSuchProject(NO_PROJECT.format(name=cleaned))
            with from_page():
                return tools.open(name)

    def close_project(self) -> str:
        with self.project_lock:
            tools = self._tools()
            with from_page():
                return tools.close()

    def _publish_projects(self, _name=None) -> None:
        self.hub.publish({"type": "projects", **self.projects()})

    def _publish_logged(self, project: str) -> None:
        """A message was saved in `project`'s page log: only its counts are read again (this runs on the thread
        that saved it, the voice thread before the brain is asked)."""
        store = self.project_store
        if store is None:
            return
        self.hub.publish({"type": "projects", **store.listing(only=project)})

    # --- the context meter ------------------------------------------------------
    def _take_context(self, brain) -> None:
        if brain is not None:
            brain.on_context = self._measured

    def _measured(self, snap: ContextSnapshot) -> None:
        """A request was answered (on the brain's thread): remember it for its chat, show it if that chat is open."""
        self._contexts[snap.chat] = snap
        if snap.chat == self._open_chat():
            self.hub.publish(snap.event())

    def _open_chat(self) -> str | None:
        return self.chats.current().id if self.chats is not None else self.hub.chat

    def context_event(self) -> dict | None:
        """The open chat's `context` event: its last measured request, else an estimate (None when there is
        nothing to estimate from: no brain yet, or a turn is running)."""
        chat = self._open_chat()
        mode = getattr(getattr(self.brain, "config", None), "brain_mode", None)
        snap = self._contexts.get(chat)
        if snap is None or snap.mode != mode:
            estimate = getattr(self.brain, "context_estimate", None)
            snap = estimate(chat) if estimate is not None and not self._not_ready() else snap
        return snap.event() if isinstance(snap, ContextSnapshot) else None

    def publish_context(self) -> None:
        try:
            event = self.context_event()
            if event is not None:
                self.hub.publish(event)
        except Exception:  # noqa: BLE001 - a meter must never break a switch
            log.exception("could not publish the context")

    # --- Claude usage ---------------------------------------------------------
    def _take_usage(self, brain) -> bool:
        """Follow the brain's usage store. Only a real one counts: a test's MagicMock brain has a fake attribute."""
        store = getattr(brain, "usage", None)
        if not isinstance(store, Usage) or store is self.usage_store:
            return False
        self.usage_store = store
        store.add_listener(self._publish_usage)
        return True

    def usage(self) -> dict:
        """The drawer's lines and note; empty until there is a store (the brain is built late)."""
        if self.usage_store is None:
            return {"lines": [], "note": ""}
        return self.usage_store.summary()

    def _publish_usage(self) -> None:
        """Called by the store after each record, on the store's own thread: never raises."""
        try:
            self.hub.publish({"type": "usage", **self.usage()})
        except Exception:  # noqa: BLE001 - a page that cannot be told must never break a turn
            log.exception("could not publish the Claude usage")

    # --- own tools and skills (spec 12.3) ---------------------------------------
    def _take_addons(self, brain) -> bool:
        """Follow the brain's add-ons store. Only a real one counts: a test's MagicMock brain has a fake attribute."""
        from jarvis.addons.store import Addons
        store = getattr(getattr(brain, "ctx", None), "addons", None)
        if not isinstance(store, Addons) or store is self.addons_store:
            return False
        self.addons_store = store
        self._addons_live = store.snapshot().live
        store.add_listener(self._publish_addons)
        return True

    def _addons(self):
        """The store, or ValueError: still starting (or failed), or Jarvis has none."""
        if self._not_ready():
            raise ValueError(self._not_ready())
        if self.addons_store is None:
            from jarvis.addons.files import NOT_AVAILABLE
            raise ValueError(NOT_AVAILABLE)
        return self.addons_store

    def _feature_off(self) -> str | None:
        return FEATURE_OFF if self.config.phone_access == "tailnet" else None

    @staticmethod
    def _sha256(value) -> str:
        if not isinstance(value, str):
            raise ValueError("sha256 must be a string")
        return value

    def addons_view(self, here: bool, owner_device: bool) -> dict:
        """The Tools & skills view, with what this request may do."""
        return {**self._addons().view(), "here": here, "owner_device": owner_device,
                "feature_off": self._feature_off()}

    def addons_item(self, kind: str, name: str) -> dict:
        return self._addons().item(kind, name)

    def addons_reload(self) -> dict:
        """Read both folders again; the view without the request's flags (the route adds them)."""
        store = self._addons()
        store.reload()
        return {**store.view(), "feature_off": self._feature_off()}

    def addons_save(self, kind: str, name: str, body: dict, *, here: bool) -> dict:
        """Save the whole text (always left off). A new file is the owner's only when saved in the window."""
        text, new, before = body.get("text"), body.get("new"), body.get("sha256_before")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        if not isinstance(new, bool):
            raise ValueError("new must be true or false")
        if before is not None and not isinstance(before, str):
            raise ValueError("sha256_before must be a string or null")
        return self._addons().save(kind, name, text, new=new, sha256_before=before, in_window=here)

    def addons_on(self, kind: str, name: str, sha256, *, here: bool) -> dict:
        """Switch on the bytes whose hash was shown. A tool only in Jarvis's own window (the guard said so already;
        this is the second lock)."""
        if kind == "tools" and not here:
            raise PcOnly(PC_ONLY)
        store = self._addons()
        return store.switch_on(kind, name, self._sha256(sha256), in_window=here)

    def addons_off(self, kind: str, name: str) -> dict:
        return self._addons().switch_off(kind, name)

    def addons_delete(self, kind: str, name: str) -> dict:
        return {"moved_to": str(self._addons().delete(kind, name))}

    def addons_test(self, name: str, sha256, args, *, here: bool) -> dict:
        """Run the saved bytes whose hash was shown, once; only in Jarvis's own window."""
        if not here:
            raise PcOnly(PC_ONLY)
        store = self._addons()
        sha256 = self._sha256(sha256)
        if not isinstance(args, dict):
            raise ValueError("args must be an object")
        return store.test_run(name, sha256, args)

    def addons_open(self, kind: str, *, here: bool) -> None:
        """Open the tools, skills or removed folder in Explorer; only in Jarvis's own window."""
        if not here:
            raise PcOnly(PC_ONLY)
        self._addons().open_folder(kind)

    def addons_event(self) -> dict:
        """The `addons` event from the store's cached rows: never raises, never reads the disk."""
        empty = {"type": "addons", "version": 0, "waiting": 0, "tools": [], "skills": [], "notice": None,
                 "feature_off": None}
        store = self.addons_store
        if store is None:
            return empty
        try:
            view = store.view()
            return {"type": "addons", **{key: view[key] for key in _ADDONS_EVENT_KEYS},
                    "feature_off": self._feature_off()}
        except Exception:  # noqa: BLE001 - a page that cannot be told must never break anything
            log.exception("could not make the addons event")
            return empty

    def _publish_addons(self) -> None:
        """Called by the store after each change, on the thread that made it: never raises. When what is live
        changed and the brain is local, the engine reads the new prompt and tools ahead of the next turn."""
        try:
            self.hub.publish(self.addons_event())
            store = self.addons_store
            if store is None:
                return
            live = store.snapshot().live
            changed, self._addons_live = live != self._addons_live, live
            brain = self.brain
            if changed and brain is not None and getattr(getattr(brain, "config", None), "brain_mode", None) == "local":
                brain.warm_up_soon()
        except Exception:  # noqa: BLE001
            log.exception("could not publish own tools and skills")

    # --- settings -------------------------------------------------------------
    def settings(self) -> dict:
        installed = self.ollama.installed() if self.ollama is not None else []
        return {**{key: getattr(self.config, key) for key in EDITABLE}, "voices": list(VOICES),
                "local_models": installed, "unrestricted_ready": self._can_unrestrict(), "version": __version__}

    def _can_unrestrict(self) -> bool:
        """Whether the local engine has the unrestricted add-on (Ollama never does)."""
        can = getattr(self.ollama, "can_unrestrict", None)
        return can is not None and can() is True

    def _local_line(self) -> str:
        return FREE_ON if self.config.unrestricted and self._can_unrestrict() else LOCAL_ON

    def switch_unrestricted(self, on: bool) -> str:
        """A spoken or typed "go unrestricted" (local mode too, if it is off) / "back to normal". Returns the line
        Jarvis says."""
        with self._settings_lock:
            if on and not self._can_unrestrict():
                return NOT_SET_UP
            changes = {} if self.config.unrestricted is on else {"unrestricted": on}
            if on and self.config.brain_mode != "local":
                changes["brain_mode"] = "local"
            if not changes:
                return ALREADY_FREE if on else ALREADY_NORMAL
            self._apply(changes, save=True)
        if "brain_mode" in changes:
            self._owner_switched()  # outside the lock, as in switch_brain
        return FREE_ON if on else FREE_OFF

    def switch_brain(self, mode: str, temporary: bool = False) -> str:
        """A spoken or typed "go local" / "back to Claude". Returns the line Jarvis says.

        `temporary` (game mode): switch the running Jarvis only; config.toml keeps the owner's choice."""
        with self._settings_lock:
            if temporary and self._owner_mode is None:
                self._owner_mode = self.config.brain_mode  # what the owner chose; config.toml still says so
            if mode == self.config.brain_mode and self._owner_mode is not None and not temporary:
                self._apply({"brain_mode": mode}, save=True)  # the owner's word during a game: keep it for a restart
                line = self._local_line() if mode == "local" else API_ON
            elif mode == self.config.brain_mode:
                if mode == "local" and self.ollama is not None:
                    self.ollama.ensure(self.config.local_model)  # quietly fixes a stopped Ollama
                line = ALREADY_LOCAL if mode == "local" else ALREADY_API
            else:
                self._apply({"brain_mode": mode}, save=not temporary, temporary=temporary)
                line = self._local_line() if mode == "local" else API_ON
            if temporary and mode == self._owner_mode:
                self._owner_mode = None  # game mode is back where the owner had it
        if not temporary:
            self._owner_switched()  # outside the lock: game mode may be mid-switch itself
        return line

    def _owner_switched(self) -> None:
        if self.on_owner_switch is not None:
            try:
                self.on_owner_switch()
            except Exception:  # noqa: BLE001
                log.exception("game mode could not be told about the switch")

    def update_settings(self, changes: dict) -> dict:
        """Check, save to config.toml, then apply to the running Jarvis. ValueError changes nothing."""
        if changes.get("unrestricted") is True and not self._can_unrestrict():
            raise ValueError(NOT_SET_UP)
        settings = self._apply(changes, save=True)
        if "brain_mode" in changes:
            self._owner_switched()
        return settings

    def _apply(self, changes: dict, save: bool, temporary: bool = False) -> dict:
        with self._settings_lock:
            new = validate_settings(self.config, changes)
            if save and "brain_mode" in changes:
                self._owner_mode = None  # the owner has spoken: nothing is temporary any more
            if save:
                save_settings(self.config_path, {key: getattr(new, key) for key in changes})
            old, self.config = self.config, new
            if self.brain is not None:
                # A new brain or home city starts a new conversation: the brain does that itself, under its lock.
                self.brain.config = new
                self.brain.ctx.config = new
            if self.assistant is not None:
                self.assistant.config = new
            if self.wake is not None:
                self.wake.threshold = new.wake_threshold
            if self.speaker is not None and new.tts_voice != old.tts_voice:
                self.speaker.set_voice(new.tts_voice)
            self._follow_unrestricted(old, new)  # first: a model loaded by the next line starts the right way
            self._follow_brain(old, new, temporary=temporary)
        settings = self.settings()
        self.hub.publish({"type": "settings", **settings})
        log.info("settings changed: %s", sorted(changes))
        return settings

    def _follow_unrestricted(self, old: Config, new: Config) -> None:
        follow = getattr(self.ollama, "set_unrestricted", None)
        if old.unrestricted != new.unrestricted and follow is not None:
            follow(new.unrestricted)  # with the add-on gone too: "off" must reach a server that still has it

    def _follow_brain(self, old: Config, new: Config, temporary: bool = False) -> None:
        """Keep the speech model and the local engine out of each other's way in graphics memory (background, never
        raises). Whisper leaves the card BEFORE the engine loads; the engine is stopped BEFORE Whisper goes back.
        A temporary (game mode) change leaves Whisper where the local mode puts it: a game is using the card."""
        mode = "local" if temporary else new.brain_mode
        target = (new.stt_model_for(mode), new.stt_device_for(mode))
        engine = self.ollama
        if engine is None:
            self._speech_to(target)
            return
        leaving = old.brain_mode == "local" and new.brain_mode != "local"
        swapping = old.brain_mode == "local" and new.brain_mode == "local" and old.local_model != new.local_model
        loading = new.brain_mode == "local" and (old.brain_mode != "local" or swapping)
        moves = getattr(self.assistant, "transcriber", None) is not None and target != self._speech

        def job() -> None:
            if leaving:
                engine.release()
                self._wait_engine(engine)  # the card is free before Whisper takes it back
            elif swapping:
                engine.release(old.local_model)
            self._speech_to(target, wait=moves and target[1] != "cuda")  # off the card: done before the engine loads
            if loading:
                engine.ensure(new.local_model)

        self._sequenced(job, ordered=moves)

    @staticmethod
    def _wait_engine(engine) -> None:
        wait = getattr(engine, "wait_idle", None)
        if callable(wait):
            wait()

    def _speech_to(self, target: tuple[str, str], wait: bool = False) -> None:
        """The speech model `target` = (model, device) runs from now on (a background move; nothing if unchanged)."""
        transcriber = getattr(self.assistant, "transcriber", None)
        if transcriber is None:
            return
        model, device = target
        transcriber.move_to(device, model=model)
        self._speech = target
        if wait:
            transcriber.wait_moved()

    def _sequenced(self, job, ordered: bool) -> None:
        """Run `job` now when nothing needs ordering, else after the earlier ordered jobs, in the background."""
        with self._order_cond:
            if not ordered and self._order_pending == 0:
                inline = True
            else:
                inline = False
                self._order_pending += 1
                if self._order_thread is None:
                    self._order_thread = threading.Thread(target=self._order_worker, name="speech-order", daemon=True)
                    self._order_thread.start()
                self._order_jobs.put(job)
        if inline:
            job()

    def _order_worker(self) -> None:
        while True:
            job = self._order_jobs.get()
            try:
                job()
            except Exception:  # noqa: BLE001 - never let a background move take Jarvis down
                log.exception("speech model / local engine change failed")
            finally:
                with self._order_cond:
                    self._order_pending -= 1
                    self._order_cond.notify_all()

    def wait_idle(self, timeout: float | None = None) -> bool:
        """Wait until every ordered background change has finished (for tests and shutdown)."""
        with self._order_cond:
            return self._order_cond.wait_for(lambda: self._order_pending == 0, timeout)

    def preview_voice(self, voice: str) -> None:
        if not isinstance(voice, str) or not _VOICE.match(voice):
            raise ValueError(f"Unknown voice {voice!r}")
        if self.speaker is None:
            raise ValueError("No voice available")
        threading.Thread(target=self._preview, args=(voice,), name="preview", daemon=True).start()

    def _preview(self, voice: str) -> None:
        try:
            self.speaker.set_voice(voice)
            self.speaker.speak([PREVIEW_LINE], threading.Event())
        except Exception:  # noqa: BLE001
            log.exception("voice preview failed")
        finally:
            self.speaker.set_voice(self.config.tts_voice)

    # --- now-playing polling (only while a page is open) ----------------------
    def client_connected(self) -> None:
        with self._lock:
            self._clients += 1
        self._poll_wake.set()

    def client_disconnected(self) -> None:
        with self._lock:
            self._clients = max(0, self._clients - 1)

    def start_polling(self) -> None:
        self._poll_stop.clear()
        threading.Thread(target=self._poll, name="nowplaying", daemon=True).start()

    def stop_polling(self) -> None:
        self._poll_stop.set()
        self._poll_wake.set()

    def _poll(self) -> None:
        while not self._poll_stop.is_set():
            if self._clients > 0 and self.spotify is not None:
                try:
                    self.refresh_now_playing()
                except Exception:  # noqa: BLE001
                    log.exception("now playing poll failed")
                self._poll_wake.wait(self.poll_s)
            else:
                self._poll_wake.wait()  # sleep until a page opens
            self._poll_wake.clear()
