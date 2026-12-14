"""Mute and pause have one source (the assistant), announced as a `controls` event; Stop ends an answer."""

import threading
from unittest.mock import MagicMock

from test_assistant import FakeBrain, FakeSpeaker, finish, make  # noqa: F401 - the same fakes as the voice-loop tests


def controls_events(hub):
    return [c.args[0] for c in hub.publish.call_args_list if c.args and c.args[0].get("type") == "controls"]


def with_hub(**kwargs):
    a, events, sounds, wake = make(**kwargs)
    a.hub = MagicMock()
    return a, events, sounds, wake


# --- one source for muted and paused --------------------------------------------------


def test_set_muted_publishes_one_controls_event_and_calls_listeners_once():
    a, _, _, _ = with_hub()
    heard = []
    a.add_controls_listener(lambda: heard.append((a.muted, a.paused)))
    a.set_muted(True)
    assert controls_events(a.hub) == [{"type": "controls", "muted": True, "paused": False}]
    assert heard == [(True, False)]


def test_setting_the_same_value_again_publishes_nothing():
    a, _, _, _ = with_hub()
    heard = []
    a.add_controls_listener(lambda: heard.append(1))
    a.set_muted(False)
    a.set_paused(False)
    assert controls_events(a.hub) == [] and heard == []
    a.set_paused(True)
    a.set_paused(True)
    assert controls_events(a.hub) == [{"type": "controls", "muted": False, "paused": True}]
    assert heard == [1]


def test_set_paused_still_sets_the_stop_event():
    a, _, _, _ = with_hub()
    stop = a.stop_event
    a.set_paused(True)
    assert stop.is_set() and a.paused is True
    a.set_paused(False)
    assert a.paused is False
    assert controls_events(a.hub)[-1] == {"type": "controls", "muted": False, "paused": False}


def test_a_raising_listener_does_not_stop_the_others_or_the_event():
    a, _, _, _ = with_hub()
    heard = []

    def bad():
        raise RuntimeError("boom")

    a.add_controls_listener(bad)
    a.add_controls_listener(lambda: heard.append(a.muted))
    a.set_muted(True)
    assert heard == [True]
    assert controls_events(a.hub) == [{"type": "controls", "muted": True, "paused": False}]


def test_controls_without_a_hub_still_call_listeners():
    a, _, _, _ = make()
    heard = []
    a.add_controls_listener(lambda: heard.append(a.paused))
    a.set_paused(True)
    assert heard == [True]


def test_two_quick_changes_from_two_threads_are_announced_in_order():
    a, _, _, _ = with_hub()
    seen = []
    a.add_controls_listener(lambda: seen.append((a.muted, a.paused)))
    threads = [threading.Thread(target=a.set_muted, args=(True,)), threading.Thread(target=a.set_paused, args=(True,))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=2)
    events = controls_events(a.hub)
    assert len(events) == 2 and events[-1] == {"type": "controls", "muted": True, "paused": True}
    assert [(e["muted"], e["paused"]) for e in events] == seen


# --- Stop ------------------------------------------------------------------------------


class BlockingSpeaker:
    """Says the first sentence, then holds it until the answer's stop event is set (or 5 s pass)."""

    def __init__(self):
        self.spoken, self.returned = [], []
        self.started = threading.Event()

    def speak(self, sentences, stop):
        for s in sentences:
            self.spoken.append(s)
            self.started.set()
            stop.wait(5)
            if stop.is_set():
                self.returned.append(False)
                return False
        self.returned.append(True)
        return True


def run_and_stop(a, target, *args):
    t = threading.Thread(target=target, args=args, daemon=True)
    t.start()
    assert a.speaker.started.wait(3)
    stopped = a.stop_answer()
    t.join(timeout=5)
    assert not t.is_alive()
    return stopped


def test_stop_while_speaking_ends_the_answer_and_restores_the_music():
    followups = []
    speaker = BlockingSpeaker()
    a, events, sounds, wake = with_hub(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")),
                                       followup_recorder=lambda frames: followups.append(1))
    a.brain.pending = True  # a "Remove ..., sir?" in the answer was never put to the user
    assert run_and_stop(a, a.run_turn) is True
    finish(a)
    assert a.brain.pending is False
    assert speaker.returned == [False] and speaker.spoken == ["One."]
    assert followups == []  # no follow-up listening after a stopped answer
    sounds.followup_tone.assert_not_called()
    assert a.state == "idle"
    assert events[-1] == ("restore",)  # the music comes back up
    assert not a.wake_event.is_set()  # Stop is not "Hey Jarvis": nothing new is listened for
    replies = [c for c in a.hub.reply.call_args_list if c.kwargs.get("done")]
    assert len(replies) == 1 and replies[0].args[0] == "One."


def test_stop_while_speaking_in_speakers_mode_turns_the_wake_word_back_on():
    speaker = BlockingSpeaker()
    a, events, _, wake = with_hub(mode="speakers", speaker=speaker, brain=FakeBrain(("One.", "Two.")))
    assert run_and_stop(a, a.run_turn) is True
    finish(a)
    calls = [c.args for c in wake.set_enabled.call_args_list]
    assert (False,) in calls and calls[-1] == (True,)
    assert a.state == "idle" and events[-1] == ("restore",)


def test_stop_never_touches_mute_pause_or_the_wake_event():
    speaker = BlockingSpeaker()
    a, _, _, _ = with_hub(speaker=speaker, brain=FakeBrain(("One.", "Two.")))
    run_and_stop(a, a.run_turn)
    assert a.muted is False and a.paused is False and not a._shutdown.is_set()
    assert controls_events(a.hub) == []
    a.on_wake()  # Jarvis still hears "Hey Jarvis" afterwards
    assert a.wake_event.is_set()


class ThinkingBrain(FakeBrain):
    """Thinks (yields nothing) until the answer's stop event is set, then ends without a word, as Brain does."""

    def respond(self, text, stop=None, result=None):
        self.heard.append(text)
        stop.wait(5)
        if not stop.is_set():
            yield "Too late."
        if result is not None:
            result.update(links=[], silent_text=None)


def test_stop_while_thinking_before_any_speech_publishes_no_reply():
    a, events, sounds, _ = with_hub(brain=ThinkingBrain())
    t = threading.Thread(target=a.run_turn, daemon=True)
    t.start()
    for _ in range(300):
        if a.state == "thinking":
            break
        threading.Event().wait(0.01)
    assert a.stop_answer() is True
    t.join(timeout=5)
    assert not t.is_alive()
    finish(a)
    assert a.speaker.spoken == [] and a.state == "idle"
    assert [c for c in a.hub.reply.call_args_list] == []  # the question stays without an answer
    assert events[-1] == ("restore",)
    sounds.followup_tone.assert_not_called()


def test_stop_while_idle_returns_false_and_sets_nothing():
    a, _, _, _ = with_hub()
    stop = a.stop_event
    assert a.stop_answer() is False
    assert not stop.is_set() and a.state == "idle"
    a.state = "listening"
    assert a.stop_answer() is False and not a.stop_event.is_set()


def test_stop_while_thinking_sets_the_answers_stop_event():
    a, _, _, _ = with_hub()
    a.stop_event = threading.Event()
    a.state = "thinking"
    assert a.stop_answer() is True and a.stop_event.is_set()


def test_stop_during_an_announcement_stops_it_and_does_not_say_it_again():
    lines = ["Sir, your pasta timer is done.", "And a reminder: call mum."]
    followups = []
    speaker = BlockingSpeaker()
    a, _, _, _ = with_hub(speaker=speaker, followup_recorder=lambda frames: followups.append(1))
    a.announce(lines)
    assert run_and_stop(a, a.run_announcement) is True
    finish(a)
    assert speaker.spoken == lines[:1] and a._due == [] and followups == []
    assert a.state == "idle"
    a.run_announcement()  # nothing is left to say
    assert speaker.spoken == lines[:1]


def test_a_sentence_arriving_after_stop_is_not_published():
    a, _, _, _ = with_hub()
    a.hub.reply.return_value = "r1"
    stop = threading.Event()
    spoke, reply = [], [None]
    closed = []

    def sentences():
        try:
            yield "One."
            stop.set()  # Stop pressed while the next sentence was on its way
            yield "Two."
        finally:
            closed.append(True)

    shown = a._show_as_said(sentences(), spoke, reply, stop)
    assert next(shown) == "One."
    assert list(shown) == []
    assert spoke == ["One."] and a.hub.reply.call_count == 1 and closed == [True]


def test_a_sentence_arriving_after_stop_with_nothing_shown_yet_is_not_published():
    a, _, _, _ = with_hub()
    stop = threading.Event()
    stop.set()  # Stop pressed while Jarvis was still thinking: nothing was shown yet
    spoke, reply = [], [None]
    closed = []

    def sentences():
        try:
            yield "Late."
            yield "Later."
        finally:
            closed.append(True)

    # At most the one sentence goes on to the speaker (which checks `stop` and drops it); none is shown.
    assert list(a._show_as_said(sentences(), spoke, reply, stop)) == ["Late."]
    assert spoke == [] and reply == [None] and a.hub.reply.call_count == 0 and closed == [True]
