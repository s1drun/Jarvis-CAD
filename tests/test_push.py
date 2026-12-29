import base64
import json
from types import SimpleNamespace

import pytest

from jarvis.push import MAX_SUBSCRIPTIONS, PhoneNotifier, PushService
from jarvis.reminders import Item


P256DH = "BAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4fICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8"  # 65 bytes, URL-safe base64
AUTH = "AAECAwQFBgcICQoLDA0ODw"  # 16 bytes


def sub(n=1):
    return {"endpoint": f"https://fcm.googleapis.com/fcm/send/{n}", "keys": {"p256dh": P256DH, "auth": AUTH}}


class Sender:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail or {}

    def __call__(self, info, data, key, claims, timeout):
        self.calls.append(SimpleNamespace(info=info, data=json.loads(data), key=key, claims=dict(claims),
                                          timeout=timeout))
        outcome = self.fail.get(info["endpoint"])
        if outcome:
            raise outcome


def http_error(status):
    return type("E", (Exception,), {})("push service said no") if status is None else _with_status(status)


def _with_status(status):
    e = Exception(f"HTTP {status}")
    e.response = SimpleNamespace(status_code=status)
    return e


# --- keys ---------------------------------------------------------------------------------
def test_vapid_key_is_made_once_and_kept(tmp_path):
    a = PushService(tmp_path)
    key = a.public_key()
    raw = base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))
    assert len(raw) == 65 and raw[0] == 4 and "=" not in key  # an uncompressed P-256 point, URL-safe, unpadded
    assert PushService(tmp_path).public_key() == key  # a restart keeps it: subscriptions stay valid
    assert (tmp_path / "push_vapid.json").exists()


def test_private_key_is_never_in_what_is_served(tmp_path):
    p = PushService(tmp_path)
    stored = json.loads((tmp_path / "push_vapid.json").read_text())
    private = stored["private_pem"]
    assert "PRIVATE KEY" in private and private not in p.public_key()


def test_unreadable_key_file_is_replaced_not_fatal(tmp_path):
    (tmp_path / "push_vapid.json").write_text("{not json")
    assert PushService(tmp_path).public_key()


def test_a_key_file_that_exists_but_cannot_be_read_is_a_warning(tmp_path, caplog):
    (tmp_path / "push_vapid.json").write_text("{not json")
    with caplog.at_level("WARNING", logger="jarvis.push"):
        PushService(tmp_path)
    assert any(r.levelname == "WARNING" and "push_vapid.json" in r.getMessage() for r in caplog.records)


def test_a_first_run_without_a_key_file_is_not_a_warning(tmp_path, caplog):
    with caplog.at_level("WARNING", logger="jarvis.push"):
        PushService(tmp_path)
    assert not caplog.records


@pytest.mark.parametrize("status", [401, 403])
def test_a_rejected_key_is_a_warning_with_the_status_and_keeps_the_subscription(tmp_path, caplog, status):
    s = Sender({sub(1)["endpoint"]: _with_status(status)})
    p = PushService(tmp_path, sender=s)
    p.subscribe(sub(1))
    with caplog.at_level("WARNING", logger="jarvis.push"):
        p.send("Jarvis", "x")
    assert any(str(status) in r.getMessage() and "rejected" in r.getMessage() for r in caplog.records)
    assert len(p.subscriptions()) == 1


# --- subscriptions ----------------------------------------------------------------------------
def test_subscribe_keeps_across_restarts_and_dedupes(tmp_path):
    p = PushService(tmp_path)
    p.subscribe(sub(1))
    p.subscribe(sub(1))
    p.subscribe(sub(2))
    assert [s["endpoint"] for s in PushService(tmp_path).subscriptions()] == [sub(1)["endpoint"], sub(2)["endpoint"]]
    assert not list(tmp_path.glob("*.tmp"))


def test_unsubscribe_removes_only_that_one(tmp_path):
    p = PushService(tmp_path)
    p.subscribe(sub(1))
    p.subscribe(sub(2))
    p.unsubscribe(sub(1)["endpoint"])
    p.unsubscribe("https://fcm.googleapis.com/unknown")
    assert [s["endpoint"] for s in PushService(tmp_path).subscriptions()] == [sub(2)["endpoint"]]


@pytest.mark.parametrize("bad", [
    {}, {"endpoint": "http://fcm.googleapis.com/x", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://fcm.googleapis.com/x"}, {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": "a"}},
    {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": 1, "auth": "b"}},
    {"endpoint": "https://fcm.googleapis.com/x", "keys": {"p256dh": "a", "auth": ""}},
    {"endpoint": "https://" + "a" * 3000, "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": 5, "keys": {"p256dh": "a", "auth": "b"}}, [], "x",
])
def test_bad_subscriptions_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        PushService(tmp_path).subscribe(bad)


@pytest.mark.parametrize("endpoint", [
    "https://fcm.googleapis.com/fcm/send/x", "https://updates.push.services.mozilla.com/wpush/v2/x",
    "https://abc.push.services.mozilla.com/x", "https://web.push.apple.com/x", "https://x.push.apple.com/x",
    "https://wns2-par02p.notify.windows.com/w/?token=x", "https://fcm.googleapis.com:443/fcm/send/x",
])
def test_known_push_services_are_accepted(tmp_path, endpoint):
    PushService(tmp_path).subscribe({**sub(), "endpoint": endpoint})


@pytest.mark.parametrize("endpoint", [
    "https://127.0.0.1/x", "https://localhost/x", "https://[::1]/x", "https://10.0.0.5/x", "https://192.168.1.2:443/x",
    "https://evil.example/x", "https://fcm.googleapis.com.evil.example/x", "https://evilfcm.googleapis.com/x",
    "https://fcm.googleapis.com:8443/x", "https://user@fcm.googleapis.com/x", "https://notify.windows.com.evil.io/x",
    "https://push.services.mozilla.com/x", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com@evil.io/x",
])
def test_other_endpoints_are_refused(tmp_path, endpoint):
    with pytest.raises(ValueError):
        PushService(tmp_path).subscribe({**sub(), "endpoint": endpoint})


@pytest.mark.parametrize("keys", [
    {"p256dh": "P" * 10, "auth": AUTH}, {"p256dh": P256DH, "auth": "A" * 5},
    {"p256dh": P256DH[:-4], "auth": AUTH}, {"p256dh": P256DH, "auth": AUTH + "AAAA"},
    {"p256dh": "!" * 87, "auth": AUTH}, {"p256dh": P256DH, "auth": "!" * 22},
])
def test_keys_must_decode_to_65_and_16_bytes(tmp_path, keys):
    with pytest.raises(ValueError):
        PushService(tmp_path).subscribe({**sub(), "keys": keys})


def test_padded_base64_keys_are_accepted_too(tmp_path):
    PushService(tmp_path).subscribe({**sub(), "keys": {"p256dh": P256DH + "=", "auth": AUTH + "=="}})


def test_one_bad_stored_subscription_does_not_lose_the_others(tmp_path):
    p = PushService(tmp_path)
    p.subscribe(sub(1))
    stored = json.loads((tmp_path / "push_subscriptions.json").read_text())
    stored["subscriptions"].append({"endpoint": "https://evil.example/x", "keys": {"p256dh": "a", "auth": "b"}})
    (tmp_path / "push_subscriptions.json").write_text(json.dumps(stored))
    assert [s["endpoint"] for s in PushService(tmp_path).subscriptions()] == [sub(1)["endpoint"]]


def test_number_of_subscriptions_is_capped(tmp_path):
    p = PushService(tmp_path)
    for n in range(MAX_SUBSCRIPTIONS):
        p.subscribe(sub(n))
    with pytest.raises(ValueError):
        p.subscribe(sub(99))
    p.subscribe(sub(0))  # an existing one can renew


def test_extra_fields_from_the_browser_are_not_stored(tmp_path):
    p = PushService(tmp_path)
    p.subscribe({**sub(1), "expirationTime": None, "junk": "x"})
    assert set(p.subscriptions()[0]) == {"endpoint", "keys"}


# --- sending ---------------------------------------------------------------------------------
def test_send_goes_to_every_subscription_signed_and_with_a_short_timeout(tmp_path):
    s = Sender()
    p = PushService(tmp_path, sender=s)
    p.subscribe(sub(1))
    p.subscribe(sub(2))
    p.send("Jarvis", "Reminder: call mum")
    assert [c.info["endpoint"] for c in s.calls] == [sub(1)["endpoint"], sub(2)["endpoint"]]
    assert s.calls[0].data == {"title": "Jarvis", "body": "Reminder: call mum"}
    assert s.calls[0].claims["sub"] == "mailto:jarvis@example.com" and 0 < s.calls[0].timeout <= 10
    assert "PRIVATE KEY" in s.calls[0].key  # the sender gets it; nothing else does


def test_send_uses_the_tailnet_address_as_sub_when_https(tmp_path):
    s = Sender()
    p = PushService(tmp_path, sender=s)
    p.subscribe(sub())
    p.sub_source = lambda: "https://pc.tail1234.ts.net"
    p.send("Jarvis", "x")
    p.sub_source = lambda: "http://127.0.0.1:8765"  # not a valid claim: back to the placeholder
    p.send("Jarvis", "x")
    assert [c.claims["sub"] for c in s.calls] == ["https://pc.tail1234.ts.net", "mailto:jarvis@example.com"]


def test_gone_subscriptions_are_dropped(tmp_path):
    s = Sender({sub(1)["endpoint"]: _with_status(410), sub(2)["endpoint"]: _with_status(404)})
    p = PushService(tmp_path, sender=s)
    for n in (1, 2, 3):
        p.subscribe(sub(n))
    p.send("Jarvis", "x")
    assert [x["endpoint"] for x in PushService(tmp_path).subscriptions()] == [sub(3)["endpoint"]]


def test_other_failures_keep_the_subscription_and_never_raise(tmp_path):
    s = Sender({sub(1)["endpoint"]: _with_status(500), sub(2)["endpoint"]: OSError("offline")})
    p = PushService(tmp_path, sender=s)
    for n in (1, 2, 3):
        p.subscribe(sub(n))
    p.send("Jarvis", "x")
    assert len(s.calls) == 3 and len(p.subscriptions()) == 3


def test_a_failure_logs_the_http_status_but_never_the_endpoint_or_body(tmp_path, caplog):
    bad = _with_status(403)
    bad.response.text = "SECRET BODY"
    s = Sender({sub(1)["endpoint"]: bad, sub(2)["endpoint"]: OSError("offline")})
    p = PushService(tmp_path, sender=s)
    p.subscribe(sub(1))
    p.subscribe(sub(2))
    with caplog.at_level("INFO", logger="jarvis.push"):
        p.send("Jarvis", "x")
    text = caplog.text
    assert "403" in text and "SECRET BODY" not in text and "fcm.googleapis.com" not in text


def test_send_with_nobody_subscribed_does_nothing(tmp_path):
    s = Sender()
    PushService(tmp_path, sender=s).send("Jarvis", "x")
    assert s.calls == []


# --- when to send --------------------------------------------------------------------------------
class Push:
    def __init__(self):
        self.sent = []

    def send(self, title, body):
        self.sent.append((title, body))


def notifier(mode, idle=0.0, paused=False, muted=False):
    push = Push()
    state = SimpleNamespace(mode=mode, idle=idle, paused=paused, muted=muted)
    n = PhoneNotifier(push, lambda: state.mode, lambda: state.idle, lambda: state.paused, lambda: state.muted,
                      background=False)
    return n, push, state


ITEMS = [Item("a", "reminder", "call mum", 100.0), Item("b", "timer", "pasta", 100.0, 60.0),
         Item("c", "timer", "", 100.0, 300.0)]


def test_always_sends_every_due_item():
    n, push, _ = notifier("always", idle=0)
    n.due(ITEMS)
    assert push.sent == [("Jarvis", "Reminder: call mum"), ("Jarvis", "Timer: pasta is done"),
                         ("Jarvis", "Timer: 5 minutes is done")]


def test_off_never_sends():
    n, push, _ = notifier("off", idle=9999, paused=True)
    n.due(ITEMS)
    assert push.sent == []


def test_away_sends_after_five_minutes_without_input():
    n, push, s = notifier("away", idle=299)
    n.due(ITEMS[:1])
    assert push.sent == []
    s.idle = 300
    n.due(ITEMS[:1])
    assert len(push.sent) == 1


@pytest.mark.parametrize("flag", ["paused", "muted"])
def test_away_also_sends_when_paused_or_muted(flag):
    n, push, s = notifier("away", idle=0)
    setattr(s, flag, True)
    n.due(ITEMS[:1])
    assert len(push.sent) == 1


def test_away_with_unknown_idle_time_stays_quiet():
    n, push, _ = notifier("away", idle=None)
    n.due(ITEMS[:1])
    assert push.sent == []


def test_an_item_held_while_paused_is_pushed_once_and_not_again_when_it_is_spoken():
    n, push, s = notifier("away", idle=0, paused=True)
    n.held(ITEMS[:1])
    n.held(ITEMS[:1])  # checked every second while paused
    s.paused = False
    n.due(ITEMS[:1])  # Jarvis is back: it is said, and the phone has had it already
    assert len(push.sent) == 1


def test_a_broken_push_never_stops_the_announcement():
    n, push, _ = notifier("always")
    push.send = lambda *a: 1 / 0
    n.due(ITEMS)  # no exception


def test_background_send_does_not_wait_for_the_push():
    import threading
    gate, done = threading.Event(), threading.Event()

    class Slow:
        def send(self, title, body):
            gate.wait(2)
            done.set()

    n = PhoneNotifier(Slow(), lambda: "always", lambda: 0.0, lambda: False, lambda: False)
    n.due(ITEMS[:1])  # returns at once
    assert not done.is_set()
    gate.set()
    assert done.wait(2)


def test_the_real_sender_signs_with_the_stored_key(tmp_path, monkeypatch):
    # pywebpush itself is faked (no network): what matters is that it is handed a usable VAPID key.
    import pywebpush
    from py_vapid import Vapid01

    seen = {}
    monkeypatch.setattr(pywebpush, "webpush", lambda **kw: seen.update(kw))
    p = PushService(tmp_path)
    p.subscribe(sub())
    p.send("Jarvis", "hello")
    assert isinstance(seen["vapid_private_key"], Vapid01) and seen["vapid_claims"] == {"sub": "mailto:jarvis@example.com"}
    assert seen["subscription_info"]["endpoint"] == sub()["endpoint"] and seen["timeout"] <= 10


def test_notify_respects_the_away_rule():
    n, push, state = notifier("away", idle=10)
    n.notify("done")
    assert push.sent == []
    state.idle = 400
    n.notify("done")
    assert push.sent == [("Jarvis", "done")]


def test_notify_never_raises_when_the_push_fails():
    class Broken:
        def send(self, title, body):
            raise RuntimeError("no network")

    n = PhoneNotifier(Broken(), lambda: "always", lambda: 0, lambda: False, lambda: False, background=False)
    n.notify("done")
