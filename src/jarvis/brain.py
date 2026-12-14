"""The brain: Claude with tools, streamed sentence by sentence for speech."""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import date

import anthropic
import httpx

from jarvis import fallback
from jarvis.addons.files import CALL_S, FILLER_AFTER_S, OWN_PREFIX, OWN_SPENT_MSG, OWN_TURN_S, START_WAIT_S
from jarvis.addons.store import EMPTY, Snapshot
from jarvis import context_view
from jarvis.config import Config
from jarvis.fold import (FOLD_MAX_TOKENS, FOLD_PROMPT, RECORD_CHARS, SUMMARY_CHARS, SUMMARY_PROMPT, fit_record,
                         fit_summary, fold_input, summary_input)
from jarvis.persona import (LOCAL_PERSONA, PERSONA, PICTURE_LINE_GONE, PICTURE_LINE_KEPT,  # noqa: F401
                            PROJECT_LINE, system_prompt)  # re-exported for tests
from jarvis.picture import DEFAULT_QUESTION, KEEP_SIDE
from jarvis.sentences import SentenceSplitter
from jarvis.tools import look
from jarvis.tools.calendar import REMOVED_MSG
from jarvis.tools.outcome import ToolOutcome
from jarvis.tools.registry import (CAD_TOOLS, TOOLS, ToolContext, TurnExtras, dispatch, quiet_success, run_tool,
                                  web_search_tool)
from jarvis.usage import Usage, record_stream
from jarvis.weather_speech import speak_weather as _speak_weather

log = logging.getLogger(__name__)

SAID_FRESH_S = 300  # a reply to something Jarvis said unprompted comes within this long
# A chat is kept whole and sent as long as it fits: Claude's budget and llama-server's, in (estimated) tokens. The
# local one needs `-c 131072` in config.toml's llama_args (the code does not set it). Ollama keeps its window.
BUDGET_API = 80_000
BUDGET_LLAMA = 100_000
CHARS_PER_TOKEN = 4
FACTOR_MIN, FACTOR_MAX = 0.5, 3.0  # the correction learned from real counts stays within this
FACTOR_KEEP = 0.5  # how much of the factor before is kept when a new real count arrives
FOLD_AT = 0.75  # a chat is summarised when what is not summarised yet fills this much of the budget...
FOLD_TO = 0.4  # ...down to this much
LOCAL_FOLD_TOKENS = 8_000  # the most one local summary call reads: llama-server reads the prompt before it answers
SUMMARY_PIECES = 8  # summary calls in a row for one chat (each carries at most FOLD_TO of the budget)
MAX_TURNS_LOCAL = 6  # Ollama's default context is 4,096 tokens; the prompt + tools take ~2,450 (measured)
# A project's own exchange file (no chat store: the older tests) keeps turn windows; the chat store keeps by token
# budget instead. The record is folded by `chat_passes`, not here.
_PROJECT_WINDOW_API = 10
_PROJECT_WINDOW_LLAMA = 20
# A project's record in Ollama's prompt: 4,096 - ~2,450 leaves ~1,650 tokens, and the 4,000-character record
# (~1,000 tokens) would leave too little for six turns and the answer. 1,500 characters (~400 tokens) leaves ~1,250.
# Only what Ollama is shown: the file keeps the whole record, and Claude and llama-server see all of it.
RECORD_CHARS_OLLAMA = 1500
# Memories in the system prompt, the same in both modes: 22,000 characters (~5,500 tokens), the newest first. Memory
# holds up to 300 (usually short ones, so all fit); only past the budget do the oldest drop out of what Jarvis sees.
MEMORY_CHARS_API = 22000
MEMORY_CHARS_LOCAL = 22000
THINKING_ON = {"type": "enabled", "budget_tokens": 2048}  # local "think hard"
THINKING_OFF = {"type": "disabled"}
MAX_TOKENS = 4096  # includes thinking
MAX_TOKENS_API = 8192  # Claude: a whole SolidWorks build is one cad_build call with every step in it
MAX_LOOPS = 8
MAX_LOOPS_CAD = 40  # a mechanism: one cad_build per part, then the assembly, checks and exports
MAX_LINKS = 5
SEARCH_RESULT_LINKS = 3  # when Claude cites nothing, show the first few search results

SEARCH_FILLER = "One moment, sir."
REFUSAL_MSG = "I'm afraid I can't help with that, sir."
OFFLINE_MSG = "I can't reach the internet right now, sir."
CREDENTIALS_MSG = "I can't reach Claude with the current credentials, sir."
BUSY_MSG = "Claude is busy at the moment, sir. Try again in a few seconds."
ERROR_MSG = "Something went wrong on my end, sir."
LOST_MSG = "I'm afraid I lost my train of thought, sir."
DONE_MSG = "That's done, sir, but I lost the connection before I could confirm it."
# A change this turn didn't all get done (a CAD batch that stopped part-way): "That's done" would be false
PARTLY_DONE_MSG = "Some of that is done, sir, but I lost the connection before I could confirm it."
NO_SWITCH_MSG = "I can't switch brains right now, sir."
KEPT_MSG = "Kept it, sir."  # a no to "Remove ..., sir?"
LAPSED_MSG = "That question has lapsed, sir. Ask me again to remove it."
LOCAL_OFFLINE_MSG = "I can't reach the local AI, sir."
LOCAL_MISSING_MSG = "The local model {name} isn't downloaded, sir."
LOCAL_SLOW_MSG = "The local model is taking too long, sir."
# After a failed fold, the next try waits for this many more kept exchanges or this long, whichever comes first.
FOLD_RETRY_EXCHANGES = 3
FOLD_RETRY_S = 600
# An own tool's runner ends its two phases (START_WAIT_S, then at most CALL_S) on its own; past them and this grace
# the turn stops waiting for it, so one call holds a turn for at most START_WAIT_S + CALL_S + 2 * OWN_GRACE_S.
OWN_GRACE_S = 5
_monotonic = time.monotonic  # only _own_call reads it: tests drive the filler and the 45 s budget with a fake clock

_TIMER_COMMANDS = {"set_timer", "cancel_reminder", "list_reminders", "snooze_reminder"}
_MEMORY_COMMANDS = {"remember", "forget", "list_memories"}
_PC_COMMANDS = {"lock_pc", "pc_volume"}
_PROJECT_COMMANDS = {"project"}
_THINK_HARD = re.compile(r"^\s*(?:hey\s+)?(?:jarvis[,\s]*)?think (?:hard|carefully)\b", re.I)
# The AI saying it kept something ("I'll remember that", "I've noted it"); not "I remember", which is recalling.
_CLAIMS_KEPT = re.compile(r"\bI(?:'ll| will|'ve| have)\s+(?:remember|noted|(?:make|made) a note)\b", re.I)
# Asides around a fact the user mentioned: "Jarvis, ...", "..., by the way."
_ASIDE = re.compile(r"^(?:(?:hey |ok |okay )?jarvis|oh|so|well|by the way|btw|just so you know)[\s,.!]+"
                    r"|[\s,]+(?:by the way|btw|jarvis)[\s.!]*$", re.I)

# Local mode gets every tool but escalate (there is no senior model to hand over to). The CAD tools were left out
# for the old 14B model; Qwen4 has the room (they add ~2,500 tokens to a 32k context, read once: see warm_up).
# cad_view and project_picture: a picture only Claude can look at.
_NOT_LOCAL = {"escalate", "cad_view", "project_picture"}
LOCAL_TOOLS = [t for t in TOOLS if t["name"] not in _NOT_LOCAL]
_LOCAL_TOOL_NAMES = {t["name"] for t in LOCAL_TOOLS}
_WRITTEN_NAME = re.compile(r"\W*([a-z]+(?:_[a-z]+)+)")
_OWN_WRITTEN = re.compile(r"\W*([a-z][a-z0-9_]*)")  # own names may hold digits (my_inch2mm)


def _same_or_prefix(word: str, names) -> bool:
    return any(n == word or n.startswith(word + "_") or word.startswith(n + "_") for n in names)


def _written_call(text: str, extra: Sequence[str] = ()) -> bool:
    """A reply that starts with a tool's name, like 'spotify_play_playlist "My Playlist"' or 'spotify_playLiked
    songs.': with thinking off, qwen3 sometimes writes the call out instead of making it. `extra` are the turn's own
    names (use_skill, my_*): they count only for a word with an underscore that is longer than "my", so a spoken
    "my apologies, sir." is never taken for a call."""
    m = _WRITTEN_NAME.match(text)
    if m and _same_or_prefix(m[1], _LOCAL_TOOL_NAMES):
        return True
    if extra:
        own = _OWN_WRITTEN.match(text)
        if own and "_" in own[1] and len(own[1]) > len(OWN_PREFIX) and _same_or_prefix(own[1], extra):
            return True
    return False


@dataclass
class _Turn:
    """What one turn is doing; set at its start (the brain's lock is held for the whole turn)."""
    mode: str = "api"
    think: bool = False  # "think hard"
    filler_said: bool = False  # "One moment, sir." at most once per turn
    restarted: bool = False  # tried starting a stopped Ollama this turn
    waited: bool = False  # waited for a local model that was still loading (llama-server's 503) this turn
    send_thinking: bool = True  # local: send the thinking setting (dropped if the model refuses it)
    send_tools: bool = True  # local: send tools (dropped if the model refuses them)
    briefing: str | None = None  # fetched for the AI this turn; the fallback says it rather than fetch it again
    asked_again: bool = False  # local: asked again (thinking) after a tool call written out as text
    refused: bool = False  # Claude refused: the whole turn leaves the history, as a cancelled one does
    picture: bool = False  # a question about a picture the user sent: no keyword commands, not even as fallback
    changed: bool = False  # a tool changed something this turn: a model call failing after that doesn't erase it
    partial: bool = False  # ... and one such change didn't all get done (a batch that stopped part-way)
    loop_limit: int = MAX_LOOPS  # tool rounds this turn: MAX_LOOPS_CAD once a CAD tool ran
    project: str | None = None  # the project open when the turn started; its exchange is kept only there
    kept: bool = False  # the turn left a finished user/assistant pair in the messages
    user_text: str = ""  # what the project's exchange keeps as the user's words
    chat: str | None = None  # the chat open when the turn started (with a chat store); its exchange is kept where it lands
    unfolded: int = 0  # the chat's (or project's) exchanges not yet summarised at the turn's start (what _trim keeps)
    # A picture sent in a project, saved only with the turn's exchange: (picture, question, number said, the
    # user text kept if it can't be saved after all)
    picture_to_keep: tuple | None = None
    addons: Snapshot = EMPTY  # the own tools and skills of this turn, taken once at its start
    own_seconds: float = 0.0  # time own tools have taken this turn

    @property
    def local(self) -> bool:
        return self.mode == "local"


class AsideFailed(Exception):
    """A background model call that was cut off, refused or failed."""


class Brain:
    def __init__(self, client, config: Config, ctx: ToolContext, clock: Callable[[], float] = time.monotonic,
                 local_client=None, ollama=None, spawn: Callable[[Callable[[], None]], None] | None = None,
                 usage: Usage | None = None):
        self.client = client  # Claude
        self.usage = usage  # where Claude's requests are counted (None: nowhere); the local client's never are
        self.local_client = local_client  # Ollama's Claude-compatible endpoint, for local mode
        self.ollama = ollama  # the local engine (jarvis.ollama.Ollama or jarvis.llama.LlamaServer): cold-model check,
        # restarting a stopped one
        self.config = config
        self.ctx = ctx
        self.clock = clock
        self.messages: list[dict] = []
        self._system_blocks: list[dict] | None = None
        self._lock = threading.Lock()
        # For the interface, final once respond() is exhausted: links behind the answer, and what a silent
        # (music) turn did, since nothing is spoken for it.
        self.last_links: list[dict] = []
        self.last_silent_text: str | None = None
        self._turn = _Turn()
        # Set by the interface: called with "local" or "api" for a spoken/typed switch; returns the line to say.
        self.on_switch: Callable[[str], str] | None = None
        # Set by the service: called with a ContextSnapshot after each request of a turn (the page's context meter).
        self.on_context: Callable[[context_view.ContextSnapshot], None] | None = None
        self._measured: context_view.ContextSnapshot | None = None  # the request being answered, before its real count
        self._snapshot_raw = 0
        self._measured_raw = 0  # the uncorrected estimate of the request being answered
        self._factors: dict[str, float] = {}  # per mode: real input / estimated input, learned (memory only)
        self._system_pieces: dict = {}  # what the frozen system prompt holds besides the persona (see _system_prompt)
        self._conversation_key: tuple | None = None  # (brain_mode, home_city, project) the conversation started with
        self._said: tuple[float, str] | None = None  # (when, what) Jarvis last said unprompted
        self._memory_seen = 0  # memory.version the system prompt was built from
        # Set by game mode: the running game's title, or None. It goes into the system prompt from the next turn.
        self.playing: Callable[[], str | None] = lambda: None
        self._playing_seen: str | None = None
        # Runs a fold off the turn's thread; tests pass one that runs it inline.
        self.spawn: Callable[[Callable[[], None]], None] = spawn or _spawn_thread
        self._fold_lock = threading.Lock()  # one fold at a time; held from spawning it until it ends
        # Turns waiting for the brain lock: a local fold gives way to them (see _fold).
        self._turns_waiting = 0
        self._waiting_lock = threading.Lock()
        self._fold_failed: dict[str, tuple[int, float]] = {}  # project -> (exchanges then, when): the back-off
        self._project_version_seen = 0  # the store's version the system prompt was built from
        self._chat_version_seen = 0  # the chat store's version (summary writes) the system prompt was built from
        self._loaded_skills: set[str] = set()  # skills use_skill loaded in this conversation (by key)

    def note_said(self, text: str) -> None:
        """Jarvis just said `text` unprompted (a reminder going off): the AI hears it with the next question, so
        "remind me in 10 minutes" or "5 more minutes" has something to refer to. A removal question still
        waiting for its yes is dropped: it is no longer the last thing Jarvis said, so a yes isn't to it."""
        self._said = (self.clock(), text)
        self.drop_pending_removal()

    def reset(self) -> None:
        self.messages = []
        self._system_blocks = None  # frozen per conversation (see _system)
        self._loaded_skills.clear()  # one load of a skill per conversation

    # --- public ------------------------------------------------------------
    @contextmanager
    def quiet(self, why: list[str] | None = None) -> Iterator[bool]:
        """Hold the brain still for a page action that must not race a turn (renaming or deleting a project): yields
        True with no turn and no fold running and none able to start until the block ends; yields False, holding
        nothing, when a turn or a fold is running or a turn is waiting. `why`: told the reason it gave way, "fold"
        (a project fold runs, in either mode) or "turn"."""
        if not self._fold_lock.acquire(blocking=False):
            if why is not None:
                why.append("fold")
            yield False
            return
        with self._waiting_lock:
            waiting = self._turns_waiting
        if waiting or not self._lock.acquire(blocking=False):
            self._fold_lock.release()
            if why is not None:
                why.append("turn")
            yield False
            return
        try:
            yield True
        finally:
            self._lock.release()
            self._fold_lock.release()

    def respond(self, text: str, stop: threading.Event | None = None, result: dict | None = None,
                picture=None) -> Iterator[str]:
        """Speakable sentences for `text`. Setting `stop` (or closing the generator) cancels the
        turn: no further tool calls run and the turn is removed from history.

        `picture` (a jarvis.picture.Picture the user sent from the page) makes `text` a question about it.

        `result`, if given, receives this turn's "links" and "silent_text" before the lock is released (the
        last_* attributes may already belong to the next turn by the time the caller reads them)."""
        with self._waiting_lock:
            self._turns_waiting += 1  # a local fold that holds the lock sees this and gives way
        try:
            self._lock.acquire()  # one turn at a time, even if an interrupted turn is still unwinding
        finally:
            with self._waiting_lock:
                self._turns_waiting -= 1
        try:
            if stop is not None and stop.is_set():
                # Stopped while it waited for the lock: no command, no brain switch, no tool, nothing kept.
                self.last_links, self.last_silent_text = [], None
                return
            said: list[str] = []
            turn = self._respond_locked(text, stop, picture)
            try:
                for sentence in turn:
                    said.append(sentence)
                    yield sentence
            finally:
                turn.close()  # closed or failed here: its own clean-up (the roll-back) runs now, under the lock
            due = self._keep_exchange(said)  # only a turn that ran to its end
            by_chat = self._turn.chat is not None
        finally:
            if result is not None:
                result.update(links=list(self.last_links), silent_text=self.last_silent_text)
            self._lock.release()
        if due is not None and by_chat:  # after the lock: a local fold takes it, so it never overlaps a turn
            self._maybe_summarise(*due)

    def _respond_locked(self, text: str, stop: threading.Event | None, picture=None) -> Iterator[str]:
        now = self.clock()
        # A new brain, home city, chat or project starts a new conversation: the system prompt differs, and Claude's
        # history holds blocks a local model can't take. Done here, under the lock, so no other thread edits
        # history. Nothing else ends one: no idle spell, no memory change (the chat is kept whole, see _trim).
        store = getattr(self.ctx, "projects", None)
        chats = getattr(self.ctx, "chats", None)
        chat = chats.current() if chats is not None else None
        project = chat.project if chat is not None else (store.current() if store is not None else None)
        addons = self._addons_now()  # the turn's own tools and skills: a change during the turn waits for the next
        key = (self.config.brain_mode, self.config.home_city, chat.id if chat is not None else project, addons.live)
        if key != self._conversation_key:
            self.reset()
            self._conversation_key = key
        memory = getattr(self.ctx, "memory", None)
        version = memory.version if memory is not None else 0
        if version != self._memory_seen:
            # Remembered since. Ollama's six-turn window would lose a fact said in this chat, so its prompt takes it
            # now; Claude and llama keep the whole chat, and the next chat's prompt has it.
            if self._ollama(self.config.brain_mode):
                self._system_blocks = None
            self._memory_seen = version
        playing = self._playing_now()
        if playing != self._playing_seen:  # a game started or ended: the prompt says so from this turn on
            self._system_blocks = None
            self._playing_seen = playing
        self.last_links, self.last_silent_text = [], None
        self._turn = _Turn(mode=self.config.brain_mode, think=bool(_THINK_HARD.match(text)), project=project,
                           user_text=text, addons=addons, chat=chat.id if chat is not None else None)
        if chat is not None:
            self._start_chat_turn(chats, chat)
        elif project is not None:
            self._start_project_turn(store, project)
        if picture is not None:
            # A question about the picture, whatever its words: "pause" or "go local" here is no command.
            yield from self._picture_turn(text.strip() or DEFAULT_QUESTION, picture, stop, question=text.strip())
            return

        switch = fallback.brain_switch(text)
        if switch:  # before any model call, so switching works even when the current brain is down
            self.drop_pending_removal()  # Jarvis answers the switch: a later yes isn't to the removal question
            yield self._switch(switch)
            return

        calendar = getattr(self.ctx, "calendar", None)
        if calendar is not None and calendar.pending is not None:
            # The answer to Jarvis's own "Remove ..., sir?": only a plain yes removes it, never the AI.
            if fallback.is_yes(text):
                said = calendar.confirm()
            elif fallback.is_end_phrase(text):
                calendar.drop()
                said = KEPT_MSG
            else:
                calendar.drop()  # something else: the question is dropped, and this goes to the AI as usual
                said = None
            if said is not None:
                if said == REMOVED_MSG:
                    self._turn.user_text = text = _done_directly(text)
                self.messages += [{"role": "user", "content": text}, {"role": "assistant", "content": said}]
                self._trim()
                self._turn.kept = True
                yield _spoken(said)
                return
        elif calendar is not None and fallback.is_yes(text) and self._asked_removal():
            # A yes after the question lapsed: say so, rather than let the AI claim a removal that never happened.
            self.messages += [{"role": "user", "content": text}, {"role": "assistant", "content": LAPSED_MSG}]
            self._trim()
            self._turn.kept = True
            yield LAPSED_MSG
            return

        hit = fallback.match(text, self._project_names)
        if hit and (hit[0].startswith("spotify_") or hit[0] in _TIMER_COMMANDS or hit[0] in _MEMORY_COMMANDS
                    or hit[0] in _PC_COMMANDS or hit[0] in _PROJECT_COMMANDS):
            # Unambiguous music, timer, memory and PC commands skip the AI: two round trips (~2 s) for a one-line action,
            # and they work even when neither brain is reachable.
            outcome = run_tool(hit[0], hit[1], self.ctx)
            result = outcome.content
            if hit[0].startswith("spotify_"):
                self._add_spotify_link()  # music: its state is the truth, so no note
            elif outcome.changed:
                self._turn.user_text = text = _done_directly(text)
            self.messages += [{"role": "user", "content": text}, {"role": "assistant", "content": result}]
            self._trim()
            self._turn.kept = True
            if quiet_success(hit[0], hit[1], self.ctx):
                self.last_silent_text = result
            else:
                yield _spoken(result)
            return

        said, self._said = self._said, None
        fresh = said and now - said[0] <= SAID_FRESH_S
        notes = [f'[You just said, unprompted: "{said[1]}"]'] if fresh else []
        if hit and hit[0] == "morning_briefing":
            notes.append(self._briefing_note(text))
        content = "\n".join(notes + [text])
        self.messages.append({"role": "user", "content": content})
        yield from self._ask_ai(text, stop)

    def _picture_turn(self, text: str, picture, stop: threading.Event | None, question: str = "") -> Iterator[str]:
        """Claude gets the picture in the user's message; in local mode the local vision model answers, and the
        local text model isn't asked (that would swap models on the graphics card).

        In a project the picture is kept with it, as picture n: saved with the turn's exchange (see _keep_exchange),
        so a turn that fails, is stopped or refused saves nothing. It still leaves the conversation as text."""
        self._turn.picture = True
        self.drop_pending_removal()  # a picture isn't the yes to a removal question
        gone = (PICTURE_SENT if self._turn.local else PICTURE_GONE) + "\n" + text
        kept = gone
        n = self._next_picture()
        if n is not None:
            kept = (PICTURE_SENT_KEPT if self._turn.local else PICTURE_KEPT).format(n=n) + "\n" + text
            self._turn.picture_to_keep = (picture, question, n, gone)
            self._turn.user_text = kept
        if not self._turn.local:
            self.messages.append({"role": "user", "content": look.picture_for_claude(picture, text)})
            yield from self._ask_ai(text, stop, kept=kept)
            return
        self._turn.filler_said = True
        yield SEARCH_FILLER  # a model load: 15 s or more
        if self.config.local_engine != "llama" and self.ollama is not None:
            self.ollama.start()  # llama-server's see() starts what it needs itself
        answer = look.picture_local(picture, self.ollama, self.config.local_vision_model, text)
        if self._cancelled(stop):  # stopped, or the brain switched while the vision model worked: never heard
            return
        if look.vision_failed(answer, self.config.local_vision_model):  # it never looked: nothing to keep
            kept, self._turn.picture_to_keep, self._turn.user_text = gone, None, gone
        self.messages += [{"role": "user", "content": kept},
                          {"role": "assistant", "content": answer}]
        self._trim()
        self._turn.kept = True
        splitter = SentenceSplitter()
        yield from splitter.feed(_spoken(answer))
        yield from splitter.flush()

    def _ask_ai(self, text: str, stop: threading.Event | None, kept: str | None = None) -> Iterator[str]:
        """The AI answers the user message just added. `kept`: what that message becomes once answered (a
        picture's message turns into text, so the picture isn't sent again with every later question)."""
        self._trim()
        checkpoint = len(self.messages) - 1  # this turn's user message; failures roll back to here
        loaded_before = set(self._loaded_skills)  # a rolled-back use_skill took its skill's body with it
        if self._turn.local:
            model = self.config.local_model
        else:
            model = self.config.model_smart if self._turn.think else self.config.model_default
        finished = False
        try:
            yield from self._guarded(text, model, checkpoint, stop)
            finished = not (stop and stop.is_set()) and not self._turn.refused
        finally:
            self._turn.kept = finished and checkpoint < len(self.messages)
            if finished:
                _strip_thinking(self.messages)
                _drop_images(self.messages)
                if kept is not None and checkpoint < len(self.messages):  # a failure already took it out
                    self.messages[checkpoint] = {"role": "user", "content": kept}
            else:
                del self.messages[checkpoint:]
                self.drop_pending_removal()  # a question never heard must not be confirmed by a later yes
            if checkpoint >= len(self.messages):  # in place: the turn's tool context holds this same set
                self._loaded_skills.clear()
                self._loaded_skills.update(loaded_before)
        if finished and self._turn.local:
            yield from self._keep_what_it_claimed(text, checkpoint)

    # --- internals ---------------------------------------------------------
    def _keep_what_it_claimed(self, text: str, checkpoint: int) -> Iterator[str]:
        """A small local model may answer a fact the user mentions with "I'll remember that" and never call
        remember. Jarvis keeps it then, in the user's words, so the claim is true; if it can't be kept (a code,
        say), Jarvis says why. Questions are never kept, nor a turn in which it called any tool: "I've noted it"
        after set_reminder is about the reminder, and the user's words are a command, not a fact."""
        if getattr(self.ctx, "memory", None) is None or text.rstrip().endswith("?"):
            return
        reply, called = [], False
        for m in self.messages[checkpoint + 1:]:
            if m["role"] != "assistant":
                continue
            blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            for b in blocks:
                kind = _field(b, "type")
                if kind == "tool_use":
                    called = True
                elif kind == "text":
                    reply.append(_field(b, "text") or "")
        if called or not _CLAIMS_KEPT.search(" ".join(reply).replace("’", "'")):
            return
        fact, before = text.strip(), None
        while fact != before:
            before, fact = fact, _ASIDE.sub("", fact).strip(" .!")
        result = dispatch("remember", {"fact": fact}, self.ctx)
        log.info("kept what the AI said it would remember: %r -> %s", fact, result)
        if result not in ("I'll remember that", "I already remember that"):
            yield _spoken(result)

    def _briefing_note(self, text: str) -> str:
        """A small local model says a made-up briefing rather than call the tool, so Jarvis fetches it and hands the
        AI the facts to put in its own words. A bare "good morning" once today's was given is just a greeting."""
        mornings = getattr(self.ctx, "mornings", None)
        if mornings is not None and fallback.just_good_morning(text) and mornings.given_today():
            return "[You already gave today's briefing: just greet back.]"
        self._turn.briefing = dispatch("morning_briefing", {}, self.ctx)
        return f'[Today\'s briefing, from morning_briefing: "{self._turn.briefing}"]'

    def _switch(self, mode: str) -> str:
        if self.on_switch is None:
            return NO_SWITCH_MSG
        try:
            return self.on_switch(mode)
        except Exception:  # noqa: BLE001 - a failed switch must not end the voice loop
            log.exception("switching to %s failed", mode)
            return ERROR_MSG

    def _guarded_local(self, text: str, model: str, checkpoint: int, stop) -> Iterator[str]:
        """Local mode's errors. None of them ever turns to Claude. (httpx's own errors: a connection that drops
        or stalls while the answer is streaming, which the SDK passes on as they are.)"""
        try:
            yield from self._run_kept(model, stop)
        except (anthropic.APITimeoutError, httpx.TimeoutException) as e:
            log.warning("local model timed out: %s", e)
            del self.messages[checkpoint:]
            yield from self._briefing_or(LOCAL_SLOW_MSG)
        except (anthropic.APIConnectionError, httpx.TransportError) as e:
            log.warning("can't reach the local AI: %s", e)
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, LOCAL_OFFLINE_MSG)
        except anthropic.NotFoundError as e:
            log.warning("local model missing: %s", e)
            del self.messages[checkpoint:]
            # llama-server serves one model whatever the request names, so a 404 there isn't a missing download
            yield from self._briefing_or(ERROR_MSG if self.config.local_engine == "llama"
                                         else LOCAL_MISSING_MSG.format(name=model))
        except anthropic.APIError as e:
            del self.messages[checkpoint:]
            if getattr(e, "status_code", None) == 503:  # the model didn't finish loading in time
                log.warning("local model still loading: %s", e)
                yield from self._briefing_or(LOCAL_SLOW_MSG)
                return
            log.exception("local model error")
            yield from self._briefing_or(ERROR_MSG)

    def _guarded(self, text: str, model: str, checkpoint: int, stop) -> Iterator[str]:
        if self._turn.local:
            yield from self._guarded_local(text, model, checkpoint, stop)
            return
        try:
            yield from self._run_kept(model, stop)
        except (anthropic.APIConnectionError, httpx.TransportError) as e:  # httpx's own: lost while streaming
            log.warning("connection error: %s", e)
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, OFFLINE_MSG)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            log.error("credentials rejected: %s", e)
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, CREDENTIALS_MSG)
        except anthropic.RateLimitError as e:
            log.warning("rate limited: %s", e)
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, BUSY_MSG)
        except anthropic.BadRequestError as e:
            del self.messages[checkpoint:]
            if re.search(r"credit|spend|limit|billing", str(e), re.I):
                log.error("spend limit / billing: %s", e)
                yield from self._fallback_or(text, CREDENTIALS_MSG)
            else:
                log.exception("bad request")
                yield ERROR_MSG
        except anthropic.APIStatusError:
            log.exception("API error")
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, ERROR_MSG)
        except TypeError as e:
            # The SDK raises TypeError when no API key / `ant auth login` profile can be found.
            if "authentication method" not in str(e):
                raise
            log.error("no Claude credentials: %s", e)
            del self.messages[checkpoint:]
            yield from self._fallback_or(text, CREDENTIALS_MSG)

    def _run_kept(self, model: str, stop: threading.Event | None) -> Iterator[str]:
        """_run, but once a tool has changed something this turn (a reminder set, an event added) a model call
        that fails no longer erases the turn: Jarvis would call it a failure, forget it, and do it twice when
        asked again. The turn ends there instead, with DONE_MSG said and kept as its answer (PARTLY_DONE_MSG when a
        change this turn didn't all get done: "That's done" would be false)."""
        try:
            yield from self._run(model, stop)
        except anthropic.BadRequestError:
            raise  # the API turned the history itself down: it can't be kept as it is
        except (anthropic.APIError, httpx.TransportError) as e:
            if not self._turn.changed:
                raise
            log.warning("the model call failed after a tool had changed something: %s", e)
            while self.messages[-1]["role"] == "assistant":  # a paused reply that was never finished
                self.messages.pop()
            said = PARTLY_DONE_MSG if self._turn.partial else DONE_MSG
            self.messages.append({"role": "assistant", "content": said})  # after the tool results
            yield said

    def _briefing_or(self, message: str) -> Iterator[str]:
        """Local failures other than an unreachable Ollama have no keyword fallback. But a briefing fetched for
        this turn already counts as today's (fetching marks it as given), so it is said as it is rather than
        lost behind the error line."""
        yield _spoken(self._turn.briefing) if self._turn.briefing is not None else message

    def _fallback_or(self, text: str, message: str) -> Iterator[str]:
        # a picture's question is never a command
        hit = None if self._turn.picture else fallback.match(text, self._project_names)
        if not hit:
            yield message
            return
        name, args = hit
        if name == "morning_briefing" and self._turn.briefing is not None:
            result = self._turn.briefing
        else:
            result = dispatch(name, args, self.ctx)
        if name == "get_weather":
            yield from _speak_weather(result)
        else:
            yield _spoken(result)

    def _system(self) -> list[dict]:
        # Built once per conversation, and again at the start of a turn after memory changed. Never mid-turn: a
        # changed system prompt invalidates replayed thinking (finished turns have theirs stripped).
        if self._system_blocks is None:
            self._system_pieces = {}
            self._system_blocks = _blocks(self._system_prompt(self._turn.local, self._playing_seen,
                                                              self._turn.project, skills=self._turn.addons.skill_lines,
                                                              pieces=self._system_pieces))
        return self._system_blocks

    def _addons_now(self) -> Snapshot:
        """The own tools and skills that are on now (EMPTY without a store, and while phone_access is "tailnet")."""
        store = getattr(self.ctx, "addons", None)
        if store is None or self.config.phone_access == "tailnet":
            return EMPTY
        return store.snapshot()

    def _system_prompt(self, local: bool, playing: str | None, project: str | None = None,
                       skills: tuple[tuple[str, str], ...] = (), pieces: dict | None = None,
                       chat: str | None = None) -> str:
        """The system prompt. `pieces`, if given, is filled with the characters of the parts the context view shows
        by name (memories with their count, the project's record, the chat's summary); `chat` is the chat whose
        summary goes in (default: the turn's)."""
        memory = getattr(self.ctx, "memory", None)
        lines = memory.prompt_lines(MEMORY_CHARS_LOCAL if local else MEMORY_CHARS_API) if memory is not None else []
        store = getattr(self.ctx, "projects", None)
        record = ""
        if project is not None and store is not None:
            record = store.record(project).strip()
            if local and self.config.local_engine != "llama":
                record = fit_record(record, RECORD_CHARS_OLLAMA)  # the newest lines of each heading stay
        else:
            project = None  # no project store: nothing to say about a project
        chats = getattr(self.ctx, "chats", None)
        chat = chat if chat is not None else self._turn.chat
        summary = chats.summary(chat) if chats is not None and chat else ""
        if local and self.config.local_engine != "llama":
            summary = ""  # Ollama's window is small and stays as it was: its six turns, no summary
        if pieces is not None:
            pieces.update(memories=sum(len(x) + 3 for x in lines), facts=len(lines), project=len(record),
                          summary=len(summary.strip()))
        return system_prompt(local, today=_today(), city=self.config.home_city, playing=playing, memory_lines=lines,
                             project=project, record=record, skills=skills, summary=summary)

    # --- projects ----------------------------------------------------------
    def _project_names(self) -> list[str]:
        """The existing projects, for the open-project keyword: a known name opens whatever its words."""
        store = getattr(self.ctx, "projects", None)
        return store.names() if store is not None else []

    def _current_project(self) -> str | None:
        store = getattr(self.ctx, "projects", None)
        return store.current() if store is not None else None

    def _start_chat_turn(self, chats, chat) -> None:
        """A turn in a chat: the chat's exchange file is the truth, the messages are a cache of it (what is not
        summarised yet). Exchanges are read before the summary, so a summary landing in between can only show
        something twice, never hide it."""
        exchanges = chats.exchanges(chat.id)
        done = 0 if self._ollama(self._turn.mode) else chats.meta(chat.id)["summary_done_upto"]  # Ollama: no summary
        version = chats.version
        if version != self._chat_version_seen:  # a summary landed: the prompt's summary changed
            self._system_blocks = None
            self._chat_version_seen = version
        self._turn.unfolded = max(0, len(exchanges) - done)
        if not self.messages:  # a restart, a new conversation: pick up where the chat stood
            self.messages = _reloaded(exchanges[done:])
        self._system()  # frozen now, for the whole turn

    def _start_project_turn(self, store, project: str) -> None:
        """A turn in a project: the exchange file is the truth, the messages are a cache of it. Read the exchanges
        first and the record after them, so a fold landing in between can only show something twice, never hide it."""
        exchanges = store.exchanges(project)
        version = store.version
        if version != self._project_version_seen:  # a fold landed: the record in the prompt changed
            self._system_blocks = None
            self._project_version_seen = version
        self._turn.unfolded = len(exchanges)
        if not self.messages:  # a restart, an idle spell, a switch: pick up where the project stood
            self.messages = _reloaded(exchanges)
        self._system()  # frozen now, for the whole turn

    def _next_picture(self) -> int | None:
        """The number the picture sent this turn will have in the open project, or None outside one (or when the
        project's pictures can't be read: then it goes as outside a project)."""
        store = getattr(self.ctx, "projects", None)
        if store is None or self._turn.project is None:
            return None
        try:
            return max((p["n"] for p in store.pictures(self._turn.project)), default=0) + 1
        except Exception:  # noqa: BLE001
            log.warning("couldn't read the pictures of project %s", self._turn.project, exc_info=True)
            return None

    def _keep_picture(self, store) -> None:
        """Save the picture of a turn that ran to its end. If it can't be saved, or got another number after all,
        the user text said in the conversation and kept in the exchange says so."""
        turn = self._turn
        picture, question, n, gone = turn.picture_to_keep
        turn.picture_to_keep = None
        try:
            saved = store.add_picture(turn.project, base64.b64decode(picture.jpeg_b64(KEEP_SIDE)), question)
        except Exception:  # noqa: BLE001 - the turn goes on as outside a project
            log.warning("couldn't save the picture in project %s", turn.project, exc_info=True)
            saved = None
        if saved == n:
            return
        if saved is None:
            text = gone
        else:
            template = PICTURE_SENT_KEPT if turn.local else PICTURE_KEPT
            text = template.format(n=saved) + turn.user_text[len(template.format(n=n)):]
        for i in range(len(self.messages) - 1, -1, -1):
            if self.messages[i]["role"] == "user" and self.messages[i]["content"] == turn.user_text:
                self.messages[i] = {"role": "user", "content": text}
                break
        turn.user_text = text

    def _keep_exchange(self, said: list[str]) -> tuple[str, str] | None:
        """After a turn that ran to its end: its pair goes into the project that was open when it started, if that
        project is still open and the turn left a finished pair (not a failed, stopped, refused or switched one).
        Returns (project, mode) to consider folding once the turn has let go of the lock, or None."""
        turn = self._turn
        store = getattr(self.ctx, "projects", None)
        if turn.chat is not None:
            return self._keep_chat_exchange(said)
        if store is None or turn.project is None or not turn.kept:
            return None
        if self.config.brain_mode != turn.mode:  # the brain switched mid-turn: the answer was cut off
            return None
        try:
            if store.current() != turn.project:
                return None
            if turn.picture_to_keep is not None:
                self._keep_picture(store)
            jarvis = " ".join(s for s in said if s != SEARCH_FILLER) or self.last_silent_text or "Done."
            store.add_exchange(turn.project, turn.user_text, jarvis)
        except Exception:  # noqa: BLE001 - a store that can't write never ends the voice loop
            log.warning("couldn't keep the exchange in project %s", turn.project, exc_info=True)
            return None
        return turn.project, turn.mode

    def _keep_chat_exchange(self, said: list[str]) -> tuple[str, str] | None:
        """A finished pair goes into the chat where the turn landed: the chat it started in, or the one a switch it
        made (opening a project, "new chat" as a tool) ended in. Returns (chat id, mode) or None."""
        turn, chats = self._turn, self.ctx.chats
        if not turn.kept or self.config.brain_mode != turn.mode:
            return None
        try:
            target = chats.landed(turn.chat)
            store = getattr(self.ctx, "projects", None)
            if turn.picture_to_keep is not None and target == turn.chat and store is not None \
                    and turn.project is not None:
                self._keep_picture(store)
            jarvis = " ".join(s for s in said if s != SEARCH_FILLER) or self.last_silent_text or "Done."
            chats.add_exchange(target, turn.user_text, jarvis)
        except Exception:  # noqa: BLE001 - a store that can't write never ends the voice loop
            log.warning("couldn't keep the exchange in chat %s", turn.chat, exc_info=True)
            return None
        return target, turn.mode

    def _maybe_summarise(self, chat_id: str, mode: str) -> None:
        """Start a summary off the turn's thread when what the chat holds that is not summarised yet fills FOLD_AT of
        the budget (Ollama: when it is more than its window less one), unless one is running or a failed one is
        backing off (FOLD_RETRY_EXCHANGES more kept exchanges, or FOLD_RETRY_S, whichever is first)."""
        if mode == "local" or self._summary_wanted(chat_id, mode) is None:
            return  # a local one is left to the chat passes (summarise_now): nothing holds the model after a turn
        if not self._fold_lock.acquire(blocking=False):
            return
        try:
            self.spawn(lambda: self._summarise(chat_id, mode))
        except Exception:  # noqa: BLE001 - the next kept exchange tries again
            self._fold_lock.release()
            log.warning("couldn't start summarising chat %s", chat_id, exc_info=True)

    def _summary_wanted(self, chat_id: str, mode: str) -> int | None:
        """The chat's exchange count when a summary is due now (what is not summarised yet fills FOLD_AT of the
        budget, and no failed one is backing off), else None. Ollama keeps its window and never summarises."""
        chats = self.ctx.chats
        budget = self._budget(mode)
        if budget is None:
            return None
        try:
            exchanges = chats.exchanges(chat_id)
            left = exchanges[chats.meta(chat_id)["summary_done_upto"]:]
        except Exception:  # noqa: BLE001
            log.warning("couldn't read the exchanges of chat %s", chat_id, exc_info=True)
            return None
        if self._tokens(_reloaded(left), mode) <= FOLD_AT * budget:
            return None
        count = len(exchanges)
        failed = self._fold_failed.get(chat_id)
        if failed is not None and count < failed[0] + FOLD_RETRY_EXCHANGES \
                and self.clock() - failed[1] < FOLD_RETRY_S:
            return None
        return count

    def summary_wanted(self, chat_id: str) -> bool:
        """A local (llama-server) chat is due a summary: the chat passes do it once the chat is quiet."""
        return self.config.brain_mode == "local" and self._summary_wanted(chat_id, "local") is not None

    def summarise_now(self, chat_id: str) -> str:
        """For the chat passes: summarise a local chat now. "none" (not due), "again" (gave way: a turn is running or
        another background call), or "done"."""
        if not self.summary_wanted(chat_id):
            return "none"
        if not self._fold_lock.acquire(blocking=False):
            return "again"
        return "done" if self._summarise(chat_id, "local") else "again"

    def _summary_batch(self, left: list[dict], mode: str) -> list[dict]:
        """The oldest exchanges to summarise in one call: down to FOLD_TO of the budget, but never more than a call
        may carry (FOLD_TO of the budget; a local one at most LOCAL_FOLD_TOKENS), and the newest one always stays word
        for word. What is left is summarised by the next call."""
        budget = self._budget(mode)
        if budget is None:
            return left[:max(2, len(left) // 2)]
        cap = FOLD_TO * budget if mode != "local" else min(FOLD_TO * budget, LOCAL_FOLD_TOKENS)
        remaining = self._tokens(_reloaded(left), mode)
        batch: list[dict] = []
        taken = 0
        for e in left[:-1]:
            if remaining <= FOLD_TO * budget and batch:
                break
            tokens = self._tokens(_reloaded([e]), mode)
            if batch and taken + tokens > cap:
                break
            batch.append(e)
            taken += tokens
            remaining -= tokens
        return batch

    def _summarise(self, chat_id: str, mode: str) -> None:
        """Summarise the oldest exchanges of a chat into its summary and mark them (nothing is deleted). Anything
        short of a whole, usable answer writes nothing: the exchanges stay and are tried again after a back-off. Uses
        the brain's own clients and never starts or stops the local engine. A local one gives way to any turn, as
        `_fold` does."""
        local = mode == "local"
        locked = False
        count = 0
        wrote = False
        try:
            if local:
                locked = self._lock.acquire(blocking=False)
                if not locked or self._turns_waiting:
                    log.info("summary of chat %s gave way to a turn", chat_id)
                    return False
            chats = self.ctx.chats
            budget = self._budget(mode)
            for _piece in range(SUMMARY_PIECES):  # each call carries a capped batch; what is left follows
                exchanges = chats.exchanges(chat_id)
                count = len(exchanges)
                done = chats.meta(chat_id)["summary_done_upto"]
                left = exchanges[done:]
                if _piece and (budget is None or self._tokens(_reloaded(left), mode) <= FOLD_TO * budget):
                    break
                batch = self._summary_batch(left, mode)
                if not batch:
                    break
                msg = self._fold_call(SUMMARY_PROMPT.format(limit=SUMMARY_CHARS),
                                      summary_input(chats.summary(chat_id), batch), local)
                if msg is None:
                    log.info("summary of chat %s gave way to a turn", chat_id)
                    break
                if msg.stop_reason in ("max_tokens", "refusal"):  # cut off mid-sentence, or nothing
                    self._fold_failed[chat_id] = (count, self.clock())
                    log.warning("summary of chat %s ended (%s): nothing written", chat_id, msg.stop_reason)
                    break
                text = fit_summary("".join(_field(b, "text") or "" for b in msg.content
                                           if _field(b, "type") == "text"))
                if not text:
                    self._fold_failed[chat_id] = (count, self.clock())
                    log.warning("summary of chat %s gave nothing usable: nothing written", chat_id)
                    break
                chats.apply_summary(chat_id, text, done + len(batch))
                wrote = True
                self._fold_failed.pop(chat_id, None)
                log.info("summarised %d exchanges of chat %s (%d characters)", len(batch), chat_id, len(text))
                if local and self._turns_waiting:  # a question came in: the rest waits for the next quiet time
                    break
        except Exception:  # noqa: BLE001 - offline, a bad answer, a disk error: the exchanges stay
            self._fold_failed[chat_id] = (count, self.clock())
            log.warning("summarising chat %s failed", chat_id, exc_info=True)
        finally:
            if locked:
                self._lock.release()
            self._fold_lock.release()
        return wrote

    def aside(self, system: str, content: str, max_tokens: int = FOLD_MAX_TOKENS) -> str | None:
        """One background model call in the current brain mode (Claude: `config.model_default`), for the record fold
        and the memory pass. Returns the answer's text; None when it gave way: to a turn (local mode shares one
        engine with the turns: one that has not started yet doesn't start while a turn runs or waits, one running is
        dropped when a turn comes) or because a summary or another background call is running. Raises AsideFailed
        for a call that was cut off, refused or failed."""
        if not self._fold_lock.acquire(blocking=False):
            return None
        locked = False
        try:
            local = self.config.brain_mode == "local"
            if local:
                locked = self._lock.acquire(blocking=False)
                if not locked or self._turns_waiting:
                    return None
            msg = self._fold_call(system, content, local, max_tokens)
            if msg is None:
                return None
            if msg.stop_reason in ("max_tokens", "refusal"):  # cut off mid-sentence, or nothing
                raise AsideFailed(f"the answer ended ({msg.stop_reason})")
            return "".join(_field(b, "text") or "" for b in msg.content if _field(b, "type") == "text")
        except AsideFailed:
            raise
        except Exception as e:  # noqa: BLE001 - offline, a bad answer: the caller tries again after a back-off
            raise AsideFailed(str(e) or type(e).__name__) from e
        finally:
            if locked:
                self._lock.release()
            self._fold_lock.release()

    def fold_record(self, project: str, exchanges: list[dict]) -> str | None:
        """The project's new record with `exchanges` folded in (None: gave way, see `aside`; AsideFailed: nothing
        usable)."""
        store = self.ctx.projects
        text = self.aside(FOLD_PROMPT.format(name=project, limit=RECORD_CHARS),
                          fold_input(store.record(project), exchanges))
        if text is None:
            return None
        record = fit_record(text)
        if not record:
            raise AsideFailed("the record came back empty")
        return record

    def _fold_call(self, system: str, content: str, local: bool, max_tokens: int = FOLD_MAX_TOKENS):
        """A fold's or a summary's model call: the final message, or None when a local one gave way to a turn
        mid-stream. A local model that refuses the thinking setting is asked again without it, as a turn does (see
        _adapt)."""
        kwargs = dict(max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": content}])
        if local:
            client = self.local_client
            kwargs.update(model=self.config.local_model, thinking=THINKING_OFF)
        else:
            client = self.client
            kwargs["model"] = self.config.model_default
        while True:
            try:
                with ExitStack() as stack:
                    stream = stack.enter_context(client.messages.stream(**kwargs))
                    if not local:  # counted however the stream ends; the local model never is
                        stack.callback(self._count, kwargs["model"], stream)
                    for _ in stream:
                        if local and self._turns_waiting:
                            return None
                    return stream.get_final_message()
            except anthropic.APIStatusError as e:
                if not (local and "thinking" in kwargs and _refuses(e, "thinking")):
                    raise
                kwargs.pop("thinking")

    def _playing_now(self) -> str | None:
        try:
            title = self.playing()
        except Exception:  # noqa: BLE001 - game mode's trouble never stops an answer
            log.warning("couldn't ask game mode what is playing", exc_info=True)
            return None
        return str(title) if title else None

    def warm_up_soon(self) -> threading.Thread:
        """llama-server's ready callback: warm up on a thread of its own, so neither llama-server's worker (which
        also stops it for a game) nor a turn ever waits for it."""
        worker = threading.Thread(target=self.warm_up, name="local-warm-up", daemon=True)
        worker.start()
        return worker

    def warm_up(self) -> None:
        """Send the next local turn's system prompt and tools with a one-token answer, so llama-server caches that
        prefix and the first real answer doesn't wait to read it. Skipped outside local mode and while a turn is
        running; it doesn't hold the brain lock (a turn that starts meanwhile is simply queued by llama-server).
        Never speaks, never joins the history, never raises."""
        if self.config.brain_mode != "local" or self.local_client is None or self._lock.locked():
            return
        try:
            snap = self._addons_now()  # what the next turn will take, never the last turn's
            kwargs = dict(model=self.config.local_model, max_tokens=1,
                          system=_blocks(self._system_prompt(True, self._playing_now(), self._current_project(),
                                                             skills=snap.skill_lines)),
                          tools=LOCAL_TOOLS + list(snap.offered),
                          tool_choice={"type": "auto"}, thinking=THINKING_OFF,
                          messages=[{"role": "user", "content": "."}])
            with self.local_client.messages.stream(**kwargs) as stream:
                for _ in stream:
                    pass
            log.info("local model warmed up")
        except Exception:  # noqa: BLE001
            log.warning("warming up the local model failed", exc_info=True)

    def _stream(self, model: str):
        if self._turn.local:
            return self._stream_local(model)
        smart = model == self.config.model_smart
        kwargs = dict(
            model=model,
            max_tokens=MAX_TOKENS_API,
            system=self._system(),
            tools=TOOLS + [web_search_tool()] + list(self._turn.addons.offered),
            tool_choice={"type": "auto"},
            output_config={"effort": "medium" if smart else "low"},
            messages=_cached(self.messages),
        )
        self._measure(kwargs)
        if smart:
            return self.client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        return self.client.messages.stream(**kwargs)

    def _stream_local(self, model: str):
        """The same request, shaped for a model in Ollama: no web search, escalation or Claude-only options."""
        kwargs = dict(model=model, max_tokens=MAX_TOKENS, system=self._system(),
                      messages=self.messages if self._ollama("local") else _cached(self.messages))
        touch = getattr(self.ollama, "touch", None)
        if touch is not None:
            touch()  # llama-server stops itself after ten minutes without a request
        if self._turn.send_tools:
            kwargs.update(tools=LOCAL_TOOLS + list(self._turn.addons.offered), tool_choice={"type": "auto"})
        if self._turn.send_thinking:
            kwargs["thinking"] = THINKING_ON if self._turn.think else THINKING_OFF
        self._measure(kwargs)
        return self.local_client.messages.stream(**kwargs)

    # --- the context view ------------------------------------------------------
    def _measure(self, kwargs: dict) -> None:
        """Estimate what the request about to be sent holds (system prompt, tools, messages), by part. Never raises."""
        try:
            self._measured = self._snapshot(self._turn.chat, self._turn.mode, kwargs["system"], kwargs.get("tools") or [],
                                            kwargs["messages"], self._system_pieces)
            self._measured_raw = self._snapshot_raw
        except Exception:  # noqa: BLE001 - a meter must never break a turn
            log.warning("could not measure the request", exc_info=True)
            self._measured = None

    def _snapshot(self, chat, mode, system, tools, messages, pieces) -> context_view.ContextSnapshot:
        per = CHARS_PER_TOKEN
        factor = self._factor(mode)
        system_chars = sum(len(b.get("text", "")) for b in system)
        named = pieces.get("memories", 0) + pieces.get("project", 0) + pieces.get("summary", 0)
        tool_chars = len(json.dumps(tools, ensure_ascii=False, default=str))
        exchanges = sum(1 for m in messages if m["role"] == "user" and not _tool_results(m))
        tokens = {"instructions": max(0, system_chars - named) // per, "memories": pieces.get("memories", 0) // per,
                  "project": pieces.get("project", 0) // per, "summary": pieces.get("summary", 0) // per,
                  "tools": tool_chars // per, "chat": estimate_tokens(messages)}
        self._snapshot_raw = sum(tokens.values())
        tokens = {k: round(v * factor) for k, v in tokens.items()}
        counts = {"memories": pieces.get("facts", 0), "tools": len(tools), "chat": exchanges}
        return context_view.build(chat, mode, self._budget(mode), tokens, counts)

    def _report_context(self, usage) -> None:
        """The request just answered: its snapshot with the model's own input count, to the listener. Never raises."""
        snap, self._measured = self._measured, None
        if snap is None:
            return
        real = context_view.real_input(usage)
        self._learn(snap.mode, self._measured_raw, real)
        if self.on_context is None:
            return
        try:
            self.on_context(snap.with_real(real))
        except Exception:  # noqa: BLE001
            log.warning("could not report the context", exc_info=True)

    def _factor(self, mode: str) -> float:
        """What an estimate is multiplied by in `mode`: real / estimated of the last requests, 1.0 until a real
        count is known. Ollama never learns one (it keeps a window of turns, not a token budget)."""
        return 1.0 if self._ollama(mode) else self._factors.get(mode, 1.0)

    def _learn(self, mode: str, estimated: int, real: int | None) -> None:
        """Fold one request's real input count into `mode`'s factor: the first sets it, later ones are averaged
        with it; always within FACTOR_MIN..FACTOR_MAX."""
        if not real or real <= 0 or estimated <= 0 or self._ollama(mode):
            return
        seen = min(FACTOR_MAX, max(FACTOR_MIN, real / estimated))
        before = self._factors.get(mode)
        self._factors[mode] = seen if before is None else FACTOR_KEEP * before + (1 - FACTOR_KEEP) * seen

    def _tokens(self, messages: list[dict], mode: str) -> int:
        """`estimate_tokens`, corrected by what the model has really counted in `mode`."""
        return round(estimate_tokens(messages) * self._factor(mode))

    def context_estimate(self, chat: str | None) -> context_view.ContextSnapshot | None:
        """An estimate for `chat` as its next request would be built, for a chat that has none measured yet. None
        while a turn is running or when it can't be built."""
        if self._lock.locked():
            return None
        try:
            mode = self.config.brain_mode
            local = mode == "local"
            snap = self._addons_now()
            pieces: dict = {}
            system = _blocks(self._system_prompt(local, self._playing_now(), self._current_project(),
                                                 skills=snap.skill_lines, pieces=pieces, chat=chat))
            if local:
                tools = LOCAL_TOOLS + list(snap.offered)
            else:
                tools = TOOLS + [web_search_tool()] + list(snap.offered)
            chats = getattr(self.ctx, "chats", None)
            messages: list[dict] = []
            if chats is not None and chat:
                done = 0 if self._ollama(mode) else chats.meta(chat)["summary_done_upto"]
                messages = _reloaded(chats.exchanges(chat)[done:])
                if self._ollama(mode):
                    messages = messages[-2 * MAX_TURNS_LOCAL:]
            return self._snapshot(chat, mode, system, tools, messages, pieces)
        except Exception:  # noqa: BLE001
            log.warning("could not estimate the context", exc_info=True)
            return None

    def _count(self, model: str, stream) -> None:
        """Count one Claude request from what its stream reported, however it ended (all of it after a normal end;
        the full input and the output so far after an interruption or a dropped connection). Never raises, so it
        can't break or replace the turn's own error."""
        record_stream(self.usage, model, stream)

    def _open(self, stack: ExitStack, model: str, stop: threading.Event | None) -> Generator[str, None, object]:
        """Open this request's stream into `stack` and return it, saying "One moment" if a stopped Ollama has
        to be started. Returns None if the turn was stopped or the brain switched before a retry.
        Local mode adapts once each: starts a stopped Ollama, drops a thinking setting or tools the model refuses.
        Errors while a stream is being read are never retried (the words already said would repeat)."""
        while True:
            try:
                return stack.enter_context(self._stream(model))
            except anthropic.APITimeoutError:
                raise  # Ollama is up but slow: starting it won't help
            except anthropic.APIConnectionError:
                if not self._may_restart():
                    raise
                if not self._turn.filler_said:
                    self._turn.filler_said = True
                    yield SEARCH_FILLER
                if not self.ollama.start():
                    raise
            except anthropic.APIStatusError as e:
                if self._still_loading(e):  # llama-server says so for ~30 s after it starts, instead of waiting
                    self._turn.waited = True
                    if not self._turn.filler_said:
                        self._turn.filler_said = True
                        yield SEARCH_FILLER
                    if not self.ollama.start():  # waits until the model is loaded
                        raise
                elif not self._adapt(e):
                    raise
            if self._cancelled(stop):  # starting Ollama can take 15 s: the user may have moved on
                return None

    def _own_call(self, name: str, args: dict, stop: threading.Event | None) -> Generator[str, None, ToolOutcome]:
        """Run one own tool on a worker thread, so "stop", closing the answer and the turn's 45 s of own-tool time
        all hold while it runs, and say "One moment, sir." once if it takes a while (spec 8.5, with the bounded wait
        of the plan's call 11). The child always ends before the turn lets the brain lock go."""
        turn = self._turn
        if stop is not None and stop.is_set():  # Stop came during an earlier call of this reply: start no more
            return ToolOutcome("Stopped by the user.", False)
        seconds_left = OWN_TURN_S - turn.own_seconds
        if seconds_left <= 0:
            return ToolOutcome(OWN_SPENT_MSG, False)
        halt = threading.Event()  # this call's own stop, never the turn's
        extras = TurnExtras(addons=turn.addons, asked=turn.user_text, stop=halt, local=turn.local,
                            seconds_left=seconds_left, loaded_skills=self._loaded_skills)
        box: dict = {}
        worker = threading.Thread(target=lambda: box.update(o=run_tool(name, args, self.ctx, extras)),
                                  name="own-tool", daemon=True)
        started = _monotonic()
        worker.start()
        limit = START_WAIT_S + CALL_S + OWN_GRACE_S  # the runner's two phases end well before this
        try:
            while worker.is_alive():
                worker.join(0.1)
                if stop is not None and stop.is_set():
                    halt.set()
                if worker.is_alive() and _monotonic() - started >= limit:
                    halt.set()  # the runner should have ended long ago: stop waiting for it
                    break
                if (worker.is_alive() and not turn.filler_said
                        and _monotonic() - started >= FILLER_AFTER_S):
                    turn.filler_said = True
                    yield SEARCH_FILLER  # "One moment, sir."
        finally:  # also when the generator is closed at the yield: the child ends before the lock is let go
            if worker.is_alive():
                halt.set()
                worker.join(OWN_GRACE_S)  # the runner terminates the job within about 0.1 s of halt
            if worker.is_alive():
                log.error("own tool %s: the runner did not end; going on", name)
            turn.own_seconds += _monotonic() - started
        # no outcome only if the runner never ended: counted as partly done, as 8.4's "no envelope" row
        return box.get("o", ToolOutcome(f"The {name} tool stopped without an answer.", True, True))

    def _cancelled(self, stop: threading.Event | None) -> bool:
        """Stopped, or the brain was switched since this turn began: nothing more goes to the old brain."""
        if stop and stop.is_set():
            return True
        if self.config.brain_mode != self._turn.mode:
            log.info("brain switched to %s mid-turn: ending this answer", self.config.brain_mode)
            return True
        return False

    def _cold(self, model: str) -> bool:
        """The model is still being loaded (right after "go local" or startup), or isn't in memory at all."""
        return self.ollama.warming(model) or self.ollama.is_loaded(model) is False

    def _still_loading(self, error: anthropic.APIStatusError) -> bool:
        """A 503 from the local engine while its model loads: wait for it once per turn, then ask again."""
        return (self._turn.local and error.status_code == 503 and self.ollama is not None
                and not self._turn.waited)

    def _may_restart(self) -> bool:
        turn = self._turn
        if not (turn.local and self.ollama is not None and not turn.restarted and self.ollama.can_start()):
            return False
        turn.restarted = True
        return True

    def _adapt(self, error: anthropic.APIStatusError) -> bool:
        """Retry without what this local model refuses (Ollama's wording), each at most once per turn."""
        if not self._turn.local:
            return False
        if self._turn.send_thinking and _refuses(error, "thinking"):
            self._turn.send_thinking = False
            return True
        if self._turn.send_tools and _refuses(error, "tools"):
            self._turn.send_tools = False
            return True
        return False

    def _run(self, model: str, stop: threading.Event | None = None) -> Iterator[str]:
        said_anything = False
        if self._turn.local and self.ollama is not None and not self._turn.filler_said and self._cold(model):
            self._turn.filler_said = True
            yield SEARCH_FILLER  # loading a model takes 15-45 s
        own_names = [t["name"] for t in self._turn.addons.offered]
        rounds = 0
        while rounds < self._turn.loop_limit:
            rounds += 1
            if self._cancelled(stop):
                return
            # only the first chunk spoken in a turn may stop at a clause; after a tool, or after filler, it is whole sentences
            splitter = SentenceSplitter(clause_first=not said_anything and not self._turn.filler_said)
            raw, spoke, written = "", False, False  # local: nothing is said until the start isn't a tool's name
            with ExitStack() as stack:
                stream = yield from self._open(stack, model, stop)
                if stream is None:
                    return
                if not self._turn.local:
                    # Runs as the stack unwinds, before the stream closes: a normal end, the user interrupting
                    # (GeneratorExit), a dropped connection or a refusal. A request that failed to open never gets here.
                    stack.callback(self._count, model, stream)
                for event in stream:
                    if stop is not None and stop.is_set():
                        return  # Stop: the stack closes the stream (its usage still counted); the turn rolls back
                    if event.type == "content_block_start" and \
                            getattr(event.content_block, "type", None) == "server_tool_use":
                        if not self._turn.filler_said:
                            self._turn.filler_said = True
                            yield SEARCH_FILLER
                    elif event.type == "text":
                        raw += event.text
                        for sentence in splitter.feed(event.text):
                            if not spoke and self._turn.local and _written_call(raw, own_names):
                                written = True
                            if not written:
                                spoke = said_anything = True
                                yield sentence
                msg = stream.get_final_message()
            self._report_context(getattr(msg, "usage", None))
            self._add_web_links(msg.content)
            for sentence in splitter.flush():
                if not spoke and self._turn.local and _written_call(raw, own_names):
                    written = True
                if not written:
                    spoke = said_anything = True
                    yield sentence
            if written and not any(getattr(b, "type", None) == "tool_use" for b in msg.content):
                log.warning("local model wrote a tool call as text: %r", raw[:80])
                if self._turn.asked_again:
                    if not said_anything:
                        yield LOST_MSG
                    return
                # Kept out of the history (it would be copied again); thinking makes qwen3 call the tool.
                self._turn.asked_again = self._turn.think = True
                if not self._turn.filler_said:
                    self._turn.filler_said = True
                    yield SEARCH_FILLER
                continue
            if msg.stop_reason == "refusal":
                # Never kept, nor what it had begun (a tool call that would get no result): the API wants a refused
                # turn gone before the conversation goes on.
                self._turn.refused = True
                yield REFUSAL_MSG
                return
            self.messages.append({"role": "assistant", "content": msg.content})
            if msg.stop_reason == "pause_turn":
                continue
            tool_uses = [b for b in msg.content if getattr(b, "type", None) == "tool_use"]
            if not tool_uses or msg.stop_reason != "tool_use":
                if tool_uses:
                    # Cut off (max_tokens) inside a tool call: it isn't run, and a call with no result can't stay
                    # in the history. The words before it do.
                    log.warning("reply ended (%s) inside a tool call: the call is dropped", msg.stop_reason)
                    self.messages[-1] = {"role": "assistant", "content": [
                        b for b in msg.content if getattr(b, "type", None) != "tool_use"]}
                if not said_anything:
                    log.warning("turn ended (%s) with nothing to say", msg.stop_reason)
                    yield LOST_MSG
                return
            if stop and stop.is_set():
                return  # interrupted: don't run tools the user may no longer want

            results = []
            escalate = False
            all_quiet = True
            seen = None  # local mode: the vision model's answer, spoken as this turn's answer
            for block in tool_uses:
                args = block.input if isinstance(block.input, dict) else {}
                if block.name == "look_at_screen":
                    if not self._turn.filler_said:
                        self._turn.filler_said = True
                        yield SEARCH_FILLER  # a screenshot, an upload or a model load: a few seconds
                    if self._turn.local:
                        question = str(args.get("question") or "").strip() or "What's on my screen?"
                        content = seen = look.ask_local(getattr(self.ctx, "screen", None), self.ollama,
                                                        self.config.local_vision_model, question)
                    else:
                        content = look.for_claude(getattr(self.ctx, "screen", None))
                elif block.name == "escalate" and self._turn.local:
                    content = "Not available in local mode."  # never hand a local turn to Claude
                elif block.name == "escalate":
                    escalate = True
                    content = ("Handing over to the senior model."
                               if model != self.config.model_smart else "You are already the senior model.")
                else:
                    if block.name.startswith(OWN_PREFIX):
                        outcome = yield from self._own_call(block.name, args, stop)
                    else:
                        outcome = run_tool(block.name, args, self.ctx, TurnExtras(
                            addons=self._turn.addons, asked=self._turn.user_text, local=self._turn.local,
                            loaded_skills=self._loaded_skills))
                    content = outcome.content
                    if block.name in CAD_TOOLS:
                        self._turn.loop_limit = MAX_LOOPS_CAD
                    if block.name.startswith("spotify_"):
                        self._add_spotify_link()
                    if outcome.changed:  # the tool says so itself: no reply is read for it
                        self._turn.changed = True
                    if outcome.partial:
                        self._turn.partial = True
                all_quiet = all_quiet and quiet_success(block.name, args, self.ctx)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content})
            self.messages.append({"role": "user", "content": results})
            question = self._removal_question(tool_uses)
            if question:
                # Jarvis words the question itself, so the event named is always the one a yes removes.
                self.messages.append({"role": "assistant", "content": question})
                if self._cancelled(stop):
                    self.drop_pending_removal()  # never heard: a later yes must not remove it
                else:
                    yield question
                return
            if seen is not None:
                # Asking qwen3 to repeat it would swap models on the graphics card (~15 s each way).
                self.messages.append({"role": "assistant", "content": seen})
                if not self._cancelled(stop):
                    splitter = SentenceSplitter()
                    yield from splitter.feed(_spoken(seen))
                    yield from splitter.flush()
                return
            if all_quiet:
                # Music did what was asked: the music is the answer. Skip the round trip to say "done".
                self.messages.append({"role": "assistant", "content": "Done."})
                self.last_silent_text = ". ".join(r["content"] for r in results)
                return
            if escalate and model != self.config.model_smart:
                model = self.config.model_smart
                _strip_thinking(self.messages)  # the senior model can't use the junior's thinking
        log.warning("tool loop limit reached")
        if not said_anything:
            yield LOST_MSG

    def _removal_question(self, tool_uses) -> str | None:
        calendar = getattr(self.ctx, "calendar", None)
        if calendar is None or not any(b.name == "calendar_remove" for b in tool_uses):
            return None
        return calendar.question() or None

    def _asked_removal(self) -> bool:
        """Jarvis's last words were a removal question ("Remove ..., sir?"), with nothing said unprompted since."""
        last = self.messages[-1] if self.messages else None
        return (self._said is None and last is not None and last.get("role") == "assistant"
                and isinstance(last.get("content"), str)
                and last["content"].startswith("Remove ") and last["content"].endswith(", sir?"))

    def drop_pending_removal(self) -> bool:
        """The user ended the conversation ("no", "never mind"): forget the removal Jarvis asked about."""
        calendar = getattr(self.ctx, "calendar", None)
        return calendar.drop() if calendar is not None else False

    def _add_link(self, link: dict) -> None:
        if (len(self.last_links) < MAX_LINKS and link.get("url")
                and all(existing["url"] != link["url"] for existing in self.last_links)):
            self.last_links.append(link)

    def _add_spotify_link(self) -> None:
        link = getattr(self.ctx.spotify, "last_link", None)
        if isinstance(link, dict):
            self._add_link(link)

    def _add_web_links(self, content) -> None:
        """Sources behind an answer: what Claude cited, else the first search results."""
        cited = [c for block in content if _field(block, "type") == "text"
                 for c in (_field(block, "citations") or []) if _field(c, "url")]
        if cited:
            for c in cited:
                self._add_link({"title": _field(c, "title") or _field(c, "url"), "url": _field(c, "url"),
                                "kind": "web"})
            return
        for block in content:
            if _field(block, "type") == "web_search_tool_result" and isinstance(_field(block, "content"), list):
                for r in _field(block, "content")[:SEARCH_RESULT_LINKS]:
                    if _field(r, "url"):
                        self._add_link({"title": _field(r, "title") or _field(r, "url"), "url": _field(r, "url"),
                                        "kind": "web"})

    def _ollama(self, mode: str) -> bool:
        return mode == "local" and self.config.local_engine != "llama"

    def _window(self, mode: str) -> int:
        """How many user turns a project's own exchange file keeps in `mode` (no chat store)."""
        if mode != "local":
            return _PROJECT_WINDOW_API
        return _PROJECT_WINDOW_LLAMA if self.config.local_engine == "llama" else MAX_TURNS_LOCAL

    def _budget(self, mode: str) -> int | None:
        """The tokens a conversation may fill in `mode`; None for Ollama, which keeps a window of turns instead."""
        if mode != "local":
            return BUDGET_API
        return BUDGET_LLAMA if self.config.local_engine == "llama" else None

    def _trim(self) -> None:
        """Cut only where a user turn starts. A chat: what is not summarised yet plus the turn in progress, and
        while that is over the token budget the oldest turns go (they stay in the file). Ollama: its window of
        MAX_TURNS_LOCAL turns. A project's own file (no chat store): one turn per unfolded exchange plus the turn in
        progress, at most twice the window (Ollama: the window)."""
        turn = self._turn
        starts = [i for i, m in enumerate(self.messages) if m["role"] == "user" and not _tool_results(m)]
        limit = None
        if self._ollama(turn.mode):
            limit = MAX_TURNS_LOCAL
        if turn.chat is not None or turn.project is not None:
            cap = turn.unfolded + 1
            if turn.chat is None and not self._ollama(turn.mode):
                cap = min(cap, 2 * self._window(turn.mode))
            limit = cap if limit is None else min(limit, cap)
        if limit is not None and len(starts) > limit:
            del self.messages[:starts[-limit]]
            starts = [i - starts[-limit] for i in starts[-limit:]]
            self._loaded_skills.clear()  # a skill's body may have gone with them; at worst it loads once more
        budget = self._budget(turn.mode) if turn.chat is not None or turn.project is None else None
        if budget is not None and len(starts) > 1 and self._tokens(self.messages, turn.mode) > budget:
            while len(starts) > 1 and self._tokens(self.messages, turn.mode) > budget:
                cut = starts[1]
                del self.messages[:cut]
                starts = [i - cut for i in starts[1:]]
            self._loaded_skills.clear()


def estimate_tokens(messages: list[dict]) -> int:
    """About how many tokens `messages` take: the characters of every text, tool input and tool result, over 4."""
    chars = 0
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            chars += len(content)
            continue
        for block in content:
            chars += _block_chars(block)
    return chars // CHARS_PER_TOKEN


def _block_chars(block) -> int:
    kind = _field(block, "type")
    if kind == "text":
        return len(_field(block, "text") or "")
    if kind in ("tool_use", "server_tool_use"):
        try:
            return len(json.dumps(_field(block, "input") or {}, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            return 0
    if kind == "tool_result":
        inner = _field(block, "content")
        if isinstance(inner, str):
            return len(inner)
        return sum(_block_chars(b) for b in inner or [])
    return len(str(_field(block, "text") or ""))


def _cached(messages: list[dict]) -> list[dict]:
    """The messages as sent: a copy whose last block carries the cache mark, so the whole conversation up to the
    new question is read from the cache. The kept messages themselves are never changed."""
    if not messages:
        return messages
    last = messages[-1]
    content = last["content"]
    mark = {"type": "ephemeral"}
    if isinstance(content, str):
        if not content:
            return messages
        blocks = [{"type": "text", "text": content, "cache_control": mark}]
    else:
        if not content or not isinstance(content[-1], dict):
            return messages
        blocks = list(content[:-1]) + [{**content[-1], "cache_control": mark}]
    return list(messages[:-1]) + [{**last, "content": blocks}]


def _refuses(error: anthropic.APIStatusError, what: str) -> bool:
    """The local engine says the model can't take `what` ("thinking", "tools"), in Ollama's wording."""
    return f"does not support {what}" in str(error).lower()


def _spawn_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="project-fold", daemon=True).start()


def _reloaded(exchanges: list[dict]) -> list[dict]:
    """A project's exchanges as a conversation: plain user and assistant text, strictly alternating, never a tool
    call or a picture."""
    messages: list[dict] = []
    for e in exchanges:
        user, jarvis = str(e.get("user") or ""), str(e.get("jarvis") or "")
        messages += [{"role": "user", "content": user if user.strip() else "(no words)"},
                     {"role": "assistant", "content": jarvis if jarvis.strip() else "(no answer)"}]
    return messages


def _field(obj, name: str):
    """Read a field from an SDK object or a plain dict."""
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _today() -> str:
    return date.today().strftime("%A, %d %B %Y")


def _blank(block) -> bool:
    """A text block with nothing in it."""
    return _field(block, "type") == "text" and not (_field(block, "text") or "").strip()


def _blocks(prompt: str) -> list[dict]:
    return [{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}]


def _strip_thinking(messages: list[dict]) -> None:
    """Remove thinking blocks from history (all of them, which the API allows), and text blocks with nothing in
    them (which it rejects). Done at the end of each turn so later trimming or tool changes never invalidate a
    replayed block, and a reply that came back empty is never sent again as it is."""
    for i, m in enumerate(messages):
        if m["role"] == "assistant" and isinstance(m["content"], list):
            kept = [b for b in m["content"]
                    if (b.get("type") if isinstance(b, dict) else getattr(b, "type", None))
                    not in ("thinking", "redacted_thinking") and not _blank(b)]
            if len(kept) != len(m["content"]) or not kept:
                if not kept:  # the API rejects an empty assistant turn
                    kept = [{"type": "text", "text": "(no answer)"}]
                messages[i] = {**m, "content": kept}  # new dict: never mutate a sent request


PICTURE_GONE = "(The user sent a picture with this; it isn't kept. To look again, they need to send it again.)"
PICTURE_SENT = "(The user sent a picture with this; the vision model answered.)"
# No tool named: a pair kept in Claude mode is reloaded as it is in local mode, which can't look again. Claude
# learns how to look again from PICTURE_LINE_KEPT in its system prompt.
PICTURE_KEPT = "(The user sent a picture with this; it is saved with the project as picture {n}.)"
PICTURE_SENT_KEPT = "(The user sent a picture with this; the vision model answered. It is saved with the project as picture {n}.)"
SCREENSHOT_GONE = "(A screenshot was here; it isn't kept. Look again if the user asks about the screen.)"
# On the user turn of a keyword command that changed something (the reply after it is the tool's own, with no tool
# call behind it): the model would otherwise read that reply as a claim it never acted on, and do it again.
KEYWORD_DONE = "(The app did this itself, without asking you; it is done and needs nothing more.)"


def _done_directly(text: str) -> str:
    """The user turn of a keyword command that changed something, as the model reads it later (and the project's
    exchange keeps it): the note, then the user's words. What was said and shown is untouched."""
    return KEYWORD_DONE + "\n" + text


def _drop_images(messages: list[dict]) -> None:
    """Replace screenshots in tool results with a note at the end of each turn: the answer stays in the
    conversation, the picture isn't re-sent (and paid for) with every later question."""
    for i, m in enumerate(messages):
        if m["role"] != "user" or not isinstance(m["content"], list):
            continue
        changed, results = False, []
        for r in m["content"]:
            if isinstance(r, dict) and r.get("type") == "tool_result" and isinstance(r.get("content"), list) \
                    and any(isinstance(b, dict) and b.get("type") == "image" for b in r["content"]):
                kept = [b for b in r["content"] if not (isinstance(b, dict) and b.get("type") == "image")]
                r = {**r, "content": [{"type": "text", "text": SCREENSHOT_GONE}, *kept]}
                changed = True
            results.append(r)
        if changed:
            messages[i] = {**m, "content": results}  # new dicts: never mutate a sent request


def _tool_results(message: dict) -> bool:
    """A user message that only carries tool results (not the user's own words, or a picture they sent)."""
    content = message["content"]
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def _spoken(result: str) -> str:
    """A tool's result as Jarvis says it: 'Paused' -> 'Paused, sir.'; full sentences stay as they are."""
    return result if result.endswith((".", "!", "?")) else f"{result}, sir."
