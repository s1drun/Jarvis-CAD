import pytest

from jarvis.config import Config
from jarvis.tools.registry import TOOLS, ToolContext, dispatch

PC_TOOLS = ["open_app", "close_app", "open_website", "pc_volume", "media_key", "lock_pc"]


class FakePC:
    """Stands in for jarvis.pc.PC: records what it was asked, answers with a sentence."""

    def __init__(self, error: Exception | None = None):
        self.calls = []
        self.error = error

    def _did(self, *call):
        self.calls.append(call)
        if self.error:
            raise self.error
        return "Done"

    def open_app(self, name):
        return self._did("open_app", name)

    def close_app(self, name):
        return self._did("close_app", name)

    def open_website(self, url):
        return self._did("open_website", url)

    def volume(self, level=None, step=None, mute=None):
        return self._did("volume", level, step, mute)

    def media(self, action):
        return self._did("media", action)

    def lock(self):
        return self._did("lock")


def ctx(pc):
    return ToolContext(spotify=None, config=Config(), pc=pc)


@pytest.mark.parametrize("name, args, call", [
    ("open_app", {"name": "Steam"}, ("open_app", "Steam")),
    ("close_app", {"name": "chrome"}, ("close_app", "chrome")),
    ("open_website", {"url": "youtube.com"}, ("open_website", "youtube.com")),
    ("pc_volume", {"level": 30, "step": None, "mute": None}, ("volume", 30, None, None)),
    ("pc_volume", {"level": None, "step": "up", "mute": None}, ("volume", None, "up", None)),
    ("pc_volume", {"level": None, "step": None, "mute": True}, ("volume", None, None, True)),
    ("pc_volume", {"level": None, "step": None, "mute": None}, ("volume", None, None, None)),
    ("media_key", {"action": "next"}, ("media", "next")),
    ("lock_pc", {}, ("lock",)),
])
def test_each_tool_asks_the_pc(name, args, call):
    pc = FakePC()
    assert dispatch(name, args, ctx(pc)) == "Done"
    assert pc.calls == [call]


@pytest.mark.parametrize("name, args, call", [  # what a small local model may send
    ("pc_volume", {"level": "30"}, ("volume", 30, None, None)),
    ("pc_volume", {"level": "30%"}, ("volume", 30, None, None)),
    ("pc_volume", {"level": "40 percent", "step": "null", "mute": "null"}, ("volume", 40, None, None)),
    ("pc_volume", {"level": 30.6}, ("volume", 31, None, None)),
    ("pc_volume", {"level": "null", "step": "UP", "mute": "false"}, ("volume", None, "up", False)),
    ("pc_volume", {"mute": "true"}, ("volume", None, None, True)),
    ("pc_volume", {"step": "louder"}, ("volume", None, None, None)),
    ("media_key", {"action": "pause"}, ("media", "play_pause")),
    ("media_key", {"action": "play"}, ("media", "play_pause")),
    ("media_key", {"action": "play/pause"}, ("media", "play_pause")),
    ("media_key", {"action": "Next track"}, ("media", "next")),
    ("media_key", {"action": "skip"}, ("media", "next")),
    ("media_key", {"action": "previous track"}, ("media", "previous")),
    ("media_key", {"action": "back"}, ("media", "previous")),
    ("open_app", {}, ("open_app", "")),
    ("open_website", {"url": None}, ("open_website", "")),
    ("lock_pc", {"confirm": True}, ("lock",)),
])
def test_odd_arguments_from_a_small_model(name, args, call):
    pc = FakePC()
    dispatch(name, args, ctx(pc))
    assert pc.calls == [call]


@pytest.mark.parametrize("name", PC_TOOLS)
def test_no_pc_control(name):
    assert dispatch(name, {}, ctx(None)) == "PC control isn't available right now."


def test_a_problem_reaches_the_ai_as_said():
    pc = FakePC(error=ValueError("Give me a web address, like youtube.com"))
    assert dispatch("open_website", {"url": "the bbc"}, ctx(pc)) == "Give me a web address, like youtube.com"


def test_the_tools_are_offered():
    tools = {t["name"]: t for t in TOOLS}
    assert all(name in tools for name in PC_TOOLS)
    assert list(tools["pc_volume"]["input_schema"]["properties"]) == ["level", "step", "mute"]
    action = tools["media_key"]["input_schema"]["properties"]["action"]
    assert action["enum"] == ["play_pause", "next", "previous", "stop"]
    assert tools["lock_pc"]["input_schema"]["properties"] == {}
    assert "Spotify" in tools["media_key"]["description"] and "all sound" in tools["pc_volume"]["description"]
