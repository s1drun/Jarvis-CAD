"""The `context` event: the open chat's measured request, sent after an answer, on a chat switch and on connect."""
from types import SimpleNamespace as NS

import pytest

from jarvis import context_view
from test_chats_api import say
from test_projects_api import LOCAL, QuietBrain, app_for, ok, post


def snapshot(chat, total=23_000, real=True):
    parts = {"instructions": 4000, "tools": 3000, "chat": total - 7000}
    snap = context_view.build(chat, "api", 80_000, parts, {"tools": 31, "chat": 5})
    return snap.with_real(total) if real else snap


class ContextBrain(QuietBrain):
    """Measures nothing itself: hands out an estimate on request, and says which chats it was asked about."""

    def __init__(self):
        super().__init__()
        self.on_context = None
        self.asked = []
        self.config = NS(brain_mode="api")

    def context_estimate(self, chat):
        self.asked.append(chat)
        return snapshot(chat, 9_000, real=False)


@pytest.fixture
def made(tmp_path):
    brain = ContextBrain()
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    got = []
    hub.add_client(got.append)
    return client, service, hub, brain, got


def contexts(got):
    return [e for e in got if e["type"] == "context"]


def test_the_service_listens_to_the_brain_and_tells_the_page_about_the_open_chat(made):
    client, service, hub, brain, got = made
    open_chat = service.chats.current().id
    brain.on_context(snapshot(open_chat))
    [event] = contexts(got)
    assert event["chat"] == open_chat and event["total"] == 23_000 and event["limit"] == 80_000
    assert event["estimated"] is False and [p["key"] for p in event["parts"]] == ["instructions", "tools", "chat"]


def test_another_chats_figures_are_kept_but_not_shown(made):
    client, service, hub, brain, got = made
    brain.on_context(snapshot("20201201-000000-abcd"))
    assert contexts(got) == []


def test_switching_chats_shows_that_chats_last_figures(made):
    client, service, hub, brain, got = made
    say(service, hub, "first chat")
    first = service.chats.current().id
    brain.on_context(snapshot(first, 12_345))
    second = post(client, "/api/chats/new").json()["id"]
    got.clear()
    post(client, "/api/chats/open", {"id": first})
    assert [(e["chat"], e["total"], e["estimated"]) for e in contexts(got)] == [(first, 12_345, False)]
    assert second not in brain.asked or brain.asked == [second]  # no estimate was needed for the first chat


def test_a_chat_with_no_figures_gets_an_estimate_from_the_brain(made):
    client, service, hub, brain, got = made
    got.clear()
    second = post(client, "/api/chats/new").json()["id"]
    [event] = contexts(got)[-1:]
    assert event["chat"] == second and event["estimated"] is True and brain.asked[-1] == second


def test_figures_from_another_brain_mode_are_estimated_again(made):
    client, service, hub, brain, got = made
    open_chat = service.chats.current().id
    brain.on_context(snapshot(open_chat))
    brain.config = NS(brain_mode="local")
    assert service.context_event()["estimated"] is True and brain.asked[-1] == open_chat


def test_connecting_sends_the_open_chats_context_last(made):
    client, service, hub, brain, got = made
    open_chat = service.chats.current().id
    brain.on_context(snapshot(open_chat))
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok(LOCAL)}) as ws:
        seen = [ws.receive_json()["type"] for _ in range(10)]
    assert seen[-2:] == ["chats", "context"]


def test_no_event_while_there_is_no_brain_to_estimate(tmp_path):
    client, service, hub, bin_ = app_for(tmp_path, brain=None)
    assert service.context_event() is None
