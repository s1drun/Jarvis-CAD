"""Task 9, routes: the chat list, new, open, rename, delete, search, "older" and paging back (spec: chats section).

Every test builds a real service on `tmp_path`; the Recycle Bin is the injected FakeBin."""

import re

import pytest

from jarvis.chats import from_page
from test_projects_api import QuietBrain, app_for, make_project, ok, post, types


@pytest.fixture
def made(tmp_path):
    brain = QuietBrain()
    client, service, hub, bin_ = app_for(tmp_path, brain=brain)
    got = []
    hub.add_client(got.append)
    return client, service, hub, bin_, brain, got


def say(service, hub, text):
    """What a typed question does first: the chat is saved with it, and it lands in the page log."""
    service.chats.before_user(text)
    hub.user(text, "typed")


def chat_ids(client):
    return [row["id"] for row in client.get("/api/chats?project=all", headers=ok()).json()["items"]]


def test_new_open_rename_delete_round_trip(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "first chat about boats")
    first = service.chats.current().id
    got.clear()
    r = post(client, "/api/chats/new")
    assert r.status_code == 200 and re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4}", r.json()["id"])
    second = r.json()["id"]
    assert service.chats.current().id == second and second != first
    assert "chats" in types(got)  # the list changed (the first chat is kept and listed)
    assert chat_ids(client) == [first]  # the new one is not saved yet

    got.clear()
    r = post(client, "/api/chats/open", {"id": first})
    assert r.status_code == 200 and r.json() == {"id": first, "project": None}
    history = [e for e in got if e["type"] == "history"][-1]
    assert history["chat"] == first and [i["text"] for i in history["items"]] == ["first chat about boats"]

    got.clear()
    r = post(client, "/api/chats/rename", {"id": first, "title": "  Boats\nand more  "})
    assert r.status_code == 200 and r.json() == {"title": "Boats and more"}
    assert "chats" in types(got)
    assert client.get("/api/chats", headers=ok()).json()["items"][0]["title"] == "Boats and more"

    post(client, "/api/chats/new")
    say(service, hub, "second chat")  # the open chat stays; a closed one is deleted
    post(client, "/api/chats/open", {"id": first})
    others = [i for i in chat_ids(client) if i != first]
    assert len(others) == 1
    got.clear()
    assert post(client, "/api/chats/delete", {"id": others[0]}).status_code == 204
    assert len(bin_.paths) == 1 and bin_.paths[0].name == others[0]
    assert chat_ids(client) == [first] and "chats" in types(got)


def test_listing_defaults_to_all_and_the_open_projects_sub_chats(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "a general chat")
    general = service.chats.current().id
    make_project(service, "boat", open_it=True)
    say(service, hub, "a boat chat")
    sub = service.chats.current().id
    assert service.chats.current().project == "boat"
    assert [r["id"] for r in client.get("/api/chats", headers=ok()).json()["items"]] == [sub]
    assert set(chat_ids(client)) == {general, sub}
    only = client.get("/api/chats?project=general", headers=ok()).json()["items"]
    assert [r["id"] for r in only] == [general]


def test_load_earlier_pages_back_200_entries_at_a_time(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "m0")
    chat = service.chats.current().id
    for i in range(1, 251):
        hub.user(f"m{i}", "typed")
    first = client.get(f"/api/chats/{chat}/history", headers=ok()).json()
    assert len(first["items"]) == 200 and first["more"] is True
    assert first["items"][-1]["text"] == "m250" and first["items"][0]["text"] == "m51"
    before = first["items"][0]["id"]
    second = client.get(f"/api/chats/{chat}/history?before={before}", headers=ok()).json()
    assert [i["text"] for i in second["items"]] == [f"m{i}" for i in range(0, 51)] and second["more"] is False


def test_search_and_older_answer_json(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "the Zebra question")
    r = client.get("/api/chats/search?q=zebra", headers=ok())
    assert r.status_code == 200 and [i["title"] for i in r.json()["items"]] == ["the Zebra question"]
    assert client.get("/api/chats/search?q=%5B.%2A", headers=ok()).json() == {"items": []}  # plain text, not a regex
    assert client.get("/api/chats/search", headers=ok()).json() == {"items": []}
    assert client.get("/api/chats/older", headers=ok()).json() == {"months": []}


def test_deleting_the_open_chat_while_jarvis_answers_is_refused(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "being answered")
    chat = service.chats.current().id
    brain.busy = True
    r = post(client, "/api/chats/delete", {"id": chat})
    assert r.status_code == 409 and bin_.paths == []
    assert service.chats.current().id == chat
    brain.busy = False
    assert post(client, "/api/chats/delete", {"id": chat}).status_code == 204
    assert len(bin_.paths) == 1 and service.chats.current().id != chat
    assert hub.chat == service.chats.current().id  # the page shows the new chat


def test_a_closed_chat_is_deleted_even_while_jarvis_answers(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "old one")
    old = service.chats.current().id
    post(client, "/api/chats/new")
    brain.busy = True
    assert post(client, "/api/chats/delete", {"id": old}).status_code == 204


def test_the_old_clear_route_is_gone(made):
    client = made[0]
    assert client.post("/api/history/clear", json={}, headers=ok()).status_code in (404, 405)


def test_opening_a_sub_chat_of_another_project_opens_that_project(made):
    client, service, hub, bin_, brain, got = made
    make_project(service, "boat", open_it=True)
    say(service, hub, "boat talk")
    sub = service.chats.current().id
    with from_page():
        service.project_store.close()
    assert service.project_store.current() is None
    r = post(client, "/api/chats/open", {"id": sub})
    assert r.status_code == 200 and r.json() == {"id": sub, "project": "boat"}
    assert service.project_store.current() == "boat" and service.chats.current().id == sub


def test_opening_a_general_chat_closes_the_open_project(made):
    client, service, hub, bin_, brain, got = made
    say(service, hub, "general talk")
    general = service.chats.current().id
    make_project(service, "boat", open_it=True)
    r = post(client, "/api/chats/open", {"id": general})
    assert r.status_code == 200 and r.json() == {"id": general, "project": None}
    assert service.project_store.current() is None and service.chats.current().id == general


@pytest.mark.parametrize("bad", ["../x", "20260101-000000-zzzz", "", "a" * 40, 5, None])
def test_ids_are_checked_before_any_path_is_built(made, bad):
    client = made[0]
    assert post(client, "/api/chats/open", {"id": bad}).status_code == 400
    assert post(client, "/api/chats/delete", {"id": bad}).status_code == 400
    assert post(client, "/api/chats/rename", {"id": bad, "title": "x"}).status_code == 400
    if isinstance(bad, str):
        assert client.get(f"/api/chats/{bad}/history", headers=ok()).status_code in (400, 404)


def test_an_unknown_but_well_formed_id_is_not_found(made):
    client = made[0]
    ghost = "20260101-000000-abcd"
    assert post(client, "/api/chats/open", {"id": ghost}).status_code == 404
    assert post(client, "/api/chats/delete", {"id": ghost}).status_code == 404
    assert post(client, "/api/chats/rename", {"id": ghost, "title": "x"}).status_code == 404


def test_a_blank_title_is_refused(made):
    client, service, hub, *_ = made
    say(service, hub, "something")
    r = post(client, "/api/chats/rename", {"id": service.chats.current().id, "title": "   "})
    assert r.status_code == 400


def test_a_chat_that_is_first_saved_is_announced(made):
    client, service, hub, bin_, brain, got = made
    brain.respond = lambda *a, **k: iter(["Hello, sir."])
    got.clear()
    service._answer_typed("hello there")
    kinds = types(got)
    assert "chats" in kinds
    event = [e for e in got if e["type"] == "chats"][-1]
    assert [r["title"] for r in event["items"]] == ["hello there"] and event["open"] == service.chats.current().id
    got.clear()
    service._answer_typed("and a second message")
    assert "chats" not in types(got)  # nothing new to list
