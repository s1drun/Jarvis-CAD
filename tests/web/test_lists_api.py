"""Reminders and memory from the page (spec PART 1, sections 2.4 and 10.5), against a real service."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.reminders import Reminders
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import JarvisService

LOCAL = "http://127.0.0.1:8765"
ORIGIN = {"origin": LOCAL}
NOW = datetime(2026, 12, 4, 15, 0).timestamp()
TIMER = "A timer can run from 1 minute to 24 hours."


class Rig:
    def __init__(self, tmp_path: Path, memory=True, reminders=True):
        self.hub = Hub(None)
        self.memory = Memory(tmp_path / "memory.json") if memory else None
        self.reminders = Reminders(tmp_path / "reminders.json", clock=lambda: NOW) if reminders else None
        self.service = JarvisService(self.hub, None, None, Config(data_dir=tmp_path), tmp_path / "config.toml",
                                     reminders=self.reminders, memory=self.memory)
        self.events: list[dict] = []
        self.hub.add_client(self.events.append)
        allowed = AllowedHosts(8765, lookup=tailnet_lookup())
        self.client = TestClient(create_app(self.service, self.hub, allowed), base_url=LOCAL)

    def post(self, path, body):
        return self.client.post(path, json=body, headers=ORIGIN)

    def types(self, kind):
        return [e for e in self.events if e["type"] == kind]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


# --- memories/add -----------------------------------------------------------------------------
def test_add_a_memory_then_the_same_again(rig):
    r = rig.post("/api/memories/add", {"text": "I take my coffee black"})
    body = r.json()
    assert r.status_code == 200 and body["added"] is True and body["text"] == "I take my coffee black"
    assert set(body) == {"id", "text", "created", "source", "added"} and isinstance(body["created"], float)
    assert len(rig.types("memories")) == 1
    again = rig.post("/api/memories/add", {"text": " i take my coffee BLACK. "})
    assert again.status_code == 200
    assert again.json() == {**body, "added": False}
    assert len(rig.types("memories")) == 1  # nothing changed, nothing sent


@pytest.mark.parametrize("text, said", [
    ("", "Write what Jarvis should remember."),
    ("   ", "Write what Jarvis should remember."),
    ("x" * 201, "That's too long: keep it to 200 characters."),
    ("my password is hunter2",
     "Jarvis doesn't keep passwords, PINs or codes: a memory file isn't the place for them."),
])
def test_add_refusals_have_page_sentences(rig, text, said):
    r = rig.post("/api/memories/add", {"text": text})
    assert r.status_code == 400 and r.json() == {"error": said}
    assert rig.memory.items() == []


def test_the_301st_fact_is_refused(rig):
    for i in range(300):
        rig.memory.add(f"fact number {i}")
    r = rig.post("/api/memories/add", {"text": "one more"})
    assert r.status_code == 400
    assert r.json() == {"error": "Jarvis can remember 300 things at most: forget some first."}
    assert rig.post("/api/memories/add", {"text": "fact number 3"}).json()["added"] is False  # not new: fine


@pytest.mark.parametrize("body", [{"text": 5}, {"text": None}, {"text": ["a"]}, {}])
def test_add_needs_a_string(rig, body):
    r = rig.post("/api/memories/add", body)
    assert r.status_code == 400 and r.json() == {"error": "text must be a string"}


def test_memory_routes_without_a_store(tmp_path):
    rig = Rig(tmp_path, memory=False)
    for path in ("/api/memories/add", "/api/memories/abc/edit"):
        r = rig.post(path, {"text": "x"})
        assert r.status_code == 400 and r.json() == {"error": "Memory isn't available right now."}


# --- memories/edit ----------------------------------------------------------------------------
def test_edit_keeps_id_and_created(rig):
    fact = rig.memory.add("alpha")
    rig.memory.add("bravo")
    rig.events.clear()
    forgotten, version = rig.memory.forgotten, rig.memory.version
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": "alpha two"})
    assert r.status_code == 200
    assert r.json() == {"id": fact.id, "text": "alpha two", "created": fact.created, "source": ""}
    assert [f.text for f in rig.memory.items()] == ["bravo", "alpha two"]
    assert len(rig.types("memories")) == 1
    assert (rig.memory.forgotten, rig.memory.version) == (forgotten + 1, version + 1)


def test_edit_to_the_same_text_sends_nothing(rig):
    fact = rig.memory.add("alpha")
    rig.events.clear()
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": "alpha"})
    assert r.status_code == 200 and r.json()["text"] == "alpha"
    assert rig.types("memories") == []


def test_edit_to_another_facts_text(rig):
    rig.memory.add("alpha")
    b = rig.memory.add("bravo")
    r = rig.post(f"/api/memories/{b.id}/edit", {"text": "Alpha"})
    assert r.status_code == 400 and r.json() == {"error": "Jarvis already remembers that."}


def test_edit_refusals(rig):
    fact = rig.memory.add("alpha")
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": "the pin code is 4521"})
    assert r.status_code == 400 and r.json()["error"].startswith("Jarvis doesn't keep passwords")
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": ""})
    assert r.json() == {"error": "Write what Jarvis should remember."}
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": "x" * 201})
    assert r.json() == {"error": "That's too long: keep it to 200 characters."}
    r = rig.post(f"/api/memories/{fact.id}/edit", {"text": 7})
    assert r.json() == {"error": "text must be a string"}
    assert rig.memory.items() == [fact]


def test_edit_of_an_unknown_id(rig):
    r = rig.post("/api/memories/nope/edit", {"text": "beta"})
    assert r.status_code == 400 and r.json() == {"error": "That one is already gone"}


# --- reminders/timer --------------------------------------------------------------------------
def test_a_timer(rig):
    r = rig.post("/api/reminders/timer", {"minutes": 5, "name": "pasta"})
    body = r.json()
    assert r.status_code == 200
    assert set(body) == {"id", "kind", "text", "due", "seconds"}
    assert (body["kind"], body["text"], body["seconds"], body["due"]) == ("timer", "pasta", 300, NOW + 300)
    assert len(rig.types("reminders")) == 1
    assert rig.post("/api/reminders/timer", {"minutes": 1.5}).json()["seconds"] == 90
    assert rig.post("/api/reminders/timer", {"minutes": 1440, "name": None}).status_code == 200
    assert rig.post("/api/reminders/timer", {"minutes": 1, "name": "x" * 40}).status_code == 200


@pytest.mark.parametrize("body", [{"minutes": 0}, {"minutes": 0.5}, {"minutes": 1441}, {"minutes": -3},
                                  {"minutes": True}, {"minutes": "5"}, {"minutes": None}, {"minutes": [5]},
                                  {"minutes": float("nan")}, {}])
def test_timer_length_refusals(rig, body):
    r = rig.client.post("/api/reminders/timer", content=__import__("json").dumps(body), headers=ORIGIN)
    assert r.status_code == 400 and r.json() == {"error": TIMER}
    assert rig.reminders.items() == [] and rig.types("reminders") == []


def test_timer_name_refusals(rig):
    r = rig.post("/api/reminders/timer", {"minutes": 5, "name": 7})
    assert r.status_code == 400 and r.json() == {"error": "name must be a string"}
    r = rig.post("/api/reminders/timer", {"minutes": 5, "name": "x" * 41})
    assert r.status_code == 400 and r.json() == {"error": "A timer's name can be up to 40 characters."}
    assert rig.post("/api/reminders/timer", {"minutes": 5, "name": "  " + "x" * 40 + "  "}).status_code == 200


def test_the_51st_item_is_refused_with_the_stores_sentence(rig):
    for i in range(50):
        rig.reminders.add_timer(60 + i)
    r = rig.post("/api/reminders/timer", {"minutes": 5})
    assert r.status_code == 400
    assert r.json() == {"error": "There are 50 timers and reminders already: cancel some first."}


def test_reminder_routes_without_a_store(tmp_path):
    rig = Rig(tmp_path, reminders=False)
    said = {"error": "Timers and reminders aren't available right now."}
    r = rig.post("/api/reminders/timer", {"minutes": 5})
    assert r.status_code == 400 and r.json() == said
    r = rig.post("/api/reminders/reminder", {"text": "x", "date": "2026-12-05", "time": "09:30"})
    assert r.status_code == 400 and r.json() == said


# --- reminders/reminder -----------------------------------------------------------------------
def test_a_reminder(rig):
    asked = datetime(2026, 12, 5, 9, 30).timestamp()
    r = rig.post("/api/reminders/reminder", {"text": "  call   mum ", "date": "2026-12-05", "time": "09:30"})
    body = r.json()
    assert r.status_code == 200 and set(body) == {"id", "kind", "text", "due", "seconds"}
    assert (body["kind"], body["text"], body["due"], body["seconds"]) == ("reminder", "call mum", asked, 0.0)
    assert len(rig.types("reminders")) == 1


def test_seconds_in_the_time_are_dropped(rig):
    a = rig.post("/api/reminders/reminder", {"text": "a", "date": "2026-12-05", "time": "09:30"}).json()
    b = rig.post("/api/reminders/reminder", {"text": "b", "date": "2026-12-05", "time": "09:30:00"}).json()
    assert a["due"] == b["due"]


@pytest.mark.parametrize("date, time", [("2026-02-30", "09:30"), ("2026-12-05", "7pm"), ("2026-12-05", "7:30"),
                                        ("2026-12-05", "09:30:5"), (None, "09:30"), ("2026-12-05", None),
                                        ("", ""), (20261205, "09:30"), ("2026-12-05", 930)])
def test_no_real_time_is_pick_a_date_and_a_time(rig, date, time):
    body = {"text": "x", "date": date, "time": time}
    r = rig.post("/api/reminders/reminder", {k: v for k, v in body.items() if v is not None})
    assert r.status_code == 400 and r.json() == {"error": "Pick a date and a time."}


def test_the_past_and_the_far_future(rig):
    r = rig.post("/api/reminders/reminder", {"text": "x", "date": "2026-12-04", "time": "15:00"})
    assert r.status_code == 400 and r.json() == {"error": "Pick a time in the future."}
    r = rig.post("/api/reminders/reminder", {"text": "x", "date": "2026-12-04", "time": "14:59"})
    assert r.json() == {"error": "Pick a time in the future."}
    far = (datetime.fromtimestamp(NOW) + timedelta(days=367)).strftime("%Y-%m-%d")
    r = rig.post("/api/reminders/reminder", {"text": "x", "date": far, "time": "15:00"})
    assert r.status_code == 400 and r.json() == {"error": "That's more than a year away."}
    assert rig.reminders.items() == [] and rig.types("reminders") == []


def test_reminder_text_refusals(rig):
    when = {"date": "2026-12-05", "time": "09:30"}
    r = rig.post("/api/reminders/reminder", {"text": "  ", **when})
    assert r.status_code == 400 and r.json() == {"error": "Write what the reminder is for."}
    r = rig.post("/api/reminders/reminder", {"text": "x" * 201, **when})
    assert r.json() == {"error": "A reminder can be up to 200 characters."}
    r = rig.post("/api/reminders/reminder", {"text": 5, **when})
    assert r.json() == {"error": "text must be a string"}
    assert rig.post("/api/reminders/reminder", {"text": "x" * 200, **when}).status_code == 200


def test_the_51st_reminder_is_refused(rig):
    for i in range(50):
        rig.reminders.add_timer(60 + i)
    r = rig.post("/api/reminders/reminder", {"text": "x", "date": "2026-12-05", "time": "09:30"})
    assert r.json() == {"error": "There are 50 timers and reminders already: cancel some first."}


def test_the_routes_are_origin_checked(rig):
    assert rig.client.post("/api/memories/add", json={"text": "x"}).status_code == 403
    assert rig.client.post("/api/reminders/timer", json={"minutes": 5}).status_code == 403
