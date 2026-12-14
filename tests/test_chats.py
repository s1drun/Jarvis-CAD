import json

import pytest

from jarvis.chats import (QUIET_NEW_CHAT_S, Chats, is_new_chat_phrase, made_by_page, from_page, new_id,
                          title_from)
from jarvis.projects import Projects


def test_a_new_chat_is_not_saved_until_the_user_says_something(tmp_path):
    c = Chats(tmp_path, clock=lambda: 1_800_000_000.0)
    info = c.start_new(None)
    assert not info.saved and c.folder(info.id) is None and not (tmp_path / "chats" / info.id).exists()
    assert c.before_user("What's the weather in Tartu?") is False
    meta = c.meta(c.current().id)
    assert meta["title"] == "What's the weather in Tartu?" and meta["project"] is None
    assert c.current().saved and (c.root / info.id / "chat.json").exists()


def test_a_picture_only_chat_is_titled_picture(tmp_path):
    c = Chats(tmp_path)
    c.before_user("")
    assert c.meta(c.current().id)["title"] == "Picture"


def test_ids_sort_by_age():
    assert new_id(1_800_000_000.0) < new_id(1_800_000_060.0)


def test_title_is_the_first_message_cut_to_60_whole_characters():
    assert title_from("x" * 5000) == "x" * 59 + "…" and len(title_from("😀" * 80)) == 60
    assert title_from("half \ud83d emoji") == "half ? emoji" and title_from("   ") == ""


def test_the_new_chat_phrase():
    for said in ("new chat", "New chat.", "start a new chat", "Jarvis, new chat!", "start new chat"):
        assert is_new_chat_phrase(said)
    for said in ("a new chat app", "what is a new chat", "new chats"):
        assert not is_new_chat_phrase(said)


def test_from_page_is_per_block():
    assert not made_by_page()
    with from_page():
        assert made_by_page()
    assert not made_by_page()


def test_saying_new_chat_starts_one_and_is_not_logged(tmp_path):
    c = Chats(tmp_path); first = c.start_new(None); c.before_user("hello"); c.add_exchange(first.id, "hello", "Hi.")
    seen = []; c.add_listener(lambda old, new, by_turn: seen.append((old.id, new.id, by_turn)))
    assert c.before_user("new chat") is True
    assert c.current().id != first.id and not c.current().saved and seen == [(first.id, c.current().id, False)]


def test_three_hours_of_quiet_starts_a_new_chat_in_the_same_project(tmp_path):
    now = [1_800_000_000.0]; store = Projects(tmp_path); store.open("boat")
    c = Chats(tmp_path, clock=lambda: now[0], projects=store); first = c.start_new("boat")
    c.before_user("u1"); c.add_exchange(first.id, "u1", "j1")
    assert c.folder(first.id) == store.folder("boat") / "chats" / first.id
    now[0] += QUIET_NEW_CHAT_S - 1; c.before_user("u2"); assert c.current().id == first.id
    c.add_exchange(first.id, "u2", "j2"); now[0] += QUIET_NEW_CHAT_S + 1; c.before_user("u3")
    assert c.current().id != first.id and c.current().project == "boat"


def test_exchanges_are_kept_and_marks_never_go_down(tmp_path):
    c = Chats(tmp_path); i = c.start_new(None).id; c.before_user("u0")
    assert [c.add_exchange(i, f"u{n}", f"j{n}") for n in range(3)] == [1, 2, 3]
    c.mark(i, "memory_done_upto", 2); c.mark(i, "memory_done_upto", 1)
    assert c.meta(i)["memory_done_upto"] == 2 and len(c.exchanges(i)) == 3 and i in c.dirty()
    assert c.unprocessed() == [i]


def test_a_summary_is_written_and_marked_without_deleting_exchanges(tmp_path):
    c = Chats(tmp_path); i = c.start_new(None).id; c.before_user("u")
    for n in range(4): c.add_exchange(i, f"u{n}", f"j{n}")
    v = c.version; c.apply_summary(i, "- talked about boats", 3)
    assert c.summary(i) == "- talked about boats" and c.meta(i)["summary_done_upto"] == 3
    assert len(c.exchanges(i)) == 4 and c.version == v + 1


def test_a_damaged_chat_json_is_rebuilt_from_the_page_log(tmp_path):
    c = Chats(tmp_path); i = c.start_new(None).id; c.before_user("first words")
    (c.root / i / "history.jsonl").write_text(
        '{"id":"a","role":"user","text":"first words","time":5}\n{"id":"b","role":"jarvis","text":"ok","time":6}', "utf-8")
    (c.root / i / "chat.json").write_text("{not json", "utf-8")
    meta = Chats(tmp_path).meta(i)
    assert meta["title"] == "first words" and meta["created"] == 5 and meta["memory_done_upto"] == 0
    assert json.loads((c.root / i / "chat.json").read_text("utf-8"))["title"] == "first words"


def test_an_exchange_after_a_cut_off_line_goes_on_its_own_line(tmp_path):
    c = Chats(tmp_path); i = c.start_new(None).id; c.before_user("u"); c.add_exchange(i, "u", "j")
    with open(c.root / i / "exchanges.jsonl", "ab") as f: f.write(b'{"id":"half')
    c.add_exchange(i, "u2", "j2")
    assert [e["user"] for e in c.exchanges(i)] == ["u", "u2"]


def test_landed_follows_switches_made_by_a_turn(tmp_path):
    c = Chats(tmp_path); a = c.start_new(None).id; c.before_user("open boat")
    b = c.start_new(None, by_turn=True).id; d = c.start_new(None).id
    assert c.landed(a) == b and c.landed(b) == b and c.landed(d) == d


def test_a_switch_from_the_page_is_never_by_turn(tmp_path):
    c = Chats(tmp_path); a = c.start_new(None).id; seen = []
    c.add_listener(lambda old, new, by_turn: seen.append(by_turn))
    with from_page():
        c.start_new(None, by_turn=True)
    assert seen == [False] and c.landed(a) == a


def test_paging_the_page_log(tmp_path):
    c = Chats(tmp_path); i = c.start_new(None).id; c.before_user("u")
    lines = [{"id": f"e{n}", "role": "user", "text": str(n), "time": n} for n in range(450)]
    (c.root / i / "history.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines), "utf-8")
    items, more = c.page(i, before="e250")
    assert [e["id"] for e in items] == [f"e{n}" for n in range(50, 250)] and more is True
    items, more = c.page(i, before="e50")
    assert len(items) == 50 and more is False
    items, more = c.page(i, before=None)
    assert items[-1]["id"] == "e449" and len(items) == 200 and more is True


def test_a_deleted_project_chat_takes_no_more_exchanges(tmp_path):
    store = Projects(tmp_path); store.open("boat")
    c = Chats(tmp_path, projects=store); i = c.start_new("boat").id; c.before_user("u")
    import shutil; shutil.rmtree(store.folder("boat"))
    assert c.add_exchange(i, "u", "j") == 0 and not store.folder("boat").exists()


def test_a_question_in_a_saved_chat_moves_it_to_the_top_of_the_list(tmp_path):
    now = [1_800_000_000.0]
    c = Chats(tmp_path, clock=lambda: now[0])
    first = c.start_new(None)
    c.before_user("first chat")
    c.add_exchange(first.id, "first chat", "Yes.")
    now[0] += 600
    second = c.start_new(None)
    c.before_user("second chat")
    c.add_exchange(second.id, "second chat", "Yes.")
    now[0] += 600
    c.open(first.id)
    assert [r["title"] for r in c.listing()["items"]] == ["second chat", "first chat"]
    now[0] += 60
    assert c.before_user("and one more thing") is False
    assert [r["title"] for r in c.listing()["items"]] == ["first chat", "second chat"]


def test_an_old_chat_the_user_just_opened_is_continued_not_replaced(tmp_path):
    now = [1_800_000_000.0]
    c = Chats(tmp_path, clock=lambda: now[0])
    old = c.start_new(None)
    c.before_user("old talk")
    c.add_exchange(old.id, "old talk", "Yes.")
    now[0] += QUIET_NEW_CHAT_S * 10
    c.start_new(None)
    now[0] += 60
    c.open(old.id)
    now[0] += 60
    assert c.before_user("carrying on") is False
    assert c.current().id == old.id
    now[0] += QUIET_NEW_CHAT_S + 1  # but 3 quiet hours after that, the next question is a new chat
    c.before_user("much later")
    assert c.current().id != old.id
