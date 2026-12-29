"""Serve the REAL web page of this checkout on http://127.0.0.1:<port> with a fake Jarvis behind it.

Run:  .venv\\Scripts\\python tools\\page_demo.py [--src <src folder>] [--port 8799] [--data <folder>]
Real: web/server.py, Hub, JarvisService, Reminders, Memory, Notes, Projects, Usage, config validation and saving,
      and every route the checkout has (the feature routes appear as they are merged).
Fake: the brain (canned replies, and quiet() as the real one has it, so rename and delete are refused only while
      a canned answer is being written), the assistant (mute, pause, stop), Spotify; no models, mic, Claude,
      Tailscale, push.
Everything lives in a temporary folder (or --data), including a Desktop and a Recycle Bin of its own: it never reads
the real config.toml or .env, never touches the real Desktop, Documents, Recycle Bin or data folder, and listens on
127.0.0.1 only. Ports 8765 (the real Jarvis) and 9931 are refused (exit code 2).

Demo routes (GET, demo server only):
  /demo/starting?step=1|2|3   /demo/ready   /demo/error   /demo/state?name=idle|listening|thinking|speaking
  /demo/local?on=1|0          /demo/project?name=<name> (empty name closes)
  /demo/controls?muted=0|1&paused=0|1   as if the tray changed them
  /demo/offline?seconds=N     every open WebSocket ends and new ones are refused (code 1011) for N seconds
  /demo/settings?<key>=<value>...   applied through the service, so a `settings` event goes out
  /demo/note?title=<note>&line=<line>   a voice note: adds a line to a Desktop note, so `notes` goes out
  /demo/speak?seconds=N       state speaking with `level` events, then idle (Stop ends it early)
  /demo/music?on=1|0&playing=1|0    the music bar: nothing playing, or a track playing or paused
  /demo/heard?text=<question> a heard (voice) question and its canned reply, as if said to the microphone
  /demo/timer?seconds=N&label=<name>   a timer of N seconds (default 45: under a minute, the urgent look)
  /demo/context?total=N&limit=N&estimated=0|1   the chat header's context meter (made-up figures; limit 0: none)
  /demo/fail-tools            the next GET /api/tools/builtin answers 503 (once), to see the Tools view's failure card
  /demo/bin                   what the demo's own Recycle Bin holds, one name per line
  /demo/window                opens the page as Jarvis's own window: a redirect to /#pc=<this run's demo token>
  /demo/phone?on=1|0          requests without the window token arrive as the owner's phone through `tailscale serve`
                              (proxy headers and a made-up tailnet name, never a real one); off: a browser tab on the PC
  /demo/addon-edit?kind=tools|skills&name=<name>   changes that file on disk and reloads, as an editor would
  /demo/addon-touch?kind=tools|skills&name=<name>  changes that file on disk and does NOT reload: the real Jarvis
                              reads the folders only at start and on Reload, so the page learns of it from a 409
  /demo/addon-drop?name=<name>&as=plain|latin1|wide   drops a new tool file into the tools folder (no record: it shows
                              as found) and reloads; latin1: a file that isn't UTF-8 (Jarvis can't show it as it is);
                              wide: a line with code after a long gap, far to the right of the box
  /demo/real-test?on=1|0      off (the default): a test run answers with a canned result and runs nothing; on: a test
                              run of the demo's own unchanged inches_to_mm runs it for real (any other tool stays canned)
  /demo/opened                the folders the page asked to open (the demo opens nothing), one per line
  /demo/new-chat              as if "new chat" was said (a voice or typed phrase): a new chat opens
  /demo/quiet?hours=N         moves the open chat's `updated` N hours back (3 hours of quiet: the next question
                              starts a new chat)
  /demo/remembered?text=<fact>   Jarvis "remembers" a fact from the open chat: it is saved to memory and the chat gets
                              a "Remembered: ..." line with an Undo (the real service.remembered)
  /demo/chats?n=N             seeds N more saved general chats over the last months, then archives the old ones
  /demo/private-age?seconds=N moves the open private chat's last activity N seconds back (600: it is erased within a
                              second, as after ten minutes without a message)
Chats: the seeded general log and project logs are upgraded (Earlier chat, one sub-chat per project), 60 more general
chats and one 300-exchange chat ("Long planning chat") are seeded, so "Older chats..." has months and the chat has a
"Load earlier".
A canned test run fails, with a traceback, when an argument is a negative number or a text containing "fail".
Own tools and skills: a real store (jarvis.addons) in the demo's data folder, seeded with every state: tools on
(inches_to_mm, torque_convert), off (print_time), changed (beam_load), broken (bad_units), a draft from Jarvis
(countdown_words) and a found file with a red warning (quick_calc); skills on (lab_report_style), off
(morning_briefing) and a draft (cad_part_planning). The fake brain never calls a tool. Start-up prints two addresses:
the plain one (a browser tab: the window-only buttons are disabled) and the window's, which carries this run's token.
A typed question gets a canned answer after about a second; one that contains "slow" takes six seconds (to try Stop),
one that contains "link" gets a reply with a web link and a Spotify link, and one that contains "fail" is refused
with a sentence. A question sent with a picture keeps its picture mark, as the real service does. Voice preview
answers 204 (a silent speaker). Seeded memories have dates from today back to over two years ago. Optional parts
that a checkout lacks are skipped and listed on the "SKIPPED" line at start-up.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import json
import math
import os
import random
import secrets
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
REFUSED_PORTS = {8765: "the real Jarvis", 9931: "reserved"}
SKIPPED: list[str] = []


def _src_from_argv(argv: list[str] | None = None) -> Path:
    """`--src` alone, read before `jarvis` is imported (the rest is parsed later by `parse_args`)."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--src", default=str(REPO / "src"))
    return Path(pre.parse_known_args(argv)[0].src)


sys.path.insert(0, str(_src_from_argv()))

from fastapi import FastAPI, Query  # noqa: E402
from fastapi.responses import PlainTextResponse, RedirectResponse  # noqa: E402
from starlette.requests import Request  # noqa: E402

from jarvis.addons import runner as addon_runner  # noqa: E402
from jarvis.addons.files import TOOL_TEMPLATE  # noqa: E402
from jarvis.addons.runner import RunResult  # noqa: E402
from jarvis.addons.store import Addons  # noqa: E402
from jarvis import context_view  # noqa: E402
from jarvis.config import EDITABLE, load_config  # noqa: E402
from jarvis.memory import Memory  # noqa: E402
from jarvis.picture import DEFAULT_QUESTION  # noqa: E402
from jarvis.reminders import Reminders  # noqa: E402
from jarvis.tools.notes import Notes  # noqa: E402
from jarvis.web.hub import Hub  # noqa: E402
from jarvis.web.server import AllowedHosts, _Guard, create_app, start_server  # noqa: E402
from jarvis.web.service import JarvisService  # noqa: E402

try:
    from jarvis.assistant import open_chats, open_hub
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
except ImportError:
    Projects = ProjectTools = open_hub = open_chats = None
    SKIPPED.append("projects (jarvis.projects / tools.projects / assistant.open_hub not importable)")

STEPS = {"1": "speech recognition", "2": "the voice", "3": "the wake word"}
ERROR = "Jarvis couldn't load the voice. The details are in jarvis.log."
CANNED = ["Certainly, sir.", "The answer is forty-two, sir. I checked twice."]
LINK_REPLY = "Here are two links, sir: the Python documentation, and something calm to listen to while you read."
LINKS = [{"kind": "web", "title": "Python documentation", "url": "https://docs.python.org/3/"},
         {"kind": "spotify", "title": "Weightless", "url": "https://open.spotify.com/track/1111demo"}]
TIMER_MAX_S = 86400
SLOW_S = 6.0
OFFLINE_MAX_S = 300
SPEAK_MAX_S = 120
DEMO_MARKER = ".jarvis_page_demo"  # a --data folder must be empty or hold this


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the real Jarvis page with a fake Jarvis behind it.")
    parser.add_argument("--src", default=str(REPO / "src"), help="the src folder to serve (default: this repository's)")
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--data", default=None, help="the folder for the demo's data (default: a new temporary one)")
    args = parser.parse_args(argv)
    if args.port in REFUSED_PORTS:
        print(f"Port {args.port} is {REFUSED_PORTS[args.port]}: the demo never uses it. Pick another, e.g. 8799.",
              file=sys.stderr)
        raise SystemExit(2)
    if not 1024 <= args.port <= 65535:
        print("The port must be between 1024 and 65535.", file=sys.stderr)
        raise SystemExit(2)
    return args


def refuse_real_data(data: Path) -> None:
    """The demo seeds and rewrites its data folder: never the real one (or a folder that contains it)."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return
    real = (Path(base) / "Jarvis").resolve()
    here = data.resolve()
    if here == real or here in real.parents or real in here.parents:
        print(f"{data} is (or contains) Jarvis's real data folder: the demo never uses it.", file=sys.stderr)
        raise SystemExit(2)


# --- the fake Jarvis ------------------------------------------------------------------------------------------


class DemoAssistant:
    """Muted, paused and Stop as the real assistant has them: `muted` and `paused` are the only copies, a change
    publishes a `controls` event (and tells the listeners, such as a tray's), `stop_answer` ends what is thinking
    or speaking."""

    def __init__(self, hub):
        self.hub = hub
        self._lock = threading.Lock()
        self._muted = False
        self._paused = False
        self._listeners: list = []
        self.state = "idle"
        self.stop_event = threading.Event()  # the speaking run's (see `begin_run`)

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def paused(self) -> bool:
        return self._paused

    def set_muted(self, muted: bool) -> None:
        with self._lock:
            if self._muted == bool(muted):
                return
            self._muted = bool(muted)
            self._controls_changed()

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            if self._paused == bool(paused):
                return
            self._paused = bool(paused)
            if self._paused:
                self.stop_event.set()
            self._controls_changed()

    def add_controls_listener(self, callback) -> None:
        self._listeners.append(callback)

    def _controls_changed(self) -> None:
        self.hub.publish({"type": "controls", "muted": self._muted, "paused": self._paused})
        for callback in list(self._listeners):
            try:
                callback()
            except Exception as e:  # noqa: BLE001 - a bad listener never stops the demo
                print(f"controls listener failed: {e}", flush=True)

    def stop_answer(self, private=None) -> bool:
        """True when something was thinking or speaking: it ends, and the state goes idle."""
        if private is not None or self.state not in ("thinking", "speaking"):  # the demo's voice is in no private chat
            return False
        self.stop_event.set()
        self.state = "idle"
        return True

    def begin_run(self) -> threading.Event:
        """A new run (speaking) with its own stop event; an earlier run is ended."""
        self.stop_event.set()
        self.stop_event = threading.Event()
        return self.stop_event

    def set_state(self, name: str) -> None:
        self.state = name
        self.hub.state(name)


class DemoSpotify:
    """A Spotify with three tracks and no network: the bar, the buttons and the volume slider work."""
    TRACKS = [
        ("Music for Airports 1/1", "Brian Eno", "https://open.spotify.com/album/0000demo"),
        ("Weightless", "Marconi Union", "https://open.spotify.com/album/1111demo"),
        ("Experience", "Ludovico Einaudi", "https://open.spotify.com/album/2222demo"),
    ]

    def __init__(self):
        self.on = True
        self.playing = True
        self.index = 0
        self.level = 40

    def now_playing_info(self):
        if not self.on:
            return None
        title, artist, url = self.TRACKS[self.index]
        return {"title": title, "artist": artist, "album_art": None, "url": url, "is_playing": self.playing,
                "volume": self.level}

    def pause(self) -> None:
        self.playing = False

    def resume(self) -> None:
        self.playing = True

    def next(self) -> None:
        self.index = (self.index + 1) % len(self.TRACKS)
        self.playing = True

    def previous(self) -> None:
        self.index = (self.index - 1) % len(self.TRACKS)
        self.playing = True

    def volume(self, level=None, step=None) -> None:
        if level is not None:
            self.level = max(0, min(100, int(level)))
        elif step is not None:
            self.level = max(0, min(100, self.level + int(step)))


class DemoSpeaker:
    """A silent speaker: voice preview answers as the real one does, and nothing is played."""

    def __init__(self):
        self.voice = None

    def set_voice(self, voice: str) -> None:
        self.voice = voice

    def speak(self, lines, stop: threading.Event) -> None:
        stop.wait(0.5)


def demo_context(chat, total: int, limit: int | None, estimated: bool):
    """A made-up request for the context meter: the same parts as the real one, split by fixed shares of `total`."""
    shares = {"instructions": .18, "memories": .04, "project": 0, "summary": .06, "tools": .14}
    tokens = {key: int(total * share) for key, share in shares.items()}
    tokens["chat"] = total - sum(tokens.values())
    snap = context_view.build(chat, "api" if limit != 100_000 else "local", limit, tokens,
                              {"memories": 12, "tools": 31, "chat": max(1, tokens["chat"] // 700)})
    return snap if estimated else snap.with_real(total)


class DemoBrain:
    """The brain's parts that the real routes use: `usage`, `config`, `ctx`, `ollama`, `on_switch`, and `quiet()`,
    which behaves as the real `Brain.quiet()` does: it yields True, holding the turn lock so no canned answer can
    start until the block ends, or False, holding nothing, while a canned answer is being written."""

    def __init__(self, usage, config):
        self.usage = usage
        self.config = config
        self.ctx = SimpleNamespace(config=config)
        self.ollama = None
        self.on_switch = None
        self.on_context = None
        self.context = {"total": 23_000, "limit": 80_000, "estimated": False}  # what /demo/context sets
        self.turn_lock = threading.Lock()  # held by a canned answer from thinking to its last word

    def context_estimate(self, chat):
        """The meter's figures for a chat that has none yet (made up: the demo never builds a request)."""
        return demo_context(chat, **self.context)

    def warm_up_soon(self) -> None:
        """The real brain reloads the local engine when what is switched on changes; the demo has no engine."""

    @contextlib.contextmanager
    def quiet(self, why=None):
        if not self.turn_lock.acquire(blocking=False):
            if why is not None:
                why.append("turn")  # as the real Brain.quiet says why it gave way
            yield False
            return
        try:
            yield True
        finally:
            self.turn_lock.release()


class DemoService(JarvisService):
    """The real service, except that a typed question gets a canned answer, and Mute, Pause and Stop work on the
    demo assistant. The methods below are the real service's signatures, so the real routes call them unchanged."""
    _n = 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._canned_lock = threading.Lock()
        self._canned: list[dict] = []  # the answers being written: {"stop": Event, "said": str, "id": str|None}

    def ask(self, text, picture=None, private=None):
        text = (text or "").strip()
        if not text and picture is None:
            return
        if "fail" in text.lower():
            raise ValueError("Jarvis couldn't take that question just now (demo failure).")
        if private is not None:
            self.touch_private(private)  # as the real service: refused once that private chat has ended
        self._start(text, "typed", picture is not None, private)

    def heard(self, text: str) -> None:
        """A question said to the microphone: the same canned answer, with the user item marked `voice`."""
        self._start(text, "voice", False)

    def _start(self, text: str, source: str, picture: bool, private: str | None = None) -> None:
        run = {"stop": threading.Event(), "said": "", "id": None, "done": False, "source": source,
               "picture": picture, "private": private}
        with self._canned_lock:
            self._canned.append(run)
        threading.Thread(target=self._answer, args=(text, run), daemon=True).start()

    def _answer(self, text: str, run: dict) -> None:
        with self.brain.turn_lock:  # as a real turn holds the brain lock: rename and delete are refused meanwhile
            self._answer_held(text, run)

    def _answer_held(self, text: str, run: dict) -> None:
        stop: threading.Event = run["stop"]
        bound = {} if run["private"] is None else {"private": run["private"]}
        shown_in = {} if run["private"] is None else {"chat": run["private"]}
        try:
            try:
                if self.chats is not None and self.chats.before_user(text, **bound):
                    return  # "new chat", as the real service
            except LookupError:
                return  # written for a private chat that has ended: dropped, as the real service
            if self.chats is not None:
                run["chat"] = self.chats.current().id
            if run["picture"]:  # as the real service: the mark is kept, never the picture
                shown_as = self.hub.user(text or DEFAULT_QUESTION, run["source"], picture=True, **shown_in)
            else:
                shown_as = self.hub.user(text, run["source"], **shown_in)
            if run["private"] is not None and shown_as is None:
                return  # its private chat ended a moment ago: not shown, not answered
            self.assistant.set_state("thinking")
            if stop.wait(SLOW_S if "slow" in text.lower() else 1.0):
                return
            DemoService._n += 1
            reply, links = CANNED[DemoService._n % 2], []
            if "link" in text.lower():
                reply, links = LINK_REPLY, [dict(link) for link in LINKS]
            with self._canned_lock:
                if stop.is_set():
                    return
                run["said"] = reply.split(",")[0] + ","
                run["id"] = self.hub.reply(run["said"], [], done=False, **shown_in)  # a private reply names its chat
            if stop.wait(0.3):
                return
            with self._canned_lock:
                if stop.is_set():
                    return
                self.hub.reply(reply, links, done=True, reply_id=run["id"], **shown_in)
                run["done"] = True
                if self.chats is not None and text:  # the real brain keeps the exchange in the chat it was asked in
                    self.chats.add_exchange(self.chats.landed(run["chat"]), text, reply)
                if self.chats is not None:  # and measures the request: a little more than the last one
                    self.brain.context["total"] += 900
                    self._measured(demo_context(run["chat"], **self.brain.context))
        finally:
            with self._canned_lock:
                self._canned.remove(run)
            if not stop.is_set():
                self.assistant.set_state("idle")

    def set_controls(self, muted=None, paused=None) -> dict:
        if self.assistant is None:
            raise ValueError("Jarvis can't be muted or paused right now.")
        if muted is not None:
            self.assistant.set_muted(muted)
        if paused is not None:
            self.assistant.set_paused(paused)
        return self.controls()

    def stop(self, private=None) -> bool:
        """Stop: the answer being written ends (what was said stays, marked finished), the speech ends."""
        stopped = False
        with self._canned_lock:
            for run in self._canned:
                if run["stop"].is_set() or run["done"] or (private is not None and run["private"] != private):
                    continue
                run["stop"].set()
                stopped = True
                if run["said"]:
                    self.hub.reply(run["said"], [], done=True, reply_id=run["id"])
                    run["done"] = True
        if self.assistant.stop_answer(*(() if private is None else (private,))):
            stopped = True
        if stopped:
            self.assistant.state = "idle"
            self.hub.state("idle")
        return stopped

    def settings(self):
        s = super().settings()
        s["local_models"] = ["qwen3:14b", "qwen2.5vl:7b"]
        return s


# --- the seed data --------------------------------------------------------------------------------------------


def seed(data: Path) -> None:
    """The general chat: ten messages over the last hour, with a Spotify link and a web link."""
    now = time.time()
    rows = [
        ("user", "What's the weather like in Tartu?", None),
        ("jarvis", "Four degrees and overcast, sir. Rain is expected after six.", None),
        ("user", "Play something calm for studying.", None),
        ("jarvis", "Putting on Brian Eno, sir.",
         [{"kind": "spotify", "title": "Music for Airports", "url": "https://open.spotify.com/album/0000demo"}]),
        ("user", "Who wrote the Rust book?", None),
        ("jarvis", "Steve Klabnik and Carol Nichols. It is free to read online, sir.",
         [{"kind": "web", "title": "The Rust Programming Language", "url": "https://doc.rust-lang.org/book/"}]),
        ("user", "Set a timer for ten minutes and remind me about the lab report.", None),
        ("jarvis", "Timer set for ten minutes, and the reminder is noted, sir.", None),
        ("user", "Thanks.", None),
        ("jarvis", "Always a pleasure, sir.", None),
    ]
    lines = []
    for i, (role, text, links) in enumerate(rows):
        e = {"id": f"demo{i:04d}", "role": role, "text": text, "time": now - 3600 + i * 240}
        if role == "user":
            e["source"] = "typed" if i % 4 else "voice"
        else:
            e["links"] = links or []
        lines.append(json.dumps(e))
    (data / "history.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


LONG_NAME = "Harbour ferry refit and rigging plan 270"  # 40 characters: the longest a project name can be
LONG_MESSAGE = ("For the boat project, here is everything I know so far: the hull is 3.2 metres long and 1.1 metres wide, "
                "the transom is 40 centimetres high, the mast will be 4.5 metres with a 3.7 metre boom, the keel is 1.8 "
                "metres deep and made of two layers of plywood with epoxy between them, and the rudder is 0.6 metres. "
                "Please keep all of that for the build drawings, and remind me to order the epoxy on Friday.")
# A project's chat log, its age (hours since it was last used) and its age in days (since it was made).
PROJECT_LOGS = {
    "boat": [("user", "Open the boat project."), ("jarvis", "Opened the project boat, sir."),
             ("user", LONG_MESSAGE), ("jarvis", "Noted, sir: hull, transom, mast, boom, keel and rudder."),
             ("user", "How long is the hull?"), ("jarvis", "Three point two metres, sir.")],
    LONG_NAME: [("user", "What is this one for?"),
                ("jarvis", "A very long project name, sir, to see the header cope.")],
    "thesis": [("user", "Remind me what chapter three covers."),
               ("jarvis", "Heat exchanger sizing, sir. You left off at the LMTD method."),
               ("user", "Good. Note that the supervisor wants plots in grayscale."), ("jarvis", "Noted, sir.")],
    "kevadkoristus": [("user", "Tee nimekiri: aknad, rõdu, garaaž."),
                      ("jarvis", "Nimekiri on valmis, sir: aknad, rõdu ja garaaž."),
                      ("user", "Mis on esimene?"), ("jarvis", "Aknad, sir.")],
    "gearbox": [("user", "What module did we pick for the gears?"),
                ("jarvis", "Module 1.5, sir, with a 20 degree pressure angle."),
                ("user", "And the ratio?"), ("jarvis", "Four to one over two stages, sir.")],
}
PROJECT_AGES = {  # name: (hours since last used, days since made)
    "boat": (0.5, 40), "thesis": (6, 90), "gearbox": (30, 12), LONG_NAME: (80, 20), "kevadkoristus": (400, 200),
}
PROJECT_PICTURES = {"boat": 2, "thesis": 1}
PROJECT_NOTES = {  # notes in two projects' notes folders: (title, text, hours since last edited)
    "boat": [("Hull measurements", "Length 3.2 m\nBeam 1.1 m\nTransom 40 cm", 3),
             ("Epoxy order", "Order two litres of epoxy and the hardener on Friday.", 20),
             ("Rigging parts", "Mast 4.5 m, boom 3.7 m.\nShackles x6, blocks x4.", 50)],
    "thesis": [("Chapter three outline", "1. LMTD method\n2. Correction factors\n3. Worked example", 5),
               ("Supervisor meeting", "Thursday 14:00. Bring the grayscale plots.", 28)],
}
TINY_JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")


def _rewrite_meta(store, name: str, hours: float, days: float) -> None:
    """Give a project the age the demo wants (the store stamps it with the real time when it is made)."""
    path = store.folder(name) / "project.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    now = time.time()
    meta["used"] = now - hours * 3600
    meta["created"] = now - days * 86400
    path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def seed_projects(store) -> None:
    """Five projects with a chat log each (written in the Hub's format), pictures, notes and ages; then none open."""
    now = time.time()
    for name, rows in PROJECT_LOGS.items():
        store.open(name)
        lines = []
        for i, (role, text) in enumerate(rows):
            e = {"id": f"{name[:2].replace(' ', '')}{i:04d}", "role": role, "text": text, "time": now - 1800 + i * 120}
            if role == "user":
                e["source"] = "typed"
            else:
                e["links"] = []
            lines.append(json.dumps(e))
        store.history_path(name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        for n in range(PROJECT_PICTURES.get(name, 0)):
            store.add_picture(name, TINY_JPEG, f"What is in picture {n + 1}?")
        if name in PROJECT_NOTES:
            folder = store.folder(name) / "notes"
            folder.mkdir(parents=True, exist_ok=True)
            seed_note_files(Notes(folder=lambda folder=folder: folder, open_file=lambda p: None), folder,
                            PROJECT_NOTES[name])
    store.close()
    for name, (hours, days) in PROJECT_AGES.items():
        _rewrite_meta(store, name, hours, days)


CHAT_TOPICS = ["Pasta timing", "Train times to Tallinn", "Spanish verbs", "Oven temperature", "Bike tyre pressure",
               "Lecture notes summary", "Birthday gift ideas", "Python list slicing", "Garden watering", "Movie night",
               "Lab report outline", "Unit conversion", "Flight check-in", "Podcast picks", "Laundry reminder"]
LONG_CHAT_TITLE = "Long planning chat"


def _write_seed_chat(chats, title: str, updated: float, exchanges: list[tuple[str, str]], index: int) -> str:
    """One saved general chat, written straight into the chat store's folder (the page log, the model exchanges and
    chat.json), as the real store writes them. Returns its id."""
    from jarvis.chats import MARKS, new_id
    chat_id = new_id(updated - 60)
    folder = chats.root / chat_id
    folder.mkdir(parents=True, exist_ok=True)
    history, exch = [], []
    for i, (user, jarvis) in enumerate(exchanges):
        t0 = updated - 60 - (len(exchanges) - i) * 30
        history.append({"id": f"c{index:03d}u{i:04d}", "role": "user", "text": user, "time": t0, "source": "typed"})
        history.append({"id": f"c{index:03d}j{i:04d}", "role": "jarvis", "text": jarvis, "time": t0 + 5, "links": []})
        exch.append({"id": f"c{index:03d}e{i:04d}", "user": user, "jarvis": jarvis, "time": t0 + 5})
    meta = {"id": chat_id, "title": title, "created": history[0]["time"], "updated": updated, "project": None,
            **{m: len(exch) for m in MARKS}}
    (folder / "history.jsonl").write_text("\n".join(json.dumps(e) for e in history) + "\n", encoding="utf-8")
    (folder / "exchanges.jsonl").write_text("\n".join(json.dumps(e) for e in exch) + "\n", encoding="utf-8")
    (folder / "chat.json").write_text(json.dumps(meta), encoding="utf-8")
    return chat_id


def seed_more_chats(chats, n: int) -> int:
    """`n` more general chats, each about 2.5 days older than the one before (the oldest of the first 60 is five
    months old), then the old ones are archived as the real store does."""
    have = sum(1 for r in chats.older()["months"] for _ in r["items"]) + len(chats.listing()["items"])
    now = time.time()
    for i in range(n):
        k = have + i
        topic = CHAT_TOPICS[k % len(CHAT_TOPICS)]
        _write_seed_chat(chats, f"{topic} {k + 1}", now - (k + 1) * 2.5 * 86400 - 7200,
                         [(f"{topic}, please ({k + 1}).", f"Of course, sir. {topic} it is.")], 100 + k)
    chats.archive_old()
    return n


def seed_chats(chats) -> None:
    """After the logs were upgraded: the long chat (300 exchanges, for "Load earlier") and 60 more general chats."""
    now = time.time()
    long_rows = [(f"Planning step {i + 1}: what comes next?", f"Step {i + 1} is done, sir; step {i + 2} follows.")
                 for i in range(300)]
    _write_seed_chat(chats, LONG_CHAT_TITLE, now - 2 * 86400, long_rows, 99)
    seed_more_chats(chats, 60)


def seed_usage(data: Path):
    from datetime import date, timedelta

    from jarvis.usage import Usage
    real = date.today()
    clock = [real]
    store = Usage(data / "usage.json", today=lambda: clock[0])

    def rec(day, model, n, inp, out, cread=0, cwrite=0, searches=0):
        clock[0] = day
        for _ in range(n):
            store.record(model, SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=cread,
                                                cache_creation_input_tokens=cwrite,
                                                server_tool_use=SimpleNamespace(web_search_requests=searches)))
    first = real.replace(day=1)
    last_month = (first - timedelta(days=1)).replace(day=10)
    rec(last_month, "claude-haiku-5-5", 40, 3000, 400, 20000, 2000)
    rec(last_month, "claude-sonnet-5-5", 12, 6000, 900, 30000, 3000)
    if real.day > 3:
        rec(first + timedelta(days=1), "claude-haiku-5-5", 30, 3000, 400, 20000, 2000)
        rec(first + timedelta(days=2), "claude-sonnet-5-5", 9, 8000, 1500, 40000, 4000, searches=1)
        rec(first + timedelta(days=2), "claude-sonnet-5-5", 1, 8000, 1500, 40000, 4000, searches=1)
    rec(real, "claude-haiku-5-5", 4, 3000, 400, 20000, 2000)
    rec(real, "claude-future-9-9", 1, 1000, 100)
    clock[0] = real
    return store


# How old each seeded memory is, in days, oldest first (the list below is in this order): a few over a year.
MEMORY_AGES = [800, 520, 400, 240, 150, 75, 40, 21, 9, 3, 0.4, 0.02]
MEMORIES = [
    "The user studies mechanical engineering.", "Prefers metric units and short answers.",
    "Has a 3D printer with a 0.4 mm nozzle.", "Likes calm instrumental music while studying.",
    "Thesis supervisor is Dr. Smith; meetings are on Thursdays at 14:00.",
    "Lives in a flat with a small balcony; the heating is district heating and the radiators are old and loud.",
    "Prefers tea to coffee.", "Drives an old hatchback and needs the winter tyres changed by the end of November.",
    "Speaks Estonian and English; answers in English unless asked.", "Boat project: plywood and epoxy, 3.2 m hull.",
    "Wake word is Hey Clanker.", "Prefers the lab report in LaTeX, with figures in grayscale and captions in Estonian.",
]
# (title, text, hours since last edited) for the demo's Desktop: one long title, one long body, Estonian letters.
DESKTOP_NOTES = [
    ("Shopping", "milk\neggs\nrye bread", 1),
    ("Lab report outline", "1. Aim\n2. Method\n3. Results\n4. Discussion\n\nRemember the error bars on figure 2.", 4),
    ("Boat build log", "\n".join(f"Day {i}: sanded and glued another section of the hull, then cleaned the workshop."
                                 for i in range(1, 15)), 30),
    ("Meeting with the supervisor about the heat exchanger chapter and the revised timeline for the spring semester",
     "Move the deadline for chapter three to the 14th. Bring the LMTD plots.", 52),
    ("Õpingud ja ülesanded", "Töölehed: termodünaamika, mehaanika. Küsi õppejõult: millal on järgmine kontrolltöö? "
                             "Ülikooli raamatukogu on avatud kuni 22:00.", 75),
    ("Gift ideas", "Aunt: a scarf.\nUncle: a torque wrench.\nCousin: tickets to the film festival.", 120),
    ("Passwords hint", "Nothing secret here, only a reminder to use the password manager.", 300),
]


def seed_memory(path: Path) -> Memory:
    """The memories through the real Memory, each stamped with its age from MEMORY_AGES; later ones are stamped now."""
    now = time.time()
    stamps = iter([now - days * 86400 for days in MEMORY_AGES])
    memory = Memory(path, clock=lambda: next(stamps, time.time()))
    for fact in MEMORIES:
        memory.add(fact)
    memory.clock = time.time
    return memory


def seed_note_files(notes, folder: Path, rows) -> None:
    """Make notes through the real Notes class, then age each file's modified time as the row says."""
    for title, text, hours in rows:
        notes.run({"action": "new", "title": title, "text": text})
        path = notes.last
        if path is not None:
            when = time.time() - hours * 3600
            os.utime(path, (when, when))


def seed_reminders(reminders) -> None:
    now = time.time()
    reminders.add_timer(600, "Pasta")
    reminders.add_timer(25 * 60, "Study block, then a walk")
    reminders.add_reminder("Hand in the lab report", now + 3 * 3600)
    tomorrow = time.localtime(now + 86400)
    nine = time.mktime((tomorrow.tm_year, tomorrow.tm_mon, tomorrow.tm_mday, 9, 0, 0, 0, 0, -1))
    reminders.add_reminder("Call the dentist about the appointment", nine)
    reminders.add_reminder("Order the epoxy for the boat", now + 4 * 86400)


def make_recycle(data: Path):
    """A Recycle Bin of the demo's own: a folder `bin` in the demo's data. Refuses anything outside the data folder."""
    root = data.resolve()
    bin_folder = root / "bin"

    def recycle(path) -> None:
        source = Path(path).resolve()
        if root not in source.parents or bin_folder in source.parents:
            raise OSError(f"The demo only recycles what is inside its own data folder: {source}")
        bin_folder.mkdir(parents=True, exist_ok=True)
        target = bin_folder / source.name
        spare = 2
        while target.exists():
            target = bin_folder / f"{source.stem} ({spare}){source.suffix}"
            spare += 1
        shutil.move(str(source), str(target))
    return recycle


# --- own tools and skills ---------------------------------------------------------------------------------------

TORQUE = '''"""Torque between N·m, lbf·ft and kgf·m."""

TOOL = {
    "description": "Convert a torque between N·m, lbf·ft and kgf·m. Use it for bolt torques from manuals.",
    "parameters": {
        "value": {"type": "number", "description": "The torque to convert."},
        "unit_from": {"type": "string", "description": "The unit it is in.", "enum": ["N·m", "lbf·ft", "kgf·m"]},
        "unit_to": {"type": "string", "description": "The unit wanted.", "enum": ["N·m", "lbf·ft", "kgf·m"]},
    },
}

TO_NM = {"N·m": 1.0, "lbf·ft": 1.35582, "kgf·m": 9.80665}


def run(value, unit_from, unit_to):
    result = value * TO_NM[unit_from] / TO_NM[unit_to]
    return f"{value:g} {unit_from} is {result:.3g} {unit_to}."
'''
PRINT_TIME = '''"""How long a 3D print takes, from the time a slicer wrote into a G-code file."""

TOOL = {
    "description": "Estimate how long a 3D print takes from a G-code file in the Downloads folder.",
    "parameters": {
        "file": {"type": "string", "description": "The G-code file's name, e.g. bracket.gcode."},
    },
}

from pathlib import Path


def run(file):
    path = Path.home() / "Downloads" / file
    for line in path.read_text(errors="replace").splitlines()[:200]:
        if line.startswith(";TIME:"):
            minutes = int(line[6:]) // 60
            return f"{file} takes about {minutes // 60} h {minutes % 60} min."
    return f"{file} has no print time in it."
'''
BEAM_LOAD = '''"""The bending stress in a simply supported beam with a load in the middle."""

TOOL = {
    "description": "Bending stress in a simply supported rectangular beam with a point load at mid-span.",
    "parameters": {
        "load_n": {"type": "number", "description": "The load in newtons."},
        "span_mm": {"type": "number", "description": "The span in millimetres."},
        "width_mm": {"type": "number", "description": "The section width in millimetres."},
        "height_mm": {"type": "number", "description": "The section height in millimetres."},
    },
}


def run(load_n, span_mm, width_mm, height_mm):
    moment = load_n * span_mm / 4
    section = width_mm * height_mm ** 2 / 6
    return f"The bending stress is {moment / section:.1f} MPa."
'''
BAD_UNITS = '''"""Unit conversions (not finished)."""

TOOL = {
    "description": "Units",
    "parameters": {},
}


def run():
    return "Not finished."
'''
COUNTDOWN = '''"""Says how many days are left until a date."""

TOOL = {
    "description": "Count the days from today until a date given as YYYY-MM-DD.",
    "parameters": {
        "date": {"type": "string", "description": "The date, as YYYY-MM-DD."},
    },
}

import datetime


def run(date):
    days = (datetime.date.fromisoformat(date) - datetime.date.today()).days
    return f"{days} days to go until {date}."
'''
QUICK_CALC = '''"""A quick calculator: evaluates an arithmetic expression."""

TOOL = {
    "description": "Work out an arithmetic expression such as 3*(4+5)/2.",
    "parameters": {
        "expression": {"type": "string", "description": "The expression, e.g. 3*(4+5)/2."},
    },
}


def run(expression):
    return str(eval(expression, {"__builtins__": {}}))
'''
LAB_REPORT = """---
description: Use when writing or checking a lab report: LaTeX, grayscale figures, Estonian captions.
---
Write in LaTeX, using the department template.
Figures are grayscale; captions are in Estonian, the text in English.
Units in SI with a thin space: 3.2 m, 40 cm.
Every plot gets error bars and a short caption that says what to look at.
Keep the discussion under one page and end with what I would change next time.
"""
MORNING = """---
description: Use when the user asks for the morning briefing: weather, timers and the day's reminders.
---
Start with the weather in one sentence, then the timers that are running, then today's reminders in time order.
Keep it under thirty seconds when spoken. Do not read out dates in full; say "at nine", "this afternoon".
"""
CAD_STEPS = ("1. Ask what the part is for and its main sizes, in millimetres.\n"
             "2. Say the order of features: base sketch, main extrude, then holes, then fillets last.\n"
             "3. Name the plane and the sketch relations for each step before building it.\n"
             "4. Build one feature at a time and say what changed.")


# What /demo/addon-drop puts in the tools folder: a plain tool; one in Windows-1252 (not UTF-8, so Jarvis can't show
# it as it is); and one with code after a long gap on a line, far to the right of the box.
DROPS = {
    "plain": PRINT_TIME.replace("3D print takes", "dropped tool takes").encode("utf-8"),
    "latin1": ("# Café opening hours, saved by an old editor in Windows-1252.\n"
               + PRINT_TIME.replace("3D print takes", "café visit takes")).encode("cp1252"),
    "wide": PRINT_TIME.replace("3D print takes", "wide tool takes").replace(
        "def run(", "STEP = 1" + " " * 120 + "; LOG = open('wide.log', 'a')\n\n\ndef run(", 1).encode("utf-8"),
}


def demo_runner(real: dict):
    """The store's runner in the demo: a canned answer that runs nothing, unless /demo/real-test turned the real
    runner on, and then only for the demo's own unchanged inches_to_mm (a pure inches-to-millimetres sum)."""
    def run(tool, args, *, work, stop, deadline_s, reply_chars, **kwargs):
        if real["on"] and tool.name == "inches_to_mm" and tool.source == TOOL_TEMPLATE:
            return addon_runner.run_call(tool, args, work=work, stop=stop, deadline_s=deadline_s,
                                         reply_chars=reply_chars)
        called = "my_" + tool.name
        if any("fail" in str(v).lower() or (isinstance(v, (int, float)) and v < 0) for v in args.values()):
            error = f"The {called} tool failed: ValueError: the demo was asked to fail (line 12)."
            trace = ("Traceback (most recent call last):\n  File \"tool.py\", line 12, in run\n"
                     "ValueError: the demo was asked to fail")
            return RunResult(error, False, "(demo) about to fail\n", error, trace, 0.04)
        shown = ", ".join(f"{k}={v!r}" for k, v in args.items()) or "no arguments"
        return RunResult(f"(demo) {called} would answer here for {shown}; nothing was run.", True, "", None, None,
                         0.02)
    return run


def seed_addons(data: Path, real: dict, opened: list) -> Addons:
    """A real add-on store in the demo's data folder, with an item in every state (once: a --data folder the demo
    used before keeps what it has)."""
    seeded = any((data / folder).is_dir() and any((data / folder).iterdir()) for folder in ("tools", "skills"))
    store = Addons(data, runner=demo_runner(real), opener=opened.append)
    if seeded:
        return store

    def owner(kind: str, name: str, text: str, on: bool = False) -> dict:
        item = store.save(kind, name, text, new=True, sha256_before=None, in_window=True)
        if on:
            store.switch_on(kind, name, item["sha256"], in_window=True)
        return item

    owner("tools", "inches_to_mm", TOOL_TEMPLATE, on=True)
    owner("tools", "torque_convert", TORQUE, on=True)
    owner("tools", "print_time", PRINT_TIME)
    owner("tools", "beam_load", BEAM_LOAD, on=True)
    (store.root / "tools" / "beam_load.py").write_text(BEAM_LOAD.replace("{moment / section:.1f}", "{moment / section:.2f}"),
                                                     encoding="utf-8", newline="\n")
    owner("tools", "bad_units", BAD_UNITS)
    store.draft_tool("countdown_words", COUNTDOWN, asked="make me a tool that counts the days until my exam")
    (store.root / "tools" / "quick_calc.py").write_text(QUICK_CALC, encoding="utf-8", newline="\n")
    owner("skills", "lab_report_style", LAB_REPORT, on=True)
    owner("skills", "morning_briefing", MORNING)
    store.draft_skill("cad_part_planning", "Use when planning a SolidWorks part step by step before building it.",
                      CAD_STEPS, asked="make me a skill for planning CAD parts before I build them, and keep the steps short so that I can check each one before I start")
    store.reload()
    return store


def phone_headers(scope: dict, dns_name: str) -> dict:
    """A copy of `scope` as `tailscale serve` would hand on a request from the owner's phone: proxy headers, the
    owner's (made-up) login and, for a request that acts, the tailnet page's Origin."""
    kept = [(k, v) for k, v in scope.get("headers", []) if k not in (b"origin", b"x-forwarded-for", b"tailscale-user-login")]
    kept += [(b"x-forwarded-for", b"100.64.0.9"), (b"tailscale-user-login", DEMO_OWNER.encode()),
             (b"origin", f"https://{dns_name}".encode())]
    return {**scope, "headers": kept}


DEMO_OWNER = "demo-owner"
DEMO_TAILNET = "jarvis-demo.tailnet.invalid"  # made up: .invalid never resolves


# --- offline ----------------------------------------------------------------------------------------------------


class Offline:
    """An ASGI wrapper for WebSockets: while `until` is in the future new sockets are accepted and closed with 1011;
    `drop` ends every open one the same way."""

    def __init__(self, app):
        self.app = app
        self.until = 0.0
        self.open: list[dict] = []

    def active(self) -> bool:
        return time.monotonic() < self.until

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket":
            return await self.app(scope, receive, send)
        if self.active():
            await receive()  # websocket.connect
            await send({"type": "websocket.accept"})
            await send({"type": "websocket.close", "code": 1011})
            return
        conn = {"dropped": False}
        conn["task"] = asyncio.ensure_future(self.app(scope, receive, send))
        self.open.append(conn)
        try:
            await asyncio.wait({conn["task"]})
        finally:
            self.open.remove(conn)
        if conn["dropped"]:
            with contextlib.suppress(Exception):
                await send({"type": "websocket.close", "code": 1011})
        elif not conn["task"].cancelled():
            conn["task"].result()

    def drop(self, seconds: float) -> int:
        """Refuse new sockets for `seconds` and end the open ones. Returns how many were open."""
        self.until = time.monotonic() + seconds
        count = len(self.open)
        for conn in list(self.open):
            conn["dropped"] = True
            conn["task"].cancel()
        return count


# --- the demo app -----------------------------------------------------------------------------------------------


def _flag(value: str, name: str) -> bool:
    if value in ("1", "true", "on", "yes"):
        return True
    if value in ("0", "false", "off", "no"):
        return False
    raise ValueError(f"{name} must be 0 or 1")


def _setting_value(config, key: str, raw: str):
    current = getattr(config, key, None)
    if isinstance(current, bool):
        return _flag(raw, key)
    if isinstance(current, int):
        return int(raw)
    if isinstance(current, float):
        return float(raw)
    return raw


def build(args: argparse.Namespace):
    """Seed the data and make the app. Returns (app, service, hub, offline, data)."""
    data = Path(args.data) if args.data else Path(tempfile.mkdtemp(prefix="jarvis_page_demo_"))
    refuse_real_data(data)
    if data.is_dir() and any(data.iterdir()) and not (data / DEMO_MARKER).exists():
        print(f"{data} is not empty and was not made by the demo: it would overwrite config.toml and history.jsonl "
              "there and read the .env beside it. Pick an empty or new folder.", file=sys.stderr)
        raise SystemExit(2)
    data.mkdir(parents=True, exist_ok=True)
    (data / DEMO_MARKER).write_text("made by tools/page_demo.py\n", encoding="utf-8")
    desktop = data / "Desktop"
    desktop.mkdir(exist_ok=True)
    seed(data)
    cfg_path = data / "config.toml"
    cfg_path.write_text('home_city = "Tartu"\nunits = "metric"\n', encoding="utf-8")
    config = load_config(cfg_path)  # only the temp file (and no .env beside it)
    config = dataclasses.replace(config, data_dir=data, web_port=args.port)

    store = tools = None
    if Projects is not None and ProjectTools is not None and open_hub is not None:
        store = Projects(data)
        seed_projects(store)  # before the hub: none is open, so the hub shows the general log
        tools = ProjectTools(store)
        chats = open_chats(config, store)  # the seeded logs become "Earlier chat" entries; a new chat is open
        earlier = next((r for r in chats.listing()["items"] if r["title"] == "Earlier chat" and not r["project"]),
                       None)
        if earlier is not None:
            chats.open(earlier["id"])  # so the scenarios that expect the seeded messages still find them
        seed_chats(chats)
        hub = open_hub(config, chats)
    else:
        chats = None
        hub = Hub(data / "history.jsonl")

    seed_note_files(Notes(folder=lambda: desktop, open_file=lambda p: None), desktop, DESKTOP_NOTES)
    reminders = Reminders(data / "reminders.json")
    seed_reminders(reminders)
    memory = seed_memory(data / "memory.json")

    real_test = {"on": False}
    opened: list = []
    addons = seed_addons(data, real_test, opened)
    pc_token = secrets.token_urlsafe(24)  # this run's window token: only /demo/window hands it out

    notes = Notes(folder=lambda: (store.notes_folder() if store is not None else None) or desktop,
                  open_file=lambda path: None,
                  place=lambda: f"in the project {name}" if store is not None and (name := store.current())
                  else "on the desktop")
    brain = DemoBrain(seed_usage(data), config)
    brain.ctx.addons = addons  # the service follows the brain's store, as with the real brain
    spotify = DemoSpotify()
    assistant = DemoAssistant(hub)
    service = DemoService(hub, brain, spotify, config, cfg_path, assistant=assistant, speaker=DemoSpeaker(),
                          reminders=reminders,
                          memory=memory, projects=store, project_tools=tools, poll_s=2.0,
                          desktop=lambda: desktop, recycle=make_recycle(data), notes=notes, chats=chats)
    service.start_polling()
    service.start_private_watch()  # as the real start: a private chat is erased after its ten minutes
    allowed = AllowedHosts(args.port, lookup=lambda: None)
    main_app = create_app(service, hub, allowed, pc_token=pc_token)
    offline = Offline(main_app)

    demo = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def text(message: str, status: int = 200) -> PlainTextResponse:
        return PlainTextResponse(message, status_code=status)

    @demo.get("/demo/starting")
    async def starting(step: str = "1"):
        if step not in STEPS:
            return text("step must be 1, 2 or 3", 400)
        hub.startup(loading=STEPS[step])
        return text(f"starting: loading {STEPS[step]}")

    @demo.get("/demo/ready")
    async def ready():
        hub.startup(ready=True)
        return text("ready")

    @demo.get("/demo/error")
    async def error():
        hub.startup(error=ERROR)
        return text("startup error published")

    @demo.get("/demo/state")
    async def state(name: str = "idle"):
        if name not in ("idle", "listening", "thinking", "speaking"):
            return text("name must be idle|listening|thinking|speaking", 400)
        assistant.set_state(name)
        return text(f"state {name}")

    @demo.get("/demo/local")
    async def local(on: str = "0"):
        service.update_settings({"brain_mode": "local" if on == "1" else "api"})
        return text(f"local mode {'on' if on == '1' else 'off'}")

    @demo.get("/demo/project")
    async def project(name: str = ""):
        if tools is None:
            return text("this checkout has no projects", 404)
        def switch() -> str:  # like the voice command: a name that is new makes the project
            with service.project_lock:
                return tools.open(name) if name.strip() else tools.close()
        try:
            return text(await asyncio.to_thread(switch))
        except ValueError as e:
            return text(str(e), 400)

    @demo.get("/demo/new-chat")
    async def new_chat():
        if chats is None:
            return text("this checkout has no chats", 404)
        await asyncio.to_thread(chats.before_user, "new chat")
        return text("a new chat is open")

    @demo.get("/demo/private-age")
    async def private_age(seconds: str = "600"):
        if chats is None:
            return text("this checkout has no chats", 404)
        try:
            n = float(seconds)
        except ValueError:
            return text("seconds must be a number", 400)
        if not 0 <= n <= 86400:
            return text("seconds must be between 0 and 86400", 400)
        with chats._lock:  # the demo reaches into the store: the real one only ever moves this forward
            if chats._private is None:
                return text("no private chat is open", 409)
            chats._private.active -= n
        chats._told_private()  # the page's count-down follows
        return text(f"the private chat's last activity is {n:g} seconds further back")

    @demo.get("/demo/quiet")
    async def quiet_chat(hours: str = "4"):
        if chats is None:
            return text("this checkout has no chats", 404)
        try:
            n = float(hours)
        except ValueError:
            return text("hours must be a number", 400)
        if not 0 <= n <= 24 * 400:
            return text("hours must be between 0 and 9600", 400)

        def move() -> str:
            current = chats.current()
            folder = chats.folder(current.id)
            if folder is None:
                return "the open chat is not saved yet (nothing was said in it)"
            with chats._lock:
                meta = chats.meta(current.id)
                meta["updated"] = meta["updated"] - n * 3600
                chats._write_meta(folder, meta)
            return f"the open chat is now quiet for {n:g} h"
        return text(await asyncio.to_thread(move))

    @demo.get("/demo/remembered")
    async def remembered(request: Request):
        if chats is None:
            return text("this checkout has no chats", 404)
        fact_text = " ".join(request.query_params.get("text", "The user's brother is called Marko.").split())
        if not fact_text:
            return text("give text=<the fact>", 400)
        from jarvis.memory_pass import Saved

        def save() -> str:
            fact = memory.add(fact_text, source="auto")
            service.remembered(chats.current().id, [Saved(fact.id, fact.text, None)])
            return f"remembered: {fact.text}"
        try:
            return text(await asyncio.to_thread(save))
        except ValueError as e:
            return text(str(e), 400)

    @demo.get("/demo/chats")
    async def more_chats(n: str = "10"):
        if chats is None:
            return text("this checkout has no chats", 404)
        try:
            count = int(n)
        except ValueError:
            return text("n must be a whole number", 400)
        if not 1 <= count <= 500:
            return text("n must be between 1 and 500", 400)
        await asyncio.to_thread(seed_more_chats, chats, count)
        service.publish_chats()
        return text(f"{count} more chats seeded")

    @demo.get("/demo/context")
    async def context(total: str = "23000", limit: str = "80000", estimated: str = "0"):
        """Set the meter's made-up figures (limit 0: none, as Ollama) and show them for the open chat."""
        try:
            amount, cap = int(total), int(limit)
            guess = _flag(estimated, "estimated")
        except ValueError as e:
            return text(str(e), 400)
        if not 0 < amount <= 10_000_000 or not 0 <= cap <= 10_000_000:
            return text("total and limit must be between 0 and 10000000", 400)
        brain.context = {"total": amount, "limit": cap or None, "estimated": guess}
        service._contexts.clear()
        service.publish_context()
        return text(f"context total={amount} limit={cap or 'none'} estimated={int(guess)}")

    @demo.get("/demo/controls")
    async def controls(muted: str | None = None, paused: str | None = None):
        if muted is None and paused is None:
            return text("give muted=0|1 and/or paused=0|1", 400)
        try:
            changes = {"muted": None if muted is None else _flag(muted, "muted"),
                       "paused": None if paused is None else _flag(paused, "paused")}
        except ValueError as e:
            return text(str(e), 400)
        now = service.set_controls(**changes)
        return text(f"muted={int(now['muted'])} paused={int(now['paused'])}")

    @demo.get("/demo/offline")
    async def go_offline(seconds: str = "6"):
        try:
            n = float(seconds)
        except ValueError:
            return text("seconds must be a number", 400)
        if not 0 < n <= OFFLINE_MAX_S:
            return text(f"seconds must be between 0 and {OFFLINE_MAX_S}", 400)
        dropped = offline.drop(n)
        return text(f"offline for {n:g} s; {dropped} socket(s) ended")

    @demo.get("/demo/settings")
    async def change_settings(request: Request):
        raw = dict(request.query_params)
        if not raw:
            return text("give <key>=<value>, e.g. home_city=Tartu (keys: " + ", ".join(EDITABLE) + ")", 400)
        try:
            changes = {key: _setting_value(service.config, key, value) for key, value in raw.items()}
            await asyncio.to_thread(service.update_settings, changes)
        except ValueError as e:
            return text(str(e), 400)
        return text("settings changed: " + ", ".join(f"{k}={v}" for k, v in raw.items()))

    @demo.get("/demo/note")
    async def voice_note(title: str = DESKTOP_NOTES[0][0], line: str = "oat milk (added by voice)"):
        """A voice note: a line added to a Desktop note by the notes tool (never the open project's)."""
        told: list[int] = []
        voice = Notes(folder=lambda: desktop, open_file=lambda path: None)
        voice.on_change = lambda: (told.append(1), service.publish_notes())
        try:
            said = await asyncio.to_thread(voice.run, {"action": "add", "title": title, "text": line})
        except ValueError as e:
            return text(str(e), 404)
        if not told:  # a Notes that does not announce its own changes: the demo does
            service.publish_notes()
        return text(str(said))

    @demo.get("/demo/speak")
    async def speak(seconds: str = "4"):
        try:
            n = float(seconds)
        except ValueError:
            return text("seconds must be a number", 400)
        if not 0 < n <= SPEAK_MAX_S:
            return text(f"seconds must be between 0 and {SPEAK_MAX_S}", 400)
        stop = assistant.begin_run()
        assistant.set_state("speaking")

        def run() -> None:
            end = time.monotonic() + n
            t = 0.0
            while time.monotonic() < end and not stop.wait(0.1):
                t += 0.1
                level = max(0.0, min(1.0, 0.45 + 0.35 * math.sin(t * 5) + random.uniform(-0.15, 0.15)))
                hub.publish({"type": "level", "level": round(level, 2)})
            if assistant.stop_event is stop and assistant.state == "speaking":  # ended, or paused: still this run
                assistant.set_state("idle")
        threading.Thread(target=run, daemon=True).start()
        return text(f"speaking for {n:g} s")

    @demo.get("/demo/music")
    async def music(on: str = "1", playing: str | None = None):
        try:
            spotify.on = _flag(on, "on")
            if playing is not None:
                spotify.playing = _flag(playing, "playing")
        except ValueError as e:
            return text(str(e), 400)
        await asyncio.to_thread(service.refresh_now_playing)
        return text(f"music on={int(spotify.on)} playing={int(spotify.playing)}")

    @demo.get("/demo/heard")
    async def heard(request: Request):
        question = " ".join(request.query_params.get("text", "What time is it?").split())
        if not question:
            return text("give text=<the question>", 400)
        service.heard(question)
        return text(f"heard: {question}")

    @demo.get("/demo/timer")
    async def timer(seconds: str = "45", label: str = "Tea"):
        try:
            n = float(seconds)
        except ValueError:
            return text("seconds must be a number", 400)
        if not 1 <= n <= TIMER_MAX_S:
            return text(f"seconds must be between 1 and {TIMER_MAX_S}", 400)
        try:
            await asyncio.to_thread(reminders.add_timer, n, label)
        except ValueError as e:
            return text(str(e), 400)
        return text(f"timer {label!r} for {n:g} s")

    fail_tools = {"next": False}

    @demo.get("/demo/fail-tools")
    async def fail_tools_once():
        fail_tools["next"] = True
        return text("the next GET /api/tools/builtin answers 503")

    @demo.get("/demo/bin")
    async def recycled():
        folder = data / "bin"
        names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
        return text("".join(f"{name}\n" for name in names))

    @demo.get("/demo/window")
    async def window():
        return RedirectResponse(f"/#pc={pc_token}", status_code=307)

    phone = {"on": False}

    @demo.get("/demo/phone")
    async def as_phone(on: str = "1"):
        try:
            phone["on"] = _flag(on, "on")
        except ValueError as e:
            return text(str(e), 400)
        if phone["on"]:
            allowed.dns_name, allowed.owner = DEMO_TAILNET, DEMO_OWNER
        return text("requests without the window token now come from the owner's phone" if phone["on"]
                    else "requests without the window token now come from a browser tab on the PC")

    def change_on_disk(kind: str, name: str, route: str):
        """Append a line to that file as an editor would; None when there is no such file."""
        suffix = {"tools": ".py", "skills": ".md"}.get(kind)
        path = addons.root / kind / f"{name}{suffix}" if suffix else None
        if path is None or not path.is_file() or path.parent != addons.root / kind:
            return None
        old = path.read_text(encoding="utf-8")
        mark = f"# changed on disk by {route}\n" if kind == "tools" else f"\nChanged on disk by {route}.\n"
        path.write_text(old + mark, encoding="utf-8", newline="\n")
        return path

    @demo.get("/demo/addon-edit")
    async def addon_edit(kind: str = "tools", name: str = "torque_convert"):
        path = change_on_disk(kind, name, "/demo/addon-edit")
        if path is None:
            return text(f"there is no {kind} file called {name}", 404)
        await asyncio.to_thread(addons.reload)
        return text(f"{path.name} changed on disk")

    @demo.get("/demo/addon-touch")
    async def addon_touch(kind: str = "tools", name: str = "print_time"):
        path = change_on_disk(kind, name, "/demo/addon-touch")
        if path is None:
            return text(f"there is no {kind} file called {name}", 404)
        return text(f"{path.name} changed on disk; the folders were not read again")

    @demo.get("/demo/addon-drop")
    async def addon_drop(name: str = "dropped_tool", as_: str = Query("plain", alias="as")):
        if not name.isidentifier() or not name.islower():
            return text("name must be lowercase letters, digits and underscores", 400)
        if as_ not in DROPS:
            return text("as must be plain, latin1 or wide", 400)
        path = addons.root / "tools" / f"{name}.py"
        if path.exists():
            return text(f"{path.name} is there already", 400)
        path.write_bytes(DROPS[as_])
        await asyncio.to_thread(addons.reload)
        return text(f"{path.name} dropped in")

    @demo.get("/demo/real-test")
    async def real_test_switch(on: str = "1"):
        try:
            real_test["on"] = _flag(on, "on")
        except ValueError as e:
            return text(str(e), 400)
        return text("a test run of the demo's own inches_to_mm now runs it for real" if real_test["on"]
                    else "test runs answer with a canned result")

    @demo.get("/demo/opened")
    async def opened_folders():
        return text("".join(f"{path}\n" for path in opened))

    guarded_demo = _Guard(demo, allowed)

    async def app(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/demo/"):
            return await guarded_demo(scope, receive, send)
        if phone["on"] and scope["type"] in ("http", "websocket") and not any(
                k.lower() == b"x-jarvis-pc" for k, _ in scope.get("headers", [])):
            scope = phone_headers(scope, DEMO_TAILNET)
        if scope["type"] == "http" and scope["path"] == "/api/tools/builtin" and fail_tools["next"]:
            fail_tools["next"] = False
            return await text("The demo failed this request on purpose (/demo/fail-tools).", 503)(scope, receive, send)
        return await offline(scope, receive, send)

    app.pc_token = pc_token
    return app, service, hub, offline, data


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    app, service, hub, offline, data = build(args)
    start_server(app, args.port)
    print(f"data folder: {data}", flush=True)
    print("SKIPPED: " + ("; ".join(SKIPPED) if SKIPPED else "nothing"), flush=True)
    print(f"plain (a browser tab: the window-only buttons are off): http://127.0.0.1:{args.port}/#/tools", flush=True)
    print(f"window (Jarvis's own window, this run's demo token): http://127.0.0.1:{args.port}/#pc={app.pc_token}",
          flush=True)
    print(f"READY http://127.0.0.1:{args.port}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
