"""Web Push: timers and reminders that reach the phone when the user is away from the PC.

The phone's browser subscribes through the Jarvis page; the subscription (a push-service address and two keys) is
kept in the data folder. A message goes encrypted through the browser vendor's push service (Google, Apple,
Mozilla) and is signed with a VAPID key made on the first run and kept in `push_vapid.json`. Only the public half
of that key is ever served; the private half never leaves this PC except inside the signature."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from jarvis.reminders import Item, say_duration

log = logging.getLogger(__name__)

MAX_SUBSCRIPTIONS = 10
SEND_TIMEOUT_S = 8
AWAY_S = 5 * 60  # no keyboard or mouse for this long: the user is away from the PC
PLACEHOLDER_SUB = "mailto:jarvis@example.com"  # the VAPID "sub" claim: a mailto: or https: address; Apple rejects ".localhost"
_MAX_ENDPOINT, _MAX_KEY = 1000, 200
# The push services of the browsers' vendors: an endpoint elsewhere would make Jarvis post to whatever address a
# (malicious) page sent it. Exact hosts, or a suffix after a dot.
_PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
_PUSH_DOMAINS = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
_GONE = (404, 410)  # the push service says this subscription no longer exists


def _webpush(info: dict, data: str, key: str, claims: dict, timeout: float) -> None:
    from py_vapid import Vapid02
    from pywebpush import webpush

    webpush(subscription_info=info, data=data, vapid_private_key=Vapid02.from_pem(key.encode("ascii")),
            vapid_claims=claims, timeout=timeout, ttl=3600)


class PushService:
    """VAPID key, subscriptions and sending. Thread-safe; `send` never raises."""

    def __init__(self, data_dir: Path, sender: Callable[[dict, str, str, dict, float], None] = _webpush):
        self.dir = Path(data_dir)
        self.sender = sender
        self.sub_source: Callable[[], str | None] = lambda: None  # the tailnet address, once known
        self._lock = threading.Lock()
        self._keys = self._load_keys()
        self._subs = self._load_subs()

    # --- keys ------------------------------------------------------------------------
    def public_key(self) -> str:
        """The key as the browser wants it: the uncompressed point, URL-safe base64 without padding."""
        return self._keys["public_key"]

    def _load_keys(self) -> dict:
        path = self.dir / "push_vapid.json"
        existed = path.exists()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data.get("private_pem"), str) and isinstance(data.get("public_key"), str):
                return {"private_pem": data["private_pem"], "public_key": data["public_key"]}
        except (OSError, ValueError, AttributeError):
            pass
        if existed:  # a new key makes every phone's subscription useless: say so, don't do it quietly
            log.warning("push_vapid.json exists but can't be read; making a new push key, so phones must turn "
                        "reminders on again")
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid02

        vapid = Vapid02()
        vapid.generate_keys()
        point = vapid.public_key.public_bytes(serialization.Encoding.X962,
                                              serialization.PublicFormat.UncompressedPoint)
        keys = {"private_pem": vapid.private_pem().decode("ascii"),
                "public_key": base64.urlsafe_b64encode(point).rstrip(b"=").decode("ascii")}
        _write(path, keys)
        log.info("made a new push key")
        return keys

    # --- subscriptions ----------------------------------------------------------------
    def subscriptions(self) -> list[dict]:
        with self._lock:
            return [dict(s, keys=dict(s["keys"])) for s in self._subs]

    def subscribe(self, info) -> None:
        clean = _check(info)
        with self._lock:
            others = [s for s in self._subs if s["endpoint"] != clean["endpoint"]]
            if len(others) >= MAX_SUBSCRIPTIONS:
                raise ValueError(f"Reminders can go to {MAX_SUBSCRIPTIONS} devices at most")
            self._subs = [*others, clean]
            self._save()

    def unsubscribe(self, endpoint) -> None:
        with self._lock:
            self._subs = [s for s in self._subs if s["endpoint"] != endpoint]
            self._save()

    def _load_subs(self) -> list[dict]:
        try:
            data = json.loads((self.dir / "push_subscriptions.json").read_text(encoding="utf-8"))
            stored = data["subscriptions"]
            if not isinstance(stored, list):
                return []
        except (OSError, ValueError, KeyError, TypeError):
            return []
        good = []
        for s in stored:
            try:
                good.append(_check(s))
            except ValueError:
                log.warning("dropped a stored push subscription that is no longer valid")
        return good[:MAX_SUBSCRIPTIONS]

    def _save(self) -> None:
        """Called with the lock held."""
        try:
            _write(self.dir / "push_subscriptions.json", {"subscriptions": self._subs})
        except OSError as e:
            log.warning("could not save push subscriptions: %s", e)

    # --- sending ----------------------------------------------------------------------
    def send(self, title: str, body: str) -> None:
        """Push to every subscribed device. Slow or failing push services cost only a log line."""
        subs = self.subscriptions()
        if not subs:
            return
        data = json.dumps({"title": title, "body": body}, ensure_ascii=False)
        address = self.sub_source() or ""
        claim = address if address.startswith("https://") else PLACEHOLDER_SUB
        for s in subs:
            try:
                self.sender(s, data, self._keys["private_pem"], {"sub": claim}, SEND_TIMEOUT_S)
            except Exception as e:  # noqa: BLE001 - one dead phone must not stop the rest
                status = getattr(getattr(e, "response", None), "status_code", None)
                if status in _GONE:
                    self.unsubscribe(s["endpoint"])
                    log.info("push subscription gone (%s): removed", status)
                elif status in (401, 403):
                    log.warning("push service rejected the push key (HTTP %s); the subscription is kept", status)
                else:
                    # the status says why (a rejected key shows as 400/403); never the endpoint or body: secrets
                    log.warning("push failed: %s%s", type(e).__name__, f" (HTTP {status})" if status else "")


def _check(info) -> dict:
    if not isinstance(info, dict):
        raise ValueError("Expected a push subscription")
    endpoint, keys = info.get("endpoint"), info.get("keys")
    if not isinstance(endpoint, str) or len(endpoint) > _MAX_ENDPOINT or not _push_service(endpoint):
        raise ValueError("The subscription needs an https endpoint of a known push service")
    if not isinstance(keys, dict):
        raise ValueError("The subscription needs keys")
    for name, size in (("p256dh", 65), ("auth", 16)):
        value = keys.get(name)
        if not isinstance(value, str) or len(value) > _MAX_KEY or _decoded_size(value) != size:
            raise ValueError(f"The subscription's {name} key is missing or wrong")
    return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}


def _push_service(endpoint: str) -> bool:
    """https on port 443 to one of the browser vendors' push services; no IP literal, no localhost, no login part."""
    try:
        url = urlsplit(endpoint)
        host, port = url.hostname, url.port
    except ValueError:
        return False
    if url.scheme != "https" or not host or url.username is not None or url.password is not None or port not in (None, 443):
        return False
    return host in _PUSH_HOSTS or any(host.endswith(d) and len(host) > len(d) for d in _PUSH_DOMAINS)


def _decoded_size(value: str) -> int | None:
    """How many bytes a base64url value decodes to (padding is optional); None if it isn't base64url."""
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value):
        return None
    bare = value.rstrip("=")
    try:
        return len(base64.urlsafe_b64decode(bare + "=" * (-len(bare) % 4)))
    except ValueError:
        return None


def _write(path: Path, data: dict) -> None:
    """Temporary file, then swapped in: a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# --- when --------------------------------------------------------------------------------------
class PhoneNotifier:
    """Decides whether a due timer or reminder also goes to the phone, and sends it without holding anything up.

    `mode` is the phone_reminders setting: "always", "away" (the PC unused for five minutes, or Jarvis paused or
    muted) or "off"."""

    def __init__(self, push, mode: Callable[[], str], idle: Callable[[], float | None],
                 paused: Callable[[], bool], muted: Callable[[], bool], background: bool = True):
        self.push, self.mode, self.idle, self.paused, self.muted = push, mode, idle, paused, muted
        self.background = background
        self._sent: set[str] = set()  # pushed while held back by a pause: not again when said
        self._lock = threading.Lock()

    def due(self, items: list[Item]) -> None:
        """Items that are being announced now."""
        with self._lock:
            fresh = [i for i in items if i.id not in self._sent]
            self._sent.difference_update(i.id for i in items)
        self._send(fresh)

    def held(self, items: list[Item]) -> None:
        """Items that are due while Jarvis is paused (so not announced), checked again every second."""
        with self._lock:
            fresh = [i for i in items if i.id not in self._sent]
            if not fresh or not self._wanted():
                return
            self._sent.update(i.id for i in fresh)
        self._send(fresh, checked=True)

    def notify(self, text: str) -> None:
        """A plain message (a finished simulation): to the phone under the same rule as reminders."""
        if not self._wanted():
            return

        def run() -> None:
            try:
                self.push.send("Jarvis", text)
            except Exception:  # noqa: BLE001
                log.exception("phone notification failed")

        if self.background:
            threading.Thread(target=run, name="push", daemon=True).start()
        else:
            run()

    def _wanted(self) -> bool:
        try:
            mode = self.mode()
            if mode == "always":
                return True
            if mode != "away":
                return False
            idle = self.idle()
            return self.paused() or self.muted() or (idle is not None and idle >= AWAY_S)
        except Exception:  # noqa: BLE001
            log.exception("deciding on a phone reminder failed")
            return False

    def _send(self, items: list[Item], checked: bool = False) -> None:
        if not items or (not checked and not self._wanted()):
            return
        messages = [body(i) for i in sorted(items, key=lambda i: i.due)]

        def run() -> None:
            for text in messages:
                try:
                    self.push.send("Jarvis", text)
                except Exception:  # noqa: BLE001
                    log.exception("phone reminder failed")

        if self.background:
            threading.Thread(target=run, name="push", daemon=True).start()
        else:
            run()


def body(item: Item) -> str:
    """'Reminder: call mum', 'Timer: pasta is done', 'Timer: 5 minutes is done'."""
    if item.kind == "reminder":
        return f"Reminder: {item.text.rstrip(' .!?')}"
    label = item.text.strip() or say_duration(item.seconds)
    return f"Timer: {label} is done"
