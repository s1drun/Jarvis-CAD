import shutil

import pytest

from jarvis.projects import BAD_NAME, NO_NAME, Projects, check_name


def test_open_makes_a_project_and_remembers_it_across_a_restart(tmp_path):
    p = Projects(tmp_path)
    assert p.current() is None and p.names() == []
    assert p.open("boat") == ("boat", True, None)
    assert (tmp_path / "projects" / "boat" / "project.json").exists()
    assert Projects(tmp_path).current() == "boat"
    assert p.open("boat") == ("boat", False, None)


def test_find_is_case_blind(tmp_path):
    p = Projects(tmp_path)
    p.open("Boat Hull")
    assert p.find("boat hull") == "Boat Hull"
    assert p.open("BOAT HULL")[:2] == ("Boat Hull", False)


def test_opening_another_closes_the_first(tmp_path):
    p, seen = Projects(tmp_path), []
    p.add_listener(seen.append)
    p.open("boat")
    assert p.open("gearbox") == ("gearbox", True, "boat")
    assert p.close() == "gearbox" and p.close() is None
    assert seen == ["boat", "gearbox", None]
    assert Projects(tmp_path).current() is None


@pytest.mark.parametrize("bad", ["../x", "a/b", "con", "LPT1", "", "   ", "the", "x" * 41, "_hidden"])
def test_unsafe_names_are_refused_and_nothing_is_made(tmp_path, bad):
    with pytest.raises(ValueError) as e:
        Projects(tmp_path).open(bad)
    assert str(e.value) in (BAD_NAME, NO_NAME)
    assert not (tmp_path / "projects").exists() and not (tmp_path / "open_project.json").exists()


def test_check_name_cleans_spoken_punctuation():
    assert check_name("  boat   hull. ") == "boat hull"
    assert check_name("Mäe-paat") == "Mäe-paat"


def test_most_recently_used_first(tmp_path):
    t = [1000.0]
    p = Projects(tmp_path, clock=lambda: t[0])
    p.open("alpha")
    t[0] = 2000.0
    p.open("bravo")
    t[0] = 3000.0
    p.add_exchange("alpha", "hi", "Hello, sir.")
    assert p.names() == ["alpha", "bravo"]
    assert p.snapshot() == {"open": "bravo", "items": [{"name": "alpha", "used": 3000.0}, {"name": "bravo", "used": 2000.0}]}


def test_exchanges_and_fold(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    for i in range(3):
        p.add_exchange("boat", f"u{i}", f"j{i}")
    ex = p.exchanges("boat")
    assert [(e["user"], e["jarvis"]) for e in ex] == [("u0", "j0"), ("u1", "j1"), ("u2", "j2")]
    v = p.version
    p.apply_fold("boat", "What it is:\n- a boat")
    assert p.record("boat") == "What it is:\n- a boat" and p.version == v + 1
    assert [e["user"] for e in Projects(tmp_path).exchanges("boat")] == ["u0", "u1", "u2"]  # a fold only marks


def test_unreadable_files_read_as_empty(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    (p.folder("boat") / "exchanges.jsonl").write_text(
        '{"id": "a", "user": "u", "jarvis": "j", "time": 1}\nnot json\n', encoding="utf-8")
    (tmp_path / "open_project.json").write_text("{", encoding="utf-8")
    assert [e["user"] for e in p.exchanges("boat")] == ["u"]
    assert Projects(tmp_path).current() is None


def test_a_project_whose_folder_is_gone_is_not_open(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    shutil.rmtree(p.folder("boat"))
    assert Projects(tmp_path).current() is None


def test_pictures_are_numbered_and_read_back(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    assert p.add_picture("boat", b"JPEG1", "what hull is this") == 1
    assert p.add_picture("boat", b"JPEG2", "") == 2
    assert [(x["n"], x["file"], x["question"]) for x in p.pictures("boat")] == [
        (1, "001.jpg", "what hull is this"), (2, "002.jpg", "")]
    assert p.picture_bytes("boat", 2) == b"JPEG2"
    with pytest.raises(ValueError):
        p.picture_bytes("boat", 3)


def test_notes_folder_only_in_a_project(tmp_path):
    p = Projects(tmp_path)
    assert p.notes_folder() is None
    p.open("boat")
    assert p.notes_folder() == tmp_path / "projects" / "boat" / "notes" and p.notes_folder().is_dir()


def test_cad_folder_is_kept(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    assert p.cad_folder("boat") is None
    p.set_cad_folder("boat", tmp_path / "cad" / "boat v2")
    assert Projects(tmp_path).cad_folder("boat") == tmp_path / "cad" / "boat v2"


def test_a_failing_listener_does_not_stop_the_others(tmp_path):
    p, seen = Projects(tmp_path), []
    p.add_listener(lambda n: 1 / 0)
    p.add_listener(seen.append)
    p.open("boat")
    assert seen == ["boat"]


def test_constructing_writes_nothing(tmp_path):
    Projects(tmp_path / "data")
    assert not (tmp_path / "data").exists()


def test_a_quit_in_the_middle_of_writing_leaves_the_open_project_whole(tmp_path, monkeypatch):
    # Jarvis quitting (daemon threads end mid-call) between writing the temp file and replacing: the old file stays.
    import jarvis.projects as jp
    Projects(tmp_path).open("boat")
    p = Projects(tmp_path)
    monkeypatch.setattr(jp.os, "replace", lambda *a: (_ for _ in ()).throw(SystemExit()))
    with pytest.raises(SystemExit):
        p.open("gearbox")
    monkeypatch.undo()
    assert (tmp_path / "open_project.json").read_text(encoding="utf-8") == '{"name": "boat"}'
    assert Projects(tmp_path).current() == "boat"


def test_starting_up_writes_nothing_to_the_open_project_file(tmp_path):
    from jarvis.tools.projects import ProjectTools
    Projects(tmp_path).open("boat")
    before = (tmp_path / "open_project.json").stat().st_mtime_ns
    store = Projects(tmp_path)
    ProjectTools(store).restore()
    assert store.current() == "boat" and (tmp_path / "open_project.json").stat().st_mtime_ns == before


@pytest.mark.parametrize("word", ["next", "last", "previous", "current", "new", "cad", "solidworks", "SolidWorks",
                                   "settings", "file", "folder"])
def test_check_name_refuses_more_filler(word):
    with pytest.raises(ValueError, match=NO_NAME):
        check_name(word)


def test_an_exchange_after_a_line_cut_off_by_a_kill_is_kept(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    p.add_exchange("boat", "u0", "j0")
    with open(p.folder("boat") / "exchanges.jsonl", "ab") as f:
        f.write(b'{"id": "cut", "user": "half')  # killed mid-write: no newline
    p.add_exchange("boat", "u1", "j1")
    assert [e["user"] for e in p.exchanges("boat")] == ["u0", "u1"]


@pytest.mark.parametrize("data", ['{"name": "../x"}', '{"name": "..\\\\x"}', '{"name": "con"}', '{"name": 5}',
                                  '["boat"]', "{"])
def test_a_bad_open_project_file_means_no_project_open(tmp_path, caplog, data):
    import logging
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "project.json").write_text('{"name": "x"}', encoding="utf-8")  # what "../x" would reach
    (tmp_path / "open_project.json").write_text(data, encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="jarvis.projects"):
        p = Projects(tmp_path)
    assert p.current() is None and p._open is None
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1


def _damage(p, name, text):
    (p.folder(name) / "project.json").write_text(text, encoding="utf-8")


def test_a_damaged_project_file_keeps_the_project_and_its_cad_tie(tmp_path):
    p = Projects(tmp_path, clock=lambda: 100.0)
    p.open("boat")
    p.set_cad_folder("boat", tmp_path / "cad" / "Boat")
    p.add_exchange("boat", "u0", "j0")
    p.close()
    whole = (p.folder("boat") / "project.json").read_text(encoding="utf-8")
    _damage(p, "boat", whole.rstrip()[:-1] + ", \"us")  # cut off mid-write: the CAD folder is still readable
    q = Projects(tmp_path, clock=lambda: 200.0)
    assert q.names() == ["boat"]
    assert q.open("boat") == ("boat", False, None)
    assert q.cad_folder("boat") == tmp_path / "cad" / "Boat"
    assert [e["user"] for e in q.exchanges("boat")] == ["u0"]
    import json
    meta = json.loads((q.folder("boat") / "project.json").read_text(encoding="utf-8"))
    assert meta["name"] == "boat" and meta["used"] == 200.0 and meta["cad_folder"] == str(tmp_path / "cad" / "Boat")


def test_a_garbled_project_file_opens_the_project_untied(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    p.set_cad_folder("boat", tmp_path / "cad" / "Boat")
    _damage(p, "boat", "\x00\x00garbage")
    q = Projects(tmp_path)
    assert q.current() == "boat"  # still open after a restart
    assert q.names() == ["boat"] and q.cad_folder("boat") is None
    assert q.open("boat")[1] is False and q.cad_folder("boat") is None


def test_a_project_with_no_project_file_is_still_listed_and_opened(tmp_path):
    p = Projects(tmp_path)
    p.open("boat")
    (p.folder("boat") / "project.json").unlink()
    assert p.names() == ["boat"] and p.open("boat")[1] is False
    assert (p.folder("boat") / "project.json").is_file()
