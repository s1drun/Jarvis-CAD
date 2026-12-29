"""The brain: Claude with tools, streamed sentence by sentence for speech."""

from __future__ import annotations

import base64
import json
import logging
import ntpath
import re
import threading
import time
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import ExitStack, contextmanager, nullcontext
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
from jarvis.private import hold as hold_private
from jarvis.sentences import PageText, SentenceSplitter, shown
from jarvis.tools import look
from jarvis.tools.cad import NO_SOLID_NOTE
from jarvis.tools.calendar import REMOVED_MSG
from jarvis.tools.outcome import ToolOutcome
from jarvis.tools.cad_script import CADQUERY_MISSING, CLOSEST_KEPT, MAX_SCRIPT_RUNS, SPOKEN_HEAD, say_mm
from jarvis.tools.registry import (CAD_TOOLS, LOCAL_DESCRIPTIONS, LOCAL_ONLY_TOOLS, TOOLS, ToolContext, TurnExtras, dispatch, quiet_success, run_tool,
                                  web_search_tool)
from jarvis.usage import Usage, record_stream
from jarvis.weather_speech import speak_weather as _speak_weather

log = logging.getLogger(__name__)

SAID_FRESH_S = 300  # a reply to something Jarvis said unprompted comes within this long
# A chat is kept whole and sent as long as it fits: Claude's budget and llama-server's, in (estimated) tokens. The
# local one follows the `-c` / `--ctx-size` in config.toml's llama_args (the code does not set it): at most
# BUDGET_LLAMA (what `-c 131072` allows), else that window less room for the longest local answer. Ollama keeps its window.
BUDGET_API = 80_000
BUDGET_LLAMA = 100_000
LLAMA_SAFETY_TOKENS = 2_048  # left free in llama-server's window on top of the longest answer (estimates are rough)
BUDGET_LLAMA_MIN = 4_096  # a tiny or nonsense -c never shrinks the local budget below this (the server would overflow anyway)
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
# A local CAD turn: the model thinks the part through before it writes the script (the bench, 2026-12-17: thinking on
# 30/30, off 26 and 27 of 30). Some of its answers outran 8,192 tokens there, so the budget stops thinking at 8,192 and
# max_tokens leaves room for the script after it.
THINKING_CAD = {"type": "enabled", "budget_tokens": 8192}
MAX_TOKENS_CAD_LOCAL = 12288
_CTX_ARG = re.compile(r"(?:^|\s)(?:-c|--ctx-size)(?:\s+|=)(\d+)(?=\s|$)")


def llama_ctx_size(args: str) -> int | None:
    """The window llama_args asks of llama-server (`-c N`, `--ctx-size N`, `--ctx-size=N`, `-c=N`; the last one
    wins); None when it names none or 0 (llama-server then takes the model's own)."""
    found = _CTX_ARG.findall(args or "")
    return int(found[-1]) or None if found else None


def llama_budget(args: str) -> int:
    """The tokens a chat may fill for the llama-server that `args` start: BUDGET_LLAMA at most, else its window less
    the longest local answer and LLAMA_SAFETY_TOKENS, never below BUDGET_LLAMA_MIN."""
    ctx = llama_ctx_size(args)
    if ctx is None:
        return BUDGET_LLAMA
    room = ctx - MAX_TOKENS_CAD_LOCAL - LLAMA_SAFETY_TOKENS
    return max(BUDGET_LLAMA_MIN, min(BUDGET_LLAMA, room))
MAX_TOKENS = 4096  # includes thinking
MAX_TOKENS_API = 8192  # Claude: a whole SolidWorks build is one cad_build call with every step in it
MAX_LOOPS = 8
MAX_LOOPS_CAD = 40  # a mechanism: one cad_build per part, then the assembly, checks and exports
MAX_LINKS = 5
SEARCH_RESULT_LINKS = 3  # when Claude cites nothing, show the first few search results

SEARCH_FILLER = "One moment, sir."
GUIDE_LEAD = "The guide is on the page, sir."  # said by Jarvis when the model wrote a guide with no sentence before it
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
# A CAD turn that ends with its build failed or unchecked: said by Jarvis himself after the model's words, so a
# reply like "I built it" is never the last word on a part that isn't there.
CAD_UNFINISHED_MSG = "I couldn't finish the part, sir: {reason}."
CAD_CLOSEST_MSG = " The closest attempt is kept in the CAD parts folder as {name}."  # after the line, when one was kept
CAD_NO_SOLID = "the part has no solid body"
CAD_OUT_OF_ROUNDS = "I ran out of tool rounds before it was done"
_STEP_FAILED = re.compile(r"\bStep (\d+) \(([^)]*)\) didn't work")
KEPT_MSG = "Kept it, sir."  # a no to "Remove ..., sir?"
LAPSED_MSG = "That question has lapsed, sir. Ask me again to remove it."
# A question written for a private chat that ended before it was answered: never answered in another chat
PRIVATE_ENDED_MSG = "That was for a private chat that has ended, sir, so I left it unanswered."
# An ordinary question whose chat was deleted while it waited, with a private chat open now
CHAT_GONE_MSG = "The chat you asked that in is gone, sir, so I left it unanswered."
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
# A request about a part: a size in mm, cm or millimetres, or CAD named. In local mode such a turn thinks (THINKING_CAD).
_CAD_REQUEST = re.compile(r"\d\s*(?:mm|cm|millimet(?:er|re)s?|centimet(?:er|re)s?)\b|\b(?:cad|solidworks|cadquery|"
                          r"3d[- ]?print\w*|stl|step file)\b", re.I)
# ... or a thing asked for with no size ("make an airplane", "build me a phone stand", "model a gear"): a making verb
# at the start, then within its next three words nothing that isn't a part (a reminder, a playlist, a coffee, a
# schedule, "it"). A miss is caught by the cut-off retry in _run; a wrong hit only costs a bigger token allowance.
_MAKE_ASK = re.compile(r"^\W*(?:(?:hey|ok|okay)\s+)?(?:jarvis\W+)?(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?"
                       r"(?:make|build|model|design|create|sculpt)\s+(?:(?:me|us)\s+)?(.*)", re.I)
_NOT_A_PART = frozenset("""reminder reminders timer timers alarm alarms note notes list lists playlist playlists song
    songs mix schedule schedules plan plans timetable appointment appointments meeting meetings event events calendar
    call calls booking reservation coffee tea cup sandwich dinner lunch breakfast food meal drink drinks cake joke jokes
    story stories poem summary email emails message messages text texts skill skills tool tools project projects folder
    file files document documents backup copy decision choice guess wish it that this sure time sense noise sound
    louder quieter quiet room bed lists program app website page shortcut memory""".split())
# A guide asked for ("how do I make ...", "guide me through ...", "give me steps for ..."): an answer to read, never a
# part to build, whatever sizes or CAD words are in it. Not "make a drill guide" or "build a set of steps".
_GUIDE_ASK = re.compile(
    r"\bhow\s+(?:do|can|could|would|should|does|did)\s+(?:i|you|we|one|someone|people)\b|\bhow\s+to\b"
    r"|\b(?:guide|walk|talk|take)\s+me\s+through\b|\b(?:show|teach|tell)\s+me\s+how\s+to\b"
    r"|\bwhat\s+are\s+the\s+steps\b|\bstep[- ]by[- ]step\b"
    r"|\b(?:give|tell|show|list|write)\s+(?:me\s+)?(?:the\s+|some\s+)?(?:steps|instructions|directions)\b"
    r"|\b(?:a|the)\s+(?:guide|recipe|tutorial|walkthrough)\s+(?:for|to|on)\b", re.I)
# A picture sent with a request to make it ("turn this into a model", "make this", "it needs to be turned into a
# model race boat"), on top of _cad_request's rule; "make this brighter" or "turn this into a poem" are not.
_PICTURE_MAKE = re.compile(
    r"\b(?:turn|turned|turning|convert|converted|converting|make|made|build|built)\b[^.?!]*?\binto\s+"
    r"(?:an?\s+|the\s+)?(?:[\w-]+\s+){0,2}?(?:model|part|3d|cad|stl|solid|object|print)\b"
    r"|^\W*(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?(?:make|build|model|print|3d[- ]?print)\s+(?:me\s+)?"
    r"(?:this|that|it)(?:\s+(?:for\s+me|please))*\W*$", re.I)
# A picture sent to correct the part built earlier in this conversation ("this is how it should look at bottom and
# side", "make it like this", "change the bottom to this"); only counts once a part was built here.
_PICTURE_FIX = re.compile(
    r"\b(?:should|must|has\s+to|have\s+to|needs?\s+to|ought\s+to)\s+(?:look|be|have)\b|\blike\s+(?:this|that)\b"
    r"|\b(?:change|fix|update|correct|adjust|redo|rebuild)\b|\binstead\b|\bthis\s+is\s+how\b", re.I)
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
LOCAL_TOOLS = [{**t, "description": LOCAL_DESCRIPTIONS[t["name"]]} if t["name"] in LOCAL_DESCRIPTIONS else t
               for t in TOOLS if t["name"] not in _NOT_LOCAL] + LOCAL_ONLY_TOOLS  # + cad_script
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
    cad_built: bool = False  # cad_build ran this turn
    cad_failed: str | None = None  # why the latest cad_build didn't all get built (None: it did)
    cad_no_solid: bool = False  # cad_status after the latest cad_build found no solid
    cad_think: bool = False  # local: a CAD turn, run with THINKING_CAD (a part asked for, or a CAD tool ran)
    cad_reasked: bool = False  # local: a cad_script call written without thinking was dropped and asked again
    script_fails: int = 0  # cad_script runs of the current part that failed (0 again after a success)
    cad_closest: str | None = None  # the folder of the closest attempt cad_script kept (None: none, or a success)
    script_ran: bool = False  # cad_script ran this turn: from then on only a reply without a tool call is spoken
    measured: tuple | None = None  # the box of the part cad_script built last this turn, mm
    spoken: str | None = None  # what Jarvis says of the hull built last this turn, made by the tool from its call
    reading: str | None = None  # which scale a drawing's height was read at, said within `spoken`
    cut_reasked: bool = False  # local: a reply cut off inside a cad_script call was asked again with CAD room
    project: str | None = None  # the project open when the turn started; its exchange is kept only there
    kept: bool = False  # the turn left a finished user/assistant pair in the messages
    user_text: str = ""  # what the project's exchange keeps as the user's words
    chat: str | None = None  # the chat open when the turn started (with a chat store); its exchange is kept where it lands
    private: bool = False  # that chat is a private one: nothing of the turn is kept outside it, memory included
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
        # The same for "go unrestricted" (True) and "back to normal" (False).
        self.on_unrestricted: Callable[[bool], str] | None = None
        # Set by the service: called with a ContextSnapshot after each request of a turn (the page's context meter).
        self.on_context: Callable[[context_view.ContextSnapshot], None] | None = None
        self._measured: context_view.ContextSnapshot | None = None  # the request being answered, before its real count
        self._snapshot_raw = 0
        self._measured_raw = 0  # the uncorrected estimate of the request being answered
        self._factors: dict[str, float] = {}  # per mode: real input / estimated input, learned (memory only)
        self._system_pieces: dict = {}  # what the frozen system prompt holds besides the persona (see _system_prompt)
        self._conversation_key: tuple | None = None  # (brain_mode, home_city, project) the conversation started with
        self._said: tuple[float, str] | None = None  # (when, what) Jarvis last said unprompted
        # (chat id, user, jarvis, kept) added to a chat from outside a turn; kept: already in the open project's file
        self._noted: list[tuple[str | None, str, str, bool]] = []
        # note_exchange comes from a simulation's thread; re-entrant: a chat-less turn start holds it while it takes
        # the noted exchanges and reloads the project file, so a result kept in the file lands before or after both
        self._noted_lock = threading.RLock()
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
        with self._noted_lock:
            self._said = (self.clock(), text)
        self.drop_pending_removal()

    def note_exchange(self, chat_id: str | None, user: str, jarvis: str, said: bool = False) -> None:
        """An exchange just written into chat `chat_id`'s file from outside a turn (a finished simulation): that
        chat's cached conversation takes it at its next turn, however long after, so "make it stronger" has the
        result. Never another chat's: a chat whose cache is reloaded from its file has it there already.

        `chat_id` None: the conversation with no chat store (`--text`). Its next turn takes it as Jarvis's own
        words, however late; it goes into the open project's exchange file now, when a project is open (once: the
        next turn does not write it again).

        `said`: it was also just said aloud (as note_said), noted under the same lock, so a turn starting meanwhile
        takes both or neither and the model hears it once."""
        with self._noted_lock:  # written and noted as one step (see _start_chatless_turn)
            kept = chat_id is None and self._keep_in_open_project(user, jarvis)
            self._noted.append((chat_id, user, jarvis, kept))
            if said:
                self._said = (self.clock(), jarvis)
        if said:
            self.drop_pending_removal()

    def _keep_in_open_project(self, user: str, jarvis: str) -> bool:
        """Write an exchange noted for the chat-less conversation into the open project's file; False when no
        project is open or it can't be written (the next turn then keeps it)."""
        store = getattr(self.ctx, "projects", None)
        if store is None:
            return False
        try:
            project = store.current()
            if project is None:
                return False
            store.add_exchange(project, user, jarvis)
        except Exception:  # noqa: BLE001 - the next turn still has it
            log.exception("keeping a noted exchange in the open project failed")
            return False
        return True

    def _take_noted(self, chat_id: str | None) -> list[tuple[str, str, bool]]:
        """The exchanges noted for `chat_id` since its last turn as (user, jarvis, kept in the project file
        already), taken off the queue. One that was also noted as said is in the conversation now, so not also
        "you just said"."""
        with self._noted_lock:
            noted = [(u, j, k) for c, u, j, k in self._noted if c == chat_id]
            self._noted = [n for n in self._noted if n[0] != chat_id]
            if noted and self._said is not None and self._said[1] in {j for _, j, _ in noted}:
                self._said = None
        return noted

    def _take_said(self) -> tuple[float, str] | None:
        """What Jarvis last said unprompted, taken; None for one still waiting as a noted exchange (it landed after
        this turn took the noted ones: the next turn has it as Jarvis's own words, so not also "you just said")."""
        with self._noted_lock:
            said, self._said = self._said, None
            if said is not None and said[1] in {j for _, _, j, _ in self._noted}:
                return None
        return said

    def reset(self) -> None:
        self.messages = []
        self._last_part = None  # the folder of the part cad_script built last in this conversation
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

    def forget_chat(self, chat_id: str) -> None:
        """A private chat ended: whatever the brain still holds of it goes now, not at the next turn. Waits for a
        turn that is still running (never call it from a turn's own thread)."""
        with self._noted_lock:
            dropped = {jarvis for chat, _, jarvis, _ in self._noted if chat == chat_id}
            self._noted = [n for n in self._noted if n[0] != chat_id]
            if self._said is not None and self._said[1] in dropped:
                self._said = None  # said aloud in that chat too: the next chat's model must not be told of it
        self._fold_failed.pop(chat_id, None)
        with self._lock:
            if self._turn.chat == chat_id:
                self._turn = _Turn()
                self.last_links, self.last_silent_text = [], None
                self._measured = None
            if self._conversation_key is not None and self._conversation_key[2] == chat_id:
                self.reset()
                self._conversation_key = None

    def _private_now(self, private: str | None) -> bool:
        """The turn about to start is a private one: asked for a private chat, or a private chat is open."""
        if private is not None:
            return True
        chats = getattr(self.ctx, "chats", None)
        try:
            return bool(chats is not None and getattr(chats.current(), "private", False) is True)
        except Exception:  # noqa: BLE001 - a store that cannot say is taken as it always was
            return False

    def respond(self, text: str, stop: threading.Event | None = None, result: dict | None = None,
                picture=None, private: str | None = None, asked_in: str | None = None) -> Iterator[str]:
        """Speakable sentences for `text`. Setting `stop` (or closing the generator) cancels the
        turn: no further tool calls run and the turn is removed from history.

        A guide's body comes as jarvis.sentences.PageText pieces (whole lines): shown and kept, never spoken.

        `picture` (a jarvis.picture.Picture the user sent from the page) makes `text` a question about it.

        `private`: the id of the private chat the question was asked in. If that chat is no longer the open one
        when the turn starts, it is not answered (only PRIVATE_ENDED_MSG is said): answering it would save it in
        whatever chat is open now.

        `asked_in`: the ordinary chat the question was taken into. It is answered and kept there (or where a turn
        before it led that chat), also when another chat, a private one say, was opened while it waited.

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
            # a private turn: no value of it reaches the log, to its last line, even if the chat ends meanwhile
            with hold_private() if self._private_now(private) else nullcontext():
                turn = self._respond_locked(text, stop, picture, private, asked_in)
                try:
                    worded = False  # something of the answer has gone to the voice (the filler is no answer)
                    for sentence in turn:
                        if isinstance(sentence, PageText) and not worded:
                            said.append(GUIDE_LEAD)  # a guide is never shown in silence
                            yield GUIDE_LEAD
                        worded = worded or sentence != SEARCH_FILLER
                        said.append(sentence)
                        yield sentence
                finally:
                    turn.close()  # closed or failed here: its own clean-up (the roll-back) runs now, under the lock
                due = self._keep_exchange(said)  # only a turn that ran to its end
                by_chat = self._turn.chat is not None
        finally:
            self.ctx.private = False
            if result is not None:
                result.update(links=list(self.last_links), silent_text=self.last_silent_text)
            self._lock.release()
        if due is not None and by_chat:  # after the lock: a local fold takes it, so it never overlaps a turn
            self._maybe_summarise(*due)

    def _respond_locked(self, text: str, stop: threading.Event | None, picture=None,
                        private: str | None = None, asked_in: str | None = None) -> Iterator[str]:
        now = self.clock()
        # A new brain, home city, chat or project starts a new conversation: the system prompt differs, and Claude's
        # history holds blocks a local model can't take. Done here, under the lock, so no other thread edits
        # history. Nothing else ends one: no idle spell, no memory change (the chat is kept whole, see _trim).
        store = getattr(self.ctx, "projects", None)
        chats = getattr(self.ctx, "chats", None)
        chat = chats.current() if chats is not None else None
        if private is not None and (chat is None or chat.id != private or getattr(chat, "private", False) is not True):
            self._turn = _Turn()  # nothing of it is kept anywhere: not in this chat, not in the conversation
            self.last_links, self.last_silent_text = [], None
            yield PRIVATE_ENDED_MSG
            return
        if asked_in is not None and private is None and chat is not None:
            own = chats.info(chats.landed(asked_in))
            if own.saved:
                chat = own
            elif chat.private:  # deleted meanwhile: the open chat would take it, but never a private one
                self._turn = _Turn()
                self.last_links, self.last_silent_text = [], None
                yield CHAT_GONE_MSG
                return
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
                           user_text=text, addons=addons, chat=chat.id if chat is not None else None,
                           private=chat is not None and getattr(chat, "private", False) is True)
        self.ctx.private = self._turn.private  # the tools' own check: `remember` keeps nothing in a private chat
        self._turn.cad_think = self._turn.local and _cad_request(text)
        if chat is not None:
            self._start_chat_turn(chats, chat)
        else:
            self._start_chatless_turn(store, project)
        if picture is not None:
            # A question about the picture, whatever its words: "pause" or "go local" here is no command.
            yield from self._picture_turn(text.strip() or DEFAULT_QUESTION, picture, stop, question=text.strip())
            return

        switch = fallback.brain_switch(text)
        if switch:  # before any model call, so switching works even when the current brain is down
            self.drop_pending_removal()  # Jarvis answers the switch: a later yes isn't to the removal question
            yield self._switch(self.on_switch, switch)
            return
        unrestricted = fallback.restriction_switch(
            text, self.config.unrestricted and self.config.brain_mode == "local")
        if unrestricted is not None:
            self.drop_pending_removal()
            yield self._switch(self.on_unrestricted, unrestricted)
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

        said = self._take_said()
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
        if _cad_request(text) or _PICTURE_MAKE.search(text):
            yield from self._picture_to_part(text, picture, stop, n)
            return
        if _PICTURE_FIX.search(text) and self._built_a_part():
            yield from self._picture_to_part(text, picture, stop, n, update=True)
            return
        measured = _measured_drawing(picture, hull=False)  # a question: no build values with a default size
        asked = f"{text}\n\n{DRAWING_NOTE}\n{measured}" if measured else text
        answer = look.picture_local(picture, self.ollama, self.config.local_vision_model, asked)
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

    def _last_hull(self) -> dict | None:
        """The hull() values of the last cad_script call in this conversation (none: None)."""
        from jarvis.tools.cad_script import _hull_args
        for m in reversed(self.messages):
            blocks = m.get("content") if isinstance(m, dict) else None
            for blk in reversed(blocks if isinstance(blocks, list) else []):
                name = getattr(blk, "name", None) or (blk.get("name") if isinstance(blk, dict) else None)
                if name == "cad_script":
                    args = getattr(blk, "input", None) or (blk.get("input") if isinstance(blk, dict) else None)
                    return _hull_args((args or {}).get("script", "")) if isinstance(args, dict) else None
        return None

    def _built_a_part(self) -> bool:
        """A cad_script call is in this conversation: a picture with correction words is about that part."""
        return any(getattr(b, "name", None) == "cad_script" or (isinstance(b, dict) and b.get("name") == "cad_script")
                   for m in self.messages if m["role"] == "assistant" and isinstance(m["content"], list)
                   for b in m["content"])

    def _picture_to_part(self, text: str, picture, stop: threading.Event | None, n: int | None,
                         update: bool = False) -> Iterator[str]:
        """Local mode, a picture to make into a part: the vision model describes it measured and in plain terms,
        then the CAD model builds from the user's words and that description, with its tools, in this same turn.
        The CAD model gets the description as text, not the picture: that works with either engine (Ollama's
        vision model is another model) and keeps the picture's tokens out of a long build."""
        measured, self._turn.reading = _drawing(picture, self._last_hull() if update else None)
        brief = look.cad_brief(picture, self.ollama, self.config.local_vision_model, text, measured)
        if self._cancelled(stop):
            return
        if not brief or look.vision_failed(brief, self.config.local_vision_model):
            answer = brief or look.EMPTY_ANSWER
            self._turn.picture_to_keep = None
            self.messages += [{"role": "user", "content": PICTURE_SENT + "\n" + text},
                              {"role": "assistant", "content": answer}]
            self._trim()
            self._turn.kept = True
            yield answer + "."
            return
        head = PICTURE_DESCRIBED if n is None else PICTURE_DESCRIBED_KEPT.format(n=n)
        content = f"{head}\n{text}\n\n{CAD_UPDATE_HEAD + chr(10) if update else ''}{CAD_BRIEF_HEAD}\n{brief}"
        if measured:
            content += f"\n\n{measured}\n{CAD_MEASURED_HINT}"
        if n is not None:
            self._turn.user_text = content
        self._turn.cad_think = True
        self.messages.append({"role": "user", "content": content})
        yield from self._ask_ai(text, stop)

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
        if getattr(self.ctx, "memory", None) is None or text.rstrip().endswith("?") or self._turn.private:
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

    @staticmethod
    def _switch(hook: Callable | None, to: str | bool) -> str:
        if hook is None:
            return NO_SWITCH_MSG
        try:
            return hook(to)
        except Exception:  # noqa: BLE001 - a failed switch must not end the voice loop
            log.exception("switching to %s failed", to)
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
        noted = self._take_noted(chat.id)  # exchanges added to this chat from outside a turn since its last one
        if not self.messages:  # a restart, a new conversation: pick up where the chat stood (the noted ones too)
            self.messages = _reloaded(exchanges[done:])
        elif noted:  # one a reload since picked up from the file isn't added twice
            seen = {m["content"] for m in self.messages[-6:] if isinstance(m.get("content"), str)}
            self.messages += _reloaded([{"user": u, "jarvis": j} for u, j, _ in noted if j not in seen])
        self._system()  # frozen now, for the whole turn

    def _start_chatless_turn(self, store, project: str | None) -> None:
        """A turn with no chat store (`--text`): what was noted for it since its last turn (a finished simulation)
        joins the conversation as Jarvis's own words, and the open project's exchange file (when it was not kept
        there as it was said), before the turn. The noted exchanges are taken and the file is reloaded under the noted
        lock, the one a result kept in the file as it is said is written and noted under: a result can't land
        between the two (it would come from the file now and again as noted at the next turn)."""
        with self._noted_lock:
            noted = self._take_noted(None)
            if project is not None:
                for user, jarvis, kept in noted:
                    if kept:
                        continue
                    try:
                        store.add_exchange(project, user, jarvis)
                    except Exception:  # noqa: BLE001 - the conversation still gets it below
                        log.exception("keeping a noted exchange in the project %s failed", project)
                self._start_project_turn(store, project)  # a reload from the file has them already
        seen = {m["content"] for m in self.messages[-2 * len(noted):] if isinstance(m.get("content"), str)}
        self.messages += _reloaded([{"user": u, "jarvis": j} for u, j, _ in noted if j not in seen])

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
            jarvis = shown((s for s in said if s != SEARCH_FILLER), mark=True) or self.last_silent_text or "Done."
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
            if turn.private and target != turn.chat:
                return None  # a private turn is kept in its own chat (in memory) or nowhere
            store = getattr(self.ctx, "projects", None)
            if turn.picture_to_keep is not None and target == turn.chat and store is not None \
                    and turn.project is not None:
                self._keep_picture(store)
            jarvis = shown((s for s in said if s != SEARCH_FILLER), mark=True) or self.last_silent_text or "Done."
            if not chats.add_exchange(target, turn.user_text, jarvis):
                return None  # the chat is gone (a private one that ended meanwhile): nothing kept, nothing to summarise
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

    def warm_up_soon(self, after_turn: bool = False) -> threading.Thread:
        """llama-server's ready callback: warm up on a thread of its own, so neither llama-server's worker (which
        also stops it for a game) nor a turn ever waits for it. `after_turn`: once the running turn is over (the one
        that asked for the switch), as warm_up does nothing during a turn."""
        def run() -> None:
            if after_turn:
                with self._lock:
                    pass
            self.warm_up()

        worker = threading.Thread(target=run, name="local-warm-up", daemon=True)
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
            if self._turn.cad_think:
                kwargs.update(thinking=THINKING_CAD, max_tokens=MAX_TOKENS_CAD_LOCAL)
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
        extras = TurnExtras(addons=turn.addons, asked="" if turn.private else turn.user_text, stop=halt, local=turn.local,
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
        if self._turn.local and not self._turn.filler_said and _GUIDE_ASK.search(self._turn.user_text):
            self._turn.filler_said = True
            yield SEARCH_FILLER  # the local model thinks 15-25 s before a guide's first word (live 2026-12-29)
        own_names = [t["name"] for t in self._turn.addons.offered]
        rounds = 0
        paused = None  # the splitter of a reply that paused inside a guide: what comes next is still the guide
        while rounds < self._turn.loop_limit:
            rounds += 1
            if self._cancelled(stop):
                return
            # only the first chunk spoken in a turn may stop at a clause; after a tool, or after filler, it is whole sentences
            splitter = paused or SentenceSplitter(clause_first=not said_anything and not self._turn.filler_said)
            raw, spoke, written = "", False, False  # local: nothing is said until the start isn't a tool's name
            # After a cad_script run the model's words beside its next call (a repair's narration) are not spoken: a
            # reply's sentences wait until it is known to hold no tool call. They stay in the history either way.
            # A local CAD turn holds them from its start too (live 2026-12-17: "I'll take the proportions from your
            # drawing..." was spoken before the build); a reply that calls a step tool (cad_build) is said as before.
            after_script = self._turn.script_ran
            hold, held = after_script or (self._turn.local and self._turn.cad_think), []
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
                            if not written and hold:
                                held.append(sentence)
                            elif not written:
                                spoke = said_anything = True
                                yield sentence
                msg = stream.get_final_message()
            self._report_context(getattr(msg, "usage", None))
            self._add_web_links(msg.content)
            # a pause inside a guide: the line it stopped in is not ended, and the same splitter takes the rest
            paused = splitter if splitter.page and msg.stop_reason == "pause_turn" else None
            for sentence in splitter.flush() if paused is None else []:
                if not spoke and self._turn.local and _written_call(raw, own_names):
                    written = True
                if not written and hold:
                    held.append(sentence)
                elif not written:
                    spoke = said_anything = True
                    yield sentence
            calls = [getattr(b, "name", None) for b in msg.content if getattr(b, "type", None) == "tool_use"]
            words = _said_words(held)  # a guide's lines are shown, never read as what was said of a part
            if held and calls and "cad_script" not in calls and not after_script:
                spoke = said_anything = True  # narration beside a step tool: said as it always was
                yield from held
                held = []
            if held and calls and "cad_script" in calls and not self._turn.filler_said:
                self._turn.filler_said = True  # words held back before a build: the filler instead of them
                yield SEARCH_FILLER
            if not calls and self._turn.spoken:
                # A hull: said from its call, with at most the model's remark on which reading it used; its own
                # description of the part is dropped (it drifted from what was built: live 2026-12-17).
                spoke = said_anything = True
                spoken, reading = self._turn.spoken, self._turn.reading
                remark = None if reading else _reading_remark(words)
                if remark and _stated_sizes(" ".join(words)):  # it described the part again (live 2026-12-17):
                    reading, remark = _reading_clause(remark), None  # only its reading clause goes into the sentence
                if reading:  # the scale reading goes into the sentence itself, not left to the model
                    spoken = re.sub(r" millimetres,", f" millimetres ({reading}),", spoken, count=1)
                yield spoken
                if remark:
                    yield remark
                    fix = _size_fix(remark, self._turn.measured)
                    if fix:
                        yield fix
                yield from (s for s in held if isinstance(s, PageText))
                held = []
            if held and not calls:
                spoke = said_anything = True  # the final answer: said now, whole
                yield from held
                fix = _size_fix(" ".join(words), self._turn.measured)
                if fix:  # it stated a size the part doesn't have: the measured one follows
                    log.warning("spoken size differs from the measured part: %r", " ".join(words)[:120])
                    yield fix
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
            if self._turn.local and self._turn.send_thinking and not self._turn.cad_think \
                    and any(getattr(b, "name", None) == "cad_script" for b in msg.content
                            if getattr(b, "type", None) == "tool_use") \
                    and not any(getattr(b, "type", None) == "thinking" and str(getattr(b, "thinking", "")).strip()
                                for b in msg.content):
                # A part's script written without thinking: dropped unrun, and the round asked again with thinking
                # (the bench: thinking off made wrong parts). Once a turn: after this the turn thinks. llama-server
                # thinks even when asked not to (live 2026-12-17), so a script that came with thinking runs.
                log.info("cad_script written without thinking: asking again with thinking on")
                self._turn.cad_think = self._turn.cad_reasked = True
                if not self._turn.filler_said:
                    self._turn.filler_said = True
                    yield SEARCH_FILLER
                continue
            if self._turn.local and msg.stop_reason == "max_tokens" and not self._turn.cut_reasked \
                    and any(getattr(b, "type", None) == "tool_use" and getattr(b, "name", None) == "cad_script"
                            for b in msg.content):
                # Cut off while writing a part's script (live 2026-12-17: "make an airplane" ran out of the 4,096
                # tokens of a turn that wasn't known to be about CAD): asked again once, with the CAD allowance.
                log.warning("reply cut off inside a cad_script call: asking again with the CAD allowance")
                self._turn.cad_think = self._turn.cut_reasked = True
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
                unfinished = self._cad_unfinished()
                if unfinished:
                    log.warning("CAD turn ended with the build not finished: %s", unfinished)
                    last = self.messages[-1]["content"]  # the model reads the line later as its own
                    self.messages[-1] = {"role": "assistant", "content": (
                        [*last, {"type": "text", "text": unfinished}] if isinstance(last, list)
                        else f"{last} {unfinished}".strip())}
                    yield unfinished
                elif not said_anything:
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
                            addons=self._turn.addons, asked="" if self._turn.private else self._turn.user_text,
                            local=self._turn.local,
                            loaded_skills=self._loaded_skills, cad_failed_runs=self._turn.script_fails,
                            cad_last_part=getattr(self, "_last_part", None)))
                    content = outcome.content
                    if block.name in CAD_TOOLS:
                        self._turn.loop_limit = MAX_LOOPS_CAD
                        self._turn.cad_think = self._turn.local
                        self._note_cad(block.name, outcome)
                    if block.name.startswith("spotify_"):
                        self._add_spotify_link()
                    if outcome.changed:  # the tool says so itself: no reply is read for it
                        self._turn.changed = True
                    if outcome.partial:
                        self._turn.partial = True
                all_quiet = all_quiet and quiet_success(block.name, args, self.ctx)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": content})
            self.messages.append({"role": "user", "content": results})
            if self._turn.script_fails >= MAX_SCRIPT_RUNS:
                # The part's last allowed run failed: Jarvis says so himself, and the model isn't asked again.
                line = self._unfinished_line(self._turn.cad_failed or "the script didn't work")
                log.warning("cad_script failed its last run: %s", line)
                self.messages.append({"role": "assistant", "content": line})
                if not self._cancelled(stop):
                    yield line
                return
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
        if self._turn.loop_limit == MAX_LOOPS_CAD:  # a CAD turn cut off is a part not finished
            yield CAD_UNFINISHED_MSG.format(reason=self._turn.cad_failed or CAD_OUT_OF_ROUNDS)
        elif not said_anything:
            yield LOST_MSG

    def _note_cad(self, name: str, outcome: ToolOutcome) -> None:
        """Keep track of how this turn's build stands: a cad_build that didn't all get built (nothing changed, or a
        batch that stopped part-way), and whether cad_status found a solid after it."""
        if name == "cad_build":
            self._turn.cad_built, self._turn.cad_no_solid = True, False
            done = outcome.changed and not outcome.partial
            self._turn.cad_failed = None if done else _short_reason(str(outcome.content))
        elif name == "cad_script":
            self._turn.cad_built, self._turn.cad_no_solid, self._turn.script_ran = True, False, True
            if outcome.changed:
                self._turn.cad_failed, self._turn.script_fails, self._turn.cad_closest = None, 0, None
                built = re.match(r"Built (.+?): ", str(outcome.content))
                if built:
                    self._last_part = built[1]
                box = re.search(r"^Built .+?: ([\d.]+) x ([\d.]+) x ([\d.]+) mm", str(outcome.content))
                self._turn.measured = tuple(float(v) for v in box.groups()) if box else None
                line = re.search("^" + re.escape(SPOKEN_HEAD) + r"(.+)$", str(outcome.content), re.M)
                self._turn.spoken = line[1].strip() if line else None
            else:
                said = str(outcome.content)
                self._turn.cad_failed = _short_reason(said)
                self._turn.spoken = None
                kept = re.search(re.escape(CLOSEST_KEPT) + r"(.+?)\.\s*(?:\n|$)", said)
                if kept:
                    self._turn.cad_closest = kept[1]
                # no CadQuery on this PC: no run can work, so the cap is reached at once
                self._turn.script_fails = MAX_SCRIPT_RUNS if said.startswith(CADQUERY_MISSING) \
                    else self._turn.script_fails + 1
        elif name == "cad_status" and self._turn.cad_built and isinstance(outcome.content, str):
            self._turn.cad_no_solid = NO_SOLID_NOTE in outcome.content

    def _cad_unfinished(self) -> str | None:
        """The line Jarvis adds when this turn built in CAD and the build failed or has no solid; else None."""
        if not self._turn.cad_built:
            return None
        reason = self._turn.cad_failed or (CAD_NO_SOLID if self._turn.cad_no_solid else None)
        return self._unfinished_line(reason) if reason else None

    def _unfinished_line(self, reason: str) -> str:
        """CAD_UNFINISHED_MSG, and where the closest attempt is kept when cad_script kept one."""
        line = CAD_UNFINISHED_MSG.format(reason=reason)
        if self._turn.cad_closest:
            line += CAD_CLOSEST_MSG.format(name=ntpath.basename(self._turn.cad_closest.rstrip("\\/")))
        return line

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
        return llama_budget(self.config.llama_args) if self.config.local_engine == "llama" else None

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


def _cad_request(text: str) -> bool:
    """Whether a local turn is about making a part: a size or CAD words, or a making verb with a thing after it.
    Never a guide asked for: that is answered in words."""
    if _GUIDE_ASK.search(text):
        return False
    if _CAD_REQUEST.search(text):
        return True
    m = _MAKE_ASK.match(text)
    if not m:
        return False
    words = [w for w in re.findall(r"[a-z]+", m[1].lower()) if w not in ("a", "an", "the", "some", "my", "our")]
    return bool(words) and not any(w in _NOT_A_PART for w in words[:3])


_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SPOKEN_TOKEN = re.compile(r"\d+(?:\.\d+)?|[a-z]+|[x×]", re.I)
SIZE_FIX = "To be exact, sir: it measures {size} millimetres."


def _numbers_and_words(text: str) -> list:
    """The text as numbers (digits or English number words, "five hundred and fifty") and other words."""
    out, run, total, current = [], False, 0, 0

    def close():
        nonlocal run, total, current
        if run:
            out.append(float(total + current))
        run, total, current = False, 0, 0

    tokens = _SPOKEN_TOKEN.findall(text.replace("-", " "))
    for i, tok in enumerate(tokens):
        w = tok.lower()
        if w[0].isdigit():
            close()
            out.append(float(w))
        elif w in _UNITS or w in _TENS:
            run, current = True, current + _UNITS.get(w, 0) + _TENS.get(w, 0)
        elif w == "hundred" and (run or (i and tokens[i - 1].lower() == "a")):
            run, current = True, (current or 1) * 100
        elif w == "thousand" and run:
            total, current = total + (current or 1) * 1000, 0
        elif w == "and" and run and i + 1 < len(tokens) and (tokens[i + 1].lower() in _UNITS or
                                                               tokens[i + 1].lower() in _TENS):
            continue
        elif w == "a" and i + 1 < len(tokens) and tokens[i + 1].lower() == "hundred":
            continue
        else:
            close()
            out.append(w)
    close()
    return out


def _stated_sizes(text: str) -> list[list[float]]:
    """Sizes stated as two or three numbers joined by "by" or "x" ("five hundred millimetres long by two hundred
    wide by sixty deep", "550 x 200 x 60 mm")."""
    groups, group, linked, gap = [], [], False, 0
    for item in _numbers_and_words(text):
        if isinstance(item, float):
            if group and linked and gap <= 4:
                group.append(item)
            else:
                if len(group) >= 2:
                    groups.append(group)
                group = [item]
            linked, gap = False, 0
        elif item in ("by", "x", "×"):
            linked = True
        else:
            gap += 1
    if len(group) >= 2:
        groups.append(group)
    return groups


_READING = re.compile(r"\b(?:proportions?|scales?|ratios?|reading|readings|measured|measurements?)\b", re.I)


def _said_words(parts: list[str]) -> list[str]:
    """The sentences of `parts` that are spoken: a guide's page text is left out."""
    return [s for s in parts if not isinstance(s, PageText)]


def _reading_remark(sentences: list[str]) -> str | None:
    """The model's one short sentence on which reading of the drawing it used, if it said one."""
    for s in sentences:
        s = s.strip()
        if _READING.search(s) and len(s) <= 200:
            return s
    return None


def _reading_clause(sentence: str) -> str | None:
    """The clause of `sentence` that says which reading of the drawing was used ("taking the height against the
    bottom view's length"), without the rest of it; None when no clause says so."""
    for clause in re.split(r",\s+|;\s+|:\s+|\s+[—–-]\s+", sentence.strip()):
        clause = clause.strip().rstrip(".!?").strip()
        if _READING.search(clause) and not _stated_sizes(clause):
            return clause[:1].lower() + clause[1:]
    return None


def _size_fix(text: str, measured: tuple | None) -> str | None:
    """The correction line when `text` states a part size (two or three numbers) that the measured box doesn't
    have in any order (within 2 % or 1.5 mm); else None."""
    if not measured:
        return None
    from itertools import permutations

    def close(a: float, b: float) -> bool:
        return abs(a - b) <= max(1.5, 0.02 * b)

    for group in _stated_sizes(text):
        if len(group) > 3 or not any(all(close(a, b) for a, b in zip(group, p))
                                     for p in permutations(measured, len(group))):
            return SIZE_FIX.format(size=" by ".join(say_mm(v) for v in measured))
    return None


def _measured_drawing(picture, keep: dict | None = None, hull: bool = True) -> str:
    """The drawing's views measured from its ink (jarvis.drawing), as lines for the models; "" for a picture that
    isn't a line drawing or can't be read. `keep`: the hull() values of the part an update changes."""
    return _drawing(picture, keep, hull)[0]


def _drawing(picture, keep: dict | None = None, hull: bool = True) -> tuple[str, str | None]:
    """The measured lines (as _measured_drawing) and, when its views are drawn at different lengths, the clause
    saying which scale the height was read at (said in the machine sentence)."""
    image = getattr(picture, "image", None)
    if image is None:
        return "", None
    try:
        from jarvis import drawing
        views = drawing.measure(image)
        return drawing.summary(views, keep=keep, hull=hull), drawing.scale_reading(views)
    except Exception:  # noqa: BLE001 - measuring is a help, never a failed turn
        log.warning("couldn't measure the drawing", exc_info=True)
        return "", None


def _short_reason(text: str) -> str:
    """Why a cad_build failed, short enough to say after "I couldn't finish the part, sir:": the failed step of a
    batch, else the reply's first sentence without its "sir"."""
    m = _STEP_FAILED.search(text)
    if m:
        return f"step {m[1]} ({m[2]}) didn't work"
    first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].replace(", sir", "").rstrip(".!? ")
    word = first.split(" ", 1)[0]
    if word != "I" and word[1:].islower():  # "Nothing ..." -> "nothing ...", never "SolidWorks" or "I"
        first = first[:1].lower() + first[1:]
    return first or "the build didn't work"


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
PICTURE_DESCRIBED = "(The user sent a picture with this, to be made into a part; the vision model described it.)"
PICTURE_DESCRIBED_KEPT = ("(The user sent a picture with this, to be made into a part; the vision model described "
                          "it. It is saved with the project as picture {n}.)")
CAD_BRIEF_HEAD = ("What the picture shows, measured by the vision model (build from this: the picture itself isn't "
                  "here). Every line and feature the description lists must appear in the part (when a computed "
                  "hull() call is given, it already holds what the drawing shows: use it as is): on a hull's bottom "
                  "view a centre line is deadrise (a V bottom with a keel), lines parallel to it are strakes from "
                  "where they start to the stern, and a line along the side is a chine; sides drawn straight and "
                  "parallel are the full beam over that stretch (hull: parallel_to); on other parts a line is an "
                  "edge, a step or a groove. Before calling cad_script, check each listed line and feature against "
                  "your call. In your answer, describe only what your call does:")
CAD_UPDATE_HEAD = ("This picture corrects the part built last in this conversation (its cad_script call is above): "
                   "change that script to match it, keep everything the picture doesn't change, keep the part's "
                   "name, and call cad_script again with the whole script. In your answer, describe only what "
                   "your call does.")
DRAWING_NOTE = ("(The picture is a line drawing. Code found separate views in it, measured below: it is likely a "
                "technical sketch of one object drawn from several sides, such as a top view and a side view.)")
CAD_MEASURED_HINT = ("Use these measured ratios, not estimates: a side view's short/long side is its height/length "
                     "(depth = that x length), a top or bottom view's is its beam/length (beam = that x length). "
                     "When one view is drawn shorter than another, by default the views share one scale: take a "
                     "height against the plan view's length, and use a view's own ratio only if the user says the "
                     "views are at different scales; say in your answer in one short clause which reading you used "
                     "(e.g. 'the height against the bottom view's length, as they share one scale'). The "
                     "widths along a plan view's long side show where it is widest and where its sides run "
                     "parallel. For a boat, use the computed hull() call as is: code read its sizes and its "
                     "fractions from the stern off the drawing; add or change an option only if the user's words ask "
                     "for it (a size, a wall), scaling every size if the user gives one.")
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
