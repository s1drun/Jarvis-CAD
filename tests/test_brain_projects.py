import dataclasses
import threading
from unittest.mock import MagicMock, patch

import anthropic
import httpx

from fakes import FakeClient, Turn, tool_use
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.tools.registry import ToolContext


def make(tmp_path, *turns, open_="boat", mode="api", local=None, ollama=None, clock=None):
    store = Projects(tmp_path)
    if open_:
        store.open(open_)
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn", brain_mode=mode), projects=store)
    b = Brain(client, ctx.config, ctx, clock=clock or (lambda: 0.0), local_client=local, ollama=ollama,
              spawn=lambda job: job())
    return b, client, store


def fill(store, n, name="boat"):
    for i in range(n):
        store.add_exchange(name, f"u{i}", f"j{i}")


OFFLINE = anthropic.APIConnectionError(request=httpx.Request("POST", "http://x"))


def test_a_project_turn_is_kept_as_an_exchange(tmp_path):
    b, _, store = make(tmp_path, Turn(["Noted, sir."]))
    list(b.respond("the hull is 1.2 m long"))
    assert [(e["user"], e["jarvis"]) for e in store.exchanges("boat")] == [("the hull is 1.2 m long", "Noted, sir.")]


def test_a_keyword_turn_is_kept_with_its_silent_text(tmp_path):
    b, _, store = make(tmp_path)
    b.ctx.spotify.pause.return_value = "Paused."; b.ctx.spotify.last_ok = True
    list(b.respond("pause"))
    assert [(e["user"], e["jarvis"]) for e in store.exchanges("boat")] == [("pause", "Paused.")]


def test_the_record_is_in_one_cached_system_block(tmp_path):
    b, client, store = make(tmp_path, Turn(["Yes, sir."]))
    store.apply_fold("boat", "What it is:\n- a model boat")
    list(b.respond("what are we building?"))
    system = client.requests[0]["system"]
    assert len(system) == 1 and system[0]["cache_control"] == {"type": "ephemeral"}
    assert "The project boat is open" in system[0]["text"]
    assert system[0]["text"].endswith("What it is:\n- a model boat")


def test_the_system_block_is_unchanged_until_a_fold(tmp_path):
    b, client, store = make(tmp_path, Turn(["One."]), Turn(["Two."]), Turn(["Three."]))
    list(b.respond("a")); list(b.respond("b"))
    assert client.requests[0]["system"] == client.requests[1]["system"]
    store.apply_fold("boat", "Decided:\n- oak")
    list(b.respond("c"))
    assert client.requests[2]["system"][0]["text"].endswith("Decided:\n- oak")


def test_restart_reloads_plain_text_exchanges(tmp_path):
    b, client, store = make(tmp_path, Turn(["Right, sir."]))
    fill(store, 3)
    list(b.respond("what comes next?"))  # the plan's "next" is the Spotify keyword command
    assert client.requests[0]["messages"] == [
        {"role": "user", "content": "u0"}, {"role": "assistant", "content": "j0"},
        {"role": "user", "content": "u1"}, {"role": "assistant", "content": "j1"},
        {"role": "user", "content": "u2"}, {"role": "assistant", "content": "j2"},
        {"role": "user", "content": "what comes next?"}]


def test_a_mode_switch_reloads_from_the_file_but_an_idle_spell_does_not(tmp_path):
    t = [0.0]
    b, client, store = make(tmp_path, Turn(content=[tool_use("get_weather", {"location": "Tallinn"})],
                                           stop_reason="tool_use"),
                            Turn(["Sunny, sir."]), Turn(["Yes, sir."]), clock=lambda: t[0])
    with patch("jarvis.tools.registry.get_weather", return_value={"temp": 5}):
        list(b.respond("weather?"))
    t[0] = 3 * 3600.0  # no idle forgetting any more: the conversation (with its tool round) goes on
    list(b.respond("and tomorrow?"))
    assert len(client.requests[-1]["messages"]) == 5
    b.reset()
    local = FakeClient(Turn(["Local, sir."]))
    b.local_client = local
    b.config = b.ctx.config = dataclasses.replace(b.config, brain_mode="local")
    list(b.respond("still there?"))
    assert all(isinstance(m["content"], str) for m in local.requests[0]["messages"])
    assert [m["content"] for m in local.requests[0]["messages"]][:2] == ["weather?", "Sunny, sir."]


def test_turns_that_fail_or_switch_project_are_not_kept(tmp_path):
    b, _, store = make(tmp_path, Turn(raise_exc=OFFLINE),
                       Turn(content=[tool_use("spotify_play", {"query": "x", "kind": None})], stop_reason="tool_use"),
                       Turn(["Playing."]))
    list(b.respond("hello"))
    b.ctx.spotify.play.side_effect = lambda *a, **k: (store.open("gearbox"), "Playing x.")[1]
    list(b.respond("play x"))
    assert store.exchanges("boat") == [] and store.exchanges("gearbox") == []


def test_a_cancelled_turn_is_not_kept(tmp_path):
    b, _, store = make(tmp_path, Turn(["One. Two. Three."]))
    gen = b.respond("count")
    next(gen); gen.close()
    assert store.exchanges("boat") == []


def test_general_chat_writes_no_project_files(tmp_path):
    b, client, store = make(tmp_path, *[Turn([f"A{i}."]) for i in range(12)], open_=None)
    for i in range(12):
        list(b.respond(f"q{i}"))
    assert not (tmp_path / "projects").exists()
    assert sum(1 for m in client.requests[-1]["messages"] if m["role"] == "user") == 12  # nothing cut by count
    assert "The project" not in client.requests[-1]["system"][0]["text"]


def test_closing_the_project_starts_a_fresh_general_conversation(tmp_path):
    b, client, store = make(tmp_path, Turn(["In boat."]), Turn(["General."]))
    list(b.respond("boat question"))
    store.close()
    list(b.respond("general question"))
    assert client.requests[1]["messages"] == [{"role": "user", "content": "general question"}]


def test_warm_up_caches_the_project_prompt(tmp_path):
    local = FakeClient(Turn(["."]))
    b, _, store = make(tmp_path, mode="local", local=local)
    store.apply_fold("boat", "Decided:\n- oak")
    b.warm_up()
    assert local.requests[0]["system"][0]["text"].endswith("Decided:\n- oak")


# --- beyond the plan's list: properties the task must hold ------------------------------------------------------

def test_a_refused_or_stopped_turn_is_not_kept(tmp_path):
    b, _, store = make(tmp_path, Turn(["I won't"], stop_reason="refusal"), Turn(["Never heard."]))
    list(b.respond("something bad"))
    stop = threading.Event(); stop.set()
    list(b.respond("stopped", stop=stop))
    assert store.exchanges("boat") == [] and b.messages == []


def test_a_turn_cut_by_a_mode_switch_is_not_kept(tmp_path):
    b, _, store = make(tmp_path, Turn(content=[tool_use("spotify_pause")], stop_reason="tool_use"), Turn(["Gone."]))

    def switch(*a, **k):
        b.config = b.ctx.config = dataclasses.replace(b.config, brain_mode="local")
        return "Paused."
    b.ctx.spotify.pause.side_effect = switch
    b.ctx.spotify.last_ok = False  # not a quiet success: the turn would go on to another model call
    list(b.respond("do the pause thing for me"))  # not the keyword
    assert store.exchanges("boat") == []


def test_a_reload_is_strictly_alternating_plain_text(tmp_path):
    b, client, store = make(tmp_path, Turn(["Yes, sir."]))
    store.add_exchange("boat", "built it?", "")
    store.add_exchange("boat", "", "Silence, sir.")
    list(b.respond("now?"))
    sent = client.requests[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user", "assistant", "user"]
    assert all(isinstance(m["content"], str) and m["content"].strip() for m in sent)
    assert sent[1]["content"] == "(no answer)"


def test_the_default_spawn_runs_the_fold_on_its_own_thread(tmp_path):
    store = Projects(tmp_path)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"), projects=store)
    b = Brain(FakeClient(), ctx.config, ctx)
    seen = []
    done = threading.Event()
    b.spawn(lambda: (seen.append((threading.current_thread().name, threading.current_thread().daemon)), done.set()))
    assert done.wait(5) and seen == [("project-fold", True)]


def test_open_project_is_a_keyword_command_in_both_modes(tmp_path):
    from jarvis.tools.projects import ProjectTools
    for mode in ("api", "local"):
        b, client, store = make(tmp_path / mode, open_=None, mode=mode, local=FakeClient())
        b.ctx.project_tools = ProjectTools(store)
        assert list(b.respond("open project boat")) == ["Made a new project called boat, sir."]
        assert client.requests == [] and b.local_client.requests == []
        assert store.current() == "boat" and store.exchanges("boat") == []


def test_project_line_is_in_both_personas():
    from jarvis.brain import LOCAL_PERSONA, PERSONA, PROJECT_LINE
    assert PROJECT_LINE in PERSONA and PROJECT_LINE in LOCAL_PERSONA


# --- Task 5: pictures kept with the project ---------------------------------------------------------------------

from jarvis.brain import (LOCAL_PERSONA, LOCAL_TOOLS, PERSONA, PICTURE_GONE, PICTURE_KEPT, PICTURE_LINE_GONE,  # noqa: E402
                          PICTURE_LINE_KEPT, PICTURE_SENT, PICTURE_SENT_KEPT)
from jarvis.tools.projects import ProjectTools  # noqa: E402


class _Sent:
    def jpeg_b64(self, max_side):
        return "U0VOVA=="


def _user_images(messages):
    return [b for m in messages if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"] if isinstance(b, dict) and b.get("type") == "image"]


def _jpeg():
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(buf, "JPEG")
    return buf.getvalue()


def test_a_picture_in_a_project_is_saved_and_kept_as_text(tmp_path):
    b, client, store = make(tmp_path, Turn(["A hull, sir."]))
    list(b.respond("what hull is this?", picture=_Sent()))
    assert store.picture_bytes("boat", 1) == b"SENT"
    kept = PICTURE_KEPT.format(n=1) + "\nwhat hull is this?"
    assert b.messages[0] == {"role": "user", "content": kept}
    assert store.exchanges("boat")[0]["user"] == kept
    text = client.requests[0]["system"][0]["text"]
    assert PICTURE_LINE_KEPT in text and PICTURE_LINE_GONE not in text


def test_outside_a_project_pictures_are_as_today(tmp_path):
    b, client, store = make(tmp_path, Turn(["A fern, sir."]), open_=None)
    list(b.respond("what plant?", picture=_Sent()))
    assert b.messages[0]["content"].startswith(PICTURE_GONE) and not (tmp_path / "projects").exists()
    assert PICTURE_LINE_GONE in client.requests[0]["system"][0]["text"]


def test_project_picture_is_claude_only():
    assert "project_picture" not in {t["name"] for t in LOCAL_TOOLS}
    assert PERSONA.count(PICTURE_LINE_GONE) == 1


def test_claude_looks_at_a_project_picture_and_it_leaves_after_the_turn(tmp_path):
    # Ruling: a real JPEG, not b"SENT": the tool refuses a damaged file with a sentence instead of sending it.
    jpeg = _jpeg()
    b, client, store = make(tmp_path, Turn(content=[tool_use("project_picture", {"number": 1})], stop_reason="tool_use"),
                            Turn(["It matches, sir."]))
    b.ctx.project_tools = ProjectTools(store)
    store.add_picture("boat", jpeg, "the reference")
    list(b.respond("compare with the photo"))
    result = client.requests[1]["messages"][-1]["content"][0]["content"]
    import base64
    assert result[0]["type"] == "image" and result[0]["source"]["data"] == base64.b64encode(jpeg).decode()
    assert all(not (isinstance(m["content"], list) and "image" in str(m["content"])) for m in b.messages)


def test_a_local_picture_in_a_project_is_saved(tmp_path):
    vision = MagicMock()
    vision.see.return_value = "A fern, sir. It likes shade."
    b, client, store = make(tmp_path, mode="local", local=FakeClient(), ollama=vision)
    assert list(b.respond("what plant is this?", picture=_Sent())) == [
        "One moment, sir.", "A fern, sir.", "It likes shade."]
    assert store.picture_bytes("boat", 1) == b"SENT"
    kept = PICTURE_SENT_KEPT.format(n=1) + "\nwhat plant is this?"
    assert b.messages[0] == {"role": "user", "content": kept}
    assert store.exchanges("boat")[0]["user"] == kept
    assert client.requests == [] and b.local_client.requests == []


# --- beyond the plan's list: properties Task 5 must hold ---------------------------------------------------------

def test_a_project_picture_is_not_saved_when_the_turn_fails_is_refused_or_stopped(tmp_path):
    b, _, store = make(tmp_path, Turn(raise_exc=OFFLINE), Turn(["I won't"], stop_reason="refusal"),
                       Turn(["Never heard."]))
    list(b.respond("what hull?", picture=_Sent()))
    list(b.respond("what hull?", picture=_Sent()))
    stop = threading.Event(); stop.set()
    list(b.respond("what hull?", picture=_Sent(), stop=stop))
    assert store.pictures("boat") == [] and store.exchanges("boat") == []
    assert not (tmp_path / "projects" / "boat" / "pictures").exists()


def test_a_project_picture_cut_off_midway_is_not_saved(tmp_path):
    b, _, store = make(tmp_path, Turn(["One. Two. Three."]))
    gen = b.respond("what hull?", picture=_Sent())
    next(gen); gen.close()
    assert store.pictures("boat") == []


def test_a_local_picture_is_not_saved_when_the_vision_model_fails_or_is_stopped(tmp_path):
    vision = MagicMock()
    vision.see.side_effect = httpx.ConnectError("down")
    b, _, store = make(tmp_path, mode="local", local=FakeClient(), ollama=vision)
    assert list(b.respond("what plant?", picture=_Sent()))[-1] == "I can't reach the local vision model, sir."
    assert store.pictures("boat") == []
    assert store.exchanges("boat")[0]["user"] == PICTURE_SENT + "\nwhat plant?"  # as outside a project
    stop = threading.Event()
    vision.see.side_effect = lambda *a: (stop.set(), "A fern.")[1]
    list(b.respond("and this?", picture=_Sent(), stop=stop))
    assert store.pictures("boat") == [] and len(store.exchanges("boat")) == 1


def test_a_picture_that_cannot_be_saved_is_kept_as_outside_a_project(tmp_path):
    b, _, store = make(tmp_path, Turn(["A hull, sir."]))
    store.add_picture = MagicMock(side_effect=OSError("disk full"))
    assert list(b.respond("what hull?", picture=_Sent())) == ["A hull, sir."]
    gone = PICTURE_GONE + "\nwhat hull?"
    assert b.messages[0] == {"role": "user", "content": gone}
    assert store.exchanges("boat")[0]["user"] == gone


def test_the_number_said_is_the_number_saved(tmp_path):
    b, _, store = make(tmp_path, Turn(["One."]), Turn(["Two."]))
    store.add_picture("boat", b"OLD", "")
    list(b.respond("first", picture=_Sent()))
    assert store.exchanges("boat")[0]["user"] == PICTURE_KEPT.format(n=2) + "\nfirst"
    assert store.picture_bytes("boat", 2) == b"SENT"


def test_local_mode_in_a_project_never_offers_looking_again(tmp_path):
    local = FakeClient(Turn(["Yes, sir."]))
    b, _, store = make(tmp_path, mode="local", local=local)
    list(b.respond("how is the boat?"))
    req = local.requests[0]
    assert PICTURE_LINE_KEPT not in req["system"][0]["text"] and "project_picture" not in req["system"][0]["text"]
    assert "project_picture" not in {t["name"] for t in req["tools"]}
    assert PICTURE_LINE_GONE not in LOCAL_PERSONA and PICTURE_LINE_KEPT not in LOCAL_PERSONA


def test_claude_outside_a_project_has_no_kept_line(tmp_path):
    b, client, _ = make(tmp_path, Turn(["Hello, sir."]), open_=None)
    list(b.respond("hello"))
    assert PICTURE_LINE_KEPT not in client.requests[0]["system"][0]["text"]


def test_a_reloaded_project_conversation_has_no_image_block(tmp_path):
    b, client, store = make(tmp_path, Turn(["A hull, sir."]),
                            Turn(content=[tool_use("project_picture", {"number": 1})], stop_reason="tool_use"),
                            Turn(["It matches, sir."]), Turn(["Yes, sir."]))
    b.ctx.project_tools = ProjectTools(store)
    store.add_picture("boat", _jpeg(), "")
    list(b.respond("what hull?", picture=_Sent()))
    list(b.respond("compare with picture one"))
    assert _user_images(b.messages) == [] and "image" not in str(store.exchanges("boat"))
    b.reset()  # a restart, an idle spell or a switch
    list(b.respond("and now?"))
    sent = client.requests[-1]["messages"]
    assert all(isinstance(m["content"], str) for m in sent) and _user_images(sent) == []


def test_a_kept_picture_names_no_tool_so_local_mode_never_reads_one(tmp_path):
    # Task 8: a pair kept in Claude mode is reloaded as it is in local mode, which has no project_picture.
    assert "project_picture" not in PICTURE_KEPT and "project_picture" not in PICTURE_SENT_KEPT
    b, _, store = make(tmp_path, Turn(["A hull, sir."]))
    list(b.respond("what hull?", picture=_Sent()))
    local = FakeClient(Turn(["Yes, sir."]))
    b.local_client = local
    b.config = b.ctx.config = dataclasses.replace(b.config, brain_mode="local")
    list(b.respond("and the deck?"))
    sent = local.requests[0]
    assert "project_picture" not in str(sent["messages"]) and "project_picture" not in sent["system"][0]["text"]
    assert "picture 1" in sent["messages"][0]["content"]


def test_a_request_after_open_project_goes_to_the_ai_and_keeps_the_open_project(tmp_path):
    from jarvis.tools.projects import ProjectTools
    b, client, store = make(tmp_path, Turn(["Right away, sir."]))
    b.ctx.project_tools = ProjectTools(store)
    assert list(b.respond("open project gearbox and make the hull two metres long")) == ["Right away, sir."]
    assert len(client.requests) == 1 and store.current() == "boat" and store.names() == ["boat"]


def test_an_existing_long_project_name_is_opened_by_the_keyword(tmp_path):
    from jarvis.tools.projects import ProjectTools
    b, client, store = make(tmp_path)
    store.open("boat and trailer"); store.open("boat")
    b.ctx.project_tools = ProjectTools(store)
    assert list(b.respond("open project boat and trailer")) == [
        "Closed the project boat. Opened the project boat and trailer, sir."]
    assert client.requests == [] and store.current() == "boat and trailer"


# --- the fold and the turns: local mode never overlaps them, a failed fold backs off -------------------------------
import logging  # noqa: E402
import time  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402


def _local_make(tmp_path, local, **kw):
    ollama = MagicMock(); ollama.warming.return_value = False; ollama.is_loaded.return_value = True
    return make(tmp_path, mode="local", local=local, ollama=ollama, **kw)


# --- Ollama's small context: the window, an earlier fold and a shorter record in the prompt ------------------------
def _user_turns(request):
    return [m["content"] for m in request["messages"] if m["role"] == "user"]


def test_ollama_keeps_at_most_the_window_of_turns_in_a_project(tmp_path):
    jobs = []
    local = FakeClient(Turn(["Eleven."]), Turn(["Twelve."]))
    b, _, store = _local_make(tmp_path, local)
    b.spawn = jobs.append  # folds pending: the file holds more than the window
    fill(store, 10)
    list(b.respond("u10")); list(b.respond("u11"))
    assert _user_turns(local.requests[0]) == ["u5", "u6", "u7", "u8", "u9", "u10"]
    assert _user_turns(local.requests[1]) == ["u6", "u7", "u8", "u9", "u10", "u11"]
    assert len(store.exchanges("boat")) == 12  # out of the window, still in the file waiting to fold


def test_ollama_sees_a_shorter_record_and_the_file_keeps_it_whole(tmp_path):
    from jarvis.brain import RECORD_CHARS_OLLAMA
    record = "What it is:\n- a boat\nMeasurements:\n" + "\n".join(f"- part {i:03d} is {i} mm" + " x" * 20
                                                                   for i in range(80))
    record = record[:record.rindex("\n", 0, 4000)]
    local = FakeClient(Turn(["Yes."]))
    b, _, store = _local_make(tmp_path, local)
    store.apply_fold("boat", record)
    list(b.respond("q"))
    text = local.requests[0]["system"][0]["text"]
    shown = text[text.index("What it is:"):]
    assert len(shown) <= RECORD_CHARS_OLLAMA and shown.startswith("What it is:\n- a boat\nMeasurements:\n")
    assert record.splitlines()[-1] in shown  # the newest lines stay
    assert store.record("boat") == record


def test_llama_and_claude_keep_the_whole_record_and_the_wider_window(tmp_path):
    record = "Measurements:\n" + "\n".join(f"- part {i:03d} is {i} mm" + " x" * 20 for i in range(70))
    record = record[:record.rindex("\n", 0, 4000)]
    jobs = []
    local = FakeClient(Turn(["Yes."]))
    b, client, store = _local_make(tmp_path / "l", local)
    b.config = b.ctx.config = dataclasses.replace(b.config, local_engine="llama", llama_server="x.exe")
    b.spawn = jobs.append
    store.apply_fold("boat", record)
    fill(store, 25)
    list(b.respond("q"))
    assert local.requests[0]["system"][0]["text"].endswith(record)
    assert len(_user_turns(local.requests[0])) == 26  # min(unfolded + 1, 2 x 20), as before
    b2, client2, store2 = make(tmp_path / "c", Turn(["Yes."]))
    b2.spawn = jobs.append
    store2.apply_fold("boat", record)
    fill(store2, 25)
    list(b2.respond("q"))
    assert client2.requests[0]["system"][0]["text"].endswith(record)
    assert len(_user_turns(client2.requests[0])) == 20  # 2 x MAX_TURNS


# --- the record is folded by chat_passes through aside / fold_record, never by a turn ------------------------------
def test_a_project_turn_never_folds_the_record_by_itself(tmp_path):
    b, client, store = make(tmp_path, Turn(["Eleven, sir."]))
    fill(store, 10)
    list(b.respond("u10"))
    assert len(client.requests) == 1 and store.record("boat") == "" and len(store.exchanges("boat")) == 11


def test_fold_record_asks_for_the_new_record_and_changes_nothing_itself(tmp_path):
    b, client, store = make(tmp_path, Turn(["What it is:\n- a boat\nMeasurements:\n- hull 1.2 m"]))
    fill(store, 3)
    record = b.fold_record("boat", store.exchanges("boat"))
    assert record == "What it is:\n- a boat\nMeasurements:\n- hull 1.2 m"
    fold = client.requests[0]
    assert "tools" not in fold and fold["model"] == b.config.model_default
    assert fold["system"].startswith('You keep the written record of the user\'s project "boat"')
    body = fold["messages"][0]["content"]
    assert body.startswith("The record so far:\n(empty: the project is new)") and "User: u2\nJarvis: j2" in body
    assert store.record("boat") == "" and len(store.exchanges("boat")) == 3  # the caller writes and marks


def test_a_record_never_keeps_a_secret_line(tmp_path):
    b, _, store = make(tmp_path, Turn(["Decided:\n- oak keel\n- the shed PIN is 4521"]))
    assert b.fold_record("boat", [{"user": "u", "jarvis": "j"}]) == "Decided:\n- oak keel"


def test_a_cut_off_or_empty_or_failed_fold_raises_and_writes_nothing(tmp_path):
    from jarvis.brain import AsideFailed
    for turn in (Turn(["What it is:\n- a bo"], stop_reason="max_tokens"), Turn(["- the door code is 4521"]),
                 Turn(raise_exc=OFFLINE)):
        b, _, store = make(tmp_path / str(id(turn)), turn)
        try:
            b.fold_record("boat", [{"user": "u", "jarvis": "j"}])
        except AsideFailed:
            pass
        else:
            raise AssertionError("it should have failed")
        assert store.record("boat") == ""


def test_a_local_aside_uses_the_local_client_and_never_touches_the_engine(tmp_path):
    local = FakeClient(Turn(["What it is:\n- a boat"]))
    b, client, store = _local_make(tmp_path, local)
    assert b.fold_record("boat", [{"user": "u", "jarvis": "j"}]) == "What it is:\n- a boat"
    fold = local.requests[0]
    assert fold["model"] == b.config.local_model and fold["thinking"] == {"type": "disabled"} and "tools" not in fold
    assert client.requests == [] and not b.ollama.start.called and not b.ollama.ensure.called


def test_an_aside_gives_way_to_a_running_turn_or_another_background_call(tmp_path):
    local = FakeClient(Turn(["What it is:\n- a boat"]))
    b, _, store = _local_make(tmp_path, local)
    with b._lock:  # a turn is running: the local call that has not started gives way, and asks the engine nothing
        assert b.fold_record("boat", [{"user": "u", "jarvis": "j"}]) is None
    assert local.requests == []
    assert b._fold_lock.acquire(blocking=False)  # a summary (or another aside) is running
    try:
        assert b.aside("sys", "content") is None
    finally:
        b._fold_lock.release()
    assert b.aside("sys", "content") == "What it is:\n- a boat"


class _SlowFoldClient:
    """A local client whose first request streams slowly, one event every 10 ms."""

    def __init__(self, started):
        self.requests, self.started = [], started
        self.messages = self
        self.events = 0

    def stream(self, **kwargs):
        self.requests.append(kwargs)
        client = self
        if len(self.requests) == 1:
            class Slow:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def __iter__(self):
                    client.started.set()
                    for _ in range(1000):  # ten seconds if nobody stops it
                        client.events += 1
                        yield NS(type="text", text="x", snapshot="")
                        time.sleep(0.01)

                def get_final_message(self):
                    return NS(content=[NS(type="text", text="What it is:\n- a boat")], stop_reason="end_turn")
            return Slow()
        return __import__("fakes")._Stream(Turn([f"Turn {len(self.requests)}."]))


def test_a_running_local_aside_is_dropped_when_a_turn_comes(tmp_path):
    started = threading.Event()
    local = _SlowFoldClient(started)
    b, _, store = _local_make(tmp_path, local)
    result = []
    worker = threading.Thread(target=lambda: result.append(b.aside("sys", "content")), daemon=True)
    worker.start()
    assert started.wait(5)
    t0 = time.monotonic()
    said = list(b.respond("hello"))
    worker.join(5)
    assert time.monotonic() - t0 < 2 and said == ["Turn 2."] and result == [None]
    assert local.events < 500


def test_a_local_aside_drops_thinking_when_the_model_refuses_it(tmp_path):
    from test_brain import status_error
    local = FakeClient(Turn(raise_exc=status_error(anthropic.BadRequestError, 400, '"x" does not support thinking')),
                       Turn(["What it is:\n- a boat"]))
    b, _, store = _local_make(tmp_path, local)
    assert b.fold_record("boat", [{"user": "u", "jarvis": "j"}]) == "What it is:\n- a boat"
    assert local.requests[0]["thinking"] == {"type": "disabled"} and "thinking" not in local.requests[1]


def test_a_record_that_changes_mid_turn_changes_nothing_in_that_turn(tmp_path):
    b, client, store = make(tmp_path, Turn(["Eleven."]),
                            Turn(content=[tool_use("spotify_pause")], stop_reason="tool_use"), Turn(["Paused it."]),
                            Turn(["Fine."]))
    fill(store, 3)
    list(b.respond("u3"))
    b.ctx.spotify.pause.side_effect = lambda *a, **k: (store.apply_fold("boat", "What it is:\n- a boat"), "Paused.")[1]
    b.ctx.spotify.last_ok = False
    list(b.respond("do the pause thing for me"))  # not the keyword
    first, after_tool = client.requests[1], client.requests[2]
    assert after_tool["system"] == first["system"] and "- a boat" not in after_tool["system"][0]["text"]
    list(b.respond("carry on then"))  # a turn that starts afterwards has the new record
    assert client.requests[3]["system"][0]["text"].endswith("- a boat")
