import json

from jarvis.projects import Projects
from fakes import follow_projects
from jarvis.web.hub import Hub


def test_user_and_reply_reach_clients_and_history(tmp_path):
    hub, got = Hub(tmp_path / "h.jsonl"), []
    hub.add_client(got.append)
    hub.user("what's the weather", "voice")
    rid = hub.reply("Sunny", [], done=False)
    hub.reply("Sunny, sir.", [{"title": "t", "url": "https://x", "kind": "web"}], done=True, reply_id=rid)
    assert [e["type"] for e in got] == ["user", "reply", "reply"]
    assert got[-1]["done"] is True and got[-1]["id"] == rid
    assert [h["text"] for h in hub.history()] == ["what's the weather", "Sunny, sir."]
    assert Hub(tmp_path / "h.jsonl").history()[-1]["links"][0]["url"] == "https://x"  # persisted


def test_failing_client_is_dropped_others_still_get_events():
    hub, got, calls = Hub(None), [], []

    def broken(e):
        calls.append(e)
        raise RuntimeError("gone")

    hub.add_client(broken)
    hub.add_client(got.append)
    hub.state("listening")
    hub.state("listening")
    hub.state("idle")
    assert [e["state"] for e in got] == ["listening", "idle"]
    assert len(calls) == 1  # dropped after its first failure


def test_remove_client():
    hub, got = Hub(None), []
    remove = hub.add_client(got.append)
    remove()
    hub.state("thinking")
    assert got == []



def test_corrupt_history_line_skipped(tmp_path):
    p = tmp_path / "h.jsonl"
    p.write_text('{"id":"1","role":"user","text":"ok","source":"voice","time":1}\nnot json\n', encoding="utf-8")
    assert [h["text"] for h in Hub(p).history()] == ["ok"]


def test_publish_passes_other_events():
    hub, got = Hub(None), []
    hub.add_client(got.append)
    hub.publish({"type": "level", "level": 0.4})
    assert got == [{"type": "level", "level": 0.4}]


def test_unreadable_history_file_starts_empty(tmp_path):
    p = tmp_path / "h.jsonl"
    p.write_bytes(b"\xff\xfe\x00garbage\x80\x81")
    assert Hub(p).history() == []


# --- saving ---------------------------------------------------------------------------------------
def test_a_save_is_on_the_disk_before_it_replaces_the_file(tmp_path, monkeypatch):
    import os
    calls, fsync, replace = [], os.fsync, os.replace

    def synced(fd):
        calls.append(("fsync", os.fstat(fd).st_size))  # the size by then: everything was flushed first
        fsync(fd)

    def replaced(src, dst):
        calls.append(("replace", os.path.basename(dst)))
        replace(src, dst)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", replaced)
    p = tmp_path / "h.jsonl"
    Hub(p).user("what's the weather", "voice")
    assert calls == [("fsync", p.stat().st_size), ("replace", "h.jsonl")]
    assert [h["text"] for h in Hub(p).history()] == ["what's the weather"]


def test_a_failed_save_keeps_the_old_history(tmp_path, monkeypatch, caplog):
    p = tmp_path / "h.jsonl"
    hub, got = Hub(p), []
    hub.add_client(got.append)
    hub.user("first", "voice")
    before = p.read_bytes()

    def fail(src, dst):
        raise OSError("disk trouble")

    monkeypatch.setattr("os.replace", fail)
    hub.user("second", "voice")  # told to the pages all the same
    assert p.read_bytes() == before
    assert [e["text"] for e in got] == ["first", "second"]
    assert "could not save interface history" in caplog.text


def test_saves_from_two_threads_take_turns(tmp_path, monkeypatch, caplog):
    import os
    import threading
    import time
    fsync = os.fsync

    def slow(fd):
        time.sleep(0.05)  # long enough for the other thread to get in the way, if it can
        fsync(fd)

    monkeypatch.setattr(os, "fsync", slow)
    p = tmp_path / "h.jsonl"
    hub = Hub(p)
    threads = [threading.Thread(target=hub.user, args=(text, "voice")) for text in ("one", "two")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(h["text"] for h in Hub(p).history()) == ["one", "two"]
    assert "could not save" not in caplog.text


# --- text that can't be written as UTF-8 ------------------------------------------------------------
def test_half_an_emoji_does_not_break_the_chat(tmp_path):
    import json
    p = tmp_path / "h.jsonl"
    hub, got = Hub(p), []
    hub.add_client(got.append)
    hub.user("ok", "voice")
    hub.user("caf\ud83d", "typed")  # a paste cut in the middle of an emoji: a lone surrogate
    hub.reply("You said caf\ud83d, sir.", [], done=True)
    hub.user("next", "voice")
    assert [(e["type"], e["text"]) for e in got] == [("user", "ok"), ("user", "caf?"),
                                                    ("reply", "You said caf?, sir."), ("user", "next")]
    json.dumps(hub.history(), ensure_ascii=False).encode("utf-8")  # a page that connects now can be sent it
    assert [h["text"] for h in Hub(p).history()] == ["ok", "caf?", "You said caf?, sir.", "next"]


def test_a_save_that_cant_be_written_does_not_stop_the_event(tmp_path, caplog, monkeypatch):
    p = tmp_path / "h.jsonl"
    hub, got = Hub(p), []
    hub.add_client(got.append)
    hub.user("ok", "voice")
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    hub.reply("Here, sir.", [{"title": "a link", "url": "https://x", "kind": "web"}], done=True)
    assert [e["type"] for e in got] == ["user", "reply"]
    assert [h["text"] for h in Hub(p).history()] == ["ok"]  # the file from before is still there
    assert "could not save interface history" in caplog.text


def test_half_an_emoji_in_a_link_does_not_stop_the_history_being_saved(tmp_path, caplog):
    import json
    p = tmp_path / "h.jsonl"
    hub, got = Hub(p), []
    hub.add_client(got.append)
    hub.reply("Here, sir.", [{"title": "half \ud83d", "url": "https://x/\ud83d", "kind": "web"}], done=True)
    assert got[0]["links"] == [{"title": "half ?", "url": "https://x/?", "kind": "web"}]
    json.dumps(got[0], ensure_ascii=False).encode("utf-8")
    assert [h["links"][0]["title"] for h in Hub(p).history()] == ["half ?"]
    assert "could not save" not in caplog.text


def test_user_entry_marks_a_picture(tmp_path):
    hub = Hub(tmp_path / "history.json")
    seen = []
    hub.add_client(seen.append)
    hub.user("what plant is this?", "typed", picture=True)
    hub.user("and the weather?", "typed")
    assert seen[0]["picture"] is True and "picture" not in seen[1]
    assert [e.get("picture") for e in Hub(tmp_path / "history.json").history()] == [True, None]


def test_switch_swaps_the_log_and_says_which_project(tmp_path):
    hub, got = Hub(tmp_path / "general.jsonl"), []
    hub.add_client(got.append)
    hub.user("general q", "typed"); hub.reply("general a", [], done=True)
    hub.user("open project boat", "voice")
    hub.switch(tmp_path / "boat.jsonl", "boat")
    assert [e["text"] for e in hub.history()] == ["open project boat"]
    assert [e["text"] for e in Hub(tmp_path / "general.jsonl").history()] == ["general q", "general a"]
    assert got[-1]["type"] == "history" and got[-1]["project"] == "boat"
    hub.reply("Made a new project called boat, sir.", [], done=True)
    hub.switch(tmp_path / "general.jsonl", None)
    assert "project" not in got[-1] and [e["text"] for e in got[-1]["items"]] == ["general q", "general a"]
    assert [e["text"] for e in Hub(tmp_path / "boat.jsonl").history()] == [
        "open project boat", "Made a new project called boat, sir."]



def test_follow_projects(tmp_path):
    store = Projects(tmp_path); hub = Hub(tmp_path / "history.jsonl")
    follow_projects(hub, store, tmp_path / "history.jsonl")
    store.open("boat")
    assert hub.project == "boat" and hub.path == store.history_path("boat")
    store.close()
    assert hub.project is None and hub.path == tmp_path / "history.jsonl"


def _texts(path):
    return [e["text"] for e in Hub(path).history()]


def test_a_turn_that_opens_a_project_takes_its_unfinished_reply_along(tmp_path):
    general, boat = tmp_path / "general.jsonl", tmp_path / "boat.jsonl"
    hub, got = Hub(general), []
    hub.user("general q", "typed"); hub.reply("general a", [], done=True)
    hub.user("open project boat", "voice")
    rid = hub.reply("One moment, sir.", [], done=False)  # said before the tool runs
    hub.add_client(got.append)
    hub.switch(boat, "boat")  # the tool opened the project, during this very turn
    assert [e["text"] for e in hub.history()] == ["open project boat", "One moment, sir."]
    assert [e["text"] for e in got[-1]["items"]] == ["open project boat", "One moment, sir."]
    assert _texts(general) == ["general q", "general a"]  # no question left without an answer, no half reply
    assert hub.reply("Made a new project called boat, sir.", [], done=True, reply_id=rid) == rid
    assert [e["text"] for e in hub.history()] == ["open project boat", "Made a new project called boat, sir."]
    assert [e["id"] for e in Hub(boat).history()][-1] == rid  # the same entry, completed
    assert _texts(boat) == ["open project boat", "Made a new project called boat, sir."]
    assert _texts(general) == ["general q", "general a"]


def test_a_finished_turn_does_not_move_with_a_later_switch(tmp_path):
    hub = Hub(tmp_path / "general.jsonl")
    hub.user("q", "typed"); hub.reply("a", [], done=True)
    hub.switch(tmp_path / "boat.jsonl", "boat")
    assert hub.history() == [] and _texts(tmp_path / "general.jsonl") == ["q", "a"]


def test_a_reply_belongs_to_the_log_its_question_was_asked_in(tmp_path):
    boat, gear = tmp_path / "boat.jsonl", tmp_path / "gear.jsonl"
    hub, got = Hub(boat, project="boat"), []
    hub.user("how long is the hull", "typed")
    rid = hub.reply("It is", [], done=False)
    hub.add_client(got.append)
    hub.switch(gear, "gearbox", turn=False)  # the user picked gearbox from the list meanwhile
    assert hub.history() == []
    got.clear()
    hub.reply("It is three metres, sir.", [], done=False, reply_id=rid)
    hub.reply("It is three metres, sir.", [{"title": "t", "url": "https://x", "kind": "web"}], done=True,
              reply_id=rid)
    assert got == [] and hub.history() == []  # not shown in gearbox's chat
    assert not gear.exists() or _texts(gear) == []  # nor saved in its file
    assert _texts(boat) == ["how long is the hull", "It is three metres, sir."]
    assert Hub(boat).history()[-1]["links"][0]["url"] == "https://x"
    hub.switch(boat, "boat", turn=False)  # back again: the whole question and answer are there
    assert [e["text"] for e in hub.history()] == ["how long is the hull", "It is three metres, sir."]
    assert len({e["id"] for e in hub.history()}) == 2


def test_a_question_without_any_reply_yet_stays_where_it_was_asked(tmp_path):
    boat, gear = tmp_path / "boat.jsonl", tmp_path / "gear.jsonl"
    hub = Hub(boat, project="boat")
    hub.user("how long is the hull", "typed")
    hub.switch(gear, "gearbox", turn=False)
    hub.reply("Three metres, sir.", [], done=True)  # the first reply of that turn: no id yet
    assert hub.history() == []
    assert _texts(boat) == ["how long is the hull", "Three metres, sir."]


def test_going_back_while_the_reply_is_still_coming_shows_it_so_far_and_completes_it(tmp_path):
    boat, gear = tmp_path / "boat.jsonl", tmp_path / "gear.jsonl"
    hub = Hub(boat, project="boat")
    hub.user("how long is the hull", "typed")
    rid = hub.reply("It is", [], done=False)
    hub.switch(gear, "gearbox", turn=False)
    hub.switch(boat, "boat", turn=False)
    assert [e["text"] for e in hub.history()] == ["how long is the hull", "It is"]
    hub.reply("It is three metres, sir.", [], done=True, reply_id=rid)
    assert [e["text"] for e in hub.history()] == ["how long is the hull", "It is three metres, sir."]
    assert _texts(boat) == ["how long is the hull", "It is three metres, sir."]


def test_a_reply_that_finishes_away_is_not_lost_when_the_file_already_has_other_turns(tmp_path):
    boat, gear = tmp_path / "boat.jsonl", tmp_path / "gear.jsonl"
    hub = Hub(boat, project="boat")
    hub.user("one", "typed"); hub.reply("first", [], done=True)
    hub.user("two", "typed")
    rid = hub.reply("sec", [], done=False)
    hub.switch(gear, "gearbox", turn=False)
    hub.user("g", "typed"); hub.reply("g answer", [], done=True)
    hub.reply("second", [], done=True, reply_id=rid)
    assert _texts(boat) == ["one", "first", "two", "second"]
    assert _texts(gear) == ["g", "g answer"]


def test_follow_projects_moves_the_turn_unless_the_page_asked(tmp_path):
    from jarvis.web.hub import from_page
    store = Projects(tmp_path); general = tmp_path / "history.jsonl"; hub = Hub(general)
    follow_projects(hub, store, general)
    hub.user("open project boat", "voice"); rid = hub.reply("One moment, sir.", [], done=False)
    store.open("boat")
    assert [e["text"] for e in hub.history()] == ["open project boat", "One moment, sir."]
    hub.reply("Opened.", [], done=True, reply_id=rid)
    hub.user("long question", "typed"); rid = hub.reply("so", [], done=False)
    with from_page():
        store.open("gearbox")
    assert hub.project == "gearbox" and hub.history() == []
    hub.reply("so there.", [], done=True, reply_id=rid)
    assert hub.history() == []
    assert _texts(store.history_path("boat"))[-2:] == ["long question", "so there."]


def test_a_running_save_of_the_old_log_cannot_write_to_the_new_path(tmp_path, monkeypatch):
    import os
    import threading
    boat, gear = tmp_path / "boat.jsonl", tmp_path / "gear.jsonl"
    hub = Hub(boat, project="boat")
    in_save, go = threading.Event(), threading.Event()
    fsync = os.fsync

    def slow(fd):
        in_save.set()
        go.wait(5)
        fsync(fd)

    monkeypatch.setattr(os, "fsync", slow)
    saver = threading.Thread(target=hub.user, args=("boat q", "typed"))
    saver.start()
    assert in_save.wait(5)
    switcher = threading.Thread(target=hub.switch, args=(gear, "gearbox"), kwargs={"turn": False})
    switcher.start()
    go.set()
    saver.join(); switcher.join()
    assert _texts(boat) == ["boat q"] and not gear.exists() or _texts(gear) == []


def test_follow_projects_goes_to_what_is_open_now_even_when_told_out_of_order(tmp_path):
    store = Projects(tmp_path); general = tmp_path / "history.jsonl"; hub = Hub(general)
    store.open("gearbox")
    follow_projects(hub, store, general)
    store.open("boat")  # a voice open and a click: boat is the last one in the store
    store._notify("gearbox")  # ...but the news of the earlier open arrives after it
    assert hub.project == "boat" and hub.path == store.history_path("boat")
    store.close()
    store._notify("boat")
    assert hub.project is None and hub.path == general


def test_notes_go_into_the_log_on_show_or_into_another_log_and_can_change(tmp_path):
    shown, other = tmp_path / "a" / "history.jsonl", tmp_path / "b" / "history.jsonl"
    hub, got = Hub(shown), []
    hub.user("hi", "typed")
    other.parent.mkdir()
    hub.add_client(got.append)
    note = {"id": "n1", "role": "note", "kind": "remembered", "text": "Remembered: x", "undone": False, "time": 1.0}
    hub.add_note(shown, None, dict(note))
    assert got[-1] == {"type": "note", **note} and [e["text"] for e in _items(shown)] == ["hi", "Remembered: x"]
    hub.add_note(other, None, dict(note, id="n2"))
    assert [e["id"] for e in _items(other)] == ["n2"] and len(got) == 1  # the page is told nothing
    assert hub.update_note(other, "n2", {"undone": True})["undone"] is True and _items(other)[0]["undone"] is True
    assert hub.update_note(shown, "n1", {"undone": True})["undone"] is True and got[-1]["undone"] is True
    assert hub.update_note(shown, "nope", {"undone": True}) is None and hub.note(other, "n2")["undone"] is True
    gone = tmp_path / "gone" / "history.jsonl"  # a deleted chat's folder is never made again
    hub.add_note(gone, None, dict(note, id="n3"))
    assert not gone.parent.exists()


def _items(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
