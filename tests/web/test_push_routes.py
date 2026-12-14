from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import from_phone, tailnet_lookup

from jarvis.push import PushService
from jarvis.web import server
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app

LOCAL = "http://127.0.0.1:8765"
STATIC = Path(server.__file__).parent / "static"
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "expirationTime": None,
       "keys": {"p256dh": "BAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4fICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8", "auth": "AAECAwQFBgcICQoLDA0ODw"}}


@pytest.fixture
def parts(tmp_path):
    push = PushService(tmp_path, sender=MagicMock())
    allowed = AllowedHosts(8765, lookup=tailnet_lookup())
    client = TestClient(create_app(MagicMock(), Hub(None), allowed, push=push), base_url=LOCAL)
    return client, push


def ok(origin=LOCAL):
    return {"origin": origin}


def test_key_is_the_public_one(parts):
    c, push = parts
    r = c.get("/api/push/key")
    assert r.status_code == 200 and r.json() == {"key": push.public_key()}
    assert "PRIVATE" not in r.text


def test_subscribe_and_unsubscribe(parts):
    c, push = parts
    assert c.post("/api/push/subscribe", json=SUB, headers=ok()).status_code == 204
    assert [s["endpoint"] for s in push.subscriptions()] == [SUB["endpoint"]]
    assert c.post("/api/push/unsubscribe", json={"endpoint": SUB["endpoint"]}, headers=ok()).status_code == 204
    assert push.subscriptions() == []


def test_from_the_tailnet_name_too(parts):
    c, push = parts
    r = c.post("/api/push/subscribe", json=SUB, headers=from_phone())
    assert r.status_code == 204 and len(push.subscriptions()) == 1


@pytest.mark.parametrize("path, payload", [("/api/push/subscribe", SUB), ("/api/push/unsubscribe", {"endpoint": "x"})])
def test_posts_need_an_allowed_origin(parts, path, payload):
    c, push = parts
    assert c.post(path, json=payload).status_code == 403
    assert c.post(path, json=payload, headers=ok("https://evil.com")).status_code == 403
    assert c.post(path, json=payload, headers={**ok(), "host": "evil.com"}).status_code == 403
    assert push.subscriptions() == []


def test_key_needs_an_allowed_host(parts):
    c, _ = parts
    assert c.get("/api/push/key", headers={"host": "evil.com"}).status_code == 403


@pytest.mark.parametrize("bad", [
    {}, {"endpoint": "http://push.example/x", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": "a"}}, [1], "text",
])
def test_bad_subscription_is_a_400(parts, bad):
    c, push = parts
    assert c.post("/api/push/subscribe", json=bad, headers=ok()).status_code == 400
    assert push.subscriptions() == []


def test_unsubscribe_needs_a_text_endpoint(parts):
    c, _ = parts
    assert c.post("/api/push/unsubscribe", json={"endpoint": 5}, headers=ok()).status_code == 400
    assert c.post("/api/push/unsubscribe", content="nope", headers=ok()).status_code == 400


def test_too_many_devices_is_a_400(parts):
    c, _ = parts
    for n in range(10):
        sub = {**SUB, "endpoint": f"https://fcm.googleapis.com/{n}"}
        assert c.post("/api/push/subscribe", json=sub, headers=ok()).status_code == 204
    assert c.post("/api/push/subscribe", json={**SUB, "endpoint": "https://fcm.googleapis.com/99"},
                  headers=ok()).status_code == 400


def test_without_push_the_routes_say_so():
    client = TestClient(create_app(MagicMock(), Hub(None), AllowedHosts(8765, lookup=lambda: None)), base_url=LOCAL)
    assert client.get("/api/push/key").status_code == 503
    assert client.post("/api/push/subscribe", json=SUB, headers=ok()).status_code == 503


# --- the service worker ---------------------------------------------------------------------------
def test_service_worker_is_served_from_the_root(parts):
    c, _ = parts
    r = c.get("/sw.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert 'addEventListener("push"' in r.text and 'addEventListener("notificationclick"' in r.text
    assert r.headers["cache-control"] == "no-cache"  # a new worker is picked up
    assert r.headers.get("service-worker-allowed") == "/"


def test_service_worker_and_manifest_still_load_with_the_security_headers(parts):
    c, _ = parts
    sw = c.get("/sw.js")
    assert sw.headers["x-frame-options"] == "DENY"  # framing is the only thing the headers forbid
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.headers["content-type"].startswith("application/manifest+json")


def test_service_worker_shows_title_body_and_opens_the_page():
    js = (STATIC / "sw.js").read_text(encoding="utf-8")
    assert "showNotification" in js and "icon.svg" in js and "clients.openWindow" in js and "matchAll" in js


def test_service_worker_gives_no_fixed_tag_so_reminders_do_not_replace_each_other():
    js = (STATIC / "sw.js").read_text(encoding="utf-8")
    assert "tag:" not in js and "renotify" not in js  # (renotify without a tag is an error, too)


def test_service_worker_resubscribes_when_the_subscription_changes():
    js = (STATIC / "sw.js").read_text(encoding="utf-8")
    assert 'addEventListener("pushsubscriptionchange"' in js
    assert "/api/push/key" in js and "/api/push/subscribe" in js and "pushManager.subscribe" in js


def test_a_service_worker_post_from_the_pages_own_origin_passes_the_guard(parts):
    c, push = parts  # a worker's same-origin fetch carries the page's origin, as the page's own post does
    r = c.post("/api/push/subscribe", json=SUB, headers=from_phone(content_type="application/json"))
    assert r.status_code == 204
