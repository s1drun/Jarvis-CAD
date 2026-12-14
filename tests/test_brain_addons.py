"""The brain and own tools and skills: one snapshot per turn, own items after every built-in, the skills section at
the very end, a new conversation when the live set changes, and own tools run on a worker (spec 8.5, 9.4-9.6)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.addons import files
from jarvis.addons.runner import RunResult
from jarvis.addons.store import Addons
from jarvis.brain import LOCAL_TOOLS, Brain, _written_call
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.persona import SKILLS_SECTION
from jarvis.projects import Projects
from jarvis.tools.registry import TOOLS, ToolContext

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "model_strings.json").read_bytes().decode("utf-8"))
TODAY = "Friday, 11 December 2026"
D = ("Use when the user wants to revise for an exam or be quizzed on a subject, such as statics or "
     "thermodynamics.")
OTHER_SKILL = "---\ndescription: Use when the user asks for a packing list for a trip.\n---\nList what to pack.\n"
LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")
ALREADY = "Skill exam_revision is already loaded in this conversation; keep following it."


@pytest.fixture(autouse=True)
def _fixed_day(monkeypatch):
    monkeypatch.setattr("jarvis.brain._today", lambda: TODAY)


def fake_runner(tool, args, **kw):
    return RunResult("Done.", True, "", None, None, 0.0)


def put(store, kind, name, text):
    (store.root / kind / (name + files.SUFFIX[kind])).write_text(text, encoding="utf-8", newline="\n")


def live(store, kind, name, text):
    put(store, kind, name, text)
    store.reload()
    store.switch_on(kind, name, store.item(kind, name)["sha256"], in_window=True)


def make(tmp_path, *turns, local=False, store=True, **cfg):
    """A brain with fake clients; returns (brain, the client asked, ctx, store or None)."""
    cfg.setdefault("home_city", "")
    if local:
        cfg.setdefault("brain_mode", "local")
    config = Config(**cfg)
    ctx = ToolContext(spotify=None, config=config)
    addons = Addons(tmp_path / "data", runner=fake_runner) if store else None
    ctx.addons = addons
    asked = FakeClient(*turns)
    if local:
        brain = Brain(FakeClient(), config, ctx, clock=lambda: 0.0, local_client=asked, spawn=lambda job: job())
    else:
        brain = Brain(asked, config, ctx, clock=lambda: 0.0, spawn=lambda job: job())
    return brain, asked, ctx, addons


def say(brain, text):
    return list(brain.respond(text))


def names(request):
    return [t["name"] for t in request["tools"]]


def use_skill_turns(answer="Right, sir."):
    return [Turn(content=[tool_use("use_skill", {"name": "exam_revision"})], stop_reason="tool_use"),
            Turn([answer])]


def last_tool_result(request) -> str:
    return request["messages"][-1]["content"][0]["content"]


# --- Task 15: one snapshot per turn ---------------------------------------------------------------------------------

def _off_draft_found(store):
    store.save("tools", "off_tool", files.TOOL_TEMPLATE, new=True, sha256_before=None, in_window=True)
    store.draft_tool("draft_one", files.TOOL_TEMPLATE, asked="make one")
    put(store, "skills", "found_skill", files.SKILL_TEMPLATE)
    store.reload()
    states = {r["name"]: r["state"] for r in store.view()["tools"] + store.view()["skills"]}
    assert states == {"off_tool": "off", "draft_one": "draft", "found_skill": "found"}


@pytest.mark.parametrize("setup", ["no store", "nothing on"])
def test_nothing_live_sends_todays_requests(tmp_path, setup):
    for local in (False, True):
        brain, asked, _, store = make(tmp_path / str(local), Turn(["Fine, sir."]), local=local,
                                      store=setup == "nothing on")
        if store is not None:
            _off_draft_found(store)
        say(brain, "how far is the moon")
        request = asked.requests[0]
        assert request["system"][0]["text"] == GOLDEN["ollama_bare" if local else "api_bare"]
        assert json.dumps(request["tools"], ensure_ascii=False) == GOLDEN["tools_local" if local else "tools_api"]


def test_live_items_come_after_every_builtin(tmp_path):
    for local in (False, True):
        brain, asked, _, store = make(tmp_path / str(local), Turn(["Fine, sir."]), local=local)
        live(store, "tools", "x_tool", files.TOOL_TEMPLATE)
        live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
        say(brain, "hello")
        if local:
            assert names(asked.requests[0]) == [t["name"] for t in LOCAL_TOOLS] + ["use_skill", "my_x_tool"]
        else:
            assert names(asked.requests[0]) == [t["name"] for t in TOOLS] + ["web_search", "use_skill", "my_x_tool"]


def test_the_skills_section_sits_once_at_the_very_end(tmp_path):
    brain, asked, ctx, store = make(tmp_path, Turn(["Fine, sir."]))
    ctx.memory = Memory(tmp_path / "memory.json", clock=lambda: datetime(2026, 12, 4, 20, 0).timestamp())
    ctx.memory.add("my sister is called Liis")
    ctx.projects = Projects(tmp_path / "projects")
    ctx.projects.open("boat")
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "hello")
    text = asked.requests[0]["system"][0]["text"]
    assert text.endswith(SKILLS_SECTION + "\n- exam_revision: " + D)
    assert text.count(SKILLS_SECTION) == 1
    assert "Liis" in text and text.index("The project boat is open") < text.index(SKILLS_SECTION)


def test_a_change_mid_turn_does_not_change_the_turn(tmp_path):
    brain, asked, _, store = make(tmp_path, *use_skill_turns())
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    stream = asked.messages.stream

    def stream_and_change(**kwargs):
        s = stream(**kwargs)
        if len(asked.requests) == 1:  # inside the turn's first request: another skill goes on
            live(store, "skills", "packing", OTHER_SKILL)
        return s

    asked.messages.stream = stream_and_change
    say(brain, "quiz me on statics")
    first, second = asked.requests
    assert "packing" in {s.name for s in store.snapshot().skills.values()}
    assert second["system"] == first["system"] and second["tools"] == first["tools"]
    assert "packing" not in second["system"][0]["text"]


def test_a_project_turn_has_the_skills_from_its_start(tmp_path):
    brain, asked, ctx, store = make(tmp_path, Turn(["Fine, sir."]))
    ctx.projects = Projects(tmp_path / "projects")
    ctx.projects.open("boat")
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "hello")
    assert asked.requests[0]["system"][0]["text"].endswith(SKILLS_SECTION + "\n- exam_revision: " + D)


def _user_words(request) -> list:
    return [m["content"] for m in request["messages"] if m["role"] == "user" and isinstance(m["content"], str)]


def test_a_live_set_change_starts_a_new_conversation(tmp_path):
    brain, asked, _, store = make(tmp_path, *use_skill_turns(), Turn(["Fine, sir."]))
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "quiz me")
    assert brain._loaded_skills == {"exam_revision"}
    live(store, "skills", "packing", OTHER_SKILL)
    say(brain, "hello again")
    assert asked.requests[-1]["messages"] == [{"role": "user", "content": "hello again"}]
    assert brain._loaded_skills == set()


def test_a_new_draft_keeps_the_conversation(tmp_path):
    brain, asked, _, store = make(tmp_path, *use_skill_turns(), Turn(["Fine, sir."]))
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "quiz me")
    store.draft_tool("inches_to_mm", files.TOOL_TEMPLATE, asked="make one")
    say(brain, "hello again")
    assert _user_words(asked.requests[-1]) == ["quiz me", "hello again"]
    assert brain._loaded_skills == {"exam_revision"}


def test_a_second_use_skill_says_already_loaded(tmp_path):
    brain, asked, _, store = make(tmp_path, *use_skill_turns(), *use_skill_turns())
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "quiz me")
    assert last_tool_result(asked.requests[1]).startswith(
        files.SKILL_LOADED.format(name="exam_revision"))
    say(brain, "quiz me again")
    assert last_tool_result(asked.requests[3]) == ALREADY


def _loaded_again(request) -> bool:
    return last_tool_result(request).startswith(files.SKILL_LOADED.format(name="exam_revision"))


def test_a_failed_use_skill_turn_does_not_keep_the_skill_loaded(tmp_path):
    import anthropic
    import httpx
    failure = anthropic.APIConnectionError(request=httpx.Request("POST", "http://x"))
    brain, asked, _, store = make(tmp_path, use_skill_turns()[0], Turn(raise_exc=failure), *use_skill_turns())
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    say(brain, "quiz me")
    assert brain.messages == [] and brain._loaded_skills == set()
    say(brain, "quiz me again")
    assert _loaded_again(asked.requests[-1])


def test_a_stopped_use_skill_turn_does_not_keep_the_skill_loaded(tmp_path):
    brain, asked, _, store = make(tmp_path, *use_skill_turns(), *use_skill_turns())
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    stop = threading.Event()
    stream = asked.messages.stream

    def stream_then_stop(**kwargs):
        if len(asked.requests) == 1:  # the owner says "stop" once the skill is loaded
            stop.set()
        return stream(**kwargs)

    asked.messages.stream = stream_then_stop
    list(brain.respond("quiz me", stop=stop))
    assert brain.messages == [] and brain._loaded_skills == set()
    say(brain, "quiz me again")
    assert _loaded_again(asked.requests[-1])


def test_a_trimmed_use_skill_turn_does_not_keep_the_skill_loaded(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 150)  # tokens: only the last turn or two fit
    brain, asked, _, store = make(tmp_path, *use_skill_turns(), Turn(["One. " + "x" * 400]), Turn(["Two. " + "x" * 400]),
                                  *use_skill_turns())
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    for text in ("quiz me", "one", "two", "quiz me again"):
        say(brain, text)
    assert not any("quiz me" == m["content"] for m in asked.requests[-1]["messages"] if m["role"] == "user")
    assert _loaded_again(asked.requests[-1])


def test_an_own_call_reaches_the_store_with_the_turns_snapshot(tmp_path, monkeypatch):
    brain, asked, _, store = make(tmp_path, Turn(content=[tool_use("my_x_tool", {"inches": "3/8"})],
                                                 stop_reason="tool_use"), Turn(["It is about ten millimetres, sir."]))
    live(store, "tools", "x_tool", files.TOOL_TEMPLATE)
    snap = store.snapshot()
    seen = []
    call = store.call

    def spy(name, args, turn):
        seen.append(turn)
        return call(name, args, turn)

    monkeypatch.setattr(store, "call", spy)
    assert say(brain, "convert 3/8") == ["It is about ten millimetres, sir."]
    assert len(seen) == 1 and seen[0].addons is snap and seen[0].asked == "convert 3/8"
    assert last_tool_result(asked.requests[1]) == "Done."


def test_tailnet_mode_offers_nothing_own(tmp_path):
    for local in (False, True):
        brain, asked, _, store = make(tmp_path / str(local), Turn(["Fine, sir."]), local=local,
                                      phone_access="tailnet")
        live(store, "tools", "x_tool", files.TOOL_TEMPLATE)
        live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
        say(brain, "how far is the moon")
        request = asked.requests[0]
        assert request["system"][0]["text"] == GOLDEN["ollama_bare" if local else "api_bare"]
        assert json.dumps(request["tools"], ensure_ascii=False) == GOLDEN["tools_local" if local else "tools_api"]


def test_warm_up_sends_the_next_local_turns_prefix(tmp_path):
    brain, asked, _, store = make(tmp_path, Turn(["Fine, sir."]), Turn(["."]), Turn(["Fine, sir."]), local=True,
                                  **LLAMA)
    say(brain, "hello")
    live(store, "skills", "exam_revision", files.SKILL_TEMPLATE)
    brain.warm_up()
    say(brain, "hello again")
    warm, turn = asked.requests[1], asked.requests[2]
    assert warm["system"] == turn["system"] and warm["tools"] == turn["tools"]
    assert "use_skill" in names(warm) and warm["system"][0]["text"].endswith(D)


@pytest.mark.parametrize("text, extra", [('my_inch2mm "3/8"', ["my_inch2mm"]),
                                         ("use_skill exam_revision", ["use_skill"]),
                                         ("my_inches", ["my_inches_to_mm"])])
def test_written_call_knows_own_names(text, extra):
    assert _written_call(text, extra) is True
    assert _written_call(text) is False


@pytest.mark.parametrize("text, extra", [("my apologies, sir.", ["my_x"]), ("my_ x", ["my_x"]), ("my", ["my_x"])])
def test_a_reply_starting_with_my_is_spoken(text, extra):
    assert _written_call(text, extra) is False


@pytest.mark.parametrize("text, expected", [('spotify_play_playlist "My Playlist"', True),
                                            ("spotify_playLiked songs on shuffle.", True),
                                            ("`spotify_resume`", True),
                                            ("Sure, playing it now.", False)])
def test_written_call_is_unchanged_for_builtins(text, expected):
    assert _written_call(text) is expected
    assert _written_call(text, ()) is expected
    assert _written_call(text, ["use_skill", "my_x_tool"]) is expected


# --- Task 16: own tools on a worker, with the filler, the 45 s budget and stop ---------------------------------------

import logging  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

from jarvis.addons.store import EMPTY  # noqa: E402

FILLER = "One moment, sir."
SPENT = "Own tools have used all the time Jarvis allows in one turn. Tell the user what you have so far."


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeAddons:
    """Stands in for the store: every my_* call runs `run(turn)` (the runner) and records the turn it got."""

    def __init__(self, run):
        self.run = run
        self.turns = []

    def snapshot(self):
        return EMPTY

    def call(self, name, args, turn):
        self.turns.append(turn)
        return self.run(turn)


def own_calls(n, answer="Done, sir."):
    return [Turn(content=[tool_use("my_x", {}, id=f"tu_{i}")], stop_reason="tool_use") for i in range(n)] + \
        [Turn([answer])]


def make_own(tmp_path, run, *turns):
    brain, asked, ctx, _ = make(tmp_path, *turns, store=False)
    ctx.addons = FakeAddons(run)
    return brain, asked, ctx.addons


@pytest.fixture
def clock(monkeypatch):
    c = FakeClock()
    monkeypatch.setattr("jarvis.brain._monotonic", c)
    return c


def test_own_time_runs_out_after_45_seconds(tmp_path, clock):
    def run(turn):
        clock.advance(46)
        return "Converted."

    brain, asked, addons = make_own(tmp_path, run, *own_calls(2))
    say(brain, "convert two things")
    assert last_tool_result(asked.requests[1]) == "Converted."
    assert last_tool_result(asked.requests[2]) == SPENT
    assert len(addons.turns) == 1


def test_each_call_gets_what_is_left(tmp_path, clock):
    def run(turn):
        clock.advance(30)
        return "Converted."

    brain, _, addons = make_own(tmp_path, run, *own_calls(2))
    say(brain, "convert two things")
    assert [t.seconds_left for t in addons.turns] == [45, 15]


def test_the_filler_once_when_a_call_is_slow(tmp_path, clock):
    def slow(turn):
        clock.advance(2)
        time.sleep(0.3)
        return "Converted."

    brain, _, _ = make_own(tmp_path, slow, *own_calls(2))
    assert say(brain, "convert two things").count(FILLER) == 1

    brain, _, _ = make_own(tmp_path / "quick", lambda turn: "Converted.", *own_calls(2))
    assert FILLER not in say(brain, "convert two things")


def test_closing_at_the_filler_stops_the_call_before_the_lock_is_released(tmp_path, clock):
    seen = {}

    def run(turn):
        clock.advance(2)
        seen["stopped"] = turn.stop.wait(5)
        seen["locked"] = brain._lock.locked()
        seen["ended"] = True
        return "Converted."

    brain, _, _ = make_own(tmp_path, run, *own_calls(1))
    answer = brain.respond("convert it")
    for sentence in answer:
        if sentence == FILLER:
            break
    answer.close()
    assert seen == {"stopped": True, "locked": True, "ended": True}
    assert brain._lock.locked() is False


def test_the_turns_stop_sets_the_calls_own_stop(tmp_path, clock):
    turn_stop = threading.Event()
    seen = {}

    def run(turn):
        turn_stop.set()  # the user says "stop" while the tool runs
        seen["stopped"] = turn.stop.wait(5)
        seen["own"] = turn.stop is not turn_stop
        return "Stopped by the user."

    brain, _, _ = make_own(tmp_path, run, *own_calls(1))
    list(brain.respond("convert it", stop=turn_stop))
    assert seen == {"stopped": True, "own": True}


def test_a_runner_that_never_ends(tmp_path, monkeypatch, caplog):
    for name in ("START_WAIT_S", "CALL_S", "OWN_GRACE_S"):
        monkeypatch.setattr(f"jarvis.brain.{name}", 0.1)
    release = threading.Event()

    def run(turn):
        release.wait(10)  # ignores its stop
        return "Too late."

    brain, asked, _ = make_own(tmp_path, run, *own_calls(1))
    try:
        began = time.monotonic()
        with caplog.at_level(logging.ERROR, logger="jarvis.brain"):
            say(brain, "convert it")
        assert time.monotonic() - began < 2
    finally:
        release.set()
    assert last_tool_result(asked.requests[1]) == "The my_x tool stopped without an answer."
    assert brain._turn.partial is True and brain._turn.changed is True
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors == ["own tool my_x: the runner did not end; going on"]


def test_own_seconds_add_up(tmp_path, clock):
    def run(turn):
        clock.advance(5)
        return "Converted."

    brain, _, _ = make_own(tmp_path, run, *own_calls(2))
    say(brain, "convert two things")
    assert brain._turn.own_seconds == 10


def test_after_stop_no_further_own_call_starts_in_the_same_reply(tmp_path, clock):
    turn_stop = threading.Event()
    calls = []

    def run(turn):
        calls.append(turn.stop.is_set())
        if len(calls) == 1:
            turn_stop.set()  # the user presses Stop while the first of two calls runs
            turn.stop.wait(5)
            return "Stopped by the user."
        return "Second ran."

    two = Turn(content=[tool_use("my_x", {}, id="a"), tool_use("my_x", {}, id="b")], stop_reason="tool_use")
    brain, _, _ = make_own(tmp_path, run, two, Turn(["Done."]))
    list(brain.respond("do both", stop=turn_stop))
    assert calls == [False]
