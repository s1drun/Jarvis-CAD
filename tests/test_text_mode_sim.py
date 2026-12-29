"""A finished test reaches the model in text mode (`python -m jarvis --text`), however late the next line comes.

The 2026-12-18 live check: the result was printed between turns, but at the next turn Claude "couldn't tell the
result" and disowned the sentence. Wired as --text wires it: a real Brain with no chat store, run_text_mode setting
the announcer, the real Simulate and Runner (only FreeCADCmd is a fake)."""

import threading
import time
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.__main__ import run_text_mode
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.tools.registry import ToolContext
from test_sim_tool import make_sim, res, strength_args

SIM_DONE_USER = "(the test finished)"


def text_mode(tmp_path, results, *turns, project=None):
    now = [0.0]
    store = Projects(tmp_path / "data")
    if project:
        store.open(project)
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"), projects=store)
    ctx.simulate = make_sim(tmp_path, results=results)
    ctx.simulate._chat_now = lambda: None  # --text has no chat store
    brain = Brain(client, ctx.config, ctx, clock=lambda: now[0], spawn=lambda job: job())
    return brain, client, store, now


def run_lines(brain, now, lines, wait_for):
    """Type `lines`; before each after the first, wait until the result is printed, then let ten minutes pass."""
    out: list[str] = []
    feed = iter(lines)
    first = [True]

    def input_fn(_prompt=""):
        if not first[0]:
            for _ in range(500):
                if any(wait_for in line for line in out):
                    break
                time.sleep(0.01)
            now[0] += 600  # well past the five minutes a "you just said" note lasts
        first[0] = False
        try:
            return next(feed)
        except StopIteration:
            raise EOFError from None

    run_text_mode(brain, input_fn=input_fn, print_fn=out.append)
    return out


def contents(request):
    return [m["content"] if isinstance(m["content"], str) else
            " ".join(b.get("text", "") for b in m["content"] if isinstance(b, dict)) for m in request["messages"]]


@pytest.mark.parametrize("project", [None, "rowing boat"])
def test_a_result_announced_between_turns_is_in_the_next_turns_messages(tmp_path, project):
    start = Turn(content=[tool_use("cad_simulate", strength_args(material="pla"))], stop_reason="tool_use")
    brain, client, store, now = text_mode(tmp_path, [res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)], start,
                                          Turn(["Testing it, sir."]), Turn(["A thicker wall, sir."]),
                                          project=project)
    out = run_lines(brain, now, ["test the bracket", "make it stronger"], "peaks at 18 MPa")
    result = next(line for line in out if "peaks at 18 MPa" in line).removeprefix("jarvis> ")
    sent = contents(client.requests[-1])
    assert sent[-3:-1] == [SIM_DONE_USER, result]  # Jarvis's own words, right before the new question
    assert sent[-1] == "make it stronger" and sum(result in c for c in sent) == 1
    if project:  # kept with the project, so a reload has it too
        assert (SIM_DONE_USER, result) in [(e["user"], e["jarvis"]) for e in store.exchanges(project)]


def test_a_failure_sentence_goes_the_same_way(tmp_path):
    failed = {"ok": False, "schema": 1, "freecad_version": "26.3.0", "error": "bodies", "message": "2 bodies",
              "bodies": [{"box_mm": [100, 10, 20], "volume_mm3": 2e4, "touches": False},
                         {"box_mm": [30, 10, 20], "volume_mm3": 6e3, "touches": False}], "touching": False}
    start = Turn(content=[tool_use("cad_simulate", strength_args(material="pla"))], stop_reason="tool_use")
    brain, client, _, now = text_mode(tmp_path, [failed], start, Turn(["Testing it, sir."]),
                                      Turn(["The biggest, sir."]))
    out = run_lines(brain, now, ["test the bracket", "the biggest alone"], "separate bodies")
    result = next(line for line in out if "separate bodies" in line).removeprefix("jarvis> ")
    assert contents(client.requests[-1])[-3:-1] == [SIM_DONE_USER, result]


def test_status_after_the_test_says_how_the_last_one_ended(tmp_path):
    brain, _, _, now = text_mode(tmp_path, [res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim = brain.ctx.simulate
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    assert sim.runner.wait(5)
    status = sim.run({"action": "status"})
    assert status.startswith("No test is running, sir. The last one, the Bracket's strength, finished ")
    assert said[0] in status


def test_status_tells_only_the_chat_that_asked(tmp_path):
    brain, _, _, _ = text_mode(tmp_path, [res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim = brain.ctx.simulate
    chat = ["c1"]
    sim._chat_now = lambda: chat[0]
    sim.announce = lambda text, chat_id: None
    sim.run(strength_args(material="pla"))
    assert sim.runner.wait(5)
    chat[0] = "c2"
    assert sim.run({"action": "status"}) == "No test is running, sir."
    chat[0] = "c1"
    assert "peaks at 18 MPa" in sim.run({"action": "status"})


def test_status_after_a_stop_says_the_last_one_was_stopped(tmp_path):
    from test_sim_tool import make_sim, wait_done
    results = [res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)]
    started = threading.Event()

    def run_job(job_dir, *, stop, **kw):
        if results:
            return results.pop(0)
        started.set()
        stop.wait(5)  # the second test runs until it is stopped
        return {"ok": False, "error": "stopped", "message": "The simulation was stopped."}

    sim = make_sim(tmp_path, run_job=run_job)
    sim.announce = lambda text, chat: None
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert "finished" in sim.run({"action": "status"})  # the first one ended with a number
    sim.run(strength_args(material="pla"))
    assert started.wait(5)
    assert sim.run({"action": "stop"}) == "Stopped testing the Bracket, sir."
    wait_done(sim)
    assert sim.run({"action": "status"}) == ("No test is running, sir. The last one, the Bracket's strength, was "
                                             "stopped just now.")


RESULT = "Fixed at the bottom, the Bracket peaks at 18 MPa: a safety factor of about 1.9 for printed PLA."


def told(client):
    return [sum(RESULT in c for c in contents(r)) for r in client.requests]


def test_a_result_landing_just_after_a_turn_starts_reaches_the_model_once(tmp_path):
    # the race in post-final review minor 1: the result lands after the turn took the noted exchanges but before it
    # read "you just said"; that turn must not get it as "you just said" and the next turn again as an exchange
    brain, client, _, now = text_mode(tmp_path, [], Turn(["Hello, sir."]), Turn(["A thicker wall, sir."]))
    take, fired = brain._take_noted, []

    def take_then_land(chat_id):
        got = take(chat_id)
        if not fired:
            fired.append(1)
            brain.note_exchange(None, SIM_DONE_USER, RESULT, said=True)
        return got

    brain._take_noted = take_then_land
    list(brain.respond("hello"))
    list(brain.respond("make it stronger"))
    assert told(client) == [0, 1]
    assert contents(client.requests[-1])[-3:-1] == [SIM_DONE_USER, RESULT]


def test_a_result_noted_and_said_together_is_taken_whole_or_not_at_all(tmp_path):
    # the other window: between note_exchange and note_said; both now happen under one lock in one call
    brain, client, _, now = text_mode(tmp_path, [], Turn(["Hello, sir."]))
    brain.note_exchange(None, SIM_DONE_USER, RESULT, said=True)
    list(brain.respond("make it stronger"))
    assert told(client) == [1]
    assert contents(client.requests[-1])[-3:-1] == [SIM_DONE_USER, RESULT]


def test_text_mode_notes_the_result_as_said_in_the_same_call(tmp_path):
    brain = MagicMock()
    run_text_mode(brain, input_fn=lambda _p: "quit", print_fn=lambda s: None)
    brain.ctx.simulate.announce(RESULT, None)
    brain.note_exchange.assert_called_once_with(None, SIM_DONE_USER, RESULT, said=True)
    brain.note_said.assert_not_called()


def test_with_a_project_open_the_result_is_kept_in_its_file_when_it_is_said_and_only_once(tmp_path):
    start = Turn(content=[tool_use("cad_simulate", strength_args(material="pla"))], stop_reason="tool_use")
    brain, client, store, now = text_mode(tmp_path, [res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)], start,
                                          Turn(["Testing it, sir."]), Turn(["A thicker wall, sir."]),
                                          project="rowing boat")
    kept_before_the_next_line = []
    lines = iter(["test the bracket", "make it stronger"])
    out: list[str] = []

    def input_fn(_prompt=""):
        line = next(lines, None)
        if line == "make it stronger":
            for _ in range(500):
                if any("peaks at 18 MPa" in s for s in out):
                    break
                time.sleep(0.01)
            kept_before_the_next_line.extend(e["jarvis"] for e in store.exchanges("rowing boat"))
        if line is None:
            raise EOFError
        return line

    run_text_mode(brain, input_fn=input_fn, print_fn=out.append)
    result = next(s for s in out if "peaks at 18 MPa" in s).removeprefix("jarvis> ")
    assert result in kept_before_the_next_line  # in the file at once, not only at the next turn
    pairs = [(e["user"], e["jarvis"]) for e in store.exchanges("rowing boat")]
    assert pairs.count((SIM_DONE_USER, result)) == 1
    assert sum(result in c for c in contents(client.requests[-1])) == 1


def test_a_result_landing_between_taking_the_noted_and_reloading_the_project_reaches_the_model_once(tmp_path):
    """With a project open the result is written into its file when it is said. One landing after a turn took its
    noted exchanges but before it reloaded the project file must not come in twice: from the file now and again as
    a noted exchange at the next turn."""
    brain, client, store, now = text_mode(tmp_path, [], Turn(["Hello, sir."]), Turn(["A thicker wall, sir."]),
                                          project="rowing boat")
    for i in range(3):  # an earlier conversation in the project: the turn keeps its whole history
        store.add_exchange("rowing boat", f"earlier {i}", f"earlier answer {i}")
    take, landed = brain._take_noted, []

    def take_then_land(chat_id):
        got = take(chat_id)
        if not landed:
            t = threading.Thread(target=brain.note_exchange, args=(None, SIM_DONE_USER, RESULT, True))
            t.start()
            t.join(0.3)  # it lands now unless the turn start holds it off until the file is read
            landed.append(t)
        return got

    brain._take_noted = take_then_land
    list(brain.respond("hello"))
    landed[0].join(5)
    list(brain.respond("make it stronger"))
    assert all(n <= 1 for n in told(client)) and told(client)[-1] == 1
    assert sum(m.get("content") == RESULT for m in brain.messages) == 1  # the conversation holds it once
    assert [e["jarvis"] for e in store.exchanges("rowing boat")].count(RESULT) == 1
