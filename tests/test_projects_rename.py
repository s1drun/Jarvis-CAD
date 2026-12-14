"""Area B, store level: renaming a project, the page's listing with its counts, and the leaving mark a project
carries while it is moved to the Recycle Bin (spec PART 1, sections 5.2 and 10.3)."""

import json
import os

import pytest

from jarvis.projects import BAD_NAME, LEAVING, NO_NAME, ProjectExists, ProjectGone, Projects


def make(tmp_path, *names, clock=None):
    times = iter(range(100, 1000))
    p = Projects(tmp_path, clock=clock or (lambda: float(next(times))))
    for name in names:
        p.open(name)
    return p


def meta(tmp_path, name):
    return json.loads((tmp_path / "projects" / name / "project.json").read_text(encoding="utf-8"))


def open_file(tmp_path):
    return json.loads((tmp_path / "open_project.json").read_text(encoding="utf-8"))


def folders(tmp_path):
    return sorted(p.name for p in (tmp_path / "projects").iterdir())


# --- rename -----------------------------------------------------------------------

def test_a_closed_project_is_renamed_with_everything_in_it(tmp_path):
    p = make(tmp_path, "boat")
    p.add_exchange("boat", "q", "a")
    p.add_picture("boat", b"\xff\xd8jpeg", "what")
    (tmp_path / "projects" / "boat" / "record.txt").write_text("the record", encoding="utf-8")
    (tmp_path / "projects" / "boat" / "notes").mkdir()
    (tmp_path / "projects" / "boat" / "notes" / "hull.txt").write_text("x", encoding="utf-8")
    p.close()
    assert p.rename("boat", "ship") == "ship"
    assert folders(tmp_path) == ["ship"]
    assert meta(tmp_path, "ship")["name"] == "ship"
    assert p.names() == ["ship"] and p.current() is None
    assert p.record("ship") == "the record"
    assert [e["user"] for e in p.exchanges("ship")] == ["q"]
    assert len(p.pictures("ship")) == 1
    assert (tmp_path / "projects" / "ship" / "notes" / "hull.txt").is_file()
    assert not (tmp_path / "open_project.json").exists()


def test_the_open_project_is_renamed_and_stays_open_across_a_restart(tmp_path):
    p = make(tmp_path, "boat")
    assert p.rename("BOAT", "  ship  hull ") == "ship hull"
    assert p.current() == "ship hull"
    assert open_file(tmp_path) == {"name": "ship hull"}
    assert Projects(tmp_path).current() == "ship hull"


def test_another_project_open_is_left_as_it_is(tmp_path):
    p = make(tmp_path, "boat", "gearbox")
    assert p.rename("boat", "ship") == "ship"
    assert p.current() == "gearbox" and open_file(tmp_path) == {"name": "gearbox"}


def test_the_same_spelling_changes_nothing(tmp_path):
    p = make(tmp_path, "boat")
    before = (tmp_path / "projects" / "boat" / "project.json").read_bytes()
    assert p.rename("Boat", "boat") == "boat"
    assert folders(tmp_path) == ["boat"]
    assert (tmp_path / "projects" / "boat" / "project.json").read_bytes() == before


def test_a_case_only_rename_works(tmp_path):
    p = make(tmp_path, "boat")
    assert p.rename("boat", "Boat") == "Boat"
    assert folders(tmp_path) == ["Boat"]
    assert meta(tmp_path, "Boat")["name"] == "Boat"
    assert p.current() == "Boat" and open_file(tmp_path) == {"name": "Boat"}


def test_a_name_that_is_taken_is_refused_and_nothing_moves(tmp_path):
    p = make(tmp_path, "boat", "Ship")
    with pytest.raises(ProjectExists) as e:
        p.rename("boat", "ship")
    assert str(e.value) == "Ship"
    assert folders(tmp_path) == ["Ship", "boat"]


def test_an_unknown_project_is_gone(tmp_path):
    p = make(tmp_path, "boat")
    with pytest.raises(ProjectGone) as e:
        p.rename("raft", "ship")
    assert str(e.value) == "raft" and isinstance(e.value, LookupError)
    assert folders(tmp_path) == ["boat"]


@pytest.mark.parametrize("bad,sentence", [("", NO_NAME), ("the", NO_NAME), ("../x", BAD_NAME), ("con", BAD_NAME),
                                          ("x" * 41, BAD_NAME)])
def test_a_bad_new_name_is_refused(tmp_path, bad, sentence):
    p = make(tmp_path, "boat")
    with pytest.raises(ValueError) as e:
        p.rename("boat", bad)
    assert str(e.value) == sentence
    assert folders(tmp_path) == ["boat"]


def test_a_folder_windows_will_not_rename_changes_nothing(tmp_path, monkeypatch):
    p = make(tmp_path, "boat")

    def refuse(src, dst):
        raise PermissionError("in use")
    monkeypatch.setattr(os, "rename", refuse)
    with pytest.raises(PermissionError):
        p.rename("boat", "ship")
    assert folders(tmp_path) == ["boat"] and p.current() == "boat"
    assert open_file(tmp_path) == {"name": "boat"} and meta(tmp_path, "boat")["name"] == "boat"


def test_open_project_json_failing_renames_the_folder_back(tmp_path, monkeypatch):
    import jarvis.projects as store

    p = make(tmp_path, "boat")
    real = store._write_atomic

    def picky(path, data):
        if path.name == "open_project.json":
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(store, "_write_atomic", picky)
    with pytest.raises(OSError):
        p.rename("boat", "ship")
    monkeypatch.setattr(store, "_write_atomic", real)
    assert folders(tmp_path) == ["boat"]
    assert p.current() == "boat" and open_file(tmp_path) == {"name": "boat"}
    assert meta(tmp_path, "boat")["name"] == "boat"


def test_project_json_failing_is_only_logged(tmp_path, monkeypatch):
    import jarvis.projects as store

    p = make(tmp_path, "boat")
    p.close()
    real = store._write_atomic

    def picky(path, data):
        if path.name == "project.json":
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(store, "_write_atomic", picky)
    assert p.rename("boat", "ship") == "ship"
    assert folders(tmp_path) == ["ship"]


def test_rename_calls_no_listener(tmp_path):
    p = make(tmp_path, "boat")
    seen = []
    p.add_listener(seen.append)
    p.rename("boat", "ship")
    assert seen == []


# --- listing -------------------------------------------------------------------------

def test_listing_counts_messages_notes_and_pictures(tmp_path):
    p = make(tmp_path, "boat", "gearbox")
    boat = tmp_path / "projects" / "boat"
    (boat / "chats" / "one").mkdir(parents=True)
    (boat / "chats" / "two").mkdir()
    (boat / "chats" / "one" / "history.jsonl").write_text('{"text": "a"}\n\n{"text": "b"}\n', encoding="utf-8")
    (boat / "chats" / "two" / "history.jsonl").write_text('   \n{"text": "c"}\n', encoding="utf-8")
    (boat / "notes").mkdir()
    for name in ("a.txt", "b.txt", "c.md"):
        (boat / "notes" / name).write_text("x", encoding="utf-8")
    (boat / "notes" / "folder.txt").mkdir()
    (boat / "notes" / "deeper").mkdir()
    (boat / "notes" / "deeper" / "d.txt").write_text("x", encoding="utf-8")
    p.add_picture("boat", b"\xff\xd8one", "q")
    p.add_picture("boat", b"\xff\xd8two", "q")
    listing = p.listing()
    assert listing["open"] == "gearbox"
    assert [i["name"] for i in listing["items"]] == ["boat", "gearbox"]  # the pictures touched boat last
    boat_item, gear = listing["items"]
    assert boat_item == {"name": "boat", "used": boat_item["used"], "created": 100.0, "open": False,
                         "messages": 3, "notes": 2, "pictures": 2}
    assert gear == {"name": "gearbox", "used": gear["used"], "created": gear["created"], "open": True,
                    "messages": 0, "notes": 0, "pictures": 0}


def test_listing_counts_nothing_for_damaged_files(tmp_path):
    p = make(tmp_path, "boat")
    boat = tmp_path / "projects" / "boat"
    (boat / "project.json").write_text("{not json", encoding="utf-8")
    (boat / "history.jsonl").write_bytes(b"\xff\xfe\x00bad")
    (boat / "pictures").mkdir()
    (boat / "pictures" / "pictures.jsonl").write_text("nonsense\n", encoding="utf-8")
    (boat / "notes").write_text("a file, not a folder", encoding="utf-8")
    item = p.listing()["items"][0]
    assert item["created"] is None
    assert (item["messages"], item["notes"], item["pictures"]) == (0, 0, 0)


def test_listing_of_a_created_that_is_not_a_number_is_null(tmp_path):
    p = make(tmp_path, "boat")
    data = meta(tmp_path, "boat")
    data["created"] = True
    (tmp_path / "projects" / "boat" / "project.json").write_text(json.dumps(data), encoding="utf-8")
    assert p.listing()["items"][0]["created"] is None


def test_listing_with_no_projects(tmp_path):
    assert Projects(tmp_path).listing() == {"open": None, "items": []}


def test_snapshot_keeps_its_shape(tmp_path):
    p = make(tmp_path, "boat")
    assert set(p.snapshot()["items"][0]) == {"name", "used"}


# --- the leaving mark ---------------------------------------------------------------------

def test_a_hidden_project_is_left_out_everywhere_and_comes_back(tmp_path):
    p = make(tmp_path, "Boat", "gearbox")
    p.hide("boat")
    assert p.names() == ["gearbox"]
    assert [i["name"] for i in p.snapshot()["items"]] == ["gearbox"]
    assert [i["name"] for i in p.listing()["items"]] == ["gearbox"]
    assert p.find("BOAT") is None
    p.unhide("BOAT")
    assert p.find("boat") == "Boat"
    assert sorted(p.names()) == ["Boat", "gearbox"]


def test_a_hidden_project_cannot_be_opened_or_made_again(tmp_path):
    p = make(tmp_path, "boat")
    p.close()
    p.hide("boat")
    seen = []
    p.add_listener(seen.append)
    with pytest.raises(ValueError) as e:
        p.open("BOAT")
    assert str(e.value) == LEAVING.format(name="BOAT")
    assert str(e.value) == "BOAT is on its way to the Recycle Bin, sir; try again in a moment."
    assert folders(tmp_path) == ["boat"] and p.current() is None and seen == []


def test_open_refuses_a_hidden_project_even_after_its_folder_is_gone(tmp_path):
    import shutil

    p = make(tmp_path, "boat")
    p.close()
    p.hide("boat")
    shutil.rmtree(tmp_path / "projects" / "boat")
    with pytest.raises(ValueError):
        p.open("boat")
    assert folders(tmp_path) == []


def test_a_bad_name_is_still_refused_as_before_while_something_is_hidden(tmp_path):
    p = make(tmp_path, "boat")
    p.hide("boat")
    with pytest.raises(ValueError) as e:
        p.open("../x")
    assert str(e.value) == BAD_NAME
