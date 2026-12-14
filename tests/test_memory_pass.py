import json
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn
from jarvis import memory_pass
from jarvis.brain import Brain
from jarvis.chat_passes import QUIET_S, Passes
from jarvis.chats import Chats
from jarvis.config import Config
from jarvis.memory import FULL, MAX_ITEMS, Memory
from jarvis.memory_pass import PROMPT, apply_ops, parse_ops, pass_input
from jarvis.projects import Projects
from jarvis.tools.registry import ToolContext
from jarvis.web.hub import Hub, follow_chats
from jarvis.web.service import JarvisService


def test_parse_ops_takes_the_array_out_of_prose_and_fences():
    assert parse_ops('Sure!\n```json\n[{"op": "add", "text": "I live in Tartu"}]\n```') == [
        {"op": "add", "text": "I live in Tartu"}]
    assert parse_ops("[]") == [] and parse_ops('[{"op": "delete", "id": "x"}, {"op": "add"}]') == []
    assert parse_ops('Note [1]: [{"op": "replace", "id": "a1", "text": "x y"}]') == [
        {"op": "replace", "id": "a1", "text": "x y"}]
    with pytest.raises(ValueError):
        parse_ops("I found nothing worth keeping.")
    with pytest.raises(ValueError):
        parse_ops('{"op": "add", "text": "an object, not an array"}')


def test_apply_ops_keeps_the_rules(tmp_path):
    m = Memory(tmp_path / "m.json")
    old = m.add("I live in Tallinn", source="auto")  # only a memory Jarvis made himself may be replaced
    saved = apply_ops(m, [{"op": "replace", "id": old.id, "text": "I live in Tartu"},
                          {"op": "replace", "id": "nope", "text": "x y z"},
                          {"op": "add", "text": "my door code is 4521"}, {"op": "add", "text": "i live in tartu"},
                          {"op": "add", "text": "z" * 201}, {"op": "add", "text": "My sister is Mari"}])
    assert [(s.text, s.old_text) for s in saved] == [("I live in Tartu", "I live in Tallinn"),
                                                     ("My sister is Mari", None)]
    assert {f.source for f in m.items()} == {"auto"}
    assert saved[0].fact_id == old.id


def test_memory_holds_300_and_says_so_past_that(tmp_path):
    m = Memory(tmp_path / "m.json")
    for i in range(300):
        m.add(f"fact number {i}")
    assert MAX_ITEMS == 300
    with pytest.raises(ValueError, match="300"):
        m.add("one too many")
    assert apply_ops(m, [{"op": "add", "text": "and another one"}]) == [] and len(m.items()) == 300
    assert str(MAX_ITEMS) in FULL


def test_the_memory_view_snapshot_carries_source(tmp_path):
    m = Memory(tmp_path / "m.json")
    m.add("x", source="auto")
    m.add("y")
    assert [i["source"] for i in m.snapshot()["items"]] == ["", "auto"]
    assert Memory(tmp_path / "m.json").snapshot()["items"][1]["source"] == "auto"  # saved and loaded


def test_an_old_memory_file_without_source_loads(tmp_path):
    (tmp_path / "m.json").write_text(json.dumps({"items": [{"id": "a", "text": "old fact", "created": 1.0}]}))
    assert Memory(tmp_path / "m.json").items()[0].source == ""


def test_replace_keeps_id_and_day_and_marks_it_automatic(tmp_path):
    m = Memory(tmp_path / "m.json", clock=lambda: 5.0)
    f = m.add("I live in Tallinn")
    new, old = m.replace(f.id, "I live in Tartu")
    assert (new.id, new.created, new.source, new.text) == (f.id, 5.0, "auto", "I live in Tartu")
    assert old.text == "I live in Tallinn" and m.replace("nope", "x y") is None
    with pytest.raises(ValueError):
        m.replace(f.id, "my pin code is 4521")


def test_pass_input_lists_the_memories_with_ids_and_the_exchanges(tmp_path):
    m = Memory(tmp_path / "m.json")
    f = m.add("I like jazz")
    text = pass_input(m.items(), [{"user": "hi", "jarvis": "Hello."}], "boat")
    assert f"[{f.id}] I like jazz" in text and "User: hi\nJarvis (context only, not a source of facts): Hello." in text and '"boat"' in text
    assert "(none yet)" in pass_input([], [], None)


# --- the pass in the app's wiring ------------------------------------------------------------------------------

def build(tmp_path, *turns, mode="api", local=None, remember=True, with_project=False):
    now = [1_800_000_000.0]
    clk = lambda: now[0]  # noqa: E731
    projects = Projects(tmp_path, clock=clk)
    chats = Chats(tmp_path, clock=clk, projects=projects)
    chats.follow_projects(projects)
    hub = Hub(chats.history_path(chats.current().id), project=None, chat=chats.current().id)
    follow_chats(hub, chats)
    memory = Memory(tmp_path / "memory.json", clock=clk)
    config = Config(data_dir=tmp_path, home_city="Tallinn", brain_mode=mode, auto_memory=remember)
    service = JarvisService(hub, None, MagicMock(), config, tmp_path / "config.toml", memory=memory, chats=chats,
                            projects=projects, recycle=lambda p: None)
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=config, memory=memory, chats=chats, projects=projects)
    brain = Brain(client, config, ctx, clock=clk, local_client=local, spawn=lambda job: job())
    passes = Passes(brain, chats, projects=projects, memory=memory, remember_on=lambda: config.auto_memory,
                    on_remembered=service.remembered, clock=clk)
    chats.add_listener(passes.on_switch)
    return passes, chats, service, memory, client, now, hub


def talk(chats, hub, n):
    chat_id = chats.current().id
    for i in range(n):
        chats.before_user(f"q{i}")
        hub.user(f"q{i}", "typed")
        hub.reply(f"a{i}", [], done=True)
        chats.add_exchange(chat_id, f"q{i}", f"a{i}")
    return chat_id


ADD_MARI = Turn(['[{"op": "add", "text": "My sister is Mari"}]'])


def test_a_quiet_chat_gets_one_pass_and_its_facts_show_in_it_with_undo(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI)
    chat_id = talk(chats, hub, 2)
    now[0] += QUIET_S + 1
    passes.tick()
    assert passes.run_pending() == 1
    request = client.requests[0]
    assert request["system"] == PROMPT and request["model"] == "claude-haiku-5-5"
    assert "tools" not in request
    assert [(f.text, f.source) for f in memory.items()] == [("My sister is Mari", "auto")]
    notes = [e for e in hub.history() if e.get("role") == "note"]
    assert [n["text"] for n in notes] == ["Remembered: My sister is Mari"] and notes[0]["undone"] is False
    assert chats.meta(chat_id)["memory_done_upto"] == 2
    passes.tick()
    assert passes.run_pending() == 0  # once
    service.undo_remembered(chat_id, notes[0]["id"])
    assert memory.items() == []
    assert [e for e in hub.history() if e.get("role") == "note"][0]["undone"] is True
    with pytest.raises(ValueError, match="already undone"):
        service.undo_remembered(chat_id, notes[0]["id"])


def test_a_note_goes_into_the_chat_even_when_the_page_shows_another(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI)
    chat_id = talk(chats, hub, 1)
    chats.start_new(None)  # left: the page shows a new chat
    assert passes.run_pending() == 1
    lines = [json.loads(x) for x in chats.history_path(chat_id).read_text(encoding="utf-8").splitlines()]
    assert lines[-1]["role"] == "note" and lines[-1]["text"] == "Remembered: My sister is Mari"
    assert [e for e in hub.history() if e.get("role") == "note"] == []
    service.undo_remembered(chat_id, lines[-1]["id"])
    assert json.loads(chats.history_path(chat_id).read_text(encoding="utf-8").splitlines()[-1])["undone"] is True


def test_undo_of_a_replacement_restores_the_old_text(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path)
    old = memory.add("I live in Tallinn", source="auto")
    client.turns.append(Turn([json.dumps([{"op": "replace", "id": old.id, "text": "I live in Tartu"}])]))
    chat_id = talk(chats, hub, 1)
    chats.start_new(None)
    assert passes.run_pending() == 1
    assert "I live in Tartu" in [f.text for f in memory.items()]
    assert f"[{old.id}] I live in Tallinn" in client.requests[0]["messages"][0]["content"]
    note = [e for e in chats.page(chat_id, None)[0] if e.get("role") == "note"][0]
    service.undo_remembered(chat_id, note["id"])
    assert [(f.id, f.text) for f in memory.items()] == [(old.id, "I live in Tallinn")]


def test_an_unusable_answer_saves_nothing_and_marks_nothing(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, Turn(["I found nothing worth keeping."]))
    chat_id = talk(chats, hub, 2)
    chats.start_new(None)
    assert passes.run_pending() == 0
    assert memory.items() == [] and chats.meta(chat_id)["memory_done_upto"] == 0


def test_an_empty_array_marks_the_chat_done_without_a_note(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, Turn(["[]"]))
    chat_id = talk(chats, hub, 2)
    chats.start_new(None)
    passes.run_pending()
    assert chats.meta(chat_id)["memory_done_upto"] == 2 and memory.items() == []
    assert [e for e in chats.page(chat_id, None)[0] if e.get("role") == "note"] == []


def test_the_setting_off_means_no_memory_pass_but_the_record_fold_still_runs(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, Turn(["What it is:\n- a boat"]),
                                                             remember=False)
    passes.projects.open("boat")
    chat_id = talk(chats, hub, 1)
    chats.start_new(None)
    assert passes.run_pending() == 1
    assert len(client.requests) == 1 and client.requests[0]["system"].startswith("You keep the written record")
    # off: the chat is marked as not for the memory pass (never mined later), the record fold ran
    assert chats.meta(chat_id)["memory_done_upto"] == 1 and chats.meta(chat_id)["record_done_upto"] == 1


def test_a_chat_in_a_project_gets_the_memory_pass_first_then_the_record_fold(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI, Turn(["What it is:\n- a boat"]))
    passes.projects.open("boat")
    chat_id = talk(chats, hub, 1)
    chats.start_new(None)
    assert passes.run_pending() == 1
    assert client.requests[0]["system"] == PROMPT and client.requests[1]["system"].startswith("You keep")
    meta = chats.meta(chat_id)
    assert (meta["memory_done_upto"], meta["record_done_upto"]) == (1, 1)


def test_a_local_pass_gives_way_to_a_turn(tmp_path):
    local = FakeClient(ADD_MARI)
    passes, chats, service, memory, client, now, hub = build(tmp_path, mode="local", local=local)
    chat_id = talk(chats, hub, 1)
    chats.start_new(None)
    with passes.brain._lock:  # a turn is running
        assert passes.run_pending() == 0
    assert local.requests == [] and chats.meta(chat_id)["memory_done_upto"] == 0
    passes.tick()
    assert passes.run_pending() == 1 and chats.meta(chat_id)["memory_done_upto"] == 1
    assert local.requests[0]["model"] == passes.brain.config.local_model


def test_only_the_newest_200_exchanges_are_sent_and_all_are_marked(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, Turn(["[]"]))
    chat_id = chats.current().id
    chats.before_user("q0")
    for i in range(230):
        chats.add_exchange(chat_id, f"q{i}", f"a{i}")
    chats.start_new(None)
    assert passes.run_pending() == 1
    body = client.requests[0]["messages"][0]["content"]
    assert "User: q229" in body and "User: q30\n" in body and "User: q29\n" not in body
    assert chats.meta(chat_id)["memory_done_upto"] == 230


def test_the_memory_prompt_text_is_exact():
    assert PROMPT.startswith("You pick what Jarvis, a voice assistant, should remember about the user")
    assert PROMPT.endswith("under 200 characters.") and memory_pass.MAX_EXCHANGES == 200
