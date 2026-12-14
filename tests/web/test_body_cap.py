"""Every page route that reads a JSON body refuses one over 256 KiB with 413 before buffering it (security-S4);
/api/ask keeps its own, larger cap for a picture."""

import json

import pytest

from jarvis.web import api
from test_notes_api import app_for, ok

TOO_MUCH = "That's too much to send at once, sir."
ROUTES = ["/api/notes/new", "/api/notes/append", "/api/notes/delete", "/api/projects/new",
          "/api/projects/rename", "/api/projects/delete", "/api/controls", "/api/memories/add",
          "/api/memories/f1/edit", "/api/reminders/timer", "/api/reminders/reminder"]


def big_body(size):
    return json.dumps({"name": "A", "text": "x" * size}).encode()


@pytest.mark.parametrize("route", ROUTES)
def test_a_body_over_the_cap_is_413_with_a_sentence(tmp_path, route):
    client, *_ = app_for(tmp_path)
    r = client.post(route, content=big_body(api.JSON_CAP), headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 413 and r.json() == {"error": TOO_MUCH}


def test_a_body_without_a_length_is_cut_off_at_the_cap_too(tmp_path):
    client, *_ = app_for(tmp_path)
    data = big_body(api.JSON_CAP)

    def chunks():
        for i in range(0, len(data), 8192):
            yield data[i:i + 8192]
    r = client.post("/api/notes/new", content=chunks(), headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 413 and r.json() == {"error": TOO_MUCH}


def test_a_body_under_the_cap_is_read_as_before(tmp_path):
    client, *_ = app_for(tmp_path)
    r = client.post("/api/notes/new", json={"name": "A", "text": "x" * 30}, headers=ok())
    assert r.status_code == 200
    r = client.post("/api/notes/new", content=b"[1]", headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": "Expected a JSON object"}
    r = client.post("/api/notes/new", content=b"{", headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": "Expected a JSON body"}


def test_ask_keeps_its_own_larger_cap(tmp_path, monkeypatch):
    client, service, *_ = app_for(tmp_path)
    asked = []
    monkeypatch.setattr(service, "ask", lambda text, **k: asked.append(len(text)))
    r = client.post("/api/ask", json={"text": "x" * (api.JSON_CAP * 2)}, headers=ok())
    assert r.status_code == 202 and asked == [api.JSON_CAP * 2]
