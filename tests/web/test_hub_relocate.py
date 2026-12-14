"""Area B, hub level: `Hub.relocate` (a project folder renamed under the hub) and `Hub.forget_dir` (a project folder
about to be moved to the Recycle Bin) (spec PART 1, sections 5.2 and 10.3)."""

import json
import os
import threading
import time

import pytest

from jarvis.projects import Projects
from fakes import follow_projects
from jarvis.web.hub import Hub, from_page


def setup(tmp_path, project="boat"):
    """A hub showing the project's log, as the app has it after the project was opened."""
    store = Projects(tmp_path)
    general = tmp_path / "history.jsonl"
    hub = Hub(general)
    follow_projects(hub, store, general)
    store.open(project)
    got = []
    hub.add_client(got.append)
    return store, hub, general, got


def texts(path):
    return [json.loads(line)["text"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def rename_folder(store, old, new):
    return lambda: os.rename(store.folder(old), store.folder(new))


# --- relocate --------------------------------------------------------------------------

def test_relocate_moves_the_log_on_show_and_tells_the_page(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("hull?", "typed")
    hub.reply("A round one, sir.", [], done=True)
    got.clear()
    hub.relocate(store.folder("boat"), store.folder("ship"), "ship", rename_folder(store, "boat", "ship"))
    assert hub.path == store.folder("ship") / "history.jsonl" and hub.project == "ship"
    assert [e["text"] for e in hub.history()] == ["hull?", "A round one, sir."]
    assert got == [{"type": "history", "items": hub.history(), "chat": None, "title": "", "more": False,
                    "project": "ship"}]
    hub.user("and the keel?", "typed")
    assert texts(store.folder("ship") / "history.jsonl") == ["hull?", "A round one, sir.", "and the keel?"]
    assert not store.folder("boat").exists()


def test_relocate_moves_an_unfinished_reply_and_the_asked_in_log(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("first?", "typed")
    rid = hub.reply("Half of it", [], done=False)  # still being written
    hub.user("second?", "voice")  # asked, no reply yet
    with from_page():
        store.close()  # the page went back to the general chat meanwhile
    assert hub.path == general
    got.clear()
    hub.relocate(store.folder("boat"), store.folder("ship"), "ship", rename_folder(store, "boat", "ship"))
    assert got == []  # the log on show did not move: nothing to tell
    hub.reply("Half of it, and the rest.", [], done=True, reply_id=rid)
    hub.reply("The second answer.", [], done=True)
    assert texts(store.folder("ship") / "history.jsonl") == ["first?", "Half of it, and the rest.", "second?",
                                                             "The second answer."]
    assert not store.folder("boat").exists()
    assert not general.exists() or texts(general) == []


def test_relocate_keeps_the_items(tmp_path):
    store, hub, general, got = setup(tmp_path)
    for i in range(3):
        hub.user(f"q{i}", "typed")
        hub.reply(f"a{i}", [], done=True)
    before = hub.history()
    hub.relocate(store.folder("boat"), store.folder("ship"), "ship", rename_folder(store, "boat", "ship"))
    assert hub.history() == before


def test_relocate_of_another_folder_changes_nothing_on_show(tmp_path):
    store, hub, general, got = setup(tmp_path)
    store.open("gearbox")
    store.open("boat")
    got.clear()
    path = hub.path
    hub.relocate(store.folder("gearbox"), store.folder("gears"), "gears", rename_folder(store, "gearbox", "gears"))
    assert hub.path == path and hub.project == "boat" and got == []


def test_a_move_that_raises_changes_nothing(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("hull?", "typed")
    rid = hub.reply("Half", [], done=False)
    got.clear()

    def refuse():
        raise PermissionError("in use")
    with pytest.raises(PermissionError):
        hub.relocate(store.folder("boat"), store.folder("ship"), "ship", refuse)
    assert hub.path == store.folder("boat") / "history.jsonl" and hub.project == "boat" and got == []
    hub.reply("Half and more", [], done=True, reply_id=rid)
    assert texts(store.folder("boat") / "history.jsonl") == ["hull?", "Half and more"]
    assert not store.folder("ship").exists()


def test_relocate_holds_the_save_lock_while_the_folder_moves(tmp_path):
    store, hub, general, got = setup(tmp_path)
    moving, go_on = threading.Event(), threading.Event()

    def slow_move():
        moving.set()
        assert go_on.wait(5)
        os.rename(store.folder("boat"), store.folder("ship"))

    mover = threading.Thread(target=hub.relocate,
                             args=(store.folder("boat"), store.folder("ship"), "ship", slow_move))
    mover.start()
    assert moving.wait(5)
    asker = threading.Thread(target=hub.user, args=("asked meanwhile", "voice"))
    asker.start()
    time.sleep(0.2)
    assert asker.is_alive()  # its save waits for the move
    assert not (store.folder("boat") / "history.jsonl").exists()
    go_on.set()
    mover.join(5)
    asker.join(5)
    assert texts(store.folder("ship") / "history.jsonl") == ["asked meanwhile"]
    assert not store.folder("boat").exists()


def test_relocate_of_a_case_only_rename(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("q", "typed")
    rid = hub.reply("half", [], done=False)
    hub.relocate(store.folder("boat"), store.folder("Boat"), "Boat", rename_folder(store, "boat", "Boat"))
    assert hub.project == "Boat" and hub.path.parent.name == "Boat"
    hub.reply("whole", [], done=True, reply_id=rid)
    assert [p.name for p in (tmp_path / "projects").iterdir()] == ["Boat"]
    assert texts(store.folder("Boat") / "history.jsonl") == ["q", "whole"]


# --- forget_dir --------------------------------------------------------------------------

def test_forget_dir_sends_late_replies_to_the_general_log(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("first?", "typed")
    rid = hub.reply("Half", [], done=False)
    hub.user("second?", "voice")
    with from_page():
        store.close()
    folder = store.folder("boat")
    hub.forget_dir(folder, general)
    os.rename(folder, tmp_path / "bin")  # the caller moves the folder afterwards
    hub.reply("Half, finished.", [], done=True, reply_id=rid)
    hub.reply("The second answer.", [], done=True)
    assert not folder.exists()
    assert texts(general)[-2:] == ["Half, finished.", "The second answer."]


def test_forget_dir_while_another_project_is_on_show(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("first?", "typed")
    rid = hub.reply("Half", [], done=False)
    with from_page():
        store.open("gearbox")
    folder = store.folder("boat")
    hub.forget_dir(folder, general)
    os.rename(folder, tmp_path / "bin")
    hub.reply("Half, finished.", [], done=True, reply_id=rid)
    assert not folder.exists()
    assert texts(general) == ["Half, finished."]
    assert not (store.folder("gearbox") / "history.jsonl").exists()


def test_forget_dir_refuses_when_the_log_on_show_is_inside(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("q", "typed")
    rid = hub.reply("half", [], done=False)
    with pytest.raises(RuntimeError) as e:
        hub.forget_dir(store.folder("BOAT"), general)  # Windows paths compare case-blind
    assert str(e.value) == "the log on show is inside the folder"
    hub.reply("whole", [], done=True, reply_id=rid)
    assert texts(store.folder("boat") / "history.jsonl") == ["q", "whole"]


def test_forget_dir_leaves_other_folders_alone(tmp_path):
    store, hub, general, got = setup(tmp_path)
    hub.user("q", "typed")
    rid = hub.reply("half", [], done=False)
    with from_page():
        store.close()
    hub.forget_dir(store.folder("boats"), general)  # a name that only starts the same
    hub.reply("whole", [], done=True, reply_id=rid)
    assert texts(store.folder("boat") / "history.jsonl") == ["q", "whole"]


# --- S0's hook still runs ------------------------------------------------------------------

def test_on_logged_is_still_called_after_a_save_in_a_project(tmp_path):
    store, hub, general, got = setup(tmp_path)
    calls = []
    hub.on_logged = lambda project: calls.append(1)
    hub.relocate(store.folder("boat"), store.folder("ship"), "ship", lambda: store.rename("boat", "ship"))
    hub.user("q", "typed")
    assert calls == [1]
    with from_page():
        store.close()
    hub.forget_dir(store.folder("ship"), general)
    hub.user("in general", "typed")
    assert calls == [1]


# --- locks-L2: a reply that has just finished never escapes relocate or forget_dir ---------

def gate_file_away(hub):
    """Stop a finished reply where it has chosen its log and is about to write it (as the reviewers' probe did)."""
    gate, entered = threading.Event(), threading.Event()
    real = hub._file_away

    def slow(entry, where):
        entered.set()
        assert gate.wait(10)
        return real(entry, where)
    hub._file_away = slow
    return gate, entered


def reply_asked_in_boat_while_general_shows(store, hub, general):
    hub.user("question", "voice")
    rid = hub.reply("half", [], done=False)
    with from_page():
        store.close()  # the page picked the general chat; the reply stays with boat
    assert hub.path == general
    return rid


def test_a_reply_finishing_during_a_rename_goes_into_the_renamed_folder(tmp_path):
    store, hub, general, got = setup(tmp_path)
    rid = reply_asked_in_boat_while_general_shows(store, hub, general)
    gate, entered = gate_file_away(hub)
    replier = threading.Thread(target=hub.reply, args=("whole answer", [], True, rid))
    replier.start()
    assert entered.wait(5)
    renamer = threading.Thread(target=hub.relocate, args=(store.folder("boat"), store.folder("ship"), "ship",
                                                          lambda: store.rename("boat", "ship")))
    renamer.start()
    renamer.join(0.3)
    waited = renamer.is_alive()  # the rename waits for the reply's write
    gate.set()
    replier.join(5)
    renamer.join(5)
    assert waited
    assert not store.folder("boat").exists()
    assert texts(store.folder("ship") / "history.jsonl") == ["question", "whole answer"]


def test_a_reply_finishing_during_a_delete_never_recreates_the_folder(tmp_path):
    store, hub, general, got = setup(tmp_path)
    rid = reply_asked_in_boat_while_general_shows(store, hub, general)
    gate, entered = gate_file_away(hub)
    replier = threading.Thread(target=hub.reply, args=("whole answer", [], True, rid))
    replier.start()
    assert entered.wait(5)
    folder = store.folder("boat")
    forgetter = threading.Thread(target=hub.forget_dir, args=(folder, general))
    forgetter.start()
    forgetter.join(0.3)
    waited = forgetter.is_alive()
    if not waited:  # the old race: the folder goes to the bin before the reply writes
        os.rename(folder, tmp_path / "binned")
        gate.set()
    else:
        gate.set()
        forgetter.join(5)
        os.rename(folder, tmp_path / "binned")
    replier.join(5)
    assert waited
    assert not folder.exists()
    assert texts(tmp_path / "binned" / "history.jsonl") == ["question", "whole answer"]


def test_forget_dir_repoints_the_waiting_logs_in_place(tmp_path):
    store, hub, general, got = setup(tmp_path)
    rid = reply_asked_in_boat_while_general_shows(store, hub, general)
    where = hub._open[rid].where
    hub.forget_dir(store.folder("boat"), general)
    assert hub._open[rid].where is where
    assert (where.path, where.project, where.chat) == (general, None, None)


def test_a_finished_reply_holds_the_save_lock_from_choosing_its_log_to_writing_it(tmp_path):
    store, hub, general, got = setup(tmp_path)
    seen = []
    real = hub._write

    def watching(path, items):
        seen.append(hub._save_lock._is_owned())
        real(path, items)
    hub._write = watching
    hub.user("q", "typed")
    hub.reply("a", [], True)
    assert seen and all(seen)


def test_the_counts_hook_runs_after_the_save_lock_is_let_go(tmp_path):
    store, hub, general, got = setup(tmp_path)
    owned = []
    hub.on_logged = lambda project: owned.append(hub._save_lock._is_owned())
    rid = reply_asked_in_boat_while_general_shows(store, hub, general)
    hub.reply("whole", [], True, rid)
    hub.user("general q", "typed")
    with from_page():
        store.open("boat")
    hub.user("boat q", "typed")
    hub.reply("boat a", [], True)
    assert owned and not any(owned)
