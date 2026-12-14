import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.chats import Chats
from tests.addons.test_store_root import junction

windows_only = pytest.mark.skipif(os.name != "nt", reason="directory junctions are a Windows thing")
DAY = 86400.0
START = 1_795_000_000.0  # 2026-11-18


def chats_with(tmp_path, n):
    now = [START]
    c = Chats(tmp_path, clock=lambda: now[0])
    ids = []
    for k in range(n):
        c.start_new(None)
        c.before_user(f"chat {k}")
        ids.append(c.current().id)
        # something in its page log: a chat with nothing in it is not kept (see test_chat_passes)
        c.history_path(ids[-1]).write_text(json.dumps({"id": f"h{k}", "role": "user", "text": f"chat {k}"}) + "\n",
                                           encoding="utf-8")
        now[0] += DAY
    return c, ids


def test_the_51st_general_chat_goes_to_its_month_folder(tmp_path):
    c, _ = chats_with(tmp_path, 51)
    assert c.archive_old() == 1
    oldest = c.older()["months"][-1]["items"][-1]
    assert oldest["archived"] and (c.root / "archive" / "2026-11" / oldest["id"] / "chat.json").exists()
    assert len(c.listing()["items"]) == 50 and c.older()["months"][-1]["label"] == "November 2026"


def test_archive_never_moves_the_open_chat_or_one_not_yet_through_its_memory_pass(tmp_path):
    c, ids = chats_with(tmp_path, 51)
    (c.root / ids[0] / "exchanges.jsonl").write_text('{"id":"x1","user":"u","jarvis":"j","time":1}\n', "utf-8")
    assert c.archive_old() == 0 and (c.root / ids[0]).is_dir()
    c.mark(ids[0], "memory_done_upto", 1)
    c.open(ids[0])  # now the open one
    assert c.archive_old() == 0 and (c.root / ids[0]).is_dir()


def test_opening_an_archived_chat_moves_it_back(tmp_path):
    c, _ = chats_with(tmp_path, 51)
    c.archive_old()
    old = c.older()["months"][-1]["items"][-1]["id"]
    info = c.open(old)
    assert not info.archived and (c.root / old).is_dir() and not any((c.root / "archive").rglob(old))
    assert c.current().id == old


def test_search_finds_titles_and_message_text_in_recent_and_archived_chats(tmp_path):
    c, ids = chats_with(tmp_path, 51)
    (c.root / ids[0] / "history.jsonl").write_text(
        '{"id":"a","role":"user","text":"about the Epoxy order for the hull","time":1}\n'
        '{"id":"b","role":"jarvis","text":"f(x) = 2","time":2}\n', "utf-8")
    c.archive_old()
    hit = c.search("epoxy")
    assert [h["id"] for h in hit] == [ids[0]] and hit[0]["archived"] and "Epoxy order" in hit[0]["snippet"]
    assert [h["id"] for h in c.search("(")] == [ids[0]]
    assert [h["id"] for h in c.search("CHAT 7")] == [ids[7]]
    assert c.search("  ") == []


def test_rename_cleans_and_cuts_the_title(tmp_path):
    c, ids = chats_with(tmp_path, 1)
    i = ids[0]
    assert c.rename(i, "  Boat   plans  ") == "Boat plans" and c.meta(i)["title"] == "Boat plans"
    assert c.rename(i, "y" * 90) == "y" * 59 + "…"
    with pytest.raises(ValueError):
        c.rename(i, "   ")
    with pytest.raises(LookupError):
        c.rename("nope", "x")


def test_delete_sends_the_folder_to_the_recycle_bin_and_an_open_chat_is_left_first(tmp_path):
    c, ids = chats_with(tmp_path, 2)
    binned = []
    open_id = c.current().id
    assert open_id == ids[1]
    c.delete(open_id, binned.append)
    assert binned == [c.root / open_id] and c.current().id != open_id and not c.current().saved
    c.delete(ids[0], binned.append)
    assert binned[-1] == c.root / ids[0]


def test_project_renamed_follows_the_open_chat_and_the_chat_files(tmp_path):
    from jarvis.projects import Projects
    store = Projects(tmp_path); store.open("boat")
    c = Chats(tmp_path, projects=store); saved = c.start_new("boat").id; c.before_user("hi")
    c.add_exchange(saved, "hi", "Hello.")
    open_unsaved = c.start_new("boat")
    assert open_unsaved.project == "boat"
    os.replace(store.folder("boat"), store.folder("yacht"))
    c.project_renamed("boat", "yacht")
    assert c.current().project == "yacht" and c.meta(saved)["project"] == "yacht"
    import json
    assert json.loads((store.folder("yacht") / "chats" / saved / "chat.json").read_text("utf-8"))["project"] == "yacht"


@pytest.fixture
def redirected(tmp_path, monkeypatch):
    real_dir = tmp_path / "Packages" / "LocalCache" / "Local" / "Jarvis"
    (real_dir / "logs").mkdir(parents=True)
    plain = tmp_path / "Local" / "Jarvis"
    plain.parent.mkdir(parents=True)
    junction(real_dir, plain)
    resolve = os.path.realpath
    top = os.path.normcase(os.path.abspath(plain))

    def realpath(path, *args, **kwargs):
        full = os.path.abspath(os.fspath(path))
        norm = os.path.normcase(full)
        if norm == top:
            return full
        if norm.startswith(top + os.sep) and not os.path.lexists(full):
            head, tail = full, []
            while not os.path.lexists(head):
                head, last = os.path.split(head)
                tail.append(last)
            return os.path.join(os.path.realpath(head), *reversed(tail))
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", realpath)
    return SimpleNamespace(plain=plain, real=Path(resolve(real_dir)))


@windows_only
def test_moves_use_the_real_folder_under_a_redirected_data_folder(redirected):
    c, _ = chats_with(redirected.plain, 51)
    assert Path(os.path.normcase(c.root)) == Path(os.path.normcase(redirected.real / "chats"))
    assert c.archive_old() == 1
    old = c.older()["months"][-1]["items"][-1]["id"]
    archived = c.folder(old)
    assert str(archived).lower().startswith(str(redirected.real).lower())
    c.open(old)
    assert (redirected.real / "chats" / old / "chat.json").exists()
    binned = []
    c.delete(old, binned.append)
    assert str(binned[0]).lower().startswith(str(redirected.real).lower())
