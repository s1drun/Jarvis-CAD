import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tailnet import TAILNET, from_phone, tailnet_lookup

from jarvis.web import server
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app, tailscale_dns_name

LOCAL = "http://127.0.0.1:8765"
STATIC = Path(server.__file__).parent / "static"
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
    service.controls.return_value = {"muted": False, "paused": False}
    service.usage.return_value = {"lines": ["Today: no requests"], "note": "n"}
    service.addons_event.return_value = EMPTY_ADDONS
    service.chat_listing.return_value = {"type": "chats", "open": None, "project": None, "items": []}
    service.context_event.return_value = None
    allowed = AllowedHosts(8765, lookup=tailnet_lookup())
    client = TestClient(create_app(service, hub, allowed), base_url=LOCAL)
    return client, hub, service


def ok(origin=LOCAL):
    return {"origin": origin}


def test_index_served(parts):
    c, _, _ = parts
    r = c.get("/")
    assert r.status_code == 200 and 'id="reactor"' in r.text


def test_page_cannot_be_put_in_a_frame(parts):
    # A hostile site open in the PC's browser could otherwise show the page invisibly and steer clicks into it.
    # (The Jarvis window loads the page directly, not in a frame.)
    c, _, _ = parts
    for path in ["/", "/static/index.html", "/api/settings"]:
        r = c.get(path)
        assert r.status_code == 200, path
        assert r.headers.get("x-frame-options") == "DENY", path
        assert "frame-ancestors 'none'" in r.headers.get("content-security-policy", ""), path
    refused = c.get("/", headers={"host": "evil.com:8765"})
    assert refused.status_code == 403 and refused.headers.get("x-frame-options") == "DENY"


def test_foreign_host_forbidden(parts):
    c, _, _ = parts
    assert c.get("/", headers={"host": "evil.com:8765"}).status_code == 403
    assert c.get("/api/settings", headers={"host": "evil.com"}).status_code == 403


def test_post_needs_origin(parts):
    c, _, service = parts
    assert c.post("/api/ask", json={"text": "hi"}).status_code == 403
    assert c.post("/api/ask", json={"text": "hi"}, headers=ok("http://evil.com")).status_code == 403
    assert c.post("/api/ask", json={"text": "hi"}, headers=ok("https://127.0.0.1:8765")).status_code == 403
    service.ask.assert_not_called()
    assert c.post("/api/ask", json={"text": "hi"}, headers=ok()).status_code == 202
    service.ask.assert_called_once_with("hi")


def test_tailnet_name_allowed(parts):
    c, _, _ = parts
    r = c.post("/api/ask", json={"text": "hi"}, headers=from_phone())  # the owner's phone, through the proxy
    assert r.status_code == 202
    r = c.post("/api/ask", json={"text": "hi"}, headers=from_phone(origin=f"http://{TAILNET}"))
    assert r.status_code == 403  # the tailnet page is only ever https


def test_ws_foreign_origin_rejected(parts):
    c, _, _ = parts
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": "http://evil.com"}) as ws:
            ws.receive_json()


def test_ws_gets_history_settings_then_live_events(parts):
    c, hub, service = parts
    hub.user("earlier", "voice")
    # TestClient's websocket ignores base_url for Host, so name it as a browser would
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = [ws.receive_json() for _ in range(9)]
        assert [e["type"] for e in first] == ["history", "settings", "state", "controls", "reminders", "memories",
                                              "projects", "addons", "chats"]
        assert first[7] == EMPTY_ADDONS
        assert first[4] == {"type": "reminders", "now": 1000.0, "items": []}
        assert first[5] == {"type": "memories", "items": []}
        assert first[0]["items"][0]["text"] == "earlier"
        assert "voices" in first[1]
        hub.user("hello", "typed")
        assert ws.receive_json()["text"] == "hello"
    service.client_connected.assert_called_once()
    service.client_disconnected.assert_called_once()


def test_ws_history_event_names_the_chat_and_whether_there_is_more(parts):
    c, hub, _ = parts
    hub.title_of = lambda chat_id: ""
    hub.switch(None, None, "c-1", turn=False)
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = ws.receive_json()
    assert first["type"] == "history" and first["chat"] == "c-1" and first["title"] == "" and first["more"] is False


def test_settings_roundtrip_and_bad_value(parts):
    c, _, service = parts
    assert c.get("/api/settings").json()["tts_voice"] == "bm_daniel"
    service.update_settings.return_value = {"units": "imperial"}
    assert c.post("/api/settings", json={"units": "imperial"}, headers=ok()).json() == {"units": "imperial"}
    service.update_settings.side_effect = ValueError("Wake sensitivity must be between 0.1 and 0.95")
    r = c.post("/api/settings", json={"wake_threshold": 5}, headers=ok())
    assert r.status_code == 400 and "between" in r.json()["error"]


def test_get_usage_returns_the_service_summary(parts):
    c, _, service = parts
    r = c.get("/api/usage")
    assert r.status_code == 200 and r.json() == {"lines": ["Today: no requests"], "note": "n"}
    assert r.headers.get("x-frame-options") == "DENY"
    service.usage.assert_called_once_with()


def test_get_usage_from_a_foreign_host_is_refused(parts):
    c, _, service = parts
    assert c.get("/api/usage", headers={"host": "evil.com"}).status_code == 403
    service.usage.assert_not_called()


def test_spotify_routes(parts):
    c, _, service = parts
    assert c.post("/api/spotify/next", headers=ok()).status_code == 204
    service.spotify_action.assert_called_once_with("next")
    assert c.post("/api/spotify/volume", json={"level": 40}, headers=ok()).status_code == 204
    service.set_volume.assert_called_once_with(40)
    assert c.post("/api/spotify/volume", json={"level": 140}, headers=ok()).status_code == 400
    service.spotify_action.side_effect = ValueError("Unknown Spotify action")
    assert c.post("/api/spotify/launch", headers=ok()).status_code == 400


def test_preview(parts):
    c, hub, service = parts
    assert c.post("/api/voice/preview", json={"voice": "bf_emma"}, headers=ok()).status_code == 204
    service.preview_voice.assert_called_once_with("bf_emma")


def test_static_assets_served(parts):
    c, _, _ = parts
    for path in ["/static/app.js", "/static/app.css", "/static/manifest.webmanifest", "/static/icon.svg"]:
        assert c.get(path).status_code == 200, path


def test_allowed_hosts_refresh():
    names = iter([None, "pc.ts.net"])
    allowed = AllowedHosts(8765, lookup=lambda: next(names))
    assert "pc.ts.net" not in allowed.hosts()
    allowed.refresh()
    assert "pc.ts.net" in allowed.hosts() and "https://pc.ts.net" in allowed.origins()
    assert {"127.0.0.1:8765", "localhost:8765"} <= allowed.hosts()


def test_tailscale_dns_name(monkeypatch):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout='{"Self": {"DNSName": "pc.tail1234.ts.net."}}', stderr="")
    monkeypatch.setattr(server.subprocess, "run", fake_run)
    assert tailscale_dns_name() == "pc.tail1234.ts.net"


def test_tailscale_dns_name_survives_an_odd_character_in_another_name(monkeypatch):
    # tailscale prints UTF-8. Read with the Windows code page, one device called "Ádám" hid this PC's name.
    raw = b'{"Self": {"DNSName": "pc.tail1234.ts.net."}, "Peer": {"x": {"HostName": "\xc3\x81d\xc3\xa1m \xff"}}}'

    def fake_run(cmd, **kw):  # decodes the way subprocess.run does: with the code page unless told otherwise
        try:
            stdout = raw.decode(kw.get("encoding") or "cp1252", kw.get("errors") or "strict")
        except UnicodeDecodeError:
            stdout = None  # the thread reading the output dies and nothing comes back
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
    monkeypatch.setattr(server.subprocess, "run", fake_run)
    assert tailscale_dns_name() == "pc.tail1234.ts.net"


def test_tailscale_dns_name_missing_returns_none(monkeypatch):
    def missing(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    monkeypatch.setattr(server.subprocess, "run", missing)
    assert tailscale_dns_name() is None


def test_cancel_reminder_route(parts):
    c, _, service = parts
    assert c.post("/api/reminders/ab12cd34/cancel", headers=ok()).status_code == 204
    service.cancel_reminder.assert_called_once_with("ab12cd34")
    service.cancel_reminder.side_effect = ValueError("That one is already gone")
    r = c.post("/api/reminders/ab12cd34/cancel", headers=ok())
    assert r.status_code == 400 and "already gone" in r.json()["error"]


def test_memory_routes(parts):
    c, _, service = parts
    assert c.post("/api/memories/ab12cd34/forget", headers=ok()).status_code == 204
    service.forget_memory.assert_called_once_with("ab12cd34")
    service.forget_memory.side_effect = ValueError("That one is already gone")
    r = c.post("/api/memories/ab12cd34/forget", headers=ok())
    assert r.status_code == 400 and "already gone" in r.json()["error"]
    assert c.post("/api/memories/clear", headers=ok()).status_code == 204
    service.clear_memories.assert_called_once_with()
    assert c.post("/api/memories/clear", headers={"origin": "http://evil.com"}).status_code == 403


# --- starting the server ------------------------------------------------------------------------
import socket  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

import uvicorn  # noqa: E402


@pytest.fixture
def served(monkeypatch):
    """uvicorn never really serves: each run only notes the address of the socket it was handed."""
    runs = []
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: runs.append(sockets[0].getsockname()))
    return runs


@pytest.fixture
def taken_port():
    """A port on this PC that another program (or a second Jarvis) is already listening on."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
        other.bind(("127.0.0.1", 0))  # 0: any free port, so the real 8765 is left alone
        other.listen()
        yield other.getsockname()[1]


def test_server_starts_without_a_console(monkeypatch, served):
    # Autostart runs pythonw.exe, which has no console: sys.stdout and sys.stderr are None there.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    server.start_server(lambda *a: None, 0).join(timeout=5)
    assert len(served) == 1


def test_server_listens_on_this_pc_only(served):
    server.start_server(lambda *a: None, 0).join(timeout=5)
    assert [host for host, _ in served] == ["127.0.0.1"]


def test_a_taken_port_is_noticed_before_anything_is_served(served, taken_port):
    with pytest.raises(OSError):
        server.start_server(lambda *a: None, taken_port)
    assert served == []


def test_interface_is_not_announced_on_a_taken_port(monkeypatch, tmp_path, served, taken_port):
    # Otherwise the Jarvis window and the tray would open whatever else is listening there.
    from jarvis.assistant import start_interface
    from jarvis.config import Config
    service = MagicMock()
    monkeypatch.setattr("jarvis.web.service.JarvisService", MagicMock(return_value=service))
    monkeypatch.setattr(server, "AllowedHosts", lambda port: AllowedHosts(port, lookup=lambda: None))
    monkeypatch.setattr(server, "keep_refreshing", MagicMock())
    address = start_interface(Config(web_port=taken_port, data_dir=tmp_path), tmp_path / "config.toml", Hub(None),
                              MagicMock(), None, MagicMock(), MagicMock(), MagicMock())
    assert address is None
    service.start_polling.assert_not_called()


def test_show_window_route(parts):
    # A second double-click on the shortcut asks the running Jarvis to show its window.
    c, _, service = parts
    assert c.post("/api/window/show").status_code == 403  # an action: needs an allowed origin
    service.show_window.assert_not_called()
    assert c.post("/api/window/show", headers=ok()).status_code == 204
    service.show_window.assert_called_once()


def _png_url() -> str:
    import base64
    import io

    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (20, 10), "green").save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def test_ask_with_picture(parts):
    c, _, service = parts
    r = c.post("/api/ask", json={"text": "what is it?", "picture": _png_url()}, headers=ok())
    assert r.status_code == 202
    (text,), kwargs = service.ask.call_args
    assert text == "what is it?" and kwargs["picture"].image.size == (20, 10)


def test_ask_bad_picture_is_400(parts):
    c, _, service = parts
    r = c.post("/api/ask", json={"text": "x", "picture": "data:image/png;base64,bm90IGEgcGljdHVyZQ=="},
               headers=ok())
    assert r.status_code == 400 and r.json()["error"] == "That picture can't be read"
    r = c.post("/api/ask", json={"text": "x", "picture": 5}, headers=ok())
    assert r.status_code == 400
    service.ask.assert_not_called()


def test_ask_too_big_is_413(parts):
    c, _, service = parts
    r = c.post("/api/ask", content=b"{}", headers={**ok(), "content-type": "application/json",
                                                     "content-length": str(17 * 1024 * 1024)})
    assert r.status_code == 413
    service.ask.assert_not_called()


def test_a_stopped_server_stops_answering():
    # Quit: the dying Jarvis must not answer a new start's "show your window", and must free the port for it.
    import socket as sk
    import time
    with sk.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    async def app(scope, receive, send):
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})
    thread = server.start_server(app, port)
    def answers():
        try:
            with sk.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            return False
    for _ in range(50):
        if answers():
            break
        time.sleep(0.1)
    assert answers()
    thread.stop()
    assert not thread.is_alive()
    assert not answers()


BAD_NAME = "That isn't a name I can keep a project under, sir."


def test_ws_sends_projects_after_memories(parts):
    c, _, service = parts
    service.projects.return_value = {"open": "boat", "items": [{"name": "boat", "used": 1.0}]}
    with c.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", **ok()}) as ws:
        first = [ws.receive_json() for _ in range(7)]
    assert first[6] == {"type": "projects", "open": "boat", "items": [{"name": "boat", "used": 1.0}]}


def test_open_and_close_project_routes(parts):
    c, _, service = parts
    service.open_project.return_value = "Opened the project boat, sir."
    r = c.post("/api/projects/open", json={"name": "boat"}, headers=ok())
    assert r.status_code == 200 and r.json() == {"said": "Opened the project boat, sir."}
    service.open_project.assert_called_once_with("boat")
    r = c.post("/api/projects/open", json={"name": 3}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "name must be a string"}
    service.open_project.side_effect = ValueError(BAD_NAME)
    r = c.post("/api/projects/open", json={"name": "a/b"}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": BAD_NAME}
    assert c.post("/api/projects/close", headers=ok()).status_code == 204
    service.close_project.assert_called_once_with()



def test_open_route_answers_a_missing_project_with_404_and_other_trouble_with_a_sentence(parts):
    from jarvis.web.service import NoSuchProject
    c, hub, service = parts
    service.open_project.side_effect = NoSuchProject("There is no project called boat any more, sir.")
    r = c.post("/api/projects/open", json={"name": "boat"}, headers=ok())
    assert r.status_code == 404 and r.json() == {"error": "There is no project called boat any more, sir."}
    service.open_project.side_effect = OSError("disk trouble")
    r = c.post("/api/projects/open", json={"name": "boat"}, headers=ok())
    assert r.status_code == 500 and "sir" in r.json()["error"] and "disk" not in r.text
    service.close_project.side_effect = OSError("disk trouble")
    r = c.post("/api/projects/close", headers=ok())
    assert r.status_code == 500 and "error" in r.json()


def test_undo_memory_route(parts):
    c, _, service = parts
    r = c.post("/api/memories/undo", json={"chat": "20261214-1000-ab12", "note": "n1"}, headers=ok())
    assert r.status_code == 204
    service.undo_remembered.assert_called_once_with("20261214-1000-ab12", "n1")
    service.undo_remembered.side_effect = ValueError("That one was already undone")
    r = c.post("/api/memories/undo", json={"chat": "c", "note": "n1"}, headers=ok())
    assert r.status_code == 400 and "already undone" in r.json()["error"]
    assert c.post("/api/memories/undo", json={"chat": 1, "note": "n1"}, headers=ok()).status_code == 400
    assert c.post("/api/memories/undo", json={"chat": "c", "note": "n"},
                  headers={"origin": "http://evil.com"}).status_code == 403
