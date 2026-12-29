import threading
import time

import pytest

from jarvis.sim.runner import Busy, Runner, Running


def test_start_returns_at_once_and_the_result_is_handed_on():
    gate, done, runner = threading.Event(), [], Runner()
    runner.start("the bracket", lambda stop: (gate.wait(2), "done")[1], done.append)
    assert runner.status().label == "the bracket" and done == []
    assert runner.is_running()
    gate.set()
    assert runner.wait(2)
    assert done == ["done"] and runner.status() is None and not runner.is_running()


def test_one_at_a_time():
    gate, runner = threading.Event(), Runner()
    runner.start("the bracket", lambda stop: (gate.wait(2), "x")[1], lambda t: None,
                 part="Bracket", kind="strength")
    with pytest.raises(Busy) as e:
        runner.start("the lid", lambda stop: "y", lambda t: None)
    assert (e.value.label, e.value.part, e.value.kind) == ("the bracket", "Bracket", "strength")
    assert (runner.status().part, runner.status().kind) == ("Bracket", "strength")
    gate.set()
    assert runner.wait(2)


def test_a_stopped_run_is_never_announced():
    done, runner = [], Runner()
    runner.start("the bracket", lambda stop: (stop.wait(5), "late")[1], done.append)
    assert runner.stop() == "the bracket" and runner.status() is None
    assert runner.wait(2)
    assert done == []


def test_a_failing_job_is_said_as_a_sentence():
    done, runner = [], Runner()
    runner.start("the bracket", lambda stop: 1 / 0, done.append)
    assert runner.wait(2)
    assert done == ["The test of the bracket failed on my side, sir."]


def test_status_knows_when_it_started():
    t = iter([100.0, 400.0])
    gate, runner = threading.Event(), Runner(clock=lambda: next(t))
    runner.start("the bracket", lambda stop: (gate.wait(2), "x")[1], lambda s: None)
    assert runner.status().started == 100.0
    gate.set()
    assert runner.wait(2)


def test_stop_with_nothing_running_is_none():
    assert Runner().stop() is None


def test_wait_with_nothing_running_is_true_at_once():
    assert Runner().wait(0)


def test_wait_says_false_when_the_job_outlasts_it():
    gate, runner = threading.Event(), Runner()
    runner.start("the bracket", lambda stop: (gate.wait(2), "x")[1], lambda s: None)
    assert runner.wait(0.01) is False
    gate.set()
    assert runner.wait(2)


def test_the_slot_is_free_before_on_done_runs():
    runner, seen = Runner(), []

    def again(text):
        runner.start("the lid", lambda stop: "second", seen.append)

    runner.start("the bracket", lambda stop: "first", again)
    deadline = time.monotonic() + 2
    while not seen and time.monotonic() < deadline:
        runner.wait(0.5)
    assert seen == ["second"]


def test_an_error_in_on_done_is_logged_not_raised(caplog):
    runner = Runner()

    def boom(text):
        raise RuntimeError("nope")

    runner.start("the bracket", lambda stop: "x", boom)
    assert runner.wait(2)
    assert not runner.is_running()
    assert "nope" in caplog.text


def test_a_new_start_works_after_a_stop():
    done, runner = [], Runner()
    runner.start("the bracket", lambda stop: (stop.wait(5), "late")[1], done.append)
    runner.stop()
    runner.start("the lid", lambda stop: "ok", done.append)
    assert runner.wait(2)
    assert done == ["ok"]


class _Abort(BaseException):
    """Not an Exception: what a worker killed from inside (SystemExit and the like) raises."""


def _abort(stop):
    raise _Abort()


def test_a_base_exception_in_the_worker_frees_the_slot_and_is_said(caplog):
    done, runner = [], Runner()
    runner.start("the bracket", _abort, done.append)
    assert runner.wait(2)
    assert runner.status() is None and done == [Runner.FAILED.format(label="the bracket")]
    assert "the bracket" in caplog.text
    runner.start("the lid", lambda stop: "ok", done.append)  # the slot is free again
    assert runner.wait(2) and done[-1] == "ok"


def test_a_stop_that_outwaits_the_worker_is_logged(caplog):
    release, runner = threading.Event(), Runner()
    runner.start("the bracket", lambda stop: (release.wait(5), "late")[1], lambda t: None)
    with caplog.at_level("WARNING", logger="jarvis.sim.runner"):
        assert runner.stop(wait_s=0.05) == "the bracket"
    assert "the bracket" in caplog.text and "still" in caplog.text
    release.set()
    assert runner.wait(2)


def test_an_empty_result_is_never_handed_on_and_frees_the_slot():
    done, runner = [], Runner()
    runner.start("the bracket", lambda stop: "", done.append)
    assert runner.wait(2)
    assert done == [] and runner.status() is None


def test_request_stop_sets_the_event_but_keeps_the_slot_until_stop():
    seen, runner = [], Runner()
    runner.start("the bracket", lambda stop: (stop.wait(5), seen.append(stop.is_set()), "late")[2], seen.append)
    assert runner.request_stop() is True
    assert runner.status() is not None or seen  # the slot is held until the worker ends or stop() frees it
    assert runner.wait(2)
    assert seen == [True] and runner.status() is None  # stopped: not handed on, slot freed
    assert Runner().request_stop() is False


def test_stop_and_request_stop_leave_a_newer_job_alone():
    runner = Runner()
    runner.start("the bracket", lambda stop: "done", lambda t: None)
    assert runner.wait(2)
    old = Running("the bracket", 0.0)  # what a stop saw: not the job running now
    gate = threading.Event()
    runner.start("the lid", lambda stop: (gate.wait(5), "lid")[1], lambda t: None)
    assert runner.request_stop(only=old) is False and runner.stop(only=old) is None
    assert runner.status().label == "the lid"
    now = runner.status()
    assert runner.stop(only=now) == "the lid" and runner.status() is None
    gate.set()
