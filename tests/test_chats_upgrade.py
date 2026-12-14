import json
import os

from jarvis import chats_upgrade
from jarvis.chats import Chats
from jarvis.chats_upgrade import BACKUP_SUFFIX, pairs_from_log, upgrade
from jarvis.projects import Projects


def e(role, text, t=0):
    return {"id": f"{role}{t}{text[:3]}", "role": role, "text": text, "time": t}


def write_log(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(json.dumps(e(r, t, ts)) + "\n" for r, t, ts in rows).encode("utf-8"))
    return path.read_bytes()


def saved(c):
    return [p.name for p in c.root.iterdir() if (p / "chat.json").exists()]


def test_the_general_log_becomes_one_earlier_chat_and_stays_as_a_backup(tmp_path):
    original = write_log(tmp_path / "history.jsonl", [("user", "hi", 100), ("jarvis", "Hello, sir.", 101),
                                                      ("user", "and?", 200), ("jarvis", "Part one.", 201),
                                                      ("jarvis", "Part two.", 202)])
    c = Chats(tmp_path)
    assert upgrade(tmp_path, c, None) == 1
    (chat_id,) = saved(c)
    meta = c.meta(chat_id)
    assert meta["title"] == "Earlier chat" and (meta["created"], meta["updated"]) == (100, 202)
    assert [(x["user"], x["jarvis"]) for x in c.exchanges(chat_id)] == [("hi", "Hello, sir."), ("and?", "Part one. Part two.")]
    assert (tmp_path / ("history.jsonl" + BACKUP_SUFFIX)).read_bytes() == original
    assert not (tmp_path / "history.jsonl").exists()
    assert len(c.page(chat_id, None)[0]) == 5


def test_a_project_log_and_its_exchanges_become_its_first_sub_chat(tmp_path):
    store = Projects(tmp_path); store.open("boat")
    folder = store.folder("boat")
    h = write_log(folder / "history.jsonl", [("user", "a", 1), ("jarvis", "b", 2), ("user", "c", 3),
                                             ("jarvis", "d", 4), ("user", "e", 5), ("jarvis", "f", 6)])
    store.add_exchange("boat", "c", "d"); store.add_exchange("boat", "e", "f")
    x = (folder / "exchanges.jsonl").read_bytes()
    (folder / "record.txt").write_text("the record", "utf-8")
    c = Chats(tmp_path, projects=store)
    assert upgrade(tmp_path, c, store) == 1
    (sub,) = [p for p in (folder / "chats").iterdir() if (p / "chat.json").exists()]
    assert (sub / "history.jsonl").read_bytes() == h and (sub / "exchanges.jsonl").read_bytes() == x
    assert c.meta(sub.name)["title"] == "Earlier chat" and c.meta(sub.name)["project"] == "boat"
    assert (folder / ("history.jsonl" + BACKUP_SUFFIX)).read_bytes() == h
    assert (folder / ("exchanges.jsonl" + BACKUP_SUFFIX)).read_bytes() == x
    assert not (folder / "history.jsonl").exists() and (folder / "record.txt").read_text("utf-8") == "the record"


def test_upgrading_twice_makes_nothing_twice(tmp_path):
    write_log(tmp_path / "history.jsonl", [("user", "hi", 100), ("jarvis", "Hello.", 101)])
    c = Chats(tmp_path)
    assert upgrade(tmp_path, c, None) == 1
    again = write_log(tmp_path / "history.jsonl", [("user", "later", 300), ("jarvis", "Yes.", 301)])
    assert upgrade(tmp_path, c, None) == 0
    assert len(saved(c)) == 1 and c.meta(saved(c)[0])["upgraded_from"] == "history.jsonl"
    assert (tmp_path / "history.jsonl").read_bytes() == again


def test_a_start_killed_after_the_chat_was_written_finishes_without_a_second_chat(tmp_path, monkeypatch):
    original = write_log(tmp_path / "history.jsonl", [("user", "hi", 100), ("jarvis", "Hello.", 101)])
    c = Chats(tmp_path)
    real = chats_upgrade._backup

    def boom(path):
        raise OSError("killed")
    monkeypatch.setattr(chats_upgrade, "_backup", boom)
    assert upgrade(tmp_path, c, None) == 0  # raised inside, logged, nothing raised out
    assert len(saved(c)) == 1 and (tmp_path / "history.jsonl").read_bytes() == original
    monkeypatch.setattr(chats_upgrade, "_backup", real)
    assert upgrade(tmp_path, c, None) == 0
    assert len(saved(c)) == 1 and not (tmp_path / "history.jsonl").exists()
    assert (tmp_path / ("history.jsonl" + BACKUP_SUFFIX)).read_bytes() == original


def test_an_empty_or_unreadable_log_makes_no_chat_and_is_left_alone(tmp_path):
    (tmp_path / "history.jsonl").write_bytes(b"")
    c = Chats(tmp_path)
    assert upgrade(tmp_path, c, None) == 0 and saved(c) == [] and (tmp_path / "history.jsonl").exists()
    (tmp_path / "history.jsonl").write_bytes(b"\xff\xfe not json\n{broken")
    assert upgrade(tmp_path, c, None) == 0 and saved(c) == [] and (tmp_path / "history.jsonl").exists()


def test_pairs_from_log_skips_unanswered_and_orphan_lines():
    got = pairs_from_log([e("jarvis", "orphan"), e("user", "q1"), e("user", "q2"), e("jarvis", "a2")])
    assert len(got) == 1 and got[0]["user"] == "q2" and got[0]["jarvis"] == "a2" and got[0]["id"]
