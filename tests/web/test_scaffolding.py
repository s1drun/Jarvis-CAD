"""S0, the redesign's scaffolding: the wiring every feature area builds on (spec PART 1, sections 1.1 and 10.1)."""

import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fakes import FakeClient, Turn
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.tools.notes import Notes
from jarvis.tools.registry import ToolContext
from fakes import follow_projects
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import JarvisService

LOCAL = "http://127.0.0.1:8765"
API = Path(__file__).resolve().parents[2] / "src" / "jarvis" / "web" / "api"


def ok(origin=LOCAL):
    return {"origin": origin}


def real_service(tmp_path, brain=None, hub=None, **kw):
    hub = hub or Hub(tmp_path / "history.jsonl")
    service = JarvisService(hub, brain, None, Config(data_dir=tmp_path), tmp_path / "config.toml", **kw)
    return service, hub


# --- the page's connection ------------------------------------------------------

def test_a_page_is_told_the_controls_between_state_and_reminders(tmp_path):
    service, hub = real_service(tmp_path)
    client = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = [ws.receive_json()]
        while first[-1]["type"] != "projects" and len(first) < 9:  # projects is last: never wait for more
            first.append(ws.receive_json())
    assert [e["type"] for e in first] == ["history", "settings", "state", "controls", "reminders", "memories",
                                          "projects"]
    assert first[3] == {"type": "controls", "muted": False, "paused": False}


def test_the_page_files_are_still_served(tmp_path):
    service, hub = real_service(tmp_path)
    client = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_no_router_imports_the_server_module():
    files = sorted(API.glob("*.py"))
    assert {f.name for f in files} >= {"__init__.py", "controls.py", "projects.py", "notes.py", "lists.py", "site.py"}
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert "jarvis.web.server" not in text, f.name
        assert "from jarvis.web import server" not in text, f.name


# --- the new errors and the JSON reader ---------------------------------------------

def test_conflict_and_trouble_are_answered_409_and_500(tmp_path, monkeypatch):
    from fastapi import APIRouter

    from jarvis.web import server
    from jarvis.web.errors import PROJECT_TROUBLE, Conflict, Trouble

    assert server.PROJECT_TROUBLE == PROJECT_TROUBLE
    assert not issubclass(Conflict, (ValueError, LookupError)) and not issubclass(Trouble, (ValueError, LookupError))
    extra = APIRouter()

    @extra.post("/api/test/conflict")
    async def conflict():
        raise Conflict("Busy, sir.")

    @extra.post("/api/test/trouble")
    async def trouble():
        raise Trouble("Broken, sir.")

    service, hub = real_service(tmp_path)
    monkeypatch.setattr("jarvis.web.api.controls.router", lambda s, h: extra)
    client = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    r = client.post("/api/test/conflict", headers=ok())
    assert r.status_code == 409 and r.json() == {"error": "Busy, sir."}
    r = client.post("/api/test/trouble", headers=ok())
    assert r.status_code == 500 and r.json() == {"error": "Broken, sir."}


def test_read_json_has_the_body_rules():
    import asyncio

    from jarvis.web.api import read_json

    class Req:
        headers = {}

        def __init__(self, raw: bytes):
            self.raw = raw

        async def stream(self):
            yield self.raw

    assert asyncio.run(read_json(Req(b'{"a": 1}'))) == {"a": 1}
    with pytest.raises(ValueError, match="^Expected a JSON body$"):
        asyncio.run(read_json(Req(b"bad")))
    with pytest.raises(ValueError, match="^Expected a JSON object$"):
        asyncio.run(read_json(Req(b"[1, 2]")))


# --- no real Recycle Bin or Desktop in a test ----------------------------------------

def test_the_real_recycle_bin_cannot_be_reached_in_a_test():
    from jarvis import recycle

    with pytest.raises(AssertionError, match="a test reached the real Recycle Bin"):
        recycle._shell32().SHFileOperationW(None)
    assert issubclass(recycle.RecycleError, OSError)


def test_the_desktop_is_a_temporary_folder_in_a_test(tmp_path, tmp_path_factory):
    service, _ = real_service(tmp_path)
    desktop = service.desktop_folder()
    assert desktop.name == "Desktop" and desktop.is_dir()
    assert Path(tmp_path_factory.getbasetemp()) in desktop.parents


def test_an_injected_desktop_and_recycle_bin_are_used(tmp_path):
    binned = []
    service, _ = real_service(tmp_path, desktop=lambda: tmp_path / "Desk", recycle=binned.append)
    assert service.desktop_folder() == tmp_path / "Desk"
    service.to_recycle_bin(tmp_path / "x")
    assert binned == [tmp_path / "x"]


def test_the_general_log_is_in_the_data_folder_without_a_chat_store(tmp_path):
    service, _ = real_service(tmp_path)
    assert service.new_general_log() == tmp_path / "history.jsonl"


def test_controls_without_an_assistant_are_off(tmp_path):
    service, _ = real_service(tmp_path)
    assert service.controls() == {"muted": False, "paused": False}
    service.assistant = SimpleNamespace(muted=True, paused=False)
    assert service.controls() == {"muted": True, "paused": False}
    service.assistant = MagicMock()  # a fake attribute is not True
    assert service.controls() == {"muted": False, "paused": False}


# --- the notes tool -------------------------------------------------------------------

def _notes(tmp_path):
    return Notes(folder=lambda: tmp_path / "Desktop", open_file=lambda p: None)


def test_notes_given_to_the_service_announce_changes(tmp_path):
    notes = _notes(tmp_path)
    service, _ = real_service(tmp_path, notes=notes)
    assert service.notes_tool is notes and notes.on_change == service.publish_notes


def test_notes_in_the_brain_at_construction_announce_changes(tmp_path):
    notes = _notes(tmp_path)
    brain = SimpleNamespace(ctx=SimpleNamespace(notes=notes))
    service, _ = real_service(tmp_path, brain=brain)
    assert service.notes_tool is notes and notes.on_change == service.publish_notes


def test_notes_in_a_brain_attached_later_announce_changes(tmp_path):
    notes = _notes(tmp_path)
    service, _ = real_service(tmp_path, starting=True)
    assert service.notes_tool is None
    config = Config(data_dir=tmp_path)
    brain = SimpleNamespace(config=config, ollama=None, on_switch=None,
                            ctx=SimpleNamespace(config=config, notes=notes, reminders=None, memory=None,
                                                projects=None, project_tools=None))
    service.attach(brain, None)
    assert service.notes_tool is notes and notes.on_change == service.publish_notes


def test_a_mock_brains_fake_notes_are_not_taken(tmp_path):
    brain = MagicMock()
    service, _ = real_service(tmp_path, brain=brain)
    assert service.notes_tool is None
    assert brain.ctx.notes.on_change != service.publish_notes


def test_publish_notes_sends_notes_then_projects(tmp_path):
    hub = MagicMock()
    service, _ = real_service(tmp_path, hub=hub)
    service.publish_notes()
    assert [c.args[0]["type"] for c in hub.publish.call_args_list] == ["notes", "projects"]
    assert hub.publish.call_args_list[0].args[0] == {"type": "notes"}


# --- the project counts follow the page log ---------------------------------------------

class CountingProjects(Projects):
    """B fills `listing()` with the counts; this stand-in counts the messages so the wiring can be seen."""

    def listing(self, only: str | None = None) -> dict:
        snap = self.snapshot()
        for item in snap["items"]:
            log = self.history_path(item["name"])
            item["messages"] = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
        return snap


def test_a_question_in_a_project_republishes_its_counts(tmp_path):
    store = CountingProjects(tmp_path)
    hub = Hub(tmp_path / "history.jsonl")
    follow_projects(hub, store, tmp_path / "history.jsonl")
    service, _ = real_service(tmp_path, hub=hub, projects=store)
    store.open("boat")
    events = []
    hub.add_client(events.append)
    hub.user("first", "typed")
    hub.user("second", "typed")
    counts = [e["items"][0]["messages"] for e in events if e["type"] == "projects"]
    assert counts == [1, 2]
    assert service.projects()["items"][0]["messages"] == 2


def test_a_question_in_the_general_chat_publishes_no_projects(tmp_path):
    store = CountingProjects(tmp_path)
    hub = Hub(tmp_path / "history.jsonl")
    follow_projects(hub, store, tmp_path / "history.jsonl")
    real_service(tmp_path, hub=hub, projects=store)
    events = []
    hub.add_client(events.append)
    hub.user("hello", "typed")
    assert [e["type"] for e in events] == ["user"]


def test_a_failing_hook_does_not_break_the_save(tmp_path):
    hub = Hub(tmp_path / "p" / "history.jsonl", project="boat")
    hub.on_logged = MagicMock(side_effect=RuntimeError("boom"))
    hub.user("hi", "typed")
    hub.on_logged.assert_called_once_with("boat")
    assert (tmp_path / "p" / "history.jsonl").exists()


# --- Brain.quiet --------------------------------------------------------------------

def make_brain(*turns):
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"))
    return Brain(client, ctx.config, ctx, clock=lambda: 0.0), client


def test_quiet_when_idle_holds_both_locks():
    brain, _ = make_brain()
    with brain.quiet() as still:
        assert still is True
        assert brain._lock.locked() and brain._fold_lock.locked()
    assert not brain._lock.locked() and not brain._fold_lock.locked()


def test_quiet_gives_way_to_a_turn_holding_the_lock():
    brain, _ = make_brain()
    brain._lock.acquire()
    try:
        with brain.quiet() as still:
            assert still is False
            assert not brain._fold_lock.locked()
    finally:
        brain._lock.release()


def test_quiet_gives_way_to_a_waiting_turn():
    brain, _ = make_brain()
    brain._turns_waiting = 1
    with brain.quiet() as still:
        assert still is False
        assert not brain._lock.locked() and not brain._fold_lock.locked()
    brain._turns_waiting = 0


def test_quiet_gives_way_to_a_fold():
    brain, _ = make_brain()
    brain._fold_lock.acquire()
    try:
        with brain.quiet() as still:
            assert still is False
            assert not brain._lock.locked()
    finally:
        brain._fold_lock.release()


def test_quiet_says_why_it_gave_way():
    brain, _ = make_brain()
    for hold, reason in ((brain._fold_lock, "fold"), (brain._lock, "turn")):
        why = []
        with hold:
            with brain.quiet(why) as still:
                assert still is False
        assert why == [reason]
    why = []
    brain._turns_waiting = 1
    with brain.quiet(why) as still:
        assert still is False
    brain._turns_waiting = 0
    assert why == ["turn"]
    why = []
    with brain.quiet(why) as still:
        assert still is True
    assert why == []


def test_a_turn_started_while_quiet_waits_until_the_block_ends():
    brain, client = make_brain(Turn(["Hello, sir."]))
    said = []
    with brain.quiet() as still:
        assert still
        worker = threading.Thread(target=lambda: said.extend(brain.respond("hello")), daemon=True)
        worker.start()
        time.sleep(0.3)
        assert said == [] and client.requests == []
    worker.join(5)
    assert said == ["Hello, sir."]
