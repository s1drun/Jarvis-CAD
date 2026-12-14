"""Mute, Pause and Stop from the page (spec PART 1, sections 2.1 and 4): the routes, and Stop of typed answers."""

import queue
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from jarvis.config import Config
from jarvis.web.hub import Hub
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import APOLOGY, JarvisService

LOCAL = "http://127.0.0.1:8765"
WAIT = 5


def ok(origin=LOCAL):
    return {"origin": origin}


# --- the routes (a MagicMock service) --------------------------------------------------


@pytest.fixture
def parts():
    service = MagicMock()
    service.set_controls.return_value = {"muted": True, "paused": False}
    client = TestClient(create_app(service, Hub(None), AllowedHosts(8765, lookup=tailnet_lookup())), base_url=LOCAL)
    return client, service


def test_mute_calls_set_controls_and_answers_its_dict(parts):
    c, service = parts
    r = c.post("/api/controls", json={"muted": True}, headers=ok())
    assert r.status_code == 200 and r.json() == {"muted": True, "paused": False}
    service.set_controls.assert_called_once_with(muted=True, paused=None)


def test_resume_alone(parts):
    c, service = parts
    service.set_controls.return_value = {"muted": False, "paused": False}
    r = c.post("/api/controls", json={"paused": False}, headers=ok())
    assert r.status_code == 200 and r.json() == {"muted": False, "paused": False}
    service.set_controls.assert_called_once_with(muted=None, paused=False)


def test_both_at_once_and_extra_fields_ignored(parts):
    c, service = parts
    service.set_controls.return_value = {"muted": True, "paused": True}
    r = c.post("/api/controls", json={"muted": True, "paused": True, "colour": "red"}, headers=ok())
    assert r.status_code == 200 and r.json() == {"muted": True, "paused": True}
    service.set_controls.assert_called_once_with(muted=True, paused=True)


def test_nothing_to_change(parts):
    c, service = parts
    r = c.post("/api/controls", json={}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "Nothing to change"}
    service.set_controls.assert_not_called()


@pytest.mark.parametrize("body", [{"muted": "yes"}, {"paused": 1}, {"muted": True, "paused": None},
                                  {"muted": 0}])
def test_a_value_that_is_not_true_or_false(parts, body):
    c, service = parts
    r = c.post("/api/controls", json=body, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "muted and paused must be true or false"}
    service.set_controls.assert_not_called()


def test_not_a_json_object(parts):
    c, service = parts
    assert c.post("/api/controls", json=[True], headers=ok()).json() == {"error": "Expected a JSON object"}
    r = c.post("/api/controls", content=b"{", headers={**ok(), "content-type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": "Expected a JSON body"}


def test_set_controls_raising_is_answered_400_with_its_sentence(parts):
    c, service = parts
    service.set_controls.side_effect = ValueError("Jarvis can't be muted or paused right now.")
    r = c.post("/api/controls", json={"muted": True}, headers=ok())
    assert r.status_code == 400 and r.json() == {"error": "Jarvis can't be muted or paused right now."}


@pytest.mark.parametrize("stopped", [True, False])
def test_stop_answers_what_the_service_says(parts, stopped):
    c, service = parts
    service.stop.return_value = stopped
    r = c.post("/api/stop", headers=ok())
    assert r.status_code == 200 and r.json() == {"stopped": stopped}
    service.stop.assert_called_once_with()


@pytest.mark.parametrize("path,body", [("/api/controls", {"muted": True}), ("/api/stop", None)])
def test_refused_without_an_origin_or_from_a_foreign_one(parts, path, body):
    c, service = parts
    assert c.post(path, json=body).status_code == 403
    assert c.post(path, json=body, headers=ok("http://evil.com")).status_code == 403
    service.set_controls.assert_not_called()
    service.stop.assert_not_called()


# --- the service: controls -------------------------------------------------------------


class RecHub:
    """Records what the service tells the page, in order; `wait_for` waits until a condition holds."""

    def __init__(self):
        self.calls = []
        self.cond = threading.Condition()
        self.on_reply = None  # optional hook, run inside reply()
        self.ids = 0

    def _add(self, item):
        with self.cond:
            self.calls.append(item)
            self.cond.notify_all()

    def user(self, text, source, picture=False):
        self._add(("user", text))
        return "u"

    def reply(self, text, links, done, reply_id=None):
        if reply_id is None:
            self.ids += 1
            reply_id = f"r{self.ids}"
        self._add(("reply", text, done, reply_id))
        if self.on_reply is not None:
            self.on_reply(text, done)
        return reply_id

    def state(self, name):
        self._add(("state", name))

    def publish(self, event):
        self._add(("publish", event))

    def replies(self):
        return [c for c in self.calls if c[0] == "reply"]

    def states(self):
        return [c for c in self.calls if c[0] == "state"]

    def wait_for(self, predicate, timeout=WAIT):
        with self.cond:
            assert self.cond.wait_for(predicate, timeout), self.calls


class StepBrain:
    """`respond` yields what the test puts in `gate`, one by one (None ends the answer, an exception is raised).
    `polite`: like the real brain, it does nothing once `stop` is set (after taking its lock, and at each step)."""

    def __init__(self, polite=True):
        self.gate: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.polite = polite
        self.past_start: list[str] = []  # questions that got the lock and were not stopped by then
        self.started = threading.Event()
        self.closed: list[str] = []
        self.config = Config()
        self.ctx = SimpleNamespace(config=self.config)

    def respond(self, text, stop=None, result=None, picture=None):
        with self.lock:
            try:
                self.started.set()
                if self.polite and stop is not None and stop.is_set():
                    return
                self.past_start.append(text)
                while True:
                    item = self.gate.get(timeout=WAIT)
                    if item is None:
                        break
                    if isinstance(item, Exception):
                        raise item
                    if self.polite and stop is not None and stop.is_set():
                        return
                    yield item
                if result is not None:
                    result.update(links=[], silent_text=None)
            finally:
                self.closed.append(text)


class FakeAssistant:
    def __init__(self, stops=False):
        self.state, self.muted, self.paused = "idle", False, False
        self.stops, self.stop_calls = stops, 0

    def stop_answer(self):
        self.stop_calls += 1
        return self.stops

    def set_muted(self, muted):
        self.muted = muted

    def set_paused(self, paused):
        self.paused = paused


def service_for(tmp_path, brain=None, assistant=None):
    hub = RecHub()
    svc = JarvisService(hub, brain or StepBrain(), None, Config(data_dir=tmp_path), tmp_path / "config.toml",
                        assistant=assistant)
    return svc, hub


def test_set_controls_without_an_assistant_says_so(tmp_path):
    svc, _ = service_for(tmp_path)
    with pytest.raises(ValueError, match=r"^Jarvis can't be muted or paused right now\.$"):
        svc.set_controls(muted=True)


def test_set_controls_changes_only_what_is_given_and_answers_the_state(tmp_path):
    assistant = MagicMock(muted=False, paused=False)
    svc, _ = service_for(tmp_path, assistant=assistant)
    assistant.set_muted.side_effect = lambda m: setattr(assistant, "muted", m)
    assert svc.set_controls(muted=True) == {"muted": True, "paused": False}
    assistant.set_muted.assert_called_once_with(True)
    assistant.set_paused.assert_not_called()
    assistant.set_paused.side_effect = lambda p: setattr(assistant, "paused", p)
    assert svc.set_controls(muted=False, paused=True) == {"muted": False, "paused": True}


def test_controls_reads_the_assistant(tmp_path):
    assistant = FakeAssistant()
    svc, _ = service_for(tmp_path, assistant=assistant)
    assert svc.controls() == {"muted": False, "paused": False}
    assistant.muted = True  # the tray muted Jarvis
    assert svc.controls() == {"muted": True, "paused": False}


def test_set_controls_with_a_real_assistant_publishes_one_controls_event(tmp_path):
    from test_assistant import make as make_assistant

    a, *_ = make_assistant()
    svc, hub = service_for(tmp_path, assistant=a)
    a.hub = hub
    assert svc.set_controls(paused=True) == {"muted": False, "paused": True}
    assert svc.set_controls(paused=True) == {"muted": False, "paused": True}  # no change: no second event
    events = [c[1] for c in hub.calls if c[0] == "publish" and c[1]["type"] == "controls"]
    assert events == [{"type": "controls", "muted": False, "paused": True}]


# --- the service: Stop ------------------------------------------------------------------


def test_stop_with_nothing_running_answers_false_and_publishes_nothing(tmp_path):
    assistant = FakeAssistant()
    svc, hub = service_for(tmp_path, assistant=assistant)
    assert svc.stop() is False
    assert hub.calls == [] and assistant.stop_calls == 1


def test_stop_without_an_assistant_is_fine(tmp_path):
    svc, hub = service_for(tmp_path)
    assert svc.stop() is False and hub.calls == []


def test_stop_asks_the_assistant_and_publishes_its_state(tmp_path):
    assistant = FakeAssistant(stops=True)  # a voice answer was cut short
    svc, hub = service_for(tmp_path, assistant=assistant)
    assert svc.stop() is True
    assert hub.calls == [("state", "idle")]


def test_stop_mid_answer_finishes_the_reply_with_the_words_so_far(tmp_path):
    brain = StepBrain(polite=False)  # it yields one more sentence after Stop: the page never sees it
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("tell me a story")
    brain.gate.put("Once upon a time.")
    hub.wait_for(lambda: len(hub.replies()) == 1)
    before = len(hub.calls)
    assert svc.stop() is True
    assert hub.calls[before:] == [("reply", "Once upon a time.", True, "r1"), ("state", "idle")]
    brain.gate.put("There was a dragon.")  # the brain had not seen the stop yet
    hub.wait_for(lambda: len(hub.states()) == 3)  # thinking, the stop's, the typed thread's last
    assert hub.replies() == [("reply", "Once upon a time.", False, "r1"), ("reply", "Once upon a time.", True, "r1")]
    assert brain.closed == ["tell me a story"]  # the generator was closed
    assert svc._typed == set()


def test_stop_before_any_sentence_publishes_no_reply(tmp_path):
    brain = StepBrain()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("what is the meaning of life")
    assert brain.started.wait(WAIT)
    assert svc.stop() is True
    brain.gate.put("Forty-two.")
    hub.wait_for(lambda: len(hub.states()) == 3)
    assert hub.replies() == []
    assert brain.closed == ["what is the meaning of life"]


def test_a_stop_before_the_brain_is_asked_never_asks_it(tmp_path):
    brain = MagicMock()
    brain.config = Config()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    stopped = []
    hub_user = hub.user
    hub.user = lambda text, source, picture=False: (hub_user(text, source), stopped.append(svc.stop()))[0]
    svc.ask("hello")
    hub.wait_for(lambda: hub.states() and hub.states()[-1] == ("state", "idle") and len(hub.states()) >= 2)
    assert stopped == [True]
    brain.respond.assert_not_called()
    assert hub.replies() == []


def test_two_queued_typed_questions_are_both_stopped(tmp_path):
    brain = StepBrain()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("first")
    assert brain.started.wait(WAIT)
    brain.gate.put("One.")
    hub.wait_for(lambda: len(hub.replies()) == 1)
    svc.ask("second")  # waits for the brain's lock
    hub.wait_for(lambda: len(hub.states()) == 2)  # its "thinking"
    with svc._lock:
        assert len(svc._typed) == 2
    assert svc.stop() is True
    brain.gate.put("Two.")  # the first one ends at its next step; the second takes the lock and lets it go at once
    hub.wait_for(lambda: len(hub.states()) == 5)
    assert brain.past_start == ["first"]  # the waiting question was never iterated past its start
    assert [r for r in hub.replies() if r[2]] == [("reply", "One.", True, "r1")]
    assert sorted(brain.closed) == ["first", "second"]
    assert svc._typed == set()


def test_a_finished_answer_is_not_published_twice_when_stop_comes_right_after_it(tmp_path):
    brain = StepBrain()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    results = []

    def stop_now(text, done):
        if done:  # the final reply is being published: Stop comes in right then, from another thread
            t = threading.Thread(target=lambda: results.append(svc.stop()), daemon=True)
            t.start()
            t.join(0.2)  # it waits for the answer to finish publishing

    hub.on_reply = stop_now
    svc.ask("two plus two")
    brain.gate.put("Four, sir.")
    brain.gate.put(None)
    hub.wait_for(lambda: len(results) == 1 and len(hub.states()) == 2)
    assert results == [False]
    assert [r for r in hub.replies() if r[2]] == [("reply", "Four, sir.", True, "r1")]


def test_an_exception_in_a_stopped_turn_publishes_no_apology(tmp_path):
    brain = StepBrain(polite=False)
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("risky")
    brain.gate.put("Starting.")
    hub.wait_for(lambda: len(hub.replies()) == 1)
    assert svc.stop() is True
    brain.gate.put(RuntimeError("boom"))
    hub.wait_for(lambda: len(hub.states()) == 3)
    assert APOLOGY not in [r[1] for r in hub.replies()]
    assert hub.replies()[-1] == ("reply", "Starting.", True, "r1")


def test_an_exception_in_a_turn_that_was_not_stopped_still_apologises(tmp_path):
    brain = StepBrain()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("risky")
    brain.gate.put(RuntimeError("boom"))
    hub.wait_for(lambda: len(hub.states()) == 2)
    assert hub.replies()[-1][1] == APOLOGY


def test_stop_reaches_the_brain(tmp_path):
    brain = StepBrain()
    seen = []
    respond = brain.respond
    brain.respond = lambda text, stop=None, result=None, picture=None: (seen.append(stop), respond(
        text, stop=stop, result=result))[1]
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("hi")
    brain.gate.put(None)
    hub.wait_for(lambda: len(hub.states()) == 2)
    assert len(seen) == 1 and isinstance(seen[0], threading.Event) and not seen[0].is_set()


def test_a_stopped_answer_letting_go_of_the_brain_does_not_show_idle_while_the_next_one_is_written(tmp_path):
    brain = StepBrain()
    svc, hub = service_for(tmp_path, brain=brain, assistant=FakeAssistant())
    svc.ask("first")
    assert brain.started.wait(WAIT)  # the model is quiet: no sentence yet
    assert svc.stop() is True
    assert hub.states()[-1] == ("state", "idle")
    svc.ask("second")  # waits for the brain's lock, which the stopped first answer still holds
    hub.wait_for(lambda: len(hub.states()) == 3)  # thinking, the stop's idle, the second's thinking
    brain.gate.put("Never shown.")  # the first one's next step: it sees the stop and lets go of the lock
    brain.gate.put("Second, part one.")  # the second one takes the lock and writes
    hub.wait_for(lambda: len(hub.replies()) == 1)
    assert brain.past_start == ["first", "second"]
    assert hub.states()[-1] == ("state", "thinking")  # the page keeps its Stop button for the second answer
    brain.gate.put(None)
    hub.wait_for(lambda: any(r[2] for r in hub.replies()) and hub.states()[-1] == ("state", "idle"))
    assert [r for r in hub.replies() if r[2]] == [("reply", "Second, part one.", True, "r1")]
