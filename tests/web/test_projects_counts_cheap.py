"""regress-R1: a saved message in a project recounts only that project; the others' counts come from the last
listing, so the voice thread never reads the other projects' files before the brain is asked."""

import builtins
import io
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.tools.projects import ProjectTools
from jarvis.chats import Chats
from jarvis.web.hub import Hub, follow_chats
from jarvis.web.service import JarvisService


def build(tmp_path):
    store = Projects(tmp_path)
    chats = Chats(tmp_path, projects=store)
    hub = Hub(chats.history_path(chats.current().id), project=None, chat=chats.current().id)
    follow_chats(hub, chats)
    chats.follow_projects(store)
    service = JarvisService(hub, None, MagicMock(), Config(data_dir=tmp_path), tmp_path / "config.toml", chats=chats,
                            projects=store, project_tools=ProjectTools(store),
                            desktop=lambda: tmp_path / "Desktop", recycle=lambda p: None)
    for name in ("Boat", "Gearbox", "Hull"):
        store.open(name)
        hub.user(f"about {name}", "typed")
        hub.reply("fine", [], True)
        (store.folder(name) / "notes").mkdir()
        (store.folder(name) / "notes" / "n.txt").write_text("x", encoding="utf-8")
    store.open("Boat")
    return store, hub, service


@pytest.fixture
def reads(monkeypatch):
    """Every file opened for reading, through open() or Path.open/read_text/read_bytes."""
    seen = []
    real_open = builtins.open
    real_io_open = io.open

    def spy(file, mode="r", *a, **k):
        if "r" in mode and "+" not in mode:
            seen.append(Path(file))
        return real_open(file, mode, *a, **k)

    def spy_io(file, mode="r", *a, **k):
        if "r" in mode and "+" not in mode:
            seen.append(Path(file))
        return real_io_open(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy_io)
    return seen


def other_projects_read(store, seen):
    others = [store.folder("Gearbox"), store.folder("Hull")]
    return [p for p in seen if any(folder == p or folder in p.parents for folder in others)]


def test_a_saved_message_does_not_read_the_other_projects_files(tmp_path, monkeypatch, reads):
    store, hub, service = build(tmp_path)
    service.projects()  # a full listing, as the page's GET does
    events = []
    hub.add_client(events.append)
    reads.clear()
    hub.user("one more", "voice")
    hub.reply("sure", [], True)
    assert other_projects_read(store, reads) == []
    listed = [e for e in events if e["type"] == "projects"]
    assert len(listed) == 2
    items = {i["name"]: i for i in listed[-1]["items"]}
    assert items["Boat"]["messages"] == 4 and items["Boat"]["open"] is True
    assert (items["Gearbox"]["messages"], items["Gearbox"]["notes"]) == (2, 1)
    assert (items["Hull"]["messages"], items["Hull"]["notes"]) == (2, 1)
    assert [i["name"] for i in listed[-1]["items"]] == [i["name"] for i in service.projects()["items"]]
    assert listed[-1]["items"] == service.projects()["items"]


def test_a_full_listing_still_reads_every_project(tmp_path, reads):
    store, hub, service = build(tmp_path)
    reads.clear()
    service.projects()
    assert other_projects_read(store, reads) != []


def test_a_note_or_rename_refreshes_the_other_counts(tmp_path):
    store, hub, service = build(tmp_path)
    service.projects()
    (store.folder("Hull") / "notes" / "m.txt").write_text("y", encoding="utf-8")
    service.publish_notes()  # a note changed: every count again
    events = []
    hub.add_client(events.append)
    hub.user("q", "typed")
    items = {i["name"]: i for i in [e for e in events if e["type"] == "projects"][-1]["items"]}
    assert items["Hull"]["notes"] == 2


def test_a_hidden_project_is_left_out_of_a_cheap_listing_too(tmp_path):
    store, hub, service = build(tmp_path)
    service.projects()
    store.hide("Hull")
    events = []
    hub.add_client(events.append)
    hub.user("q", "typed")
    names = [i["name"] for i in [e for e in events if e["type"] == "projects"][-1]["items"]]
    assert "Hull" not in names and set(names) == {"Boat", "Gearbox"}


def test_a_reply_filed_into_a_project_not_on_show_recounts_that_project(tmp_path):
    store, hub, service = build(tmp_path)
    service.projects()
    hub.user("asked in Boat", "typed")
    hub.reply("half", [], False)
    rid = hub.history()[-1]["id"]
    from jarvis.web.hub import from_page
    with from_page():
        store.open("Gearbox")
    events = []
    hub.add_client(events.append)
    hub.reply("whole", [], True, reply_id=rid)
    items = {i["name"]: i for i in [e for e in events if e["type"] == "projects"][-1]["items"]}
    assert items["Boat"]["messages"] == 4 and items["Gearbox"]["open"] is True
