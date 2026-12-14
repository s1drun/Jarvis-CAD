"""C. Notes from the page: list, read, new, add a line, delete (spec PART 1, 2.3, 6 and 10.4)."""

import os
import shutil
import subprocess
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.recycle import RecycleError
from jarvis.tools.projects import ProjectTools
from jarvis.web.api import notes as api
from fakes import follow_projects
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import JarvisService

LOCAL = "http://127.0.0.1:8765"
NOTE_NAME = 'A note name can be up to 60 characters, without \\ / : * ? " < > | and not ending in a dot.'


def ok(origin=LOCAL):
    return {"origin": origin}


class FakeBin:
    """Records what it was given and moves it into tmp/bin, like the Recycle Bin would."""

    def __init__(self, root):
        self.root = root
        self.got = []
        self.fail = None

    def __call__(self, path):
        if self.fail is not None:
            raise self.fail
        self.got.append(Path(path))
        self.root.mkdir(exist_ok=True)
        shutil.move(str(path), str(self.root / Path(path).name))


def app_for(tmp_path, with_projects=True, recycle=None):
    projects = Projects(tmp_path) if with_projects else None
    hub = Hub(tmp_path / "history.jsonl")
    if projects is not None:
        follow_projects(hub, projects, tmp_path / "history.jsonl")
    bin_ = recycle or FakeBin(tmp_path / "bin")
    service = JarvisService(hub, None, MagicMock(), Config(data_dir=tmp_path), tmp_path / "config.toml",
                            projects=projects, project_tools=ProjectTools(projects) if projects else None,
                            desktop=lambda: tmp_path / "Desktop", recycle=bin_)
    (tmp_path / "Desktop").mkdir(exist_ok=True)
    client = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    return client, service, hub, bin_


@pytest.fixture
def parts(tmp_path, monkeypatch):
    def no_notepad(*a, **k):
        raise AssertionError("a page route opened Notepad")
    monkeypatch.setattr(subprocess, "Popen", no_notepad)
    return app_for(tmp_path)


def desktop(tmp_path):
    return tmp_path / "Desktop"


def make_project(service, name):
    service.project_store.open(name)
    service.project_store.close()
    folder = service.project_store.folder(name)
    (folder / "notes").mkdir(exist_ok=True)
    return folder / "notes"


# --- list -----------------------------------------------------------------------

def test_list_has_desktop_first_then_every_project_in_use_order(parts, tmp_path):
    client, service, _, _ = parts
    service.project_store.open("Old")
    service.project_store.close()
    time.sleep(0.01)
    service.project_store.open("Fresh")
    service.project_store.close()
    groups = client.get("/api/notes").json()["groups"]
    assert [g["project"] for g in groups] == [None, "Fresh", "Old"]
    assert [g["title"] for g in groups] == ["Desktop", "Fresh", "Old"]
    assert all(g["notes"] == [] for g in groups)


def test_list_only_has_txt_files_directly_in_the_folder_newest_first(parts, tmp_path):
    client, *_ = parts
    d = desktop(tmp_path)
    (d / "old.txt").write_text("one\ntwo\n", encoding="utf-8", newline="")
    (d / "new.txt").write_text("\n\n  first real line  \nsecond", encoding="utf-8", newline="")
    (d / "skip.md").write_text("x", encoding="utf-8", newline="")
    (d / "sub").mkdir()
    (d / "sub" / "deep.txt").write_text("x", encoding="utf-8", newline="")
    os.utime(d / "old.txt", (1000, 1000))
    os.utime(d / "new.txt", (2000, 2000))
    notes = client.get("/api/notes").json()["groups"][0]["notes"]
    assert [n["name"] for n in notes] == ["new", "old"]
    assert notes[0] == {"name": "new", "modified": 2000.0, "size": len("\n\n  first real line  \nsecond"),
                        "lines": 4, "preview": "first real line"}
    assert notes[1]["lines"] == 2 and notes[1]["preview"] == "one"


def test_list_decodes_utf16_and_cuts_the_preview(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "wide.txt").write_bytes("héllo\nwörld\n".encode("utf-16"))
    (desktop(tmp_path) / "long.txt").write_text("x" * 300, encoding="utf-8", newline="")
    notes = {n["name"]: n for n in client.get("/api/notes").json()["groups"][0]["notes"]}
    assert notes["wide"]["preview"] == "héllo" and notes["wide"]["lines"] == 2
    assert notes["long"]["preview"] == "x" * 120


def test_a_big_file_has_no_line_count(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "big.txt").write_bytes(b"line\n" * (api.BIG_BYTES // 5 + 10))
    note = client.get("/api/notes").json()["groups"][0]["notes"][0]
    assert note["lines"] is None and note["preview"] == "line" and note["size"] > api.BIG_BYTES


def test_an_unreadable_file_is_listed_without_lines(parts, tmp_path, monkeypatch):
    client, *_ = parts
    (desktop(tmp_path) / "locked.txt").write_text("secret", encoding="utf-8", newline="")
    real = Path.read_bytes

    def refuse(self):
        if self.name == "locked.txt":
            raise PermissionError("no")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", refuse)
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("no"))
                        if self.name == "locked.txt" else real_open(self, *a, **k))
    note = client.get("/api/notes").json()["groups"][0]["notes"][0]
    assert note["name"] == "locked" and note["lines"] is None and note["preview"] == ""


real_open = Path.open


def test_more_than_list_cap_notes_are_cut_to_the_newest(parts, tmp_path, monkeypatch):
    client, *_ = parts
    monkeypatch.setattr(api, "LIST_CAP", 3)
    for i in range(6):
        p = desktop(tmp_path) / f"n{i}.txt"
        p.write_text("x", encoding="utf-8", newline="")
        os.utime(p, (100 + i, 100 + i))
    notes = client.get("/api/notes").json()["groups"][0]["notes"]
    assert [n["name"] for n in notes] == ["n5", "n4", "n3"]


def test_no_project_store_gives_only_the_desktop(tmp_path):
    client, *_ = app_for(tmp_path, with_projects=False)
    groups = client.get("/api/notes").json()["groups"]
    assert [g["project"] for g in groups] == [None]


def test_listing_never_creates_a_notes_folder_or_the_desktop(tmp_path):
    client, service, *_ = app_for(tmp_path)
    service.project_store.open("Boat")
    service.project_store.close()
    shutil.rmtree(desktop(tmp_path))
    groups = client.get("/api/notes").json()["groups"]
    assert [g["notes"] for g in groups] == [[], []]
    assert not (service.project_store.folder("Boat") / "notes").exists()
    assert not desktop(tmp_path).exists()


def test_group_paths_are_real_paths(parts, tmp_path):
    client, service, *_ = parts
    make_project(service, "Boat")
    groups = client.get("/api/notes").json()["groups"]
    assert groups[0]["path"] == os.path.realpath(desktop(tmp_path))
    assert groups[1]["path"] == os.path.realpath(service.project_store.folder("Boat") / "notes")


def test_a_project_group_lists_its_own_notes(parts, tmp_path):
    client, service, *_ = parts
    notes = make_project(service, "Boat")
    (notes / "hull.txt").write_text("keel\n", encoding="utf-8", newline="")
    group = client.get("/api/notes").json()["groups"][1]
    assert [n["name"] for n in group["notes"]] == ["hull"]


# --- read -----------------------------------------------------------------------

def test_read_gives_the_text_and_the_real_path(parts, tmp_path):
    client, *_ = parts
    f = desktop(tmp_path) / "Shopping.txt"
    f.write_text("milk\neggs\n", encoding="utf-8", newline="")
    r = client.get("/api/notes/read", params={"name": "Shopping"})
    assert r.status_code == 200
    assert r.json() == {"project": None, "name": "Shopping", "path": os.path.realpath(f), "text": "milk\neggs\n",
                        "cut": False, "chars": 10}


def test_read_decodes_utf16_and_a_utf8_bom(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "a.txt").write_bytes("héllo".encode("utf-16"))
    (desktop(tmp_path) / "b.txt").write_bytes(b"\xef\xbb\xbfhi")
    assert client.get("/api/notes/read", params={"name": "a"}).json()["text"] == "héllo"
    assert client.get("/api/notes/read", params={"name": "b"}).json()["text"] == "hi"


def test_a_long_note_is_cut_at_read_cap(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "big.txt").write_text("a" * (api.READ_CAP + 5), encoding="utf-8", newline="")
    body = client.get("/api/notes/read", params={"name": "big"}).json()
    assert len(body["text"]) == api.READ_CAP and body["cut"] is True and body["chars"] == api.READ_CAP + 5


def test_read_of_a_project_note(parts, tmp_path):
    client, service, *_ = parts
    notes = make_project(service, "Boat")
    (notes / "hull.txt").write_text("keel", encoding="utf-8", newline="")
    body = client.get("/api/notes/read", params={"project": "boat", "name": "hull"}).json()
    assert body["project"] == "Boat" and body["text"] == "keel"
    assert body["path"] == os.path.realpath(notes / "hull.txt")


def test_read_missing_note_and_unknown_project_are_404(parts):
    client, *_ = parts
    r = client.get("/api/notes/read", params={"name": "ghost"})
    assert r.status_code == 404 and r.json() == {"error": "There's no note called ghost there any more."}
    r = client.get("/api/notes/read", params={"project": "Nope", "name": "x"})
    assert r.status_code == 404 and r.json() == {"error": "There is no project called Nope any more, sir."}


def test_read_without_a_name_is_a_name_error(parts):
    client, *_ = parts
    r = client.get("/api/notes/read")
    assert r.status_code == 400 and r.json() == {"error": NOTE_NAME}


def test_a_project_named_without_a_store_is_projects_off(tmp_path):
    client, *_ = app_for(tmp_path, with_projects=False)
    r = client.get("/api/notes/read", params={"project": "Boat", "name": "x"})
    assert r.status_code == 400 and r.json() == {"error": "Projects aren't available right now."}


# --- new ------------------------------------------------------------------------

def pub(hub):
    """Collect every event the hub publishes from now on."""
    seen = []
    original = hub.publish

    def spy(event):
        seen.append(event)
        return original(event)
    hub.publish = spy
    return seen


def test_new_writes_utf8_without_bom_and_a_final_newline(parts, tmp_path):
    client, _, hub, _ = parts
    seen = pub(hub)
    r = client.post("/api/notes/new", json={"project": None, "name": "Shopping", "text": "  milk\r\neggs  "},
                    headers=ok())
    assert r.status_code == 200 and r.json() == {"project": None, "name": "Shopping"}
    assert (desktop(tmp_path) / "Shopping.txt").read_bytes() == b"milk\neggs\n"
    assert {"type": "notes"} in seen


def test_new_with_a_taken_name_gets_a_number_and_leaves_the_first_alone(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "Shopping.txt").write_text("mine\n", encoding="utf-8", newline="")
    r = client.post("/api/notes/new", json={"name": "Shopping", "text": "a"}, headers=ok())
    assert r.json()["name"] == "Shopping (2)"
    r = client.post("/api/notes/new", json={"name": "Shopping", "text": "b"}, headers=ok())
    assert r.json()["name"] == "Shopping (3)"
    assert (desktop(tmp_path) / "Shopping.txt").read_text(encoding="utf-8") == "mine\n"
    assert (desktop(tmp_path) / "Shopping (2).txt").read_text(encoding="utf-8") == "a\n"


def test_new_with_no_text_or_too_much_text(parts):
    client, *_ = parts
    r = client.post("/api/notes/new", json={"name": "A", "text": "  \r\n "}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "Write something for the note."}
    r = client.post("/api/notes/new", json={"name": "A", "text": "x" * (api.NEW_CAP + 1)}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "A new note can be up to 20,000 characters."}
    r = client.post("/api/notes/new", json={"name": "A", "text": "x" * api.NEW_CAP}, headers=ok())
    assert r.status_code == 200


def test_new_in_a_project_makes_the_notes_folder(parts):
    client, service, hub, _ = parts
    service.project_store.open("Boat")
    service.project_store.close()
    r = client.post("/api/notes/new", json={"project": "boat", "name": "Hull", "text": "keel"}, headers=ok())
    assert r.json() == {"project": "Boat", "name": "Hull"}
    assert (service.project_store.folder("Boat") / "notes" / "Hull.txt").read_text(encoding="utf-8") == "keel\n"


def test_new_for_a_deleted_project_never_recreates_its_folder(parts, tmp_path):
    client, service, *_ = parts
    service.project_store.open("Boat")
    service.project_store.close()
    shutil.rmtree(service.project_store.folder("Boat"))
    r = client.post("/api/notes/new", json={"project": "Boat", "name": "Hull", "text": "keel"}, headers=ok())
    assert r.status_code == 404
    assert not (tmp_path / "Boat").exists() and not service.project_store.folder("Boat").exists()


def test_new_a_trouble_is_a_500_with_the_notes_sentence(parts, monkeypatch):
    client, *_ = parts

    def boom(self, *a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(Path, "open", boom)
    monkeypatch.setattr(os, "open", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    r = client.post("/api/notes/new", json={"name": "A", "text": "x"}, headers=ok())
    assert r.status_code == 500
    assert r.json() == {"error": "Something went wrong with the note, sir; the details are in the log."}


# --- append ---------------------------------------------------------------------

def test_append_adds_a_newline_first_when_missing(parts, tmp_path):
    client, _, hub, _ = parts
    f = desktop(tmp_path) / "A.txt"
    f.write_bytes(b"one")
    seen = pub(hub)
    r = client.post("/api/notes/append", json={"name": "A", "text": " two "}, headers=ok())
    assert r.status_code == 204
    assert f.read_bytes() == b"one\ntwo\n"
    client.post("/api/notes/append", json={"name": "A", "text": "three"}, headers=ok())
    assert f.read_bytes() == b"one\ntwo\nthree\n"
    assert seen.count({"type": "notes"}) == 2


def test_append_to_an_empty_file_adds_no_blank_line(parts, tmp_path):
    client, *_ = parts
    f = desktop(tmp_path) / "A.txt"
    f.write_bytes(b"")
    client.post("/api/notes/append", json={"name": "A", "text": "x"}, headers=ok())
    assert f.read_bytes() == b"x\n"


def test_append_refuses_a_line_the_ansi_code_page_cannot_hold_and_leaves_the_file(parts, tmp_path, monkeypatch):
    """A non-UTF-8 file is taken as the ANSI code page; it is refused only when the line will not fit it."""
    monkeypatch.setattr(api, "ANSI", "ascii")
    client, *_ = parts
    f = desktop(tmp_path) / "ansi.txt"
    f.write_bytes(b"caf\xe9\n")
    before = f.read_bytes()
    r = client.post("/api/notes/append", json={"name": "ansi", "text": "\u00e9"}, headers=ok())
    assert r.status_code == 400
    assert r.json() == {"error": "Jarvis can't add to ansi: it's saved in a format he'd spoil. "
                                 "Open it in Notepad and save it as UTF-8 first."}
    assert f.read_bytes() == before


def test_append_text_rules_and_missing_note(parts, tmp_path):
    client, *_ = parts
    (desktop(tmp_path) / "A.txt").write_text("x\n", encoding="utf-8", newline="")
    r = client.post("/api/notes/append", json={"name": "A", "text": "x" * (api.LINE_CAP + 1)}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "A line can be up to 2,000 characters."}
    r = client.post("/api/notes/append", json={"name": "A", "text": "  "}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "Write something for the note."}
    r = client.post("/api/notes/append", json={"name": "Ghost", "text": "x"}, headers=ok())
    assert r.status_code == 404 and r.json() == {"error": "There's no note called Ghost there any more."}
    r = client.post("/api/notes/append", json={"project": "Nope", "name": "A", "text": "x"}, headers=ok())
    assert r.status_code == 404


def test_append_inside_a_project(parts):
    client, service, *_ = parts
    notes = make_project(service, "Boat")
    (notes / "hull.txt").write_text("keel\n", encoding="utf-8", newline="")
    r = client.post("/api/notes/append", json={"project": "Boat", "name": "hull", "text": "ribs"}, headers=ok())
    assert r.status_code == 204
    assert (notes / "hull.txt").read_text(encoding="utf-8") == "keel\nribs\n"


# --- delete ---------------------------------------------------------------------

def test_delete_gives_the_one_file_to_the_bin(parts, tmp_path):
    client, _, hub, bin_ = parts
    (desktop(tmp_path) / "A.txt").write_text("x", encoding="utf-8", newline="")
    (desktop(tmp_path) / "B.txt").write_text("y", encoding="utf-8", newline="")
    seen = pub(hub)
    r = client.post("/api/notes/delete", json={"name": "A"}, headers=ok())
    assert r.status_code == 204
    assert bin_.got == [desktop(tmp_path) / "A.txt"]
    assert (desktop(tmp_path) / "B.txt").exists() and not (desktop(tmp_path) / "A.txt").exists()
    assert {"type": "notes"} in seen


def test_a_refusing_bin_is_a_409_and_the_file_stays(tmp_path):
    bin_ = FakeBin(tmp_path / "bin")
    client, _, hub, _ = app_for(tmp_path, recycle=bin_)
    (desktop(tmp_path) / "A.txt").write_text("x", encoding="utf-8", newline="")
    seen = pub(hub)
    for failure in (RecycleError("in use"), OSError("busy")):
        bin_.fail = failure
        r = client.post("/api/notes/delete", json={"name": "A"}, headers=ok())
        assert r.status_code == 409
        assert r.json() == {"error": "Windows wouldn't move A to the Recycle Bin; it may be open in another "
                                     "program."}
    assert (desktop(tmp_path) / "A.txt").exists()
    assert {"type": "notes"} not in seen


def test_delete_missing_note_and_project_note(parts):
    client, service, _, bin_ = parts
    r = client.post("/api/notes/delete", json={"name": "Ghost"}, headers=ok())
    assert r.status_code == 404
    notes = make_project(service, "Boat")
    (notes / "hull.txt").write_text("k", encoding="utf-8", newline="")
    r = client.post("/api/notes/delete", json={"project": "Boat", "name": "hull"}, headers=ok())
    assert r.status_code == 204 and bin_.got == [notes / "hull.txt"]
    r = client.post("/api/notes/delete", json={"project": "Nope", "name": "hull"}, headers=ok())
    assert r.status_code == 404


# --- names and paths ------------------------------------------------------------

BAD_NAMES = ["..\\x", "../x", "a/b", "C:x", "a:b", "con", "CON.txt", "x.", "x" * 61, "", "   ", "a\nb", "a\r\n",
             "nul", "Com1", "lpt9.log", "con .x", "..", ".", "a|b", "a*b", "a?b", 'a"b', "a<b", "a>b",
             "C:\\Windows\\win", "\\\\server\\share\\x", "a\x00b", "aux", "prn", "com\u00b9"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_a_bad_name_is_refused_everywhere(parts, tmp_path, name):
    client, *_ = parts
    outside = tmp_path / "x.txt"
    outside.write_text("secret", encoding="utf-8", newline="")
    expect = {"error": NOTE_NAME}
    r = client.get("/api/notes/read", params={"name": name})
    assert (r.status_code, r.json()) == (400, expect)
    for route, body in (("new", {"text": "t"}), ("append", {"text": "t"}), ("delete", {})):
        r = client.post(f"/api/notes/{route}", json={"name": name, **body}, headers=ok())
        assert (r.status_code, r.json()) == (400, expect), route
        r = client.post(f"/api/notes/{route}", json={"project": None, "name": name, **body}, headers=ok())
        assert r.status_code == 400
    assert outside.read_text(encoding="utf-8") == "secret"
    assert sorted(p.name for p in desktop(tmp_path).iterdir()) == []


def test_a_bad_name_in_a_project_is_refused_too(parts):
    client, service, *_ = parts
    make_project(service, "Boat")
    r = client.post("/api/notes/new", json={"project": "Boat", "name": "..\\..\\x", "text": "t"}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": NOTE_NAME}


def test_a_name_is_trimmed_but_otherwise_kept(parts, tmp_path):
    client, *_ = parts
    r = client.post("/api/notes/new", json={"name": "  Plan b  ", "text": "t"}, headers=ok())
    assert r.json()["name"] == "Plan b"
    assert (desktop(tmp_path) / "Plan b.txt").exists()


def test_a_symlink_pointing_outside_is_refused(parts, tmp_path):
    client, *_ = parts
    target = tmp_path / "outside.txt"
    target.write_text("secret", encoding="utf-8", newline="")
    link = desktop(tmp_path) / "link.txt"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make symbolic links")
    assert client.get("/api/notes/read", params={"name": "link"}).status_code == 404
    assert client.post("/api/notes/append", json={"name": "link", "text": "x"}, headers=ok()).status_code == 404
    assert client.post("/api/notes/delete", json={"name": "link"}, headers=ok()).status_code == 404
    assert client.post("/api/notes/new", json={"name": "link", "text": "x"}, headers=ok()).json()["name"] \
        == "link (2)"
    assert target.read_text(encoding="utf-8") == "secret"
    assert "link" not in [n["name"] for n in client.get("/api/notes").json()["groups"][0]["notes"]]


def test_the_functions_refuse_a_path_that_leaves_the_folder(tmp_path):
    folder = tmp_path / "f"
    folder.mkdir()
    with pytest.raises(ValueError, match="A note name"):
        api._note_path(folder, "../x", False)
    with pytest.raises(ValueError, match="A note name"):
        api._note_path(folder, "sub\\..\\..\\y", False)


def test_type_errors_have_their_sentences(parts):
    client, *_ = parts
    r = client.post("/api/notes/new", json={"project": 5, "name": "A", "text": "t"}, headers=ok())
    assert (r.status_code, r.json()) == (400, {"error": "project must be a name or null"})
    r = client.post("/api/notes/new", json={"name": 5, "text": "t"}, headers=ok())
    assert (r.status_code, r.json()) == (400, {"error": "name must be a string"})
    r = client.post("/api/notes/new", json={"name": "A", "text": 5}, headers=ok())
    assert (r.status_code, r.json()) == (400, {"error": "text must be a string"})
    r = client.post("/api/notes/append", json={"name": "A"}, headers=ok())
    assert (r.status_code, r.json()) == (400, {"error": "text must be a string"})
    r = client.post("/api/notes/delete", json={"name": None}, headers=ok())
    assert (r.status_code, r.json()) == (400, {"error": "name must be a string"})
    r = client.post("/api/notes/delete", json=[1], headers=ok())
    assert r.status_code == 400


# --- the guard ------------------------------------------------------------------

@pytest.mark.parametrize("route", ["new", "append", "delete"])
def test_every_post_is_refused_without_an_origin_or_from_a_foreign_one(parts, tmp_path, route):
    client, *_ = parts
    (desktop(tmp_path) / "A.txt").write_text("x", encoding="utf-8", newline="")
    body = {"name": "A", "text": "t"}
    assert client.post(f"/api/notes/{route}", json=body).status_code == 403
    assert client.post(f"/api/notes/{route}", json=body, headers=ok("http://evil.example")).status_code == 403
    assert (desktop(tmp_path) / "A.txt").read_text(encoding="utf-8") == "x"


# --- locking and the voice tool -------------------------------------------------

def test_project_writes_wait_for_the_project_lock_and_desktop_writes_do_not(parts):
    import threading
    client, service, *_ = parts
    service.project_store.open("Boat")
    service.project_store.close()
    done = []

    def go():
        done.append(client.post("/api/notes/new", json={"project": "Boat", "name": "A", "text": "t"}, headers=ok()))
    service.project_lock.acquire()
    try:
        t = threading.Thread(target=go)
        t.start()
        t.join(0.3)
        assert t.is_alive() and not done  # held back by the lock
        r = client.post("/api/notes/new", json={"name": "D", "text": "t"}, headers=ok())
        assert r.status_code == 200  # the Desktop does not wait
    finally:
        service.project_lock.release()
    t.join(5)
    assert done and done[0].status_code == 200


def test_the_voice_tool_and_the_page_list_agree(parts, tmp_path):
    from jarvis.tools.notes import Notes
    client, service, hub, _ = parts
    tool = Notes(folder=lambda: desktop(tmp_path), open_file=lambda p: None)
    service._take_notes(None, tool)
    seen = pub(hub)
    tool.run({"action": "new", "title": "Voice", "text": "hello"})
    assert {"type": "notes"} in seen
    assert [n["name"] for n in client.get("/api/notes").json()["groups"][0]["notes"]] == ["Voice"]


def _fake_link(monkeypatch, tmp_path, name="link.txt"):
    """Makes `name` look like a link to tmp/outside.txt, for a PC that cannot make real links."""
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8", newline="")
    link = desktop(tmp_path) / name
    link.write_text("placeholder", encoding="utf-8", newline="")
    real_resolve, real_is_symlink = Path.resolve, Path.is_symlink
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **k: real_resolve(outside if self == link else self, *a, **k))
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self == link else real_is_symlink(self))
    return outside


def test_a_link_is_answered_as_a_missing_note_even_without_link_privilege(parts, tmp_path, monkeypatch):
    client, *_ = parts
    outside = _fake_link(monkeypatch, tmp_path)
    assert client.get("/api/notes/read", params={"name": "link"}).status_code == 404
    assert client.post("/api/notes/append", json={"name": "link", "text": "x"}, headers=ok()).status_code == 404
    assert client.post("/api/notes/delete", json={"name": "link"}, headers=ok()).status_code == 404
    assert client.post("/api/notes/new", json={"name": "link", "text": "x"}, headers=ok()).json()["name"] \
        == "link (2)"
    assert outside.read_text(encoding="utf-8") == "secret"
    assert "link" not in [n["name"] for n in client.get("/api/notes").json()["groups"][0]["notes"]]


def test_every_txt_file_the_voice_tool_reaches_is_listed_and_usable(parts, tmp_path):
    client, *_ = parts
    d = desktop(tmp_path)
    odd = ["x" * 70, ".hidden", "..", "a  b"]
    for stem in odd:
        (d / f"{stem}.txt").write_text("hello", encoding="utf-8", newline="")
    names = [n["name"] for n in client.get("/api/notes").json()["groups"][0]["notes"]]
    assert sorted(names) == sorted(odd)
    for stem in odd:
        r = client.get("/api/notes/read", params={"name": stem})
        assert r.status_code == 200 and r.json()["text"] == "hello", stem
        assert client.post("/api/notes/append", json={"name": stem, "text": "more"}, headers=ok()).status_code == 204
        assert client.post("/api/notes/delete", json={"name": stem}, headers=ok()).status_code == 204
    assert list(d.iterdir()) == []


@pytest.mark.parametrize("stem", ["shopping ", " shopping"])
def test_a_name_with_a_space_at_either_end_is_that_very_note_never_the_trimmed_one(parts, tmp_path, stem):
    client, _, _, bin_ = parts
    d = desktop(tmp_path)
    odd, plain = d / f"{stem}.txt", d / "shopping.txt"
    odd.write_text("SPACE NOTE\n", encoding="utf-8", newline="")
    plain.write_text("PLAIN NOTE\n", encoding="utf-8", newline="")
    assert sorted(n["name"] for n in client.get("/api/notes").json()["groups"][0]["notes"]) \
        == sorted([stem, "shopping"])
    r = client.get("/api/notes/read", params={"name": stem})
    assert r.status_code == 200 and (r.json()["name"], r.json()["text"]) == (stem, "SPACE NOTE\n")
    assert client.post("/api/notes/append", json={"name": stem, "text": "added"}, headers=ok()).status_code == 204
    assert odd.read_text(encoding="utf-8") == "SPACE NOTE\nadded\n"
    assert plain.read_text(encoding="utf-8") == "PLAIN NOTE\n"
    assert client.post("/api/notes/delete", json={"name": stem}, headers=ok()).status_code == 204
    assert bin_.got == [odd] and plain.exists()


def test_a_name_with_a_space_at_either_end_is_usable_when_it_is_the_only_one(parts, tmp_path):
    client, _, _, bin_ = parts
    odd = desktop(tmp_path) / "shopping .txt"
    odd.write_text("SPACE NOTE\n", encoding="utf-8", newline="")
    assert client.get("/api/notes/read", params={"name": "shopping "}).json()["text"] == "SPACE NOTE\n"
    assert client.post("/api/notes/append", json={"name": "shopping ", "text": "x"}, headers=ok()).status_code == 204
    assert client.post("/api/notes/delete", json={"name": "shopping "}, headers=ok()).status_code == 204
    assert bin_.got == [odd]


def test_a_name_with_a_space_at_either_end_is_never_trimmed_onto_another_note(parts, tmp_path):
    client, _, _, bin_ = parts
    plain = desktop(tmp_path) / "shopping.txt"
    plain.write_text("PLAIN NOTE\n", encoding="utf-8", newline="")
    for name in ("shopping ", " shopping"):
        assert client.get("/api/notes/read", params={"name": name}).status_code == 404
        assert client.post("/api/notes/append", json={"name": name, "text": "x"}, headers=ok()).status_code == 404
        assert client.post("/api/notes/delete", json={"name": name}, headers=ok()).status_code == 404
    assert plain.read_text(encoding="utf-8") == "PLAIN NOTE\n" and bin_.got == []


# --- notes saved in ANSI by old Notepad (data-D3) --------------------------------

@pytest.fixture
def ansi(monkeypatch):
    """The Windows ANSI code page, fixed to Baltic so the tests do not depend on this PC's."""
    monkeypatch.setattr(api, "ANSI", "cp1257")
    return "cp1257"


def test_an_ansi_note_is_read_and_listed_with_its_estonian_letters(parts, tmp_path, ansi):
    client, *_ = parts
    (desktop(tmp_path) / "old.txt").write_bytes("Jõulud\r\närata\r\n".encode(ansi))
    body = client.get("/api/notes/read", params={"name": "old"}).json()
    assert body["text"] == "Jõulud\r\närata\r\n" and body["chars"] == 15 and body["cut"] is False
    note = client.get("/api/notes").json()["groups"][0]["notes"][0]
    assert note["preview"] == "Jõulud" and note["lines"] == 2


def test_utf8_with_and_without_a_bom_is_still_read_as_utf8(parts, tmp_path, ansi):
    client, *_ = parts
    (desktop(tmp_path) / "a.txt").write_bytes("Jõulud".encode("utf-8"))
    (desktop(tmp_path) / "b.txt").write_bytes(b"\xef\xbb\xbf" + "ärata".encode("utf-8"))
    assert client.get("/api/notes/read", params={"name": "a"}).json()["text"] == "Jõulud"
    assert client.get("/api/notes/read", params={"name": "b"}).json()["text"] == "ärata"


def test_a_preview_cut_inside_a_utf8_letter_is_still_utf8(parts, tmp_path, ansi):
    client, *_ = parts
    raw = ("x" * (api.PREVIEW_BYTES - 1) + "õ\n").encode("utf-8")  # the 'õ' straddles the preview's end
    (desktop(tmp_path) / "edge.txt").write_bytes(b"\xc3\xb5 j\xc3\xb5ulud\n" + raw)
    note = client.get("/api/notes").json()["groups"][0]["notes"][0]
    assert note["preview"] == "õ jõulud"


def test_decoding_never_raises():
    for raw in (b"", b"\xff", b"\xfe\xff\x00", b"\xef\xbb", b"\x81\x8d\x8f\x90\x9d"):
        assert isinstance(api._decode(raw), str)


def test_append_to_an_ansi_note_keeps_its_code_page_and_crlf(parts, tmp_path, ansi):
    client, *_ = parts
    f = desktop(tmp_path) / "old.txt"
    f.write_bytes("Jõulud\r\närata".encode(ansi))
    r = client.post("/api/notes/append", json={"name": "old", "text": "küpsised"}, headers=ok())
    assert r.status_code == 204
    assert f.read_bytes() == "Jõulud\r\närata\r\nküpsised\r\n".encode(ansi)


def test_append_to_an_ansi_note_refuses_a_letter_its_code_page_cannot_hold(parts, tmp_path, ansi):
    client, *_ = parts
    f = desktop(tmp_path) / "old.txt"
    f.write_bytes("Jõulud\r\n".encode(ansi))
    r = client.post("/api/notes/append", json={"name": "old", "text": "snow ☃"}, headers=ok())
    assert r.status_code == 400
    assert r.json() == {"error": "Jarvis can't add to old: it's saved in a format he'd spoil. "
                                 "Open it in Notepad and save it as UTF-8 first."}
    assert f.read_bytes() == "Jõulud\r\n".encode(ansi)


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be"])
def test_append_to_a_utf16_note_keeps_utf16(parts, tmp_path, codec):
    client, *_ = parts
    bom = b"\xff\xfe" if codec.endswith("le") else b"\xfe\xff"
    f = desktop(tmp_path) / "wide.txt"
    f.write_bytes(bom + "héllo".encode(codec))
    r = client.post("/api/notes/append", json={"name": "wide", "text": "wörld"}, headers=ok())
    assert r.status_code == 204
    assert f.read_bytes() == bom + "héllo\nwörld\n".encode(codec)


def test_append_to_a_utf8_bom_note_with_crlf_keeps_both(parts, tmp_path):
    client, *_ = parts
    f = desktop(tmp_path) / "b.txt"
    f.write_bytes(b"\xef\xbb\xbfone\r\n")
    client.post("/api/notes/append", json={"name": "b", "text": "two\nthree"}, headers=ok())
    assert f.read_bytes() == b"\xef\xbb\xbfone\r\ntwo\r\nthree\r\n"


def test_append_to_a_bom_only_file_adds_no_blank_line(parts, tmp_path):
    client, *_ = parts
    f = desktop(tmp_path) / "b.txt"
    f.write_bytes(b"\xef\xbb\xbf")
    client.post("/api/notes/append", json={"name": "b", "text": "x"}, headers=ok())
    assert f.read_bytes() == b"\xef\xbb\xbfx\n"


def test_the_voice_tool_still_refuses_to_add_to_an_ansi_note(tmp_path):
    from jarvis.tools.notes import Notes
    f = tmp_path / "old.txt"
    f.write_bytes("Jõulud\r\n".encode("cp1257"))
    tool = Notes(folder=lambda: tmp_path, open_file=lambda p: None)
    with pytest.raises(ValueError, match="format I'd spoil"):
        tool.run({"action": "add", "title": "old", "text": "x"})
    assert f.read_bytes() == "Jõulud\r\n".encode("cp1257")


# --- a huge note is never loaded whole (data-D4, security-S2, security-S5) -------

class _Counted:
    """A file handle that records how many bytes were read through it."""

    def __init__(self, handle, got):
        self._handle, self._got = handle, got

    def __getattr__(self, name):
        return getattr(self._handle, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._handle.close()

    def read(self, n=-1):
        data = self._handle.read(n)
        self._got.append(len(data))
        return data


def count_reads(monkeypatch, name):
    """The bytes read from the file `name`; reading it whole with read_bytes fails the test."""
    got = []
    real_open_, real_read = Path.open, Path.read_bytes

    def spy_open(self, *a, **k):
        handle = real_open_(self, *a, **k)
        return _Counted(handle, got) if self.name == name else handle

    def no_whole(self):
        assert self.name != name, "the whole note was read"
        return real_read(self)
    monkeypatch.setattr(Path, "open", spy_open)
    monkeypatch.setattr(Path, "read_bytes", no_whole)
    return got


def test_listing_reads_only_the_start_of_a_note_and_counts_lines_within_it(parts, tmp_path, monkeypatch):
    client, *_ = parts
    (desktop(tmp_path) / "mid.txt").write_bytes(b"line\n" * (api.PREVIEW_BYTES // 5 + 100))
    (desktop(tmp_path) / "small.txt").write_bytes(b"a\nb\n")
    got = count_reads(monkeypatch, "mid.txt")
    notes = {n["name"]: n for n in client.get("/api/notes").json()["groups"][0]["notes"]}
    assert notes["mid"]["lines"] is None and notes["mid"]["preview"] == "line"
    assert notes["small"]["lines"] == 2
    assert sum(got) <= api.PREVIEW_BYTES + 1


def test_reading_a_huge_note_reads_only_its_start_and_says_it_is_cut(parts, tmp_path, monkeypatch):
    client, *_ = parts
    (desktop(tmp_path) / "huge.txt").write_bytes(b"x" * (api.BIG_BYTES * 3))
    got = count_reads(monkeypatch, "huge.txt")
    body = client.get("/api/notes/read", params={"name": "huge"}).json()
    assert body["text"] == "x" * api.READ_CAP and body["cut"] is True and body["chars"] is None
    assert sum(got) <= api.BIG_BYTES + 1


def test_a_note_up_to_big_bytes_still_gives_its_exact_length(parts, tmp_path, monkeypatch):
    client, *_ = parts
    (desktop(tmp_path) / "long.txt").write_bytes("õ".encode("utf-8") * (api.READ_CAP * 2))
    body = client.get("/api/notes/read", params={"name": "long"}).json()
    assert len(body["text"]) == api.READ_CAP and body["cut"] is True and body["chars"] == api.READ_CAP * 2


def test_adding_to_a_huge_note_reads_only_its_ends(parts, tmp_path, monkeypatch):
    client, *_ = parts
    f = desktop(tmp_path) / "huge.txt"
    f.write_bytes(b"row\r\n" * (api.BIG_BYTES // 5 * 3) + b"last")
    got = count_reads(monkeypatch, "huge.txt")
    r = client.post("/api/notes/append", json={"name": "huge", "text": "more"}, headers=ok())
    assert r.status_code == 204
    assert sum(got) <= 3 * api.SNIFF_BYTES
    monkeypatch.undo()
    assert f.read_bytes().endswith(b"row\r\nlast\r\nmore\r\n")


def test_adding_to_a_big_note_whose_ansi_letters_are_only_at_the_end_keeps_ansi(parts, tmp_path, ansi):
    client, *_ = parts
    f = desktop(tmp_path) / "big.txt"
    body = b"plain\n" * (api.SNIFF_BYTES // 2) + "Jõulud\n".encode(ansi)
    f.write_bytes(body)
    r = client.post("/api/notes/append", json={"name": "big", "text": "ärata"}, headers=ok())
    assert r.status_code == 204
    assert f.read_bytes() == body + "ärata\n".encode(ansi)


def test_adding_to_a_big_utf8_note_cut_inside_a_letter_stays_utf8(parts, tmp_path, ansi):
    client, *_ = parts
    f = desktop(tmp_path) / "big.txt"
    body = "õ".encode("utf-8") * api.SNIFF_BYTES + b"\n"  # both ends of what is read cut a letter in two
    f.write_bytes(body)
    client.post("/api/notes/append", json={"name": "big", "text": "ä"}, headers=ok())
    assert f.read_bytes() == body + "ä\n".encode("utf-8")
