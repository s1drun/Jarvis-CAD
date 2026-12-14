import sys
import types

from jarvis.web import window as win


class FakeEvent:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, h):
        self.handlers.append(h)
        return self


def fake_webview(monkeypatch):
    created = {}

    def create_window(title, url, **kw):
        w = types.SimpleNamespace(events=types.SimpleNamespace(closing=FakeEvent(), shown=FakeEvent()), hide=lambda: None,
                                  native=types.SimpleNamespace(Handle=types.SimpleNamespace(ToInt64=lambda: 4242)))
        created.update(kw, window=w)
        return w

    def start(func=None, **kw):
        created["start"] = kw
        if func:
            func()

    mod = types.SimpleNamespace(create_window=create_window, start=start)
    monkeypatch.setitem(sys.modules, "webview", mod)
    return created


def test_window_accepts_keyboard_and_starts_minimized(monkeypatch):
    # Review fix: focus=False makes the window unable to take keyboard input at all.
    created = fake_webview(monkeypatch)
    assert win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    assert created["focus"] is True
    assert created["minimized"] is True and created["hidden"] is False  # on the taskbar, not over a game


def test_window_hidden_when_open_window_false(monkeypatch):
    created = fake_webview(monkeypatch)
    win.open_window_loop("http://127.0.0.1:8765", False, lambda h: None)
    assert created["hidden"] is True


def test_closing_hides_unless_quitting_or_windows_shuts_down(monkeypatch):
    created = fake_webview(monkeypatch)
    handles = []
    win.open_window_loop("http://127.0.0.1:8765", True, handles.append)
    closing = created["window"].events.closing.handlers[0]
    assert closing() is False            # user closed it: just hide
    handles[0].session_ending()          # Windows sign-out / shutdown
    assert closing() is True             # must not block it


def test_window_has_the_jarvis_icon_not_pythons(monkeypatch):
    created = fake_webview(monkeypatch)
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    icon = created["start"].get("icon")
    assert icon and icon.endswith("jarvis.ico")
    from PIL import Image
    with Image.open(icon) as img:
        sizes = img.info.get("sizes") or img.ico.sizes()
    assert (16, 16) in sizes and (256, 256) in sizes


def test_window_gets_its_own_taskbar_identity_before_it_opens(monkeypatch):
    created = fake_webview(monkeypatch)
    order = []
    monkeypatch.setattr(win, "_set_app_id", lambda: order.append("app id"))
    real_create = sys.modules["webview"].create_window
    sys.modules["webview"].create_window = lambda *a, **kw: (order.append("window"), real_create(*a, **kw))[1]
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    assert order == ["app id", "window"]


def test_a_failing_app_id_does_not_stop_the_window(monkeypatch):
    fake_webview(monkeypatch)

    def boom():
        raise OSError("no shell32")

    monkeypatch.setattr(win, "_set_app_id", boom)
    assert win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)


def test_once_shown_the_window_itself_carries_the_jarvis_identity_and_icon(monkeypatch):
    # The Store Python's package identity overrides the process-wide app id: Windows still showed Python's logo
    # until the identity and icon were set on the window.
    created = fake_webview(monkeypatch)
    calls = []
    monkeypatch.setattr(win, "_set_window_identity", lambda hwnd: calls.append(hwnd))
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    for handler in created["window"].events.shown.handlers:
        handler()
    assert calls == [4242]


def test_a_failing_window_identity_does_not_break_showing(monkeypatch):
    created = fake_webview(monkeypatch)

    def boom(hwnd):
        raise OSError("no shell32")

    monkeypatch.setattr(win, "_set_window_identity", boom)
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    for handler in created["window"].events.shown.handlers:
        handler()  # must not raise


def test_window_started_by_hand_opens_visible(monkeypatch):
    created = fake_webview(monkeypatch)
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None, minimized=False)
    assert created["minimized"] is False and created["hidden"] is False


def test_window_lets_text_be_selected(monkeypatch):
    # pywebview otherwise injects user-select: none, and chat text could not be copied.
    created = fake_webview(monkeypatch)
    win.open_window_loop("http://127.0.0.1:8765", True, lambda h: None)
    assert created["text_select"] is True
