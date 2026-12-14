"""The add-on routes (spec 12.2) behind the real guard, with a MagicMock service: who reaches which route, what the
service is called with, and the error bodies. Values are made up (see tests/tailnet.py)."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import OWNER, TAILNET, from_phone, tailnet_lookup

from jarvis.addons.files import MAX_ADDON_BYTES
from jarvis.addons.store import Conflict as StoreConflict
from jarvis.addons.store import NoSuchItem
from jarvis.web.errors import OWNER_ONLY, PC_ONLY, PcOnly
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app

LOCAL = "http://127.0.0.1:8765"
TOKEN = "t"
SHA = "a" * 64
EMPTY_ADDONS = {"type": "addons", "version": 0, "waiting": 0, "tools": [], "skills": [], "notice": None,
                "feature_off": None}
VIEW = {"version": 3, "tools": [], "skills": [], "waiting": 0}
ROW = {"name": "inches_to_mm", "state": "off"}
ITEM = {**ROW, "kind": "tools", "text": "x", "sees": None}
TEST_RESULT = {"ok": True, "text": "9.53 mm", "printed": "", "error": None, "traceback": None, "seconds": 0.1}


def make_service():
    service = MagicMock()
    service.settings.return_value = {"tts_voice": "bm_daniel", "voices": ["bm_daniel"]}
    service.reminders.return_value = {"now": 1000.0, "items": []}
    service.memories.return_value = {"items": []}
    service.projects.return_value = {"open": None, "items": []}
    service.chat_listing.return_value = {"type": "chats", "open": None, "project": None, "items": []}
    service.context_event.return_value = None
    service.controls.return_value = {"muted": False, "paused": False}
    service.usage.return_value = {"lines": [], "note": ""}
    service.addons_event.return_value = EMPTY_ADDONS
    service.addons_view.side_effect = lambda here, owner_device: {**VIEW, "here": here, "owner_device": owner_device}
    service.addons_item.return_value = ITEM
    service.addons_reload.return_value = dict(VIEW)
    service.addons_save.return_value = ITEM
    service.addons_on.return_value = {**ROW, "state": "on"}
    service.addons_off.return_value = ROW
    service.addons_delete.return_value = {"moved_to": "C:\\data\\addons_removed\\20261213-120000 inches_to_mm.py"}
    service.addons_test.return_value = TEST_RESULT
    service.addons_open.return_value = None
    return service


def client(mode="owner", service=None):
    service = service or make_service()
    app = create_app(service, Hub(None), AllowedHosts(8765, lookup=tailnet_lookup()), phone_access=mode,
                     pc_token=TOKEN)
    return TestClient(app, base_url=LOCAL), service


def window(**extra) -> dict:
    return {"origin": LOCAL, "x-jarvis-pc": TOKEN, **extra}


def local(**extra) -> dict:
    return {"origin": LOCAL, **extra}


def imitating_the_phone() -> dict:
    """A local program sending the proxy's headers with the owner's login and no token (spec section 14)."""
    return {"origin": f"https://{TAILNET}", "x-forwarded-for": "100.64.0.2", "tailscale-user-login": OWNER}


# (method, path, body, service method, the call it gets when made from the window)
ROUTES = [
    ("GET", "/api/addons", None, "addons_view", ((True, True), {})),
    ("GET", "/api/addons/tools/inches_to_mm", None, "addons_item", (("tools", "inches_to_mm"), {})),
    ("GET", "/api/addons/skills/exam-revision", None, "addons_item", (("skills", "exam-revision"), {})),
    ("POST", "/api/addons/reload", None, "addons_reload", ((), {})),
    ("POST", "/api/addons/tools/inches_to_mm/save", {"text": "x", "new": True, "sha256_before": None}, "addons_save",
     (("tools", "inches_to_mm", {"text": "x", "new": True, "sha256_before": None}), {"here": True})),
    ("POST", "/api/addons/skills/exam_revision/on", {"sha256": SHA}, "addons_on",
     (("skills", "exam_revision", SHA), {"here": True})),
    ("POST", "/api/pc/addons/tools/inches_to_mm/on", {"sha256": SHA}, "addons_on",
     (("tools", "inches_to_mm", SHA), {"here": True})),
    ("POST", "/api/addons/skills/exam_revision/off", None, "addons_off", (("skills", "exam_revision"), {})),
    ("POST", "/api/addons/tools/inches_to_mm/delete", None, "addons_delete", (("tools", "inches_to_mm"), {})),
    ("POST", "/api/pc/addons/tools/inches_to_mm/test", {"sha256": SHA, "args": {"inches": "3/8"}}, "addons_test",
     (("inches_to_mm", SHA, {"inches": "3/8"}), {"here": True})),
    ("POST", "/api/pc/addons/open", {"kind": "removed"}, "addons_open", (("removed",), {"here": True})),
]
PC_ROUTES = [r for r in ROUTES if r[1].startswith("/api/pc/")]
ACTING = [r for r in ROUTES if r[0] == "POST" and r[1].startswith("/api/addons/")]
GETS = [r for r in ROUTES if r[0] == "GET"]


def send(c, method, path, body, headers):
    if method == "GET":
        return c.get(path, headers=headers)
    return c.post(path, json=body, headers=headers) if body is not None else c.post(path, headers=headers)


@pytest.mark.parametrize("method,path,body,name,call", ROUTES, ids=[f"{r[0]} {r[1]}" for r in ROUTES])
def test_every_route_works_locally_with_the_token(method, path, body, name, call):
    c, service = client()
    r = send(c, method, path, body, window())
    assert r.status_code == (204 if path == "/api/pc/addons/open" else 200), r.text
    getattr(service, name).assert_called_once_with(*call[0], **call[1])


def test_the_answers():
    c, _ = client()
    assert c.get("/api/addons", headers=window()).json() == {**VIEW, "here": True, "owner_device": True}
    assert c.get("/api/addons", headers=local()).json() == {**VIEW, "here": False, "owner_device": False}
    assert c.get("/api/addons", headers=from_phone(origin=None)).json() == {**VIEW, "here": False,
                                                                           "owner_device": True}
    assert c.post("/api/addons/reload", headers=window()).json() == {**VIEW, "here": True, "owner_device": True}
    assert c.post("/api/addons/reload", headers=from_phone()).json() == {**VIEW, "here": False,
                                                                        "owner_device": True}
    assert c.get("/api/addons/tools/inches_to_mm", headers=local()).json() == ITEM
    r = c.post("/api/pc/addons/tools/inches_to_mm/test", json={"sha256": SHA, "args": {}}, headers=window())
    assert r.json() == TEST_RESULT
    r = c.post("/api/addons/tools/inches_to_mm/delete", headers=window())
    assert r.json() == {"moved_to": "C:\\data\\addons_removed\\20261213-120000 inches_to_mm.py"}
    r = c.post("/api/pc/addons/open", json={"kind": "tools"}, headers=window())
    assert r.status_code == 204 and r.content == b""


@pytest.mark.parametrize("method,path,body,name,call", PC_ROUTES, ids=[r[1] for r in PC_ROUTES])
def test_pc_routes_are_refused_without_calling_the_service(method, path, body, name, call):
    for mode, headers in [("owner", from_phone()), ("tailnet", from_phone()),
                          ("owner", from_phone(x_jarvis_pc=TOKEN)), ("tailnet", from_phone(x_jarvis_pc=TOKEN)),
                          ("owner", local()), ("owner", local(**{"x-jarvis-pc": "t2"})),
                          ("owner", local(**{"x-jarvis-pc": "T"})), ("owner", local(**{"x-jarvis-pc": ""})),
                          ("tailnet", local()), ("owner", imitating_the_phone()),
                          ("owner", {**imitating_the_phone(), "x-jarvis-pc": TOKEN})]:
        c, service = client(mode)
        r = send(c, method, path, body, headers)
        assert r.status_code == 403, (mode, headers)
        assert r.json() == {"error": PC_ONLY}
        assert getattr(service, name).call_count == 0


@pytest.mark.parametrize("method,path,body,name,call", PC_ROUTES, ids=[r[1] for r in PC_ROUTES])
def test_a_token_that_is_not_ascii_is_refused(method, path, body, name, call):
    c, service = client()
    r = c.post(path, json=body, headers=[("origin", LOCAL), ("x-jarvis-pc", b"t\xf6")])
    assert r.status_code == 403 and r.json() == {"error": PC_ONLY}
    assert getattr(service, name).call_count == 0


@pytest.mark.parametrize("path", ["/API/pc/addons/open", "/api/PC/addons/open", "/api//pc/addons/open",
                                  "/Api/Pc/Addons/Open"])
def test_odd_spellings_of_a_pc_path_never_run(path):
    c, service = client()
    for headers in (local(), from_phone()):
        r = c.post(path, json={"kind": "tools"}, headers=headers)
        assert r.status_code == 403 and r.json() == {"error": PC_ONLY}
    r = c.post(path, json={"kind": "tools"}, headers=window())
    assert r.status_code in (200, 204, 404)  # the window may spell it oddly: either the route or none
    assert service.addons_open.call_count <= 1 and all(
        kw == {"here": True} for _, kw in service.addons_open.call_args_list)


def test_a_tool_cannot_be_switched_on_outside_the_pc_path():
    c, service = client()
    for headers in (window(), from_phone()):
        r = c.post("/api/addons/tools/inches_to_mm/on", json={"sha256": SHA}, headers=headers)
        assert r.status_code in (404, 405)
    assert service.addons_on.call_count == 0


def test_the_service_refuses_again_when_the_guard_lets_through():
    # The second lock: should the guard ever let a request through that is not `here`, the service's PcOnly is
    # answered 403 with its own sentence.
    service = make_service()
    service.addons_open.side_effect = PcOnly(PC_ONLY)
    c, _ = client(service=service)
    r = c.post("/api/pc/addons/open", json={"kind": "tools"}, headers=window())
    assert r.status_code == 403 and r.json() == {"error": PC_ONLY}


@pytest.mark.parametrize("method,path,body,name,call", ACTING, ids=[r[1] for r in ACTING])
def test_acting_routes_from_the_phone(method, path, body, name, call):
    c, service = client("owner")
    r = send(c, method, path, body, from_phone())
    assert r.status_code == 200, r.text
    expected_kwargs = {k: False for k in call[1]}  # here=False from the phone
    getattr(service, name).assert_called_once_with(*call[0], **expected_kwargs)
    for mode, headers in [("tailnet", from_phone()), ("owner", local()), ("tailnet", local()),
                          ("owner", local(**{"x-jarvis-pc": "wrong"}))]:
        c, service = client(mode)
        r = send(c, method, path, body, headers)
        assert r.status_code == 403 and r.json() == {"error": OWNER_ONLY}, (mode, headers)
        assert getattr(service, name).call_count == 0


@pytest.mark.parametrize("method,path,body,name,call", GETS, ids=[r[1] for r in GETS])
def test_gets_work_for_all(method, path, body, name, call):
    for mode, headers in [("owner", from_phone(origin=None)), ("tailnet", from_phone(origin=None)),
                          ("owner", {}), ("owner", window())]:
        c, service = client(mode)
        assert c.get(path, headers=headers).status_code == 200, (mode, headers)


def test_a_local_program_imitating_the_phone():
    # Section 14: the guard cannot tell it from the phone; it can do what the phone can, never what needs `here`.
    c, service = client("owner")
    r = c.post("/api/addons/tools/inches_to_mm/off", headers=imitating_the_phone())
    assert r.status_code == 200
    service.addons_off.assert_called_once_with("tools", "inches_to_mm")
    r = c.post("/api/addons/skills/exam_revision/on", json={"sha256": SHA}, headers=imitating_the_phone())
    assert r.status_code == 200
    service.addons_on.assert_called_once_with("skills", "exam_revision", SHA, here=False)
    r = c.post("/api/addons/tools/abc/save", json={"text": "x", "new": True, "sha256_before": None},
               headers=imitating_the_phone())
    service.addons_save.assert_called_once_with("tools", "abc", {"text": "x", "new": True, "sha256_before": None},
                                                here=False)
    for method, path, body, name, _ in PC_ROUTES:
        r = send(c, method, path, body, imitating_the_phone())
        assert r.status_code == 403 and r.json() == {"error": PC_ONLY}
    assert service.addons_test.call_count == 0 and service.addons_open.call_count == 0
    assert service.addons_on.call_count == 1  # only the skill


# --- error bodies -------------------------------------------------------------------------------------------------

def test_error_bodies():
    c, service = client()
    service.addons_save.side_effect = ValueError("x")
    r = c.post("/api/addons/tools/abc/save", json={"text": "x", "new": True, "sha256_before": None},
               headers=window())
    assert r.status_code == 400 and r.json() == {"error": "x"}
    service.addons_item.side_effect = NoSuchItem("There is no tool called abc, sir.")
    r = c.get("/api/addons/tools/abc", headers=window())
    assert r.status_code == 404 and r.json() == {"error": "There is no tool called abc, sir."}
    service.addons_on.side_effect = StoreConflict("y")
    r = c.post("/api/pc/addons/tools/abc/on", json={"sha256": SHA}, headers=window())
    assert r.status_code == 409 and r.json() == {"error": "y"}
    service.addons_delete.side_effect = PermissionError("in use")
    r = c.post("/api/addons/tools/abc/delete", headers=window())
    assert r.status_code == 500
    assert r.json() == {"error": "Windows wouldn't let Jarvis move abc, sir; nothing was deleted."}
    service.addons_off.side_effect = PermissionError("in use")
    r = c.post("/api/addons/tools/abc/off", headers=window())
    assert r.status_code == 500
    assert r.json() == {"error": "Windows wouldn't let Jarvis write abc, sir; nothing was changed."}
    service.addons_open.side_effect = OSError("no explorer")
    r = c.post("/api/pc/addons/open", json={"kind": "tools"}, headers=window())
    assert r.status_code == 500 and r.json() == {"error": "Windows wouldn't open that folder, sir."}


def test_a_body_over_the_cap_is_too_big_to_save():
    c, service = client()
    big = b'{"text": "' + b"x" * (MAX_ADDON_BYTES + 1 - 12) + b'"}'
    assert len(big) == MAX_ADDON_BYTES + 1
    r = c.post("/api/addons/tools/abc/save", content=big,
               headers=window(**{"content-type": "application/json"}))
    assert r.status_code == 413 and r.json() == {"error": "That is too big to save, sir."}
    r = c.post("/api/addons/tools/abc/save", content=b"x" * (MAX_ADDON_BYTES + 1), headers=window())
    assert r.status_code == 413 and r.json() == {"error": "That is too big to save, sir."}
    assert service.addons_save.call_count == 0


def test_a_body_at_the_cap_is_read():
    c, service = client()
    text = "x" * (MAX_ADDON_BYTES - 64)
    r = c.post("/api/addons/tools/abc/save", json={"text": text, "new": True, "sha256_before": None},
               headers=window())
    assert r.status_code == 200
    assert service.addons_save.call_args.args[2]["text"] == text


@pytest.mark.parametrize("raw,sentence", [(b"not json", "Expected a JSON body"), (b"[1]", "Expected a JSON object"),
                                          (b"", "Expected a JSON body")])
def test_bodies_follow_the_read_json_rules(raw, sentence):
    c, service = client()
    r = c.post("/api/addons/tools/abc/save", content=raw, headers=window())
    assert r.status_code == 400 and r.json() == {"error": sentence}
    assert service.addons_save.call_count == 0


@pytest.mark.parametrize("kind", [None, 3, "Tools", "../x", ""])
def test_open_needs_a_known_folder(kind):
    c, service = client()
    r = c.post("/api/pc/addons/open", json={"kind": kind}, headers=window())
    assert r.status_code == 400 and r.json() == {"error": "kind must be tools, skills or removed"}
    assert service.addons_open.call_count == 0


@pytest.mark.parametrize("path,sentence", [
    ("/api/addons/tools/abc%0A", "There is no tool called abc\n, sir."),
    ("/api/addons/tools/ABC", "There is no tool called ABC, sir."),
    ("/api/addons/tools/a-b", "There is no tool called a-b, sir."),
    ("/api/addons/skills/a.b", "There is no skill called a.b, sir."),
    ("/api/addons/skills/con", "There is no skill called con, sir."),
    ("/api/addons/plugins/abc", "There is no tool called abc, sir."),
])
def test_names_are_checked_before_the_service(path, sentence):
    c, service = client()
    for suffix, method in (("", "GET"), ("/save", "POST"), ("/off", "POST"), ("/delete", "POST")):
        r = send(c, method, path + suffix, {"text": "x", "new": True, "sha256_before": None}
                 if suffix == "/save" else None, window())
        assert r.status_code == 404, (path, suffix)
        if sentence is not None:
            assert r.json() == {"error": sentence}
    for name in ("addons_item", "addons_save", "addons_off", "addons_delete"):
        assert getattr(service, name).call_count == 0
    if sentence is not None and "/tools/" in path:
        bad = path.rsplit("/", 1)[1]
        for pc in (f"/api/pc/addons/tools/{bad}/on", f"/api/pc/addons/tools/{bad}/test"):
            r = c.post(pc, json={"sha256": SHA, "args": {}}, headers=window())
            assert r.status_code == 404 and r.json() == {"error": sentence}
        assert service.addons_on.call_count == 0 and service.addons_test.call_count == 0


# --- the replay ---------------------------------------------------------------------------------------------------

def test_the_replay_ends_with_addons():
    service = make_service()
    event = {"type": "addons", "version": 4, "waiting": 1, "tools": [ROW], "skills": [], "notice": None,
             "feature_off": None}
    service.addons_event.return_value = event
    c, _ = client(service=service)
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL}) as ws:
        got = [ws.receive_json() for _ in range(8)]
    assert [e["type"] for e in got] == ["history", "settings", "state", "controls", "reminders", "memories",
                                        "projects", "addons"]
    assert got[-1] == event


def test_the_replay_with_no_store_sends_the_empty_event(tmp_path):
    from jarvis.config import Config
    from jarvis.web.service import JarvisService
    hub = Hub(None)
    service = JarvisService(hub, None, None, Config(data_dir=tmp_path), tmp_path / "config.toml")
    c = TestClient(create_app(service, hub, AllowedHosts(8765, lookup=tailnet_lookup()), pc_token=TOKEN),
                   base_url=LOCAL)
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL}) as ws:
        got = [ws.receive_json() for _ in range(8)]
    assert got[-1] == EMPTY_ADDONS
