"""The starting state: what the page is told while the speech models load."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app

LOCAL = "http://127.0.0.1:8765"
TAILNET = "pc.tail1234.ts.net"
READY = {"type": "startup", "ready": True, "loading": None, "error": None}
EMPTY_ADDONS = {"type": "addons", "version": 0, "waiting": 0, "tools": [], "skills": [], "notice": None,
                "feature_off": None}


@pytest.fixture
def parts():
    hub = Hub(None)
    service = MagicMock()
    service.settings.return_value = {"tts_voice": "bm_daniel", "voices": ["bm_daniel"]}
    service.reminders.return_value = {"now": 1000.0, "items": []}
    service.memories.return_value = {"items": []}
    service.projects.return_value = {"open": None, "items": []}
    service.chat_listing.return_value = {"type": "chats", "open": None, "project": None, "items": []}
    service.context_event.return_value = None
    service.controls.return_value = {"muted": False, "paused": False}
    service.addons_event.return_value = EMPTY_ADDONS
    allowed = AllowedHosts(8765, lookup=lambda: TAILNET)
    client = TestClient(create_app(service, hub, allowed), base_url=LOCAL)
    return client, hub, service


def ok(origin=LOCAL):
    return {"origin": origin}


def test_startup_defaults_to_ready():
    assert Hub(None).current_startup() == READY


def test_startup_events_are_published_and_remembered():
    hub, seen = Hub(None), []
    hub.add_client(seen.append)
    hub.startup(loading="speech recognition")
    hub.startup(error="Jarvis couldn't load the voice.")
    hub.startup(ready=True)
    assert seen == [
        {"type": "startup", "ready": False, "loading": "speech recognition", "error": None},
        {"type": "startup", "ready": False, "loading": None, "error": "Jarvis couldn't load the voice."},
        READY]
    assert hub.current_startup() == READY


def test_a_page_that_connects_while_jarvis_starts_is_told_first(parts):
    c, hub, _ = parts
    hub.startup(loading="the voice")
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = [ws.receive_json() for _ in range(10)]
        assert first[0] == {"type": "startup", "ready": False, "loading": "the voice", "error": None}
        assert [e["type"] for e in first[1:]] == ["history", "settings", "state", "controls", "reminders", "memories",
                                                  "projects", "addons", "chats"]
        hub.startup(ready=True)
        assert ws.receive_json() == READY


def test_a_page_that_connects_after_start_gets_no_startup_event(parts):
    c, hub, _ = parts
    hub.startup(ready=True)
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        assert ws.receive_json()["type"] == "history"
