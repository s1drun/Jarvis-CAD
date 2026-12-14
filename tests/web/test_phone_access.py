"""Only the owner's devices get in through `tailscale serve`; the desktop window on 127.0.0.1 is unchanged.

Written as someone else on the same tailnet would try it. Values are made up (see tests/tailnet.py)."""

import logging
import subprocess
import threading
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tailnet import OWNER, TAILNET, from_phone, tailnet_lookup

from jarvis.config import Config
from jarvis.web import server
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, TailnetName, create_app, keep_refreshing, tailscale_dns_name
from jarvis.web.service import JarvisService

LOCAL = "http://127.0.0.1:8765"
REFUSED = "This Jarvis only answers its owner's devices."
EMPTY_ADDONS = {"type": "addons", "version": 0, "waiting": 0, "tools": [], "skills": [], "notice": None,
                "feature_off": None}
PAGES = ["/", "/static/app.js", "/static/js/store.js", "/static/index.html", "/manifest.webmanifest", "/sw.js",
         "/api/settings", "/api/usage", "/api/build", "/api/tools/builtin"]


def make_service(mode=None):
    service = MagicMock()
    if mode is not None:
        service.config.phone_access = mode
    service.settings.return_value = {"tts_voice": "bm_daniel", "voices": ["bm_daniel"]}
    service.reminders.return_value = {"now": 1000.0, "items": []}
    service.memories.return_value = {"items": []}
    service.projects.return_value = {"open": None, "items": []}
    service.chat_listing.return_value = {"type": "chats", "open": None, "project": None, "items": []}
    service.context_event.return_value = None
    service.controls.return_value = {"muted": False, "paused": False}
    service.usage.return_value = {"lines": [], "note": ""}
    service.addons_event.return_value = EMPTY_ADDONS
    return service


def client_for(service, owner=OWNER):
    allowed = AllowedHosts(8765, lookup=tailnet_lookup(owner))
    return TestClient(create_app(service, Hub(None), allowed), base_url=LOCAL)


@pytest.fixture
def service():
    return make_service("owner")


@pytest.fixture
def c(service):
    return client_for(service)


def refused(r):
    return r.status_code == 403 and r.text == REFUSED


# --- what must still work -------------------------------------------------------------------------------------

def test_the_desktop_window_on_this_pc_is_unchanged(c, service):
    for path in PAGES:
        assert c.get(path).status_code == 200, path
    assert c.post("/api/ask", json={"text": "hi"}, headers={"origin": LOCAL}).status_code == 202
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL}) as ws:
        assert ws.receive_json()["type"] == "history"


def test_the_owners_phone_gets_everything(c, service):
    for path in PAGES:
        assert c.get(path, headers=from_phone(origin=None)).status_code == 200, path
    assert c.post("/api/ask", json={"text": "hi"}, headers=from_phone()).status_code == 202
    service.ask.assert_called_once_with("hi")
    with c.websocket_connect("/ws", headers=from_phone()) as ws:
        assert ws.receive_json()["type"] == "history"
    service.client_connected.assert_called_once()


def test_the_login_is_compared_without_case_or_spaces(c):
    assert c.get("/", headers=from_phone(tailscale_user_login="  Owner@Example.COM ")).status_code == 200
    capitalised = {**from_phone(tailscale_user_login=None), "Tailscale-User-Login": OWNER}
    assert c.get("/", headers=capitalised).status_code == 200


# --- what an attacker on the tailnet tries ---------------------------------------------------------------------

def test_no_login_header_gets_a_plain_refusal_on_every_route(c, service):
    for path in PAGES:
        r = c.get(path, headers=from_phone(origin=None, tailscale_user_login=None))
        assert refused(r), path
        assert OWNER not in r.text and TAILNET not in r.text
    assert refused(c.post("/api/ask", json={"text": "close everything"}, headers=from_phone(tailscale_user_login=None)))
    assert refused(c.post("/api/memories/clear", headers=from_phone(tailscale_user_login=None)))
    assert refused(c.post("/api/settings", json={"units": "imperial"}, headers=from_phone(tailscale_user_login=None)))
    service.ask.assert_not_called()
    service.clear_memories.assert_not_called()
    service.update_settings.assert_not_called()


def test_someone_elses_login_is_refused(c, service):
    for login in ["intruder@example.com", "owner@example.com.evil", "owner", "", "   "]:
        assert refused(c.post("/api/ask", json={"text": "hi"}, headers=from_phone(tailscale_user_login=login))), login
    service.ask.assert_not_called()


def test_a_repeated_or_comma_joined_login_is_refused(c, service):
    phone = from_phone(tailscale_user_login=None)
    twice = [*phone.items(), ("tailscale-user-login", OWNER), ("tailscale-user-login", OWNER)]
    mixed = [*phone.items(), ("tailscale-user-login", "intruder@example.com"), ("tailscale-user-login", OWNER)]
    assert refused(c.post("/api/ask", json={"text": "hi"}, headers=twice))
    assert refused(c.post("/api/ask", json={"text": "hi"}, headers=mixed))
    cased = [*phone.items(), ("Tailscale-User-Login", OWNER), ("tailscale-user-login", OWNER)]
    assert refused(c.post("/api/ask", json={"text": "hi"}, headers=cased))
    for joined in [f"{OWNER}, {OWNER}", f"intruder@example.com,{OWNER}", f"{OWNER},"]:
        assert refused(c.post("/api/ask", json={"text": "hi"}, headers=from_phone(tailscale_user_login=joined)))
    service.ask.assert_not_called()


def test_naming_this_pc_as_the_host_through_the_proxy_does_not_skip_the_check(c, service):
    # Serve keeps the Host the client sent; a forged "localhost" must not turn a tailnet request into a local one.
    for forwarded in [{"x-forwarded-for": "100.64.0.9"}, {"x-forwarded-proto": "https"},
                      {"x-forwarded-host": "localhost:8765"}, {"tailscale-user-name": "Someone"},
                      {"tailscale-headers-info": "https://tailscale.com/s/serve-headers"}]:
        headers = {"host": "localhost:8765", "origin": "http://localhost:8765", **forwarded}
        assert refused(c.get("/", headers=headers)), forwarded
        assert refused(c.post("/api/ask", json={"text": "hi"}, headers=headers)), forwarded
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws", headers=headers) as ws:
                ws.receive_json()
    service.ask.assert_not_called()
    service.client_connected.assert_not_called()


def test_forged_host_and_origin_are_still_refused(c, service):
    # The owner's login does not open up the Host and Origin checks.
    local_origin = from_phone(origin="http://localhost:8765")  # through the proxy, the page is only ever the https one
    assert c.post("/api/ask", json={"text": "hi"}, headers=local_origin).status_code == 403
    assert c.post("/api/ask", json={"text": "hi"}, headers=from_phone(origin=f"http://{TAILNET}")).status_code == 403
    assert c.get("/", headers=from_phone(host="evil.com")).status_code == 403
    service.ask.assert_not_called()


def test_the_websocket_handshake_needs_the_owners_login(c, service):
    for login in [None, "intruder@example.com", ""]:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws", headers=from_phone(tailscale_user_login=login)) as ws:
                ws.receive_json()
    service.client_connected.assert_not_called()


def test_each_refusal_is_one_warning_without_the_login(c, caplog):
    caplog.set_level(logging.WARNING, logger="jarvis.web.server")
    c.get("/", headers=from_phone(tailscale_user_login=None))
    c.get("/", headers=from_phone(tailscale_user_login="intruder@example.com"))
    lines = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(lines) == 2
    assert "missing" in lines[0] and "different" in lines[1]
    assert not any(OWNER in line or "intruder" in line for line in lines)


# --- the owner's login can't be learned: tailnet requests are refused ------------------------------------------

def test_without_the_owners_login_the_tailnet_is_refused_and_the_log_says_why_once(service, caplog):
    caplog.set_level(logging.WARNING, logger="jarvis.web.server")
    c = client_for(service, owner=None)
    assert refused(c.get("/", headers=from_phone()))
    assert refused(c.post("/api/ask", json={"text": "hi"}, headers=from_phone()))
    assert c.get("/").status_code == 200  # this PC itself still works
    service.ask.assert_not_called()
    why = [r.getMessage() for r in caplog.records if "login" in r.getMessage() and "not known" in r.getMessage()]
    assert len(why) == 1
    assert not any(OWNER in r.getMessage() for r in caplog.records)


def test_a_plain_name_from_the_lookup_means_the_owner_is_unknown(service):
    allowed = AllowedHosts(8765, lookup=lambda: TAILNET)
    c = TestClient(create_app(service, Hub(None), allowed), base_url=LOCAL)
    assert refused(c.get("/", headers=from_phone()))


# --- phone_access = "tailnet": the old behaviour ---------------------------------------------------------------

def test_tailnet_mode_lets_any_tailnet_device_in_as_before():
    service = make_service("tailnet")
    c = client_for(service, owner=None)
    assert c.get("/", headers=from_phone(tailscale_user_login=None)).status_code == 200
    assert c.post("/api/ask", json={"text": "hi"}, headers=from_phone(tailscale_user_login="x@y")).status_code == 202
    with c.websocket_connect("/ws", headers=from_phone(tailscale_user_login=None)) as ws:
        assert ws.receive_json()["type"] == "history"
    # ...and the Host and Origin checks stay
    assert c.get("/", headers=from_phone(host="evil.com")).status_code == 403
    assert c.post("/api/ask", json={"text": "hi"}, headers=from_phone(origin="http://evil.com")).status_code == 403


def test_an_unknown_mode_is_treated_as_owner_only():
    c = client_for(make_service(), owner=OWNER)  # service.config.phone_access is not a known value here
    assert refused(c.get("/", headers=from_phone(tailscale_user_login=None)))


def test_the_page_cannot_change_phone_access(tmp_path):
    path = tmp_path / "config.toml"
    service = JarvisService(Hub(None), None, MagicMock(), Config(), path, starting=True)
    c = TestClient(create_app(service, Hub(None), AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    for headers in [{"origin": LOCAL}, from_phone()]:
        r = c.post("/api/settings", json={"phone_access": "tailnet"}, headers=headers)
        assert r.status_code == 400 and "can't be changed here" in r.json()["error"]
    assert service.config.phone_access == "owner" and not path.exists()
    assert "phone_access" not in service.settings()


# --- learning the owner's login --------------------------------------------------------------------------------

STATUS = ('{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 12345}, '
          '"User": {"12345": {"ID": 12345, "LoginName": "owner@example.com", "DisplayName": "Owner"}, '
          '"777": {"ID": 777, "LoginName": "intruder@example.com"}}}')


def fake_tailscale(monkeypatch, stdout):
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw.get("timeout")))
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
    monkeypatch.setattr(server.subprocess, "run", run)
    return calls


def test_the_owners_login_comes_from_the_same_status_call(monkeypatch):
    calls = fake_tailscale(monkeypatch, STATUS)
    name = tailscale_dns_name()
    assert name == TAILNET and name.owner == OWNER
    assert len(calls) == 1 and calls[0][0][1:] == ["status", "--json"] and calls[0][1] == 3


@pytest.mark.parametrize("stdout", [
    '{"Self": {"DNSName": "pc.tail1234.ts.net."}}',  # no user id
    '{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 12345}}',  # no user map
    '{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 99}, "User": {"12345": {"LoginName": "a@b"}}}',
    '{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 5}, "User": {"5": {"LoginName": "tagged-devices"}}}',
    '{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 5}, "User": {"5": {"LoginName": 7}}}',
    '{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 5}, "User": ["nonsense"]}',
])
def test_an_owner_that_cannot_be_read_is_none(monkeypatch, stdout):
    fake_tailscale(monkeypatch, stdout)
    name = tailscale_dns_name()
    assert name == TAILNET and name.owner is None


def test_refresh_learns_the_owner_and_keeps_it():
    answers = iter([None, TailnetName(TAILNET, None), TailnetName(TAILNET, OWNER), TailnetName(TAILNET, None)])
    allowed = AllowedHosts(8765, lookup=lambda: next(answers))
    assert allowed.owner is None
    allowed.refresh()
    assert allowed.dns_name == TAILNET and allowed.owner is None
    allowed.refresh()
    assert allowed.owner == OWNER
    allowed.refresh()  # Tailscale briefly can't say: what was learned stays
    assert allowed.owner == OWNER


def test_keep_refreshing_goes_on_until_the_owner_is_known(monkeypatch):
    monkeypatch.setattr(server, "REFRESH_S", 0.01)
    answers = iter([TailnetName(TAILNET, None), TailnetName(TAILNET, None), TailnetName(TAILNET, OWNER)])
    allowed = AllowedHosts(8765, lookup=lambda: next(answers))
    stop = threading.Event()
    keep_refreshing(allowed, stop).join(5)
    stop.set()
    assert allowed.owner == OWNER


def _count_lookups(monkeypatch, answer):
    monkeypatch.setattr(server, "REFRESH_S", 0.01)
    calls = []

    def lookup():
        calls.append(1)
        return answer
    return calls, lookup


def test_keep_refreshing_stops_once_the_name_is_known_in_tailnet_mode(monkeypatch):
    calls, lookup = _count_lookups(monkeypatch, TailnetName(TAILNET, None))
    allowed = AllowedHosts(8765, lookup=lookup)
    create_app(make_service("tailnet"), Hub(None), allowed)
    keep_refreshing(allowed, threading.Event()).join(5)
    assert len(calls) == 1  # only the start-up look; no refresh loop for ever


def test_keep_refreshing_stops_once_the_pc_is_known_to_be_tagged(monkeypatch):
    calls, lookup = _count_lookups(monkeypatch, TailnetName(TAILNET, None, tagged=True))
    allowed = AllowedHosts(8765, lookup=lookup)
    create_app(make_service("owner"), Hub(None), allowed)
    keep_refreshing(allowed, threading.Event()).join(5)
    assert len(calls) == 1


def test_the_tailscale_status_marks_a_tagged_pc(monkeypatch):
    fake_tailscale(monkeypatch, TAGGED_STATUS)
    assert tailscale_dns_name().tagged is True


TAGGED_STATUS = ('{"Self": {"DNSName": "pc.tail1234.ts.net.", "UserID": 5}, '
                 '"User": {"5": {"LoginName": "tagged-devices"}}}')


def test_a_login_with_non_ascii_characters_still_matches_its_owner():
    owner = "ülle.õun@example.com"  # made up; the proxy sends its UTF-8 bytes, Starlette reads them as Latin-1
    allowed = AllowedHosts(8765, lookup=tailnet_lookup(owner))
    c = TestClient(create_app(make_service("owner"), Hub(None), allowed), base_url=LOCAL)
    headers = {**from_phone(), "tailscale-user-login": owner.encode("utf-8")}
    assert c.get("/api/settings", headers=headers).status_code == 200
    other = {**headers, "tailscale-user-login": "ülle.öun@example.com".encode("utf-8")}
    assert refused(c.get("/api/settings", headers=other))


def test_a_login_that_is_not_valid_utf8_is_refused(c):
    bad = {**from_phone(), "tailscale-user-login": b"\xe9owner@example.com"}
    assert refused(c.get("/api/settings", headers=bad))
