"""Fixes after the review of the chats and memory branch: the setting off, cheap switches, project lists."""
from pathlib import Path

from jarvis import chats as chats_module
from jarvis.chat_passes import QUIET_S
from jarvis.chats import Chats

from test_memory_pass import ADD_MARI, build, talk
from test_chat_passes import stores


def turn_on(passes, chats):
    passes.remember_on = chats.memory_on = lambda: True


def test_chats_made_while_memory_is_off_are_marked_when_left_and_never_mined_later(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI, remember=False)
    chat_id = talk(chats, hub, 2)
    chats.start_new(None)  # left while the setting is off
    passes.run_pending()
    assert chats.meta(chat_id)["memory_done_upto"] == 2
    assert chat_id not in chats.unprocessed()
    turn_on(passes, chats)  # turned on again
    passes.catch_up()
    assert passes.run_pending() == 0 and client.requests == [] and memory.items() == []


def test_chats_made_while_off_and_never_left_are_marked_at_the_next_start(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI, remember=False)
    chat_id = talk(chats, hub, 3)
    assert chat_id not in chats.unprocessed()  # unprocessed() honours the setting
    passes.catch_up()
    assert chats.meta(chat_id)["memory_done_upto"] == 3
    turn_on(passes, chats)
    passes.catch_up()
    assert passes.run_pending() == 0 and client.requests == []


def test_a_quiet_chat_made_while_off_is_marked_by_the_tick(tmp_path):
    passes, chats, service, memory, client, now, hub = build(tmp_path, ADD_MARI, remember=False)
    chat_id = talk(chats, hub, 1)
    now[0] += QUIET_S + 1
    passes.tick()
    passes.run_pending()
    assert chats.meta(chat_id)["memory_done_upto"] == 1


def test_a_project_lists_its_sub_chats_however_many_newer_general_chats_there_are(tmp_path):
    clock = [1_800_000_000.0]
    store, chats = stores(tmp_path, lambda: clock[0])
    store.open("boat")
    sub = chats.current().id
    chats.before_user("hull?")
    chats.add_exchange(sub, "hull?", "1.2 m.")
    store.close()
    for i in range(chats_module.RECENT + 5):
        clock[0] += 10
        chats.start_new(None)
        chats.before_user(f"general {i}")
        chats.add_exchange(chats.current().id, f"general {i}", "ok")
        hist = chats.history_path(chats.current().id)
        hist.write_text('{"id":"x","role":"user","text":"hi"}\n', encoding="utf-8")
    assert [r["id"] for r in chats.listing("boat")["items"]] == [sub]


def _say(chats, text, clock=None):
    chats.before_user(text)
    chat_id = chats.current().id
    chats.add_exchange(chat_id, text, "ok")
    chats.history_path(chat_id).write_text('{"id":"x","role":"user","text":"%s"}\n' % text, encoding="utf-8")
    chats.mark(chat_id, "memory_done_upto", 1)
    return chat_id


def test_switching_chats_does_not_reopen_every_chats_files(tmp_path, monkeypatch):
    clock = [1_800_000_000.0]
    store, chats = stores(tmp_path, lambda: clock[0])
    ids = []
    for i in range(6):
        clock[0] += 10
        ids.append(_say(chats, f"chat {i}"))
        chats.start_new(None)
    store.open("boat")
    _say(chats, "hull")
    store.close()
    clock[0] += 10
    ids.append(_say(chats, "last"))
    opened = []
    real_lines, real_text = chats_module._read_lines, Path.read_text
    monkeypatch.setattr(chats_module, "_read_lines", lambda p, *a, **k: (opened.append(Path(p)), real_lines(p, *a, **k))[1])
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (opened.append(self), real_text(self, *a, **k))[1])
    chats.start_new(None)
    chats.open(ids[0])
    chats.start_new(None)
    chats.open(ids[3])
    assert [p for p in opened if p.name in ("exchanges.jsonl", "history.jsonl")] == []


def test_archiving_runs_at_the_first_switch_and_again_when_more_than_50_chats_are_recent(tmp_path):
    clock = [1_800_000_000.0]
    store, chats = stores(tmp_path, lambda: clock[0])
    ids = []
    for i in range(53):
        clock[0] += 10
        ids.append(_say(chats, f"chat {i}"))
        chats.start_new(None)
    archive = chats.root / "archive"
    assert archive.is_dir() and sum(1 for _ in archive.rglob("chat.json")) == 3
    clock[0] += 10
    ids.append(_say(chats, "one more"))
    chats.start_new(None)  # 51 recent plus one: more than 50, so they are looked at again
    assert sum(1 for _ in archive.rglob("chat.json")) == 4
