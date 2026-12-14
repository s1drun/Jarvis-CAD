"""The window token and the guard (spec 12.1): what only Jarvis's own window may do, and what an owner device may.

A probe app stands behind the guard and records what reached it; no socket is opened. Values are made up (see
tests/tailnet.py)."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from tailnet import OWNER, TAILNET, from_phone, tailnet_lookup

from jarvis.web.errors import OWNER_ONLY, PC_ONLY, PcOnly
from jarvis.web.server import AllowedHosts, _Guard, _needs

LOCAL = "http://127.0.0.1:8765"
TOKEN = "t"


class Probe:
    """An ASGI app that answers 200 and keeps each scope that reached it."""

    def __init__(self):
        self.scopes = []

    async def __call__(self, scope, receive, send):
        self.scopes.append(scope)
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"probe"})


class Client(TestClient):
    """A TestClient whose POST also takes a path starting "//": httpx would read that as a host name, so such a
    request goes to the guard as a raw ASGI call with exactly that path (as a client sending it would have it)."""

    def post(self, path, json=None, headers=None, **kw):
        if not path.startswith("//"):
            return super().post(path, json=json, headers=headers, **kw)
        return _raw_post(self.app, path, json, headers or {})


class _Raw:
    def __init__(self, status, body):
        self.status_code, self.content = status, body
        self.text = body.decode("utf-8")
        self.headers = {}

    def json(self):
        return json.loads(self.content)


def _raw_post(app, path, body, headers):
    data = json.dumps(body).encode() if body is not None else b""
    pairs = {"host": "127.0.0.1:8765", **headers}
    scope = {"type": "http", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(k.encode("latin-1"), v if isinstance(v, bytes) else v.encode("latin-1"))
                         for k, v in pairs.items()],
             "scheme": "http", "server": ("127.0.0.1", 8765), "client": ("127.0.0.1", 50000), "root_path": "",
             "http_version": "1.1", "asgi": {"version": "3.0"}}
    sent, out = [], {"status": None, "body": b"", "headers": {}}

    async def receive():
        if sent:
            return {"type": "http.disconnect"}
        sent.append(True)
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
            out["headers"] = {k.decode("latin-1"): v.decode("latin-1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    raw = _Raw(out["status"], out["body"])
    raw.headers = out["headers"]
    return raw


def guarded(owner_only=True, pc_token=TOKEN):
    probe = Probe()
    allowed = AllowedHosts(8765, lookup=tailnet_lookup())
    allowed.owner_only = owner_only
    return Client(_Guard(probe, allowed, owner_only=owner_only, pc_token=pc_token), base_url=LOCAL), probe


def local(**extra) -> dict:
    """A request from this PC (the window, a browser tab or a local program): no proxy headers."""
    headers = {"origin": LOCAL}
    headers.update({k.replace("_", "-"): v for k, v in extra.items()})
    return {k: v for k, v in headers.items() if v is not None}


def imitating_the_phone(**extra) -> dict:
    """A local program sending what `tailscale serve` would add, with the owner's login (spec section 14)."""
    return local(origin=f"https://{TAILNET}", x_forwarded_for="100.64.0.2", tailscale_user_login=OWNER, **extra)


def flags(scope) -> tuple:
    return scope["jarvis_here"], scope["jarvis_owner_device"]


KINDS = [
    ("window", True, local(x_jarvis_pc=TOKEN), (True, True)),
    ("local without the token", True, local(), (False, False)),
    ("local with a wrong token", True, local(x_jarvis_pc="t2"), (False, False)),
    ("local with an empty token", True, local(x_jarvis_pc=""), (False, False)),
    ("local with a longer token", True, local(x_jarvis_pc="tt"), (False, False)),
    ("phone in owner mode", True, from_phone(), (False, True)),
    ("phone in tailnet mode", False, from_phone(), (False, False)),
    ("phone with the right token", True, from_phone(x_jarvis_pc=TOKEN), (False, True)),
    ("phone with the right token, tailnet mode", False, from_phone(x_jarvis_pc=TOKEN), (False, False)),
    ("forged X-Forwarded-For with the right token", True, local(x_forwarded_for="1.2.3.4", x_jarvis_pc=TOKEN),
     None),  # refused as not the owner before the flags matter: see the next test
    ("a local program imitating the phone", True, imitating_the_phone(), (False, True)),
    ("a local program imitating the phone, with the token", True, imitating_the_phone(x_jarvis_pc=TOKEN),
     (False, True)),
]


@pytest.mark.parametrize("label,owner_only,headers,expected", [k for k in KINDS if k[3] is not None],
                         ids=[k[0] for k in KINDS if k[3] is not None])
def test_here_and_owner_device_per_kind_of_request(label, owner_only, headers, expected):
    c, probe = guarded(owner_only)
    assert c.get("/api/addons", headers=headers).status_code == 200
    assert flags(probe.scopes[-1]) == expected


def test_a_token_that_is_not_ascii_is_simply_not_equal():
    c, probe = guarded()
    r = c.get("/api/addons", headers=[("origin", LOCAL), ("x-jarvis-pc", b"t\xf6")])
    assert r.status_code == 200
    assert flags(probe.scopes[-1]) == (False, False)
    r = c.post("/api/pc/addons/open", headers=[("origin", LOCAL), ("x-jarvis-pc", b"t\xf6")])
    assert r.status_code == 403 and r.json() == {"error": PC_ONLY}


def test_a_forged_proxy_header_with_the_right_token_counts_as_proxied():
    # In tailnet mode the proxy headers alone let a request in; the token then never makes it the window.
    c, probe = guarded(owner_only=False)
    assert c.get("/api/addons", headers=local(x_forwarded_for="1.2.3.4", x_jarvis_pc=TOKEN)).status_code == 200
    assert flags(probe.scopes[-1]) == (False, False)
    r = c.post("/api/pc/addons/open", headers=local(x_forwarded_for="1.2.3.4", x_jarvis_pc=TOKEN))
    assert r.status_code == 403 and r.json() == {"error": PC_ONLY}
    # In owner mode such a request is not the owner's at all (no login): refused before any route.
    c, probe = guarded(owner_only=True)
    assert c.post("/api/pc/addons/open", headers=local(x_forwarded_for="1.2.3.4", x_jarvis_pc=TOKEN)).status_code \
        == 403
    assert probe.scopes == []


def test_without_a_token_nothing_is_ever_here():
    # Jarvis started without a window token (the text mode, a test): no request is the window.
    c, probe = guarded(pc_token=None)
    for value in ("", "None", "t"):
        assert c.get("/api/addons", headers=local(x_jarvis_pc=value)).status_code == 200
        assert flags(probe.scopes[-1]) == (False, False)
    r = c.post("/api/pc/addons/open", headers=local(x_jarvis_pc=""))
    assert r.status_code == 403 and r.json() == {"error": PC_ONLY}


PC_PATHS = ["/api/pc/addons/open", "/api/pc/addons/tools/x/on", "/api/pc/addons/tools/x/test",
            "//api/pc/addons/open", "/API/pc/addons/open", "/api//pc/addons/open", "/api/PC/addons/open"]


@pytest.mark.parametrize("path", PC_PATHS)
def test_pc_routes_need_the_token(path):
    for owner_only, headers in [(True, local()), (True, local(x_jarvis_pc="t2")), (True, local(x_jarvis_pc="T")),
                                (True, from_phone()), (False, from_phone()),
                                (True, from_phone(x_jarvis_pc=TOKEN)), (False, from_phone(x_jarvis_pc=TOKEN)),
                                (True, imitating_the_phone()), (True, imitating_the_phone(x_jarvis_pc=TOKEN))]:
        c, probe = guarded(owner_only)
        r = c.post(path, json={}, headers=headers)
        assert r.status_code == 403, (path, headers)
        assert r.json() == {"error": PC_ONLY}, (path, headers)
        assert r.headers.get("x-frame-options") == "DENY"
        assert probe.scopes == [], (path, headers)
    c, probe = guarded()
    assert c.post(path, json={}, headers=local(x_jarvis_pc=TOKEN)).status_code == 200
    assert len(probe.scopes) == 1


def test_addon_routes_need_an_owner_device():
    c, probe = guarded(owner_only=True)
    assert c.post("/api/addons/reload", headers=from_phone()).status_code == 200
    assert c.post("/api/addons/reload", headers=local(x_jarvis_pc=TOKEN)).status_code == 200
    assert c.post("/api/addons/reload", headers=imitating_the_phone()).status_code == 200  # section 14
    assert len(probe.scopes) == 3
    for owner_only, headers in [(False, from_phone()), (True, local()), (True, local(x_jarvis_pc="t2")),
                                (False, local())]:
        c, probe = guarded(owner_only)
        for path in ("/api/addons/reload", "/api/addons/tools/x/off", "//api/addons/skills/x/on",
                     "/API/addons/tools/x/save"):
            r = c.post(path, json={}, headers=headers)
            assert r.status_code == 403 and r.json() == {"error": OWNER_ONLY}, (path, headers)
        assert probe.scopes == []
        for path in ("/api/addons", "/api/addons/tools/x"):
            assert c.get(path, headers=headers).status_code == 200


def test_other_routes_are_untouched():
    c, probe = guarded()
    assert c.post("/api/ask", json={"text": "hi"}, headers=local()).status_code == 200
    assert flags(probe.scopes[-1]) == (False, False)
    assert c.post("/api/ask", json={"text": "hi"}, headers=local(x_jarvis_pc=TOKEN)).status_code == 200
    assert flags(probe.scopes[-1]) == (True, True)
    c, probe = guarded(owner_only=False)
    assert c.post("/api/ask", json={"text": "hi"}, headers=from_phone()).status_code == 200


def test_the_old_refusals_still_come_first():
    c, probe = guarded()
    r = c.post("/api/pc/addons/open", headers={"origin": "https://evil.example", "x-jarvis-pc": TOKEN})
    assert r.status_code == 403 and r.text == "Forbidden origin"
    r = c.post("/api/addons/reload", headers=from_phone(tailscale_user_login="someone@example.com"))
    assert r.status_code == 403 and r.text == "This Jarvis only answers its owner's devices."
    assert probe.scopes == []


def test_a_websocket_gets_the_flags_and_is_never_refused_by_them():
    seen = []

    async def ws_app(scope, receive, send):
        seen.append(scope)
        await receive()
        await send({"type": "websocket.accept"})
        await send({"type": "websocket.close", "code": 1000})

    allowed = AllowedHosts(8765, lookup=tailnet_lookup())
    c = TestClient(_Guard(ws_app, allowed, owner_only=True, pc_token=TOKEN), base_url=LOCAL)
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL, "x-jarvis-pc": TOKEN}):
        pass
    assert flags(seen[-1]) == (True, True)


@pytest.mark.parametrize("scope,expected", [
    ({"type": "http", "method": "GET", "path": "/api/pc/addons/open"}, None),
    ({"type": "http", "method": "HEAD", "path": "/api/addons/x"}, None),
    ({"type": "websocket", "path": "/api/pc/x"}, None),
    ({"type": "http", "method": "POST", "path": "/api/pc/x"}, "pc"),
    ({"type": "http", "method": "PUT", "path": "/api/pc/x"}, "pc"),
    ({"type": "http", "method": "POST", "path": "//API//PC/x"}, "pc"),
    ({"type": "http", "method": "POST", "path": "/api/addons/x"}, "owner"),
    ({"type": "http", "method": "DELETE", "path": "/api/addons/x"}, "owner"),
    ({"type": "http", "method": "POST", "path": "/api/addonsx"}, None),
    ({"type": "http", "method": "POST", "path": "/api/pcx"}, None),
    ({"type": "http", "method": "POST", "path": "/api/ask"}, None),
])
def test_needs(scope, expected):
    assert _needs(scope) == expected


def test_pc_only_is_its_own_error():
    assert str(PcOnly(PC_ONLY)) == PC_ONLY
    assert not isinstance(PcOnly(PC_ONLY), (ValueError, LookupError))
    assert PC_ONLY == ("That can only be done in Jarvis's own window on the PC, sir, not through the phone link "
                       "or a browser.")
    assert OWNER_ONLY == ("That can only be done in Jarvis's own window, or from your phone while phone_access is "
                          "\"owner\", sir.")
