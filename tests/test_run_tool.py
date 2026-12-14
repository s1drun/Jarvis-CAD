"""run_tool: a tool states its outcome (a `Changed` reply), and the model still gets the same plain text."""
from __future__ import annotations

from unittest.mock import MagicMock

import anthropic
import httpx
import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.brain import DONE_MSG, Brain
from jarvis.config import Config
from jarvis.reminders import Reminders
from jarvis.tools import registry
from jarvis.tools.outcome import Changed, ToolOutcome, same_mark
from jarvis.tools.registry import ToolContext, dispatch, run_tool


def ctx_of(tmp_path, **kw) -> ToolContext:
    kw.setdefault("spotify", None)
    return ToolContext(config=Config(home_city="Tallinn"), reminders=Reminders(tmp_path / "r.json"), **kw)


def test_a_changed_reply_reaches_the_model_as_a_plain_str(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.tools.timers.run", lambda r, name, args: Changed("Timer set for 1 minute"))
    outcome = run_tool("set_timer", {"minutes": 1}, ctx_of(tmp_path))
    assert type(outcome.content) is str and outcome.content == "Timer set for 1 minute"
    assert outcome.changed is True


def test_a_mark_outside_changing_tools_does_not_count(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.tools.timers.run", lambda r, name, args: Changed("Timer set for 1 minute"))
    assert "list_reminders" not in registry.CHANGING_TOOLS
    outcome = run_tool("list_reminders", {}, ctx_of(tmp_path))
    assert outcome == ToolOutcome("Timer set for 1 minute", False)
    assert type(outcome.content) is str


def test_dispatch_is_run_tool_content(tmp_path):
    ctx = ctx_of(tmp_path)
    said = dispatch("set_timer", {"minutes": 5, "label": "tea"}, ctx)
    assert said == "Tea timer set for 5 minutes" and type(said) is str
    assert dispatch("list_reminders", {}, ctx) == run_tool("list_reminders", {}, ctx).content


def test_a_picture_reply_is_passed_on_as_it_is(tmp_path):
    cad = MagicMock()
    cad.run.return_value = [{"type": "text", "text": "a picture"}]
    outcome = run_tool("cad_view", {}, ctx_of(tmp_path, cad=cad))
    assert outcome == ToolOutcome([{"type": "text", "text": "a picture"}], False)


def test_spotify_changes_are_read_from_state(tmp_path):
    spotify = MagicMock()
    ctx = ctx_of(tmp_path, spotify=spotify)
    spotify.pause.return_value = "Paused"
    spotify.last_ok = True
    assert run_tool("spotify_pause", {}, ctx) == ToolOutcome("Paused", True)
    spotify.last_ok = False
    assert run_tool("spotify_pause", {}, ctx).changed is False
    spotify.volume.return_value = "Volume is at 60 percent"
    spotify.last_ok = True
    assert run_tool("spotify_volume", {"level": None, "step": None}, ctx).changed is False  # only asked
    assert run_tool("spotify_volume", {"level": 30, "step": None}, ctx).changed is True
    spotify.device.return_value = "Moved to Living Room TV, sir."
    spotify.last_moved = True
    assert run_tool("spotify_device", {"device": "tv"}, ctx).changed is True
    for not_moved in (False, MagicMock()):  # a listing or a miss; a fake that says nothing
        spotify.last_moved = not_moved
        assert run_tool("spotify_device", {"device": None}, ctx).changed is False
    spotify.now_playing.return_value = "Now playing: Around the World"
    spotify.last_ok = True
    assert run_tool("spotify_now_playing", {}, ctx).changed is False  # a lookup never counts


def test_the_brain_reads_the_outcome_not_the_words(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.run_tool", lambda name, args, ctx, turn=None: ToolOutcome("Righto", True))
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    client = FakeClient(Turn(content=[tool_use("set_timer", {"minutes": 1})], stop_reason="tool_use"),
                        Turn(raise_exc=anthropic.APIConnectionError(request=request)))
    config = Config(home_city="Tallinn")
    b = Brain(client, config, ctx_of(tmp_path, spotify=MagicMock()), clock=lambda: 0.0)
    assert list(b.respond("sort that out")) == [DONE_MSG]
    assert client.requests[1]["messages"][-1]["content"][0]["content"] == "Righto"


def test_an_unmarked_reply_never_counts_whatever_it_says(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.tools.timers.run", lambda r, name, args: "Timer set for 1 minute")
    assert run_tool("set_timer", {"minutes": 1}, ctx_of(tmp_path)) == ToolOutcome("Timer set for 1 minute", False)


def test_same_mark_carries_the_mark_and_only_the_mark():
    assert type(same_mark(Changed("Extruded 5 mm, sir."), "Extruded 5 mm, sir. Saved it.")) is Changed
    plain = same_mark("Nothing is open, sir.", "Nothing is open, sir. Plate isn't saved.")
    assert type(plain) is str and plain == "Nothing is open, sir. Plate isn't saved."


def test_an_own_tools_changed_reply_counts(tmp_path):
    addons = MagicMock()
    c = ctx_of(tmp_path, addons=addons)
    addons.call.return_value = Changed("Done.")
    assert run_tool("my_x", {}, c).changed is True
    addons.call.return_value = "Done."
    assert run_tool("my_x", {}, c).changed is False
    addons.call.return_value = Changed("Done.", partial=True)
    assert run_tool("my_x", {}, c).partial is True


def test_use_skill_never_counts_as_a_change(tmp_path):
    addons = MagicMock()
    addons.call.return_value = Changed("Skill x. Follow it.")
    outcome = run_tool("use_skill", {"name": "x"}, ctx_of(tmp_path, addons=addons))
    assert outcome.changed is False and outcome.content == "Skill x. Follow it."
