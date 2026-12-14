import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

from jarvis.tray import TrayActions, make_icon_image


class FlagAssistant:
    """Real muted / paused flags (a MagicMock's `not assistant.muted` is always False)."""

    def __init__(self):
        self.muted = self.paused = False
        self.calls = []
        self.listeners = []

    def set_muted(self, muted):
        self.calls.append(("set_muted", muted))
        self.muted = muted

    def set_paused(self, paused):
        self.calls.append(("set_paused", paused))
        self.paused = paused

    def shutdown(self):
        self.calls.append(("shutdown",))

    def add_controls_listener(self, callback):
        self.listeners.append(callback)


def test_tray_actions_drive_assistant():
    assistant, icon = FlagAssistant(), MagicMock()
    acts = TrayActions(assistant)
    acts.toggle_mute(icon, None)
    assert assistant.calls[-1] == ("set_muted", True) and acts.is_muted(None) is True
    acts.toggle_mute(icon, None)
    assert assistant.calls[-1] == ("set_muted", False) and acts.is_muted(None) is False
    acts.toggle_pause(icon, None)
    assert assistant.calls[-1] == ("set_paused", True) and acts.is_paused(None) is True
    acts.quit(icon, None)
    assert assistant.calls[-1] == ("shutdown",)
    icon.stop.assert_called_once()


def test_tray_check_marks_follow_a_change_made_elsewhere():
    assistant = FlagAssistant()
    acts = TrayActions(assistant)
    assistant.muted = True  # the page muted Jarvis
    assert acts.is_muted(None) is True
    acts.toggle_mute(MagicMock(), None)  # so the tray's click unmutes
    assert assistant.calls[-1] == ("set_muted", False)
    assistant.paused = True
    assert acts.is_paused(None) is True
    assert TrayActions(MagicMock()).is_muted(None) is False  # a MagicMock's flag is not True


class FakeIcon:
    made = []

    def __init__(self, name, image, title, menu):
        self.menu, self.updates, self.ran = menu, 0, False
        FakeIcon.made.append(self)

    def update_menu(self):
        self.updates += 1

    def run(self):
        self.ran = True


def fake_pystray():
    return SimpleNamespace(Icon=FakeIcon, Menu=lambda *items: list(items),
                           MenuItem=lambda label, action, checked=None, default=False: (label, action, checked))


def test_run_tray_refreshes_the_menu_on_every_controls_change(monkeypatch):
    from jarvis.tray import run_tray
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray())
    FakeIcon.made.clear()
    assistant = FlagAssistant()
    run_tray(assistant)
    icon = FakeIcon.made[-1]
    assert icon.ran and len(assistant.listeners) == 1
    assistant.listeners[0]()  # the page muted Jarvis: the check marks are rebuilt with the public call
    assert icon.updates == 1
    checked = {label: c for label, _, c in icon.menu}
    assistant.muted = True
    assert checked["Mute mic"](None) is True and checked["Pause Jarvis"](None) is False


def test_run_tray_without_a_listener_method_still_runs(monkeypatch):
    from jarvis.tray import run_tray
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray())
    FakeIcon.made.clear()
    run_tray(SimpleNamespace(muted=False, paused=False))
    assert FakeIcon.made[-1].ran


def test_icon_image_is_64px():
    assert make_icon_image().size == (64, 64)


def test_tray_open_item_calls_open_ui():
    open_ui = MagicMock()
    acts = TrayActions(MagicMock(), open_ui=open_ui)
    acts.open(MagicMock(), None)
    open_ui.assert_called_once()


def test_tray_quit_also_runs_on_quit():
    on_quit, icon = MagicMock(), MagicMock()
    acts = TrayActions(MagicMock(), on_quit=on_quit)
    acts.quit(icon, None)
    on_quit.assert_called_once()
    icon.stop.assert_called_once()


def test_tray_without_open_ui_has_no_open_item():
    from jarvis.tray import menu_items
    assert [label for label, _ in menu_items(TrayActions(MagicMock()))] == ["Mute mic", "Pause Jarvis", "Quit"]
    assert [label for label, _ in menu_items(TrayActions(MagicMock(), open_ui=MagicMock()))][0] == "Open Jarvis"
