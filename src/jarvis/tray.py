"""System tray icon: Open Jarvis, Mute mic, Pause Jarvis, Quit."""

from __future__ import annotations

from collections.abc import Callable

from PIL import Image, ImageDraw


def make_icon_image(size: int = 64) -> Image.Image:
    """The arc reactor: the tray icon, and (in sizes up to 256) the window's jarvis.ico."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = size / 64
    d.ellipse((4 * k, 4 * k, 60 * k, 60 * k), outline=(90, 200, 255, 255), width=max(1, round(5 * k)))  # ring
    d.ellipse((22 * k, 22 * k, 42 * k, 42 * k), fill=(160, 230, 255, 255))
    return img


class TrayActions:
    def __init__(self, assistant, open_ui: Callable[[], None] | None = None,
                 on_quit: Callable[[], None] | None = None):
        self.assistant = assistant
        self.open_ui = open_ui
        self.on_quit = on_quit  # muted and paused live in the assistant only: the page changes them too

    def open(self, icon, item) -> None:
        if self.open_ui:
            self.open_ui()

    def toggle_mute(self, icon, item) -> None:
        self.assistant.set_muted(not self.assistant.muted)

    def toggle_pause(self, icon, item) -> None:
        self.assistant.set_paused(not self.assistant.paused)

    def is_muted(self, item) -> bool:
        return self.assistant.muted is True

    def is_paused(self, item) -> bool:
        return self.assistant.paused is True

    def quit(self, icon, item) -> None:
        self.assistant.shutdown()
        if self.on_quit:
            self.on_quit()
        icon.stop()


def menu_items(acts: TrayActions) -> list[tuple[str, Callable]]:
    items = [("Open Jarvis", acts.open)] if acts.open_ui else []
    return items + [("Mute mic", acts.toggle_mute), ("Pause Jarvis", acts.toggle_pause), ("Quit", acts.quit)]


def run_tray(assistant, open_ui: Callable[[], None] | None = None, on_quit: Callable[[], None] | None = None,
             address: str | None = None) -> None:
    """Blocks until Quit. With open_ui, "Open Jarvis" is the default (click) action."""
    import pystray

    acts = TrayActions(assistant, open_ui=open_ui, on_quit=on_quit)
    checked = {"Mute mic": acts.is_muted, "Pause Jarvis": acts.is_paused}
    menu = pystray.Menu(*[
        pystray.MenuItem(label, action, checked=checked.get(label), default=(label == "Open Jarvis"))
        for label, action in menu_items(acts)
    ])
    title = f"Jarvis — {address}" if address else "Jarvis"
    icon = pystray.Icon("jarvis", make_icon_image(), title, menu)
    add_listener = getattr(assistant, "add_controls_listener", None)
    if callable(add_listener):
        # pystray reads the check marks only when it builds the menu: rebuild it after a change made elsewhere
        # (the page), so the tray always shows the assistant's state.
        add_listener(icon.update_menu)
    icon.run()
