"""Stop from the page or the tray: the brain ends a turn at its next stream event, and a stopped turn that was still
waiting for the lock does nothing at all. Nothing sent to the model changes (see test_model_strings)."""

import threading
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

import fakes
from fakes import FakeClient, Turn, tool_use
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.tools.outcome import ToolOutcome
from jarvis.tools.registry import ToolContext
from jarvis.usage import Usage


class Watched(fakes._Stream):
    """The fake stream, which runs `turn.after[i]()` once the brain asks for the event after event i, and records
    that it was closed."""

    closed: list = []

    def __iter__(self):
        for i, event in enumerate(super().__iter__()):
            yield event
            hook = getattr(self.turn, "after", {}).get(i)
            if hook is not None:
                hook()

    def __exit__(self, *a):
        Watched.closed.append(self)
        return False


@pytest.fixture(autouse=True)
def watched(monkeypatch):
    Watched.closed = []
    monkeypatch.setattr(fakes, "_Stream", Watched)


def make(*turns):
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"))
    b = Brain(client, ctx.config, ctx, clock=lambda: 0.0)
    return b, client, ctx


def lock_is_free(b):
    if b._lock.acquire(blocking=False):
        b._lock.release()
        return True
    return False


def test_a_stop_while_text_streams_ends_the_turn_at_the_next_event():
    stop = threading.Event()
    turn = Turn(["The first thing, sir. ", "The second thing. ", "The third thing."])
    turn.after = {0: stop.set}
    b, client, _ = make(turn)
    result: dict = {}
    said = list(b.respond("tell me three things", stop=stop, result=result))
    assert "The second thing." not in said and "The third thing." not in said
    assert len(client.requests) == 1
    assert Watched.closed and Watched.closed[0].turn is turn  # the stream was closed (the request ended)
    assert b.messages == []  # rolled back to before the question
    assert lock_is_free(b)
    assert result == {"links": [], "silent_text": None}


def test_a_stop_set_before_the_lock_is_taken_runs_nothing():
    b, client, ctx = make()  # no scripted turn: any request fails the test
    b.on_switch = MagicMock(return_value="Local mode, sir.")
    b.last_links, b.last_silent_text = ["old link"], "old"
    kept = []
    b._keep_exchange = lambda said: kept.append(said)
    stop = threading.Event()
    stop.set()
    result: dict = {}
    assert list(b.respond("Jarvis, go local.", stop=stop, result=result)) == []
    b.on_switch.assert_not_called()  # the fallback brain switch is not carried out
    assert client.requests == [] and kept == [] and b.messages == []
    assert result == {"links": [], "silent_text": None}
    assert lock_is_free(b)


def test_a_question_stopped_while_it_waits_for_the_lock_takes_it_and_lets_go_at_once():
    b, client, _ = make()
    b.on_switch = MagicMock(return_value="Local mode, sir.")
    stop = threading.Event()
    out: list = []
    b._lock.acquire()  # another turn is answering
    t = threading.Thread(target=lambda: out.extend(b.respond("go local", stop=stop)), daemon=True)
    t.start()
    for _ in range(100):
        if b._turns_waiting:
            break
        threading.Event().wait(0.01)
    stop.set()
    b._lock.release()
    t.join(timeout=3)
    assert not t.is_alive() and out == []
    b.on_switch.assert_not_called()
    assert client.requests == [] and lock_is_free(b)


def test_a_stop_during_a_tool_lets_it_finish_and_starts_no_further_round(monkeypatch):
    stop = threading.Event()
    ran = []

    def tool(name, args, ctx, turn=None):  # run_tool now also takes the turn's add-on extras
        ran.append(name)
        stop.set()  # Stop pressed while the tool works
        return ToolOutcome("3 degrees, raining.", False, False)

    monkeypatch.setattr("jarvis.brain.run_tool", tool)
    b, client, _ = make(Turn(content=[tool_use("get_weather", {"location": None, "when": "now"})],
                             stop_reason="tool_use"),
                        Turn(["It's 3 degrees, sir."]))
    said = list(b.respond("weather?", stop=stop))
    assert ran == ["get_weather"]  # the tool ran to its end
    assert len(client.requests) == 1 and said == []  # no second round
    assert b.messages == [] and lock_is_free(b)


def test_a_turn_without_a_stop_still_runs_to_its_end():
    b, client, _ = make(Turn(["One thing, sir. ", "Another thing."]))
    assert list(b.respond("two things")) == ["One thing, sir.", "Another thing."]
    assert len(b.messages) == 2 and lock_is_free(b)


def test_a_claude_stream_stopped_mid_way_still_counts_its_usage(tmp_path):
    stop = threading.Event()
    used = NS(input_tokens=900, output_tokens=12, cache_read_input_tokens=0, cache_creation_input_tokens=0,
              server_tool_use=None, iterations=None)
    turn = Turn(["The first thing, sir. ", "The second thing. ", "The third thing."], usage=used)
    turn.after = {0: stop.set}
    client = FakeClient(turn)
    config = Config(home_city="Tallinn")
    store = Usage(tmp_path / "usage.json", today=lambda: date(2026, 12, 13))
    b = Brain(client, config, ToolContext(spotify=MagicMock(), config=config), clock=lambda: 0.0, usage=store)
    said = list(b.respond("tell me three things", stop=stop))
    assert "The third thing." not in said and b.messages == []  # stopped and rolled back
    [row] = store.rows()  # the stopped request is still counted
    assert (row.requests, row.input, row.output) == (1, 900, 12)
