"""Area B, routes: make, rename and delete a project from the page (spec PART 1, sections 2.2, 5.3 to 5.5, 10.3).

Every test builds a real service on `tmp_path`; the Recycle Bin is always the injected FakeBin."""

import json
import os
import shutil
import threading
import time
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.projects import BAD_NAME, LEAVING, NO_NAME, Projects
from jarvis.recycle import RecycleError
from jarvis.reminders import Reminders
from jarvis.tools.projects import ProjectTools
from jarvis.web.api import projects as api
from jarvis.web.errors import PROJECT_TROUBLE
from jarvis.chats import Chats
from jarvis.web.hub import Hub, follow_chats, from_page
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import NO_PROJECT, JarvisService

LOCAL = "http://127.0.0.1:8765"


def ok(origin=LOCAL):
    return {"origin": origin}


class FakeBin:
    """The Recycle Bin: records each path and moves it into tmp_path / "bin". `fail`: raise that instead;
    `hold`: wait for that event first (as a question Windows asks on the PC would)."""

    def __init__(self, tmp_path):
        self.root = tmp_path / "bin"
        self.paths = []
        self.fail = None
        self.hold = None
        self.entered = threading.Event()

    def __call__(self, path):
        self.entered.set()
        if self.hold is not None:
            assert self.hold.wait(10)
        if self.fail is not None:
            raise self.fail
        self.paths.append(path)
        self.root.mkdir(exist_ok=True)
        shutil.move(str(path), str(self.root / f"{len(self.paths)}-{path.name}"))


class QuietBrain:
    """A brain that is answering (`busy`) or not."""

    def __init__(self):
        self.busy = False
        self.held = 0

    @contextmanager
    def quiet(self, why=None):
        if self.busy:
            if why is not None:
                why.append("turn")
            yield False
            return
        self.held += 1
        try:
            yield True
        finally:
            self.held -= 1


def app_for(tmp_path, brain=None, recycle=None, assistant=None, tools=True):
    projects = Projects(tmp_path)
    chats = Chats(tmp_path, projects=projects)  # as the app has it: the hub follows the open chat
    hub = Hub(chats.history_path(chats.current().id), project=None, chat=chats.current().id)
    follow_chats(hub, chats)
    chats.follow_projects(projects)
    bin_ = recycle or FakeBin(tmp_path)
    service = JarvisService(hub, brain, MagicMock(), Config(data_dir=tmp_path), tmp_path / "config.toml", chats=chats,
                            assistant=assistant, reminders=Reminders(tmp_path / "reminders.json"),
                            memory=Memory(tmp_path / "memory.json"), projects=projects,
                            project_tools=ProjectTools(projects) if tools else None,
                            desktop=lambda: tmp_path / "Desktop", recycle=bin_)
    client = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    return client, service, hub, bin_


@pytest.fixture
def made(tmp_path):
    brain = QuietBrain()
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    got = []
    hub.add_client(got.append)
    return client, service, hub, bin_, brain, got


def post(client, path, body=None):
    return client.post(path, json=body, headers=ok()) if body is not None else client.post(path, headers=ok())


def folders(tmp_path):
    root = tmp_path / "projects"
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


def types(got):
    return [e["type"] for e in got]


def texts(path):
    return [json.loads(line)["text"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def make_project(service, name, open_it=False):
    store = service.project_store
    with from_page():
        store.open(name)
        if not open_it:
            store.close()


# --- the guard ---------------------------------------------------------------------------

@pytest.mark.parametrize("path,body", [("/api/projects/new", {"name": "boat"}),
                                       ("/api/projects/rename", {"name": "boat", "to": "ship"}),
                                       ("/api/projects/delete", {"name": "boat"})])
def test_every_new_post_needs_the_page_origin(made, tmp_path, path, body):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    assert client.post(path, json=body).status_code == 403
    assert client.post(path, json=body, headers=ok("http://evil.com")).status_code == 403
    assert folders(tmp_path) == ["boat"] and bin_.paths == []


@pytest.mark.parametrize("path", ["/api/projects/new", "/api/projects/rename", "/api/projects/delete"])
def test_a_body_that_is_not_an_object_is_refused(made, path):
    client = made[0]
    r = client.post(path, content=b"[1]", headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": "Expected a JSON object"}


# --- new ---------------------------------------------------------------------------------

def test_new_makes_and_opens_the_project(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    r = post(client, "/api/projects/new", {"name": "  Boat  hull "})
    assert r.status_code == 200
    assert r.json() == {"name": "Boat hull", "said": "Made a new project called Boat hull, sir."}
    assert service.project_store.current() == "Boat hull" and hub.project == "Boat hull"
    assert "projects" in types(got) and "history" in types(got)
    history = next(e for e in got if e["type"] == "history")
    assert history["project"] == "Boat hull" and history["items"] == []
    last = [e for e in got if e["type"] == "projects"][-1]
    assert last["open"] == "Boat hull" and last["items"][0]["name"] == "Boat hull"


@pytest.mark.parametrize("asked", ["boat", "BOAT", " Boat "])
def test_new_with_a_name_that_exists_is_refused(made, tmp_path, asked):
    client, service, hub, bin_, brain, got = made
    make_project(service, "Boat")
    got.clear()
    r = post(client, "/api/projects/new", {"name": asked})
    assert r.status_code == 409 and r.json() == {"error": "There is already a project called Boat, sir."}
    assert service.project_store.current() is None and got == []


@pytest.mark.parametrize("bad,sentence", [("", NO_NAME), ("the", NO_NAME), ("../x", BAD_NAME), ("con", BAD_NAME),
                                          ("x" * 41, BAD_NAME)])
def test_new_with_a_bad_name(made, tmp_path, bad, sentence):
    client = made[0]
    r = post(client, "/api/projects/new", {"name": bad})
    assert r.status_code == 400 and r.json() == {"error": sentence}
    assert folders(tmp_path) == []


@pytest.mark.parametrize("body", [{}, {"name": 3}, {"name": None}, {"name": ["boat"]}])
def test_new_with_a_name_that_is_not_a_string(made, body):
    r = post(made[0], "/api/projects/new", body)
    assert r.status_code == 400 and r.json() == {"error": "name must be a string"}


def test_new_without_project_tools(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=QuietBrain(), tools=False)
    r = post(client, "/api/projects/new", {"name": "boat"})
    assert r.status_code == 400 and r.json() == {"error": "Projects aren't available right now."}
    assert r.json()["error"] == api.PROJECTS_OFF
    assert folders(tmp_path) == []


def test_new_without_a_store(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=QuietBrain())
    service.project_store = None
    r = post(client, "/api/projects/new", {"name": "boat"})
    assert r.status_code == 400 and r.json() == {"error": api.PROJECTS_OFF}


def test_new_when_the_disk_fails(made, tmp_path, monkeypatch, caplog):
    client, service, hub, bin_, brain, got = made

    def broken(name):
        raise OSError("disk full")
    monkeypatch.setattr(service.project_tools, "open", broken)
    r = post(client, "/api/projects/new", {"name": "boat"})
    assert r.status_code == 500 and r.json() == {"error": PROJECT_TROUBLE}
    assert "disk full" in caplog.text


def test_new_is_allowed_while_a_turn_runs(made):
    client, service, hub, bin_, brain, got = made
    brain.busy = True
    assert post(client, "/api/projects/new", {"name": "boat"}).status_code == 200


def test_new_takes_the_project_lock(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    answers = []
    with service.project_lock:
        t = threading.Thread(target=lambda: answers.append(post(client, "/api/projects/new", {"name": "boat"})))
        t.start()
        time.sleep(0.3)
        assert answers == [] and folders(tmp_path) == []
    t.join(5)
    assert answers[0].status_code == 200


def test_new_of_a_project_on_its_way_to_the_bin(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    service.project_store.hide("boat")
    r = post(client, "/api/projects/new", {"name": "Boat"})
    assert r.status_code == 400 and r.json() == {"error": LEAVING.format(name="Boat")}
    assert folders(tmp_path) == []


# --- rename ------------------------------------------------------------------------------

def test_rename_a_closed_project(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    got.clear()
    r = post(client, "/api/projects/rename", {"name": "BOAT", "to": " ship "})
    assert r.status_code == 200 and r.json() == {"name": "ship"}
    assert folders(tmp_path) == ["ship"]
    meta = json.loads((tmp_path / "projects" / "ship" / "project.json").read_text(encoding="utf-8"))
    assert meta["name"] == "ship"
    assert [i["name"] for i in service.projects()["items"]] == ["ship"]
    assert types(got) == ["notes", "projects"]
    assert got[-1]["items"][0]["name"] == "ship" and got[-1]["open"] is None
    assert hub.project is None and brain.held == 0


def test_rename_the_open_project_keeps_everything(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    store = service.project_store
    hub.user("hull?", "typed")
    hub.reply("Round, sir.", [], done=True)
    store.add_exchange("boat", "hull?", "Round, sir.")
    store.add_picture("boat", b"\xff\xd8jpeg", "this hull")
    (store.folder("boat") / "record.txt").write_text("the record", encoding="utf-8")
    (store.folder("boat") / "notes").mkdir()
    (store.folder("boat") / "notes" / "keel.txt").write_text("deep", encoding="utf-8")
    got.clear()
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "ship"})
    assert r.status_code == 200 and r.json() == {"name": "ship"}
    assert folders(tmp_path) == ["ship"]
    assert json.loads((tmp_path / "open_project.json").read_text(encoding="utf-8")) == {"name": "ship"}
    assert store.current() == "ship" and Projects(tmp_path).current() == "ship"
    log_path = store.folder("ship") / "chats" / service.chats.current().id / "history.jsonl"
    assert hub.project == "ship" and hub.path == log_path
    assert types(got) == ["history", "notes", "projects"]
    assert got[0]["project"] == "ship" and [e["text"] for e in got[0]["items"]] == ["hull?", "Round, sir."]
    assert store.record("ship") == "the record"
    assert [e["user"] for e in store.exchanges("ship")] == ["hull?"]
    assert len(store.pictures("ship")) == 1
    assert (store.folder("ship") / "notes" / "keel.txt").read_text(encoding="utf-8") == "deep"
    item = got[-1]["items"][0]
    assert item["name"] == "ship" and item["open"] is True
    assert (item["messages"], item["notes"], item["pictures"]) == (2, 1, 1)
    hub.user("and the keel?", "typed")
    assert texts(log_path) == ["hull?", "Round, sir.", "and the keel?"]
    assert folders(tmp_path) == ["ship"]


def test_rename_to_the_same_spelling_changes_nothing(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    got.clear()
    r = post(client, "/api/projects/rename", {"name": "BOAT", "to": "boat"})
    assert r.status_code == 200 and r.json() == {"name": "boat"}
    assert got == [] and folders(tmp_path) == ["boat"]


def test_a_case_only_rename(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "Boat"})
    assert r.status_code == 200 and r.json() == {"name": "Boat"}
    assert folders(tmp_path) == ["Boat"] and hub.project == "Boat" and service.project_store.current() == "Boat"


def test_rename_to_a_name_that_is_taken(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    make_project(service, "Ship")
    got.clear()
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "SHIP"})
    assert r.status_code == 409 and r.json() == {"error": "There is already a project called Ship, sir."}
    assert folders(tmp_path) == ["Ship", "boat"] and got == []


def test_rename_of_an_unknown_project(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    r = post(client, "/api/projects/rename", {"name": "raft", "to": "ship"})
    assert r.status_code == 404 and r.json() == {"error": NO_PROJECT.format(name="raft")}
    assert got == []


@pytest.mark.parametrize("bad,sentence", [("", NO_NAME), ("../x", BAD_NAME), ("x" * 41, BAD_NAME)])
def test_rename_to_a_bad_name(made, tmp_path, bad, sentence):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    r = post(client, "/api/projects/rename", {"name": "boat", "to": bad})
    assert r.status_code == 400 and r.json() == {"error": sentence}
    assert folders(tmp_path) == ["boat"]


@pytest.mark.parametrize("body,sentence", [({"to": "ship"}, "name must be a string"),
                                           ({"name": 1, "to": "ship"}, "name must be a string"),
                                           ({"name": "boat"}, "to must be a string"),
                                           ({"name": "boat", "to": False}, "to must be a string")])
def test_rename_with_fields_that_are_not_strings(made, body, sentence):
    r = post(made[0], "/api/projects/rename", body)
    assert r.status_code == 400 and r.json() == {"error": sentence}


def test_rename_without_a_store(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=QuietBrain())
    service.project_store = None
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "ship"})
    assert r.status_code == 400 and r.json() == {"error": api.PROJECTS_OFF}


def test_rename_while_jarvis_answers_is_refused(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    brain.busy = True
    got.clear()
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "ship"})
    assert r.status_code == 409 and r.json() == {"error": api.BUSY}
    assert api.BUSY == "Jarvis is in the middle of an answer, sir; try again when he's done."
    assert folders(tmp_path) == ["boat"] and hub.project == "boat" and got == []


def test_rename_when_windows_will_not_rename_the_folder(made, tmp_path, monkeypatch, caplog):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    path = hub.path
    got.clear()

    def refuse(src, dst):
        raise PermissionError("a file is open")
    monkeypatch.setattr(os, "rename", refuse)
    r = post(client, "/api/projects/rename", {"name": "boat", "to": "ship"})
    assert r.status_code == 409
    assert r.json() == {"error": "Windows wouldn't rename boat; a file in it may be open in another program. "
                                 "Nothing was changed."}
    assert "a file is open" in caplog.text
    assert folders(tmp_path) == ["boat"] and hub.path == path and hub.project == "boat"
    assert service.project_store.current() == "boat" and got == []


def test_a_reply_still_being_written_lands_in_the_renamed_log(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    store = service.project_store
    log_path = store.folder("ship") / "chats" / service.chats.current().id / "history.jsonl"
    hub.user("long question?", "voice")
    rid = hub.reply("The first half", [], done=False)
    with from_page():
        store.close()  # the page went to the general chat meanwhile
    assert post(client, "/api/projects/rename", {"name": "boat", "to": "ship"}).status_code == 200
    hub.reply("The first half, and the second.", [], done=True, reply_id=rid)
    assert folders(tmp_path) == ["ship"]
    assert texts(log_path) == ["long question?", "The first half, and the second."]


def test_a_question_asked_just_before_gets_its_reply_in_the_renamed_log(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    log_path = service.project_store.folder("ship") / "chats" / service.chats.current().id / "history.jsonl"
    hub.user("asked just before", "typed")  # published, not yet in the brain
    assert post(client, "/api/projects/rename", {"name": "boat", "to": "ship"}).status_code == 200
    hub.reply("The answer.", [], done=True)
    assert folders(tmp_path) == ["ship"]
    assert texts(log_path) == ["asked just before", "The answer."]


def test_rename_holds_the_brain_still_and_lets_go(made, tmp_path, monkeypatch):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    seen = []
    real = service.project_store.rename

    def watch(old, new):
        seen.append((brain.held, service.project_lock.locked()))
        return real(old, new)
    monkeypatch.setattr(service.project_store, "rename", watch)
    assert post(client, "/api/projects/rename", {"name": "boat", "to": "ship"}).status_code == 200
    assert seen == [(1, True)] and brain.held == 0 and not service.project_lock.locked()


def test_rename_with_no_brain_yet(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=None)
    make_project(service, "boat")
    assert post(client, "/api/projects/rename", {"name": "boat", "to": "ship"}).json() == {"name": "ship"}


def test_open_waits_while_a_rename_holds_the_project_lock(made, tmp_path, monkeypatch):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    make_project(service, "gearbox")
    inside, go_on = threading.Event(), threading.Event()
    real = service.project_store.rename

    def slow(old, new):
        inside.set()
        assert go_on.wait(10)
        return real(old, new)
    monkeypatch.setattr(service.project_store, "rename", slow)
    answers = {}
    renamer = threading.Thread(target=lambda: answers.setdefault(
        "rename", post(client, "/api/projects/rename", {"name": "boat", "to": "ship"})))
    renamer.start()
    assert inside.wait(5)
    opener = threading.Thread(target=lambda: answers.setdefault(
        "open", post(client, "/api/projects/open", {"name": "gearbox"})))
    opener.start()
    time.sleep(0.3)
    assert "open" not in answers and service.project_store.current() is None
    go_on.set()
    renamer.join(5)
    opener.join(5)
    assert answers["rename"].status_code == 200 and answers["open"].status_code == 200
    assert service.project_store.current() == "gearbox"


# --- delete -------------------------------------------------------------------------------

def test_delete_a_closed_project(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    make_project(service, "gearbox")
    folder = service.project_store.folder("boat")
    got.clear()
    r = post(client, "/api/projects/delete", {"name": "BOAT"})
    assert r.status_code == 204 and r.content == b""
    assert bin_.paths == [folder] and not folder.exists()
    assert folders(tmp_path) == ["gearbox"]
    assert types(got) == ["projects", "notes", "projects"]
    assert [i["name"] for i in got[0]["items"]] == ["gearbox"]  # hidden while it was moved
    assert [i["name"] for i in got[-1]["items"]] == ["gearbox"]
    assert brain.held == 0 and not service.project_lock.locked()


def test_delete_the_open_project_closes_it_first(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    hub.user("hull?", "typed")
    hub.reply("Round.", [], done=True)
    folder = service.project_store.folder("boat")
    got.clear()
    r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 204
    assert service.project_store.current() is None and hub.project is None
    assert hub.path == service.new_general_log() and not (tmp_path / "open_project.json").exists()
    history = next(e for e in got if e["type"] == "history")
    assert "project" not in history
    assert types(got).index("history") < len(got) - 2
    assert types(got)[-2:] == ["notes", "projects"]
    assert bin_.paths == [folder] and folders(tmp_path) == []


def test_delete_never_touches_the_cad_folder(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    cad = tmp_path / "Documents" / "Jarvis CAD" / "boat"
    cad.mkdir(parents=True)
    (cad / "part.sldprt").write_bytes(b"part")
    service.project_store.set_cad_folder("boat", cad)
    assert post(client, "/api/projects/delete", {"name": "boat"}).status_code == 204
    assert (cad / "part.sldprt").read_bytes() == b"part"
    assert bin_.paths == [service.project_store.folder("boat")]


def test_delete_while_jarvis_answers_is_refused(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    brain.busy = True
    got.clear()
    r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 409 and r.json() == {"error": api.BUSY}
    assert folders(tmp_path) == ["boat"] and service.project_store.current() == "boat" and hub.project == "boat"
    assert bin_.paths == [] and got == []


def test_delete_of_an_unknown_project(made):
    client, service, hub, bin_, brain, got = made
    r = post(client, "/api/projects/delete", {"name": "raft"})
    assert r.status_code == 404 and r.json() == {"error": NO_PROJECT.format(name="raft")}
    assert bin_.paths == [] and got == []


@pytest.mark.parametrize("body", [{}, {"name": 2}, {"name": None}])
def test_delete_with_a_name_that_is_not_a_string(made, body):
    r = post(made[0], "/api/projects/delete", body)
    assert r.status_code == 400 and r.json() == {"error": "name must be a string"}


def test_delete_without_a_store(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=QuietBrain())
    service.project_store = None
    r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 400 and r.json() == {"error": api.PROJECTS_OFF}


def test_delete_works_without_project_tools(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=QuietBrain(), tools=False)
    make_project(service, "boat", open_it=True)
    assert post(client, "/api/projects/delete", {"name": "boat"}).status_code == 204
    assert service.project_store.current() is None and hub.project is None and folders(tmp_path) == []


@pytest.mark.parametrize("error", [RecycleError("in use"), PermissionError("in use")])
def test_delete_the_bin_refuses(made, tmp_path, caplog, error):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    bin_.fail = error
    got.clear()
    r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 409
    assert r.json() == {"error": "Windows wouldn't move boat to the Recycle Bin; a file in it may be open in another "
                                 "program. The project is still there."}
    assert r.json()["error"] == api.DELETE_LOCKED.format(name="boat")
    assert "in use" in caplog.text
    assert folders(tmp_path) == ["boat"]
    assert [i["name"] for i in service.projects()["items"]] == ["boat"]
    assert types(got) == ["projects", "notes", "projects"]
    assert got[0]["items"] == [] and [i["name"] for i in got[-1]["items"]] == ["boat"]  # listed again


def test_delete_of_the_open_project_the_bin_refuses_leaves_it_closed(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    bin_.fail = RecycleError("in use")
    r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 409
    assert r.json() == {"error": "Windows wouldn't move boat to the Recycle Bin; a file in it may be open in another "
                                 "program. The project is still there. It is closed now."}
    assert r.json()["error"] == api.DELETE_LOCKED_CLOSED.format(name="boat")
    assert service.project_store.current() is None and hub.project is None
    assert folders(tmp_path) == ["boat"] and service.project_store.find("boat") == "boat"
    assert post(client, "/api/projects/open", {"name": "boat"}).status_code == 200  # usable again


def test_a_late_reply_goes_to_the_general_log_and_the_folder_stays_gone(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    hub.user("long question?", "voice")
    rid = hub.reply("The first half", [], done=False)
    hub.user("asked just before", "typed")
    folder = service.project_store.folder("boat")
    assert post(client, "/api/projects/delete", {"name": "boat"}).status_code == 204
    hub.reply("The first half, and the rest.", [], done=True, reply_id=rid)
    hub.reply("The answer.", [], done=True)
    assert not folder.exists() and folders(tmp_path) == []
    assert texts(service.new_general_log())[-2:] == ["The first half, and the rest.", "The answer."]


def test_a_folder_that_leads_out_of_the_projects_folder_is_not_moved(made, tmp_path, monkeypatch):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    from pathlib import Path
    real = Path.resolve
    folder = service.project_store.folder("boat")

    def resolve(self, *a, **kw):
        if self == folder:
            return tmp_path / "elsewhere" / "boat"
        return real(self, *a, **kw)
    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(RuntimeError):
        api.delete_project(service, hub, "boat")
    monkeypatch.setattr(Path, "resolve", real)
    assert bin_.paths == [] and folders(tmp_path) == ["boat"]
    assert service.project_store.find("boat") == "boat"


def test_an_exception_after_hiding_still_brings_the_project_back(made, tmp_path, monkeypatch):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")

    def broken(folder, general):
        raise RuntimeError("odd")
    monkeypatch.setattr(hub, "forget_dir", broken)
    got.clear()
    with pytest.raises(RuntimeError):
        api.delete_project(service, hub, "boat")
    assert service.project_store.find("boat") == "boat" and bin_.paths == []
    assert types(got) == ["projects", "notes", "projects"]


def test_while_the_bin_waits_nothing_else_waits_but_page_project_actions(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "gearbox")
    make_project(service, "boat", open_it=True)
    store = service.project_store
    folder = store.folder("boat")
    bin_.hold = threading.Event()
    answers = {}
    deleter = threading.Thread(target=lambda: answers.setdefault(
        "delete", post(client, "/api/projects/delete", {"name": "boat"})))
    deleter.start()
    try:
        assert bin_.entered.wait(5)
        # the brain is free: a turn could start
        still = []

        def hold_the_brain():
            assert brain.held == 0
            with brain.quiet() as free:
                still.append(free)
        t = threading.Thread(target=hold_the_brain)
        t.start()
        t.join(5)
        assert still == [True]
        # the hub is free: a question is saved (to the general chat: the project was closed)
        asker = threading.Thread(target=hub.user, args=("meanwhile", "voice"))
        asker.start()
        asker.join(5)
        assert not asker.is_alive() and texts(service.new_general_log())[-1] == "meanwhile"
        # the project is hidden everywhere
        assert [i["name"] for i in store.snapshot()["items"]] == ["gearbox"]
        hidden = [e for e in got if e["type"] == "projects"][-1]
        assert [i["name"] for i in hidden["items"]] == ["gearbox"]
        # a voice "open the project boat" is refused and makes nothing
        with pytest.raises(ValueError) as e:
            store.open("boat")
        assert str(e.value) == LEAVING.format(name="boat")
        with pytest.raises(ValueError) as e:
            service.project_tools.run("project", {"action": "open", "name": "Boat"})
        assert str(e.value) == "Boat is on its way to the Recycle Bin, sir; try again in a moment."
        assert store.current() is None and folders(tmp_path) == ["boat", "gearbox"]  # nothing made, still moving
        assert service.project_tools.run("project", {"action": "list"}).startswith("You have one project")
        # a page open of another project waits for the delete
        opener = threading.Thread(target=lambda: answers.setdefault(
            "open", post(client, "/api/projects/open", {"name": "gearbox"})))
        opener.start()
        time.sleep(0.3)
        assert "open" not in answers and store.current() is None
    finally:
        bin_.hold.set()
    deleter.join(5)
    opener.join(5)
    assert answers["delete"].status_code == 204 and answers["open"].status_code == 200
    assert store.current() == "gearbox" and not folder.exists()
    assert bin_.paths == [folder]


def test_the_real_brain_is_held_still_by_a_delete(tmp_path, monkeypatch):
    """With a real Brain: a turn holding the lock makes the delete 409, and a delete holds the lock while it closes
    and hides, never while the bin works."""
    from fakes import FakeClient

    from jarvis.brain import Brain
    from jarvis.tools.registry import ToolContext

    ctx = ToolContext(spotify=MagicMock(), config=Config(data_dir=tmp_path))
    brain = Brain(FakeClient(), ctx.config, ctx, clock=lambda: 0.0)
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    make_project(service, "boat")
    with brain._lock:
        r = post(client, "/api/projects/delete", {"name": "boat"})
    assert r.status_code == 409 and r.json() == {"error": api.BUSY}
    states = []
    bin_inner = bin_.__call__

    def watching(path):
        states.append(brain._lock.locked())
        bin_inner(path)
    service._recycle = watching
    assert post(client, "/api/projects/delete", {"name": "boat"}).status_code == 204
    assert states == [False] and not brain._lock.locked()


# --- the routes that were there --------------------------------------------------------------

def test_open_and_close_still_work(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat")
    r = post(client, "/api/projects/open", {"name": "boat"})
    assert r.status_code == 200 and r.json() == {"said": "Opened the project boat, sir."}
    assert hub.project == "boat"
    assert post(client, "/api/projects/close").status_code == 204
    assert hub.project is None


def test_the_projects_event_on_connect_has_the_counts(made, tmp_path):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    hub.user("q", "typed")
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = [ws.receive_json()]
        while first[-1]["type"] != "projects" and len(first) < 9:
            first.append(ws.receive_json())
    item = first[-1]["items"][0]
    assert first[-1]["open"] == "boat"
    assert set(item) == {"name", "used", "created", "open", "messages", "notes", "pictures"}
    assert item["open"] is True and item["messages"] == 1


# --- locks-L3: a background fold is refused with its own sentence -------------------------

@pytest.mark.parametrize("route,body", [("/api/projects/rename", {"name": "boat", "to": "ship"}),
                                        ("/api/projects/delete", {"name": "boat"})])
def test_rename_and_delete_during_a_fold_say_jarvis_is_tidying_up(tmp_path, route, body):
    from fakes import FakeClient

    from jarvis.brain import Brain
    from jarvis.tools.registry import ToolContext

    ctx = ToolContext(spotify=MagicMock(), config=Config(data_dir=tmp_path))
    brain = Brain(FakeClient(), ctx.config, ctx, clock=lambda: 0.0)
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    make_project(service, "boat")
    with brain._fold_lock:
        r = post(client, route, body)
    assert r.status_code == 409 and r.json() == {"error": api.FOLDING}
    assert api.FOLDING == "Jarvis is still tidying up after his last answer, sir; try again in a moment."
    assert folders(tmp_path) == ["boat"] and bin_.paths == []
    with brain._lock:
        r = post(client, route, body)
    assert r.status_code == 409 and r.json() == {"error": api.BUSY}


# --- data-D2: a fold that starts just after a turn never rebuilds a deleted project -----------

@pytest.mark.parametrize("when", ["while the folder moves", "after the folder moved"])
def test_a_fold_that_starts_after_a_turn_never_rebuilds_a_deleted_project(tmp_path, when):
    from types import SimpleNamespace

    from fakes import FakeClient

    from jarvis.brain import Brain
    from jarvis.tools.registry import ToolContext

    ctx = ToolContext(spotify=MagicMock(), config=Config(data_dir=tmp_path))
    brain = Brain(FakeClient(), ctx.config, ctx, clock=lambda: 0.0)
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    store = service.project_store
    brain.ctx.projects = store
    make_project(service, "boat")
    for i in range(4):
        store.add_exchange("boat", f"q{i}", f"a{i}")
    fold_gate, fold_in = threading.Event(), threading.Event()

    def gated_call(system, content, local, max_tokens=None):
        fold_in.set()
        assert fold_gate.wait(10)
        return SimpleNamespace(stop_reason="end_turn", content=[{"type": "text", "text": "A record."}])
    brain._fold_call = gated_call
    bin_.hold = threading.Event()
    answers = {}
    deleter = threading.Thread(target=lambda: answers.setdefault(
        "delete", post(client, "/api/projects/delete", {"name": "boat"})))
    deleter.start()
    assert bin_.entered.wait(5)  # hidden, closed, the brain free again: the turn's fold gets its lock now

    def fold_as_passes_do():
        record = brain.fold_record("boat", store.exchanges("boat"))
        store.apply_fold("boat", record)
    folder = threading.Thread(target=fold_as_passes_do)
    folder.start()
    assert fold_in.wait(5)  # it has read the exchanges and is asking the model
    if when == "while the folder moves":
        fold_gate.set()
        folder.join(5)
        bin_.hold.set()
        deleter.join(5)
    else:
        bin_.hold.set()
        deleter.join(5)
        fold_gate.set()
        folder.join(5)
    assert answers["delete"].status_code == 204
    assert folders(tmp_path) == []
    binned = bin_.root / "1-boat"
    assert not (binned / "record.txt").exists()
    assert len((binned / "exchanges.jsonl").read_text(encoding="utf-8").splitlines()) == 4


def test_the_store_never_writes_into_a_leaving_or_missing_project(tmp_path):
    store = Projects(tmp_path)
    store.open("boat")
    store.close()
    store.add_exchange("boat", "q", "a")
    store.hide("boat")
    store.apply_fold("boat", "rec")
    store.add_exchange("boat", "q2", "a2")
    assert store.add_picture("boat", b"\xff\xd8x", "what") is None
    folder = store.folder("boat")
    assert not (folder / "record.txt").exists() and not (folder / "pictures").exists()
    assert len(store.exchanges("boat")) == 1
    store.unhide("boat")
    shutil.rmtree(folder)
    store.apply_fold("boat", "rec")
    store.add_exchange("boat", "q3", "a3")
    assert store.add_picture("boat", b"\xff\xd8x", "what") is None
    assert not folder.exists()
