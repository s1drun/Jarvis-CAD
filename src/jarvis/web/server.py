"""The interface's web server: localhost only, reached from other devices through `tailscale serve`.

Every request must name an allowed host (blocks DNS rebinding) and every change must come from an allowed
origin (blocks other websites open in the user's browser)."""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import socket
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from jarvis.chats import CHAT_ID
from jarvis.picture import Picture
from jarvis.web.api import addons, capped, chats, controls, lists, notes, projects, site
from jarvis.web.errors import OWNER_ONLY, PC_ONLY, PROJECT_TROUBLE, Conflict, PcOnly, TooBig, Trouble
from jarvis.web.static_files import PageFiles, page

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"
TAILSCALE_EXE = r"C:\Program Files\Tailscale\tailscale.exe"
REFRESH_S = 60
MAX_ASK_BYTES = 16 * 1024 * 1024  # a typed question with a picture (the page sends it shrunk, well under this)
TOO_BIG = "That picture is too big to send"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # never flash a console over a game


class TailnetName(str):
    """This PC's name on the tailnet, carrying `owner`: the login of the Tailscale account that owns this PC (None:
    not known). A str, so that whatever passes the name along (the start-up prefetch) carries the owner too."""

    owner: str | None
    tagged: bool  # this PC is a tagged device: it has no human owner, so none can ever be found

    def __new__(cls, name: str, owner: str | None = None, tagged: bool = False):
        self = super().__new__(cls, name)
        self.owner = owner
        self.tagged = tagged
        return self


def tailscale_dns_name() -> str | None:
    """This PC's name on the tailnet, e.g. 'pc.tail1234.ts.net'. None if Tailscale isn't there or isn't up."""
    for exe in ("tailscale", TAILSCALE_EXE):
        try:
            # tailscale prints UTF-8: read with the Windows code page, one odd character in any device's
            # name made the whole output unreadable.
            out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=3, creationflags=_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            continue
        try:
            status = json.loads(out.stdout or "{}")
            me = status.get("Self") or {}
            name = (me.get("DNSName") or "").rstrip(".")
        except (ValueError, AttributeError):
            return None
        return TailnetName(name, _owner_login(status, me), _is_tagged(status, me)) if name else None
    return None


def _login_name(status: dict, me: dict) -> object:
    try:
        return status["User"][str(me["UserID"])]["LoginName"]
    except (KeyError, TypeError, IndexError):
        return None


def _is_tagged(status: dict, me: dict) -> bool:
    """This PC is owned by a tag, not a person (Tailscale's login name for those is "tagged-devices")."""
    login = _login_name(status, me)
    return isinstance(login, str) and login.strip() == "tagged-devices"


def _owner_login(status: dict, me: dict) -> str | None:
    """The login of the account that owns this PC, from the same `tailscale status --json` answer: Self.UserID looked
    up in the User map. None if it isn't there (or this PC is a tagged device: it has no human owner)."""
    login = _login_name(status, me)
    if not isinstance(login, str) or not login.strip() or login.strip() == "tagged-devices":
        return None
    return login.strip()


class AllowedHosts:
    def __init__(self, port: int, lookup: Callable[[], str | None] = tailscale_dns_name):
        self.port = port
        self.lookup = lookup
        self.dns_name: str | None = None
        self.owner: str | None = None  # the login of the Tailscale account that owns this PC (never logged)
        self.tagged = False  # known to be a tagged device: there is no owner to wait for
        self.owner_only = True  # phone_access: set by create_app; "tailnet" mode needs no owner
        self.refresh()

    def refresh(self) -> None:
        try:
            found = self.lookup()
        except Exception:  # noqa: BLE001
            log.warning("tailscale lookup failed", exc_info=True)
            return
        if found:
            self.dns_name = str(found)
            self.owner = getattr(found, "owner", None) or self.owner  # a moment without an answer keeps it
            self.tagged = bool(getattr(found, "tagged", False)) or self.tagged

    def hosts(self) -> set[str]:
        hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        if self.dns_name:
            hosts |= {self.dns_name, f"{self.dns_name}:443"}  # tailscale serve forwards the https host
        return hosts

    def origins(self) -> set[str]:
        origins = {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}
        if self.dns_name:
            origins.add(f"https://{self.dns_name}")
        return origins

    def address(self) -> str:
        return f"https://{self.dns_name}" if self.dns_name else f"http://127.0.0.1:{self.port}"


# A site open in the PC's browser must not be able to show the page in a (hidden) frame and steer clicks into
# it: there the Host and Origin are Jarvis's own. The Jarvis window loads the page directly, not in a frame.
_NO_FRAMING = [(b"x-frame-options", b"DENY"), (b"content-security-policy", b"frame-ancestors 'none'")]


def _unframed(send):
    async def send_unframed(message):
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), *_NO_FRAMING]}
        await send(message)
    return send_unframed


NOT_OWNER = "This Jarvis only answers its owner's devices."
OWNER_UNKNOWN = ("The owner's Tailscale login is not known (Tailscale not running or not logged in, or this PC is a "
                 "tagged device), so requests from other devices are refused. phone_access = \"tailnet\" in "
                 "config.toml lets any device on the tailnet in.")


def _needs(scope) -> str | None:
    """What a request needs beyond the guard's usual checks (spec 12.1): "pc" (Jarvis's own window, `here`),
    "owner" (an owner device) or None. Only requests that act; the path as the router would see it, whatever the
    case or the doubled slashes."""
    if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD"):
        return None
    path = re.sub(r"/+", "/", scope.get("path", "")).lower()
    if path.startswith("/api/pc/"):
        return "pc"
    if path.startswith("/api/addons/"):
        return "owner"
    return None


class _Guard:
    """ASGI middleware (covers WebSockets too): allowed Host always, allowed Origin for anything that acts.
    With `owner_only`, a request that came through `tailscale serve` must also carry the owner's Tailscale login.
    Every HTTP answer also says it may not be framed.

    `pc_token`: the token only Jarvis's own window was given (None: there is no window, so nothing is "here"). Every
    request that gets through is marked `scope["jarvis_here"]` (not proxied and carrying that token) and
    `scope["jarvis_owner_device"]` (here, or proxied in owner mode); `/api/pc/` and `/api/addons/` requests that act
    are refused (403 JSON) without them."""

    def __init__(self, app, allowed: AllowedHosts, owner_only: bool = True, pc_token: str | None = None):
        self.app, self.allowed, self.owner_only = app, allowed, owner_only
        self.pc_token = pc_token
        self._said_owner_unknown = False

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if scope["type"] == "http":
            send = _unframed(send)
        pairs = [(k.decode("latin-1").lower(), v.decode("latin-1")) for k, v in scope.get("headers", [])]
        headers = dict(pairs)
        host_ok = headers.get("host", "").lower() in self.allowed.hosts()
        acts = scope["type"] == "websocket" or scope.get("method") not in ("GET", "HEAD")
        origin_ok = not acts or headers.get("origin", "").lower() in self.allowed.origins()
        if not (host_ok and origin_ok):
            log.warning("refused %s %s (host=%r origin=%r)", scope["type"], scope.get("path"),
                        headers.get("host"), headers.get("origin"))
            return await _refuse(scope, receive, send, "Forbidden host" if not host_ok else "Forbidden origin")
        proxied = self._proxied(pairs, headers)
        problem = self._not_the_owner(pairs, headers, acts) if self.owner_only and proxied else None
        if problem is not None:
            # Never the login itself (sent or expected) in the log: a private, e-mail-like value.
            log.warning("refused %s %s from the tailnet: %s", scope["type"], scope.get("path"), problem)
            return await _refuse(scope, receive, send, NOT_OWNER)
        here = not proxied and self._token_matches(headers)
        owner_device = here or (proxied and self.owner_only)
        scope["jarvis_here"] = here
        scope["jarvis_owner_device"] = owner_device
        needs = _needs(scope)
        if needs == "pc" and not here:
            log.warning("refused %s %s: not Jarvis's own window", scope["type"], scope.get("path"))
            return await JSONResponse({"error": PC_ONLY}, status_code=403)(scope, receive, send)
        if needs == "owner" and not owner_device:
            log.warning("refused %s %s: not an owner device", scope["type"], scope.get("path"))
            return await JSONResponse({"error": OWNER_ONLY}, status_code=403)(scope, receive, send)
        return await self.app(scope, receive, send)

    def _token_matches(self, headers: dict) -> bool:
        """The request carries the window's token. Compared as bytes in constant time (`compare_digest` raises on a
        str that is not ASCII): the header's own bytes, so one that is not ASCII is simply not equal."""
        if self.pc_token is None:
            return False
        sent = headers.get("x-jarvis-pc", "").encode("latin-1")
        return hmac.compare_digest(sent, self.pc_token.encode("ascii"))

    def _proxied(self, pairs: list[tuple[str, str]], headers: dict) -> bool:
        """Came through `tailscale serve`: it names this PC's tailnet host, or carries a header a proxy adds (Serve
        keeps the Host the client sent, so a tailnet device saying "localhost" is caught by the second half)."""
        name = self.allowed.dns_name
        if name and headers.get("host", "").lower() in {name.lower(), f"{name.lower()}:443"}:
            return True
        return any(k.startswith(("x-forwarded-", "tailscale-")) or k == "forwarded" for k, _ in pairs)

    def _not_the_owner(self, pairs: list[tuple[str, str]], headers: dict, acts: bool) -> str | None:
        """Why this proxied request is not the owner's (None: it is)."""
        owner = self.allowed.owner
        if not owner:
            if not self._said_owner_unknown:
                self._said_owner_unknown = True
                log.warning(OWNER_UNKNOWN)
            return "the owner is unknown"
        if acts and headers.get("origin", "").lower() != f"https://{(self.allowed.dns_name or '').lower()}":
            return "not from the tailnet page"
        logins = [v for k, v in pairs if k == "tailscale-user-login"]
        if not logins or not logins[0].strip():
            return "Tailscale-User-Login missing"
        if len(logins) > 1 or "," in logins[0]:
            return "Tailscale-User-Login repeated"
        try:  # the header's bytes were read as Latin-1; the proxy sends UTF-8, as Tailscale's own JSON has it
            login = logins[0].encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return "Tailscale-User-Login not UTF-8"
        if login.strip().lower() != owner.strip().lower():
            return "Tailscale-User-Login different"
        return None


async def _refuse(scope, receive, send, text: str) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    await PlainTextResponse(text, status_code=403)(scope, receive, send)


def create_app(service, hub, allowed: AllowedHosts, push=None, phone_access: str | None = None,
               pc_token: str | None = None) -> FastAPI:
    """`phone_access`: "owner" (only the owner's Tailscale login gets in through the proxy) or "tailnet" (any
    tailnet device). None: the service's config says. Anything but "tailnet" means owner only.
    `pc_token`: the token only Jarvis's own window was given (spec 12.1; None: no request is the window)."""
    if phone_access is None:
        phone_access = getattr(getattr(service, "config", None), "phone_access", None)
    owner_only = phone_access != "tailnet"
    allowed.owner_only = owner_only
    if not owner_only:
        log.info("phone_access = tailnet: any device on the tailnet may use Jarvis")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", PageFiles(directory=STATIC), name="static")

    @app.exception_handler(ValueError)
    async def bad_value(request: Request, exc: ValueError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.exception_handler(LookupError)
    async def missing(request: Request, exc: LookupError):
        return JSONResponse({"error": str(exc)}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict):
        return JSONResponse({"error": str(exc)}, status_code=409)

    @app.exception_handler(Trouble)
    async def trouble(request: Request, exc: Trouble):
        return JSONResponse({"error": str(exc)}, status_code=500)

    @app.exception_handler(TooBig)
    async def too_big(request: Request, exc: TooBig):
        return JSONResponse({"error": str(exc)}, status_code=413)

    @app.exception_handler(PcOnly)
    async def pc_only(request: Request, exc: PcOnly):
        return JSONResponse({"error": str(exc)}, status_code=403)

    for make in (controls.router, projects.router, chats.router, notes.router, lists.router, addons.router):
        app.include_router(make(service, hub))
    app.include_router(site.router(service, hub, STATIC))

    async def body(request: Request) -> dict:
        try:
            data = await request.json()
        except ValueError:
            raise ValueError("Expected a JSON body") from None
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data

    @app.get("/")
    async def index():
        return page(STATIC / "index.html")

    @app.get("/manifest.webmanifest")
    async def manifest():
        return page(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js")
    async def service_worker():
        # From the root, so that its scope is the whole page (a worker's scope can't be wider than its path).
        return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    def pusher():
        if push is None:
            raise HTTPException(503, "Reminders on the phone aren't set up")
        return push

    @app.get("/api/push/key")
    async def push_key():
        return {"key": pusher().public_key()}

    @app.post("/api/push/subscribe")
    async def push_subscribe(request: Request):
        service_ = pusher()
        await asyncio.to_thread(service_.subscribe, await body(request))
        return Response(status_code=204)

    @app.post("/api/push/unsubscribe")
    async def push_unsubscribe(request: Request):
        service_ = pusher()
        endpoint = (await body(request)).get("endpoint")
        if not isinstance(endpoint, str):
            raise ValueError("endpoint must be a string")
        await asyncio.to_thread(service_.unsubscribe, endpoint)
        return Response(status_code=204)

    @app.post("/api/ask", status_code=202)
    async def ask(request: Request):
        try:
            data = json.loads(await capped(request, MAX_ASK_BYTES))
        except TooBig:
            return JSONResponse({"error": TOO_BIG}, status_code=413)
        except ValueError:
            raise ValueError("Expected a JSON body") from None
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        text, picture, private = data.get("text"), data.get("picture"), data.get("private")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        # `private`: the private chat the page wrote this for (it is refused, 409, once that chat has ended)
        if private is not None and (not isinstance(private, str) or not CHAT_ID.fullmatch(private)):
            raise ValueError("That isn't a chat.")
        bound = {} if private is None else {"private": private}
        if picture is None:
            service.ask(text, **bound)
            return {"ok": True}
        if not isinstance(picture, str):
            raise ValueError("picture must be a data URL")
        service.ask(text, picture=await asyncio.to_thread(Picture.from_data_url, picture), **bound)  # Pillow: off the loop
        return {"ok": True}

    @app.post("/api/spotify/volume")
    async def volume(request: Request):
        level = (await body(request)).get("level")
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100:
            raise ValueError("level must be a whole number from 0 to 100")
        await asyncio.to_thread(service.set_volume, level)
        return Response(status_code=204)

    @app.post("/api/spotify/{action}")
    async def spotify(action: str):
        await asyncio.to_thread(service.spotify_action, action)
        return Response(status_code=204)

    @app.get("/api/settings")
    async def get_settings():
        return await asyncio.to_thread(service.settings)  # lists Ollama models: never block the loop

    @app.get("/api/usage")
    async def get_usage():
        return await asyncio.to_thread(service.usage)  # reads usage.json: off the loop

    @app.post("/api/settings")
    async def set_settings(request: Request):
        return await asyncio.to_thread(service.update_settings, await body(request))

    @app.post("/api/voice/preview")
    async def preview(request: Request):
        service.preview_voice((await body(request)).get("voice"))
        return Response(status_code=204)

    @app.post("/api/reminders/{item_id}/cancel")
    async def cancel_reminder(item_id: str):
        service.cancel_reminder(item_id)
        return Response(status_code=204)

    @app.post("/api/memories/clear")
    async def clear_memories():
        service.clear_memories()
        return Response(status_code=204)

    @app.post("/api/memories/undo")
    async def undo_memory(request: Request):
        data = await body(request)
        chat, note = data.get("chat"), data.get("note")
        if not isinstance(chat, str) or not isinstance(note, str):
            raise ValueError("chat and note must be text")
        await asyncio.to_thread(service.undo_remembered, chat, note)
        return Response(status_code=204)

    @app.post("/api/memories/{fact_id}/forget")
    async def forget_memory(fact_id: str):
        service.forget_memory(fact_id)
        return Response(status_code=204)

    @app.post("/api/projects/open")
    async def open_project(request: Request):
        name = (await body(request)).get("name")
        if not isinstance(name, str):
            raise ValueError("name must be a string")
        try:
            return {"said": await asyncio.to_thread(service.open_project, name)}
        except OSError:
            log.exception("could not open the project %r", name)
            return JSONResponse({"error": PROJECT_TROUBLE}, status_code=500)

    @app.post("/api/projects/close")
    async def close_project():
        try:
            await asyncio.to_thread(service.close_project)
        except OSError:
            log.exception("could not close the project")
            return JSONResponse({"error": PROJECT_TROUBLE}, status_code=500)
        return Response(status_code=204)

    @app.post("/api/window/show")
    async def show_window():
        service.show_window()  # a second start of Jarvis asks for this
        return Response(status_code=204)

    @app.websocket("/ws")
    async def events(ws: WebSocket):
        await ws.accept()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)

        def put(event: dict) -> None:
            if queue.full():
                queue.get_nowait()  # a slow phone drops old events rather than stalling Jarvis
            queue.put_nowait(event)

        def sink(event: dict) -> None:  # called from Jarvis threads
            loop.call_soon_threadsafe(put, event)

        remove = hub.add_client(sink)
        service.client_connected()
        receiver = asyncio.create_task(_drain(ws))
        try:
            snap = hub.current_startup()
            if not snap["ready"]:  # still starting (or failed): the page shows that before anything else
                await ws.send_json(snap)
            await ws.send_json(hub._history_event())
            await ws.send_json({"type": "settings", **(await asyncio.to_thread(service.settings))})
            await ws.send_json({"type": "state", "state": hub.current_state()})
            await ws.send_json({"type": "controls", **service.controls()})
            await ws.send_json({"type": "reminders", **service.reminders()})
            await ws.send_json({"type": "memories", **service.memories()})
            await ws.send_json({"type": "projects", **(await asyncio.to_thread(service.projects))})  # reads files
            await ws.send_json(service.addons_event())  # already {"type": "addons", ...}; cached, never the disk
            await ws.send_json(await asyncio.to_thread(service.chat_listing))
            context = await asyncio.to_thread(service.context_event)  # an estimate reads the chat's file
            if context is not None:
                await ws.send_json(context)
            while True:
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait({getter, receiver}, return_when=asyncio.FIRST_COMPLETED)
                if receiver in done:
                    getter.cancel()
                    break
                await ws.send_json(getter.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            receiver.cancel()
            remove()
            service.client_disconnected()

    return _Guard(app, allowed, owner_only=owner_only, pc_token=pc_token)


async def _drain(ws: WebSocket) -> None:
    """Read (and ignore) what the page sends, so a closed page is noticed."""
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        return


def start_server(app, port: int) -> threading.Thread:
    """Serve on 127.0.0.1 only, in a background thread (returned; its `stop()` ends the serving). OSError if the
    port can't be had (something else is listening there already): the caller then does without the interface,
    voice Jarvis starts regardless."""
    import uvicorn

    # log_config=None: uvicorn's own log setup needs a console, and autostart (pythonw.exe) has none.
    # Its warnings then go to jarvis.log through the root logger.
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    server.install_signal_handlers = lambda: None  # not the main thread
    # The port is bound here, not by uvicorn in the thread: there a port that is already in use only shows
    # after this has returned, with the window and the tray pointed at whatever else is listening on it.
    # (No SO_REUSEADDR: on Windows that would let two programs share the port.)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        sock.close()
        raise

    def run() -> None:
        try:
            server.run(sockets=[sock])
        except BaseException:  # noqa: BLE001 - uvicorn exits (SystemExit) when it cannot start
            log.exception("interface server stopped")
        finally:
            sock.close()

    thread = threading.Thread(target=run, name="web", daemon=True)

    def stop(timeout: float = 3.0) -> None:
        """Stop serving and free the port (waits up to `timeout` for that)."""
        server.should_exit = True
        thread.join(timeout)

    thread.stop = stop
    thread.start()
    return thread


def keep_refreshing(allowed: AllowedHosts, stop: threading.Event | None = None) -> threading.Thread:
    """Tailscale may start after Jarvis: look its name up every minute until it is known; in owner mode also the
    owner, unless this PC is a tagged device (it has none)."""
    stop = stop or threading.Event()

    def waiting() -> bool:
        if allowed.dns_name is None:
            return True
        return allowed.owner_only and allowed.owner is None and not allowed.tagged

    def run() -> None:
        while waiting() and not stop.wait(REFRESH_S):
            allowed.refresh()
        if allowed.dns_name:
            log.info("interface on the tailnet: %s", allowed.address())

    thread = threading.Thread(target=run, name="tailscale-name", daemon=True)
    thread.start()
    return thread
