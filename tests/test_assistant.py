import queue
import threading
from unittest.mock import MagicMock

import numpy as np
import pytest

from jarvis.assistant import APOLOGY, Assistant
from jarvis.config import Config


class FakeMic:
    def subscribe(self):
        return queue.Queue()

    def unsubscribe(self, q):
        pass


class FakeSpeaker:
    def __init__(self, during=None):
        self.spoken, self.during = [], during

    def speak(self, sentences, stop):
        for s in sentences:
            self.spoken.append(s)
            if self.during:
                self.during(self)
            if stop.is_set():
                return False
        return True


class FakeBrain:
    def __init__(self, reply=("Sunny, sir.",), exc=None):
        self.reply, self.exc, self.heard, self.said = list(reply), exc, [], []

    def note_said(self, text):
        self.said.append(text)

    def note_exchange(self, chat_id, user, jarvis):  # a simulation result kept in a chat
        self.exchanges = getattr(self, "exchanges", []) + [(chat_id, user, jarvis)]

    pending = False  # a calendar removal Jarvis asked about

    def drop_pending_removal(self):
        had, self.pending = self.pending, False
        return had

    def respond(self, text, stop=None, result=None, asked_in=None):
        self.heard.append(text)
        if self.exc:
            raise self.exc
        yield from self.reply
        if result is not None:  # like Brain: this turn's links / silent text
            result.update(links=list(getattr(self, "last_links", [])),
                          silent_text=getattr(self, "last_silent_text", None))


def idle_stop_recorder(frames):
    for _ in frames:  # hears nothing until the turn is over
        pass
    return None


def make(mode="headset", transcript="what's the weather", speaker=None, brain=None, stop_recorder=None,
         followup_recorder=None):
    events = []
    sounds = MagicMock()
    spotify = MagicMock()
    spotify.duck.side_effect = lambda r: events.append(("duck", r))
    spotify.restore.side_effect = lambda: events.append(("restore",))
    transcriber = MagicMock()
    transcriber.transcribe.return_value = transcript
    wake = MagicMock()
    a = Assistant(Config(audio_mode=mode), FakeMic(), wake, transcriber, speaker or FakeSpeaker(),
                  brain or FakeBrain(), spotify, recorder=lambda frames: np.ones(1600, np.int16), sounds=sounds,
                  stop_recorder=stop_recorder or idle_stop_recorder,
                  followup_recorder=followup_recorder or (lambda frames: None))
    return a, events, sounds, wake


def finish(a):
    if a.restore_thread:
        a.restore_thread.join(timeout=5)


def test_turn_happy_path_ducks_and_restores():
    a, events, sounds, _ = make()
    a.on_wake()
    a.run_turn()
    finish(a)
    sounds.chime.assert_called_once()
    assert a.brain.heard == ["what's the weather"]
    assert a.speaker.spoken == ["Sunny, sir."]
    assert events == [("duck", 0.3), ("restore",)]
    assert a.state == "idle"


def test_none_transcript_restores_silently():
    a, events, _, _ = make(transcript=None)
    a.run_turn()
    finish(a)
    assert a.brain.heard == []
    assert a.speaker.spoken == []
    assert events == [("duck", 0.3), ("restore",)]


def test_nothing_recorded_restores_silently():
    a, events, _, _ = make()
    a.recorder = lambda frames: None
    a.run_turn()
    finish(a)
    a.transcriber.transcribe.assert_not_called()
    assert events[-1] == ("restore",)


def test_wake_while_speaking_interrupts_in_headset_mode():
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")))
    a.run_turn()
    assert speaker.spoken == ["One."]          # stopped after the first sentence
    assert a.wake_event.is_set()              # a new listen is queued


def test_wake_ignored_while_speaking_in_speakers_mode():
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, _, _, wake = make(mode="speakers", speaker=speaker, brain=FakeBrain(("One.", "Two.")))
    a.run_turn()
    assert speaker.spoken == ["One.", "Two."]
    assert not a.wake_event.is_set()
    wake.set_enabled.assert_any_call(False)
    assert wake.set_enabled.call_args_list[-1].args == (True,)


def test_exception_in_turn_speaks_apology_and_continues():
    a, events, sounds, _ = make(brain=FakeBrain(exc=RuntimeError("boom")))
    a.run_turn()
    finish(a)
    sounds.error_tone.assert_called_once()
    assert a.speaker.spoken == [APOLOGY]
    assert events[-1] == ("restore",)
    assert a.state == "idle"
    a.brain.exc = None
    a.run_turn()                               # still works afterwards
    assert a.speaker.spoken[-1] == "Sunny, sir."


def test_playback_error_mid_answer_does_not_block_the_next_question():
    # The real Speaker over a sound output that fails: its producer thread must let go of the brain, which
    # holds its lock for the whole turn, or every later question would sit on "thinking".
    from jarvis.audio.tts import Speaker

    class Player:
        broken, played = True, 0

        def play(self, audio, sample_rate):
            if self.broken:
                raise OSError("no output device")
            self.played += 1

        def is_playing(self):
            return False

        def stop(self):
            pass

    class LockedBrain(FakeBrain):
        lock = threading.Lock()

        def respond(self, text, stop=None, result=None):
            with self.lock:
                yield from super().respond(text, stop, result)

    player = Player()
    speaker = Speaker("bm_daniel", synth=lambda text: np.zeros(10, np.float32), player=player)
    a, events, _, _ = make(speaker=speaker, brain=LockedBrain([f"Sentence {i}." for i in range(6)]))
    a.run_turn()  # the headset is off: the answer fails, and so does the apology
    finish(a)
    assert a.state == "idle" and events[-1] == ("restore",)
    player.broken = False
    t = threading.Thread(target=a.run_turn, daemon=True)
    t.start()
    t.join(timeout=3)
    assert not t.is_alive() and a.state == "idle"
    assert player.played == 6


def test_muted_ignores_wake():
    a, _, _, _ = make()
    a.set_muted(True)
    a.on_wake()
    assert not a.wake_event.is_set()
    a.set_muted(False)
    a.on_wake()
    assert a.wake_event.is_set()


def test_paused_ignores_wake():
    a, _, _, _ = make()
    a.set_paused(True)
    a.on_wake()
    assert not a.wake_event.is_set()


def test_run_loop_handles_wake_then_shutdown():
    a, _, _, wake = make()
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    a.on_wake()
    for _ in range(100):
        if a.speaker.spoken:
            break
        threading.Event().wait(0.02)
    a.shutdown()
    t.join(timeout=2)
    assert not t.is_alive()
    assert a.speaker.spoken == ["Sunny, sir."]
    wake.start.assert_called_once()
    wake.stop.assert_called_once()


def test_listening_starts_before_chime_and_duck():
    order = []
    a, _, sounds, _ = make()
    real_subscribe = a.mic.subscribe
    a.mic.subscribe = lambda: (order.append("subscribe"), real_subscribe())[1]
    sounds.chime.side_effect = lambda: order.append("chime")
    a.spotify.duck.side_effect = lambda r: order.append("duck")
    a.run_turn()
    assert order.index("subscribe") < order.index("chime")


def test_duck_does_not_block_listening():
    import time as _t
    a, events, _, _ = make()
    a.spotify.duck.side_effect = lambda r: _t.sleep(1.0)
    t0 = _t.monotonic()
    started = []
    a.recorder = lambda frames: (started.append(_t.monotonic() - t0), np.ones(10, np.int16))[1]
    a.run_turn()
    finish(a)
    assert started[0] < 0.5
    a.spotify.restore.assert_called_once()


def test_interrupted_old_turn_does_not_touch_state():
    a, _, _, _ = make()
    stop = threading.Event()
    stop.set()
    a.state = "listening"
    list(a._track_speaking(iter(["x"]), stop))
    assert a.state == "listening"


def test_brain_gets_turn_stop_event():
    seen = []

    class B(FakeBrain):
        def respond(self, text, stop=None, result=None):
            seen.append(stop)
            yield "ok"

    a, _, _, _ = make(brain=B())
    a.run_turn()
    assert seen[0] is a.stop_event


def test_restore_skipped_when_a_newer_turn_started():
    # Interrupted turn 1 must not restore the volume while turn 2 is listening; turn 2 restores it.
    a, events, _, _ = make()
    done = threading.Thread(target=lambda: None)
    done.start()
    a._turn_id = 2
    a._restore_after(done, turn_id=1)
    assert ("restore",) not in events
    a._restore_after(done, turn_id=2)
    assert ("restore",) in events


def test_barge_in_leaves_the_music_down_for_the_turn_that_follows():
    # "Hey Jarvis" over an answer: the turn that was cut off must not turn the music back up while the
    # owner is talking. The turn that follows keeps it down and restores it when it ends.
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, events, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.")))
    a.run_turn()
    finish(a)
    assert a.wake_event.is_set()
    assert events == [("duck", 0.3)]
    speaker.during = None
    a.wake_event.clear()
    a.run_turn()  # the turn the interruption asked for
    finish(a)
    assert events == [("duck", 0.3), ("duck", 0.3), ("restore",)]


class SlowSpotifyClient:
    """Stands in for the Spotify client: a volume change takes a while to land, reading it is quicker."""

    def __init__(self, level=60, volume_s=0.2, read_s=0.02):
        self.level, self.volume_s, self.read_s, self.calls = level, volume_s, read_s, []

    def current_playback(self):
        threading.Event().wait(self.read_s)
        return {"is_playing": True, "device": {"id": "pc", "volume_percent": self.level}}

    def volume(self, percent, device_id=None):
        self.calls.append(percent)
        threading.Event().wait(self.volume_s)
        self.level = percent


def wait_for(condition, seconds=3.0):
    for _ in range(int(seconds / 0.01)):
        if condition():
            return True
        threading.Event().wait(0.01)
    return False


def test_barge_in_never_saves_the_ducked_volume_as_the_real_one():
    # Through the real loop and the real SpotifyController: music at 60, ducked to 18 for the answer,
    # "Hey Jarvis" cuts in. Afterwards the music must be back at 60, not left at the ducked level.
    from jarvis.tools.spotify import SpotifyController
    client = SlowSpotifyClient()
    first = [True]

    def cut_in(sp):
        if first:
            first.clear()
            assert wait_for(lambda: client.level == 18)  # the music is down for the answer
            a.on_wake()

    a, _, _, _ = make(speaker=FakeSpeaker(during=cut_in), brain=FakeBrain(("One.", "Two.")))
    a.spotify = SpotifyController(client)
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    a.on_wake()
    assert wait_for(lambda: len(a.brain.heard) == 2 and a.state == "idle")
    a.shutdown()
    t.join(timeout=2)
    finish(a)
    assert client.calls == [18, 60]
    assert client.level == 60


def test_a_new_turn_waits_for_the_last_restore_to_land_before_ducking():
    # "Hey Jarvis" just as a turn ended, with the volume still on its way back up: ducking at once would
    # read the ducked 18 as the owner's own volume and leave the music there afterwards.
    from jarvis.tools.spotify import SpotifyController
    client = SlowSpotifyClient()
    a, _, _, _ = make()
    a.spotify = SpotifyController(client)
    a.run_turn()
    assert wait_for(lambda: client.calls == [18, 60])  # the restore has been sent, and has not landed yet
    a.run_turn()
    finish(a)
    assert client.calls == [18, 60, 18, 60]
    assert client.level == 60


def says_once(text_audio):
    """A stop recorder that hears one utterance right away, then nothing until the turn ends."""
    calls = []

    def rec(frames):
        if not calls:
            calls.append(1)
            return text_audio
        for _ in frames:
            pass
        return None
    return rec


def test_saying_stop_while_answering_stops_it():
    speaker = FakeSpeaker(during=lambda sp: a.stop_event.wait(2))
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")),
                      stop_recorder=says_once(np.ones(1600, np.int16)))
    a.transcriber.transcribe.side_effect = ["what's the weather", "Stop."]
    a.run_turn()
    finish(a)
    assert speaker.spoken == ["One."]
    assert not a.wake_event.is_set()  # nothing new to listen to


def test_other_speech_while_answering_does_not_stop_it():
    speaker = FakeSpeaker(during=lambda sp: a.stop_event.wait(0.1))
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")),
                      stop_recorder=says_once(np.ones(1600, np.int16)))
    a.transcriber.transcribe.side_effect = ["what's the weather", "nice shot mate"]
    a.run_turn()
    finish(a)
    assert speaker.spoken == ["One.", "Two.", "Three."]


def test_no_stop_listening_in_speakers_mode():
    heard = []
    a, _, _, _ = make(mode="speakers", stop_recorder=lambda frames: heard.append(1))
    a.run_turn()
    finish(a)
    assert heard == []


def test_stop_after_interrupting_just_ends_the_turn():
    # "Hey Jarvis" cut the answer off, then "stop": silence Jarvis, don't pause the music.
    a, _, _, _ = make(transcript="stop")
    a._interrupted = True
    a.run_turn()
    finish(a)
    assert a.brain.heard == []


def test_plain_stop_turn_still_goes_to_brain():
    a, _, _, _ = make(transcript="stop")
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["stop"]  # "Hey Jarvis... stop" when nothing is playing: pause the music


# --- conversation: follow-ups without "Hey Jarvis" ------------------------------------

def replies(*answers):
    """A follow-up recorder that hears one utterance per answer given, then silence."""
    left = list(answers)
    return lambda frames: np.ones(1600, np.int16) if left and left.pop(0) else None


def test_follow_up_is_answered_without_wake_word():
    a, events, sounds, _ = make(followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "and tomorrow?"]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["what's the weather", "and tomorrow?"]
    assert a.speaker.spoken == ["Sunny, sir.", "Sunny, sir."]
    assert events == [("duck", 0.3), ("restore",)]  # music stays down for the whole conversation
    assert sounds.followup_tone.call_count == 2      # a cue each time Jarvis keeps listening
    assert a.state == "idle"


def test_silence_after_answer_ends_conversation():
    heard = []
    a, events, _, _ = make(followup_recorder=lambda frames: heard.append(1))
    a.run_turn()
    finish(a)
    assert heard == [1]
    assert a.brain.heard == ["what's the weather"]
    assert events[-1] == ("restore",)


def test_follow_up_window_is_ten_seconds():
    from jarvis import assistant
    assert assistant.FOLLOWUP_S == 10


def test_thanks_ends_conversation_quietly():
    a, _, _, _ = make(followup_recorder=replies(True, True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "Thanks, Jarvis.", "should not be heard"]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["what's the weather"]
    assert a.speaker.spoken == ["Sunny, sir."]


@pytest.mark.parametrize("said", ["Cancel that.", "Cancel.", "Okay, cancel that, Jarvis."])
def test_cancel_after_a_finished_answer_is_a_request_for_the_brain(said):
    # "Timer set for 10 minutes, sir." - "Cancel that.": the owner wants it undone, not the conversation ended.
    a, hub = with_hub(brain=FakeBrain(("Timer set for 10 minutes, sir.",)), followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["set a timer for 10 minutes", said]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["set a timer for 10 minutes", said]
    assert [c[1] for c in hub.calls if c[0] == "user"] == ["set a timer for 10 minutes", said]
    assert len(a.speaker.spoken) == 2  # and it is answered


@pytest.mark.parametrize("said", ["Never mind.", "Stop.", "That's all, thanks."])
def test_other_end_phrases_still_end_the_conversation(said):
    a, _, _, _ = make(followup_recorder=replies(True, True))
    a.transcriber.transcribe.side_effect = ["what's the weather", said, "should not be heard"]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["what's the weather"] and a.speaker.spoken == ["Sunny, sir."]


def test_cancel_while_jarvis_is_still_speaking_means_stop():
    speaker = FakeSpeaker(during=lambda sp: a.stop_event.wait(2))
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")),
                      stop_recorder=says_once(np.ones(1600, np.int16)))
    a.transcriber.transcribe.side_effect = ["what's the weather", "Cancel that."]
    a.run_turn()
    finish(a)
    assert speaker.spoken == ["One."] and a.brain.heard == ["what's the weather"]


def test_no_follow_up_after_silent_music_command():
    heard = []
    a, _, _, _ = make(brain=FakeBrain(()), followup_recorder=lambda frames: heard.append(1))
    a.run_turn()
    finish(a)
    assert heard == []


def test_no_follow_up_after_interrupted_answer():
    heard = []
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.")),
                      followup_recorder=lambda frames: heard.append(1))
    a.run_turn()
    assert heard == []
    assert a.wake_event.is_set()  # the "Hey Jarvis" that interrupted gets its own turn


def test_no_follow_up_after_voice_stop():
    heard = []
    speaker = FakeSpeaker(during=lambda sp: a.stop_event.wait(2))
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.")),
                      stop_recorder=says_once(np.ones(1600, np.int16)),
                      followup_recorder=lambda frames: heard.append(1))
    a.transcriber.transcribe.side_effect = ["what's the weather", "Stop."]
    a.run_turn()
    finish(a)
    assert heard == []


# --- tray: Mute mic and Pause Jarvis clicked during a conversation ------------------------

def test_mute_during_an_answer_means_no_listening_for_a_reply():
    heard = []
    speaker = FakeSpeaker(during=lambda sp: a.set_muted(True))
    a, _, sounds, _ = make(speaker=speaker, followup_recorder=lambda frames: heard.append(1))
    a.run_turn()
    finish(a)
    assert speaker.spoken == ["Sunny, sir."]  # the answer itself is still said
    assert heard == [] and not sounds.followup_tone.called
    assert a.state == "idle"


def test_mute_while_listening_for_a_reply_stops_at_once_and_drops_what_was_caught():
    def rec(frames):
        a.set_muted(True)  # clicked while the reply window is open and someone is talking
        for _ in frames:
            pass
        return np.ones(1600, np.int16)  # what had been caught when the frames stopped

    a, _, _, _ = make(followup_recorder=rec)
    a.transcriber.transcribe.side_effect = ["what's the weather", "should not be heard"]
    t = threading.Thread(target=a.run_turn, daemon=True)
    t.start()
    t.join(timeout=2)
    a.shutdown()  # (lets a turn that is still listening go)
    assert not t.is_alive()
    assert a.transcriber.transcribe.call_count == 1
    assert a.brain.heard == ["what's the weather"] and a.speaker.spoken == ["Sunny, sir."]


class FeedableMic(FakeMic):
    """A mic whose listeners can be handed frames."""

    def __init__(self):
        self.queues = []

    def subscribe(self):
        self.queues.append(queue.Queue())
        return self.queues[-1]


def test_muted_mic_does_not_hear_stop_while_answering():
    def hears_at_once(frames):  # like the real recorder: needs frames to hear anything
        for _ in frames:
            return np.ones(1600, np.int16)
        return None

    def mute_then_talk(sp):
        if len(sp.spoken) == 1:
            a.set_muted(True)
            assert wait_for(lambda: len(a.mic.queues) == 2)  # the request's listener, then the "stop" one
            a.mic.queues[-1].put(np.ones(1280, np.int16))
            assert wait_for(a.mic.queues[-1].empty)
            a.stop_event.wait(0.5)  # time for a "stop" to be made of it

    speaker = FakeSpeaker(during=mute_then_talk)
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")), stop_recorder=hears_at_once)
    a.mic = FeedableMic()
    a.transcriber.transcribe.side_effect = ["what's the weather", "Stop."]
    a.run_turn()
    finish(a)
    assert speaker.spoken == ["One.", "Two.", "Three."]
    assert a.transcriber.transcribe.call_count == 1


def test_pause_while_recording_drops_the_half_heard_request():
    a, events, _, _ = make(transcript="close chrome")
    a.recorder = lambda frames: (a.set_paused(True), list(frames), np.ones(1600, np.int16))[-1]
    a.run_turn()
    finish(a)
    a.transcriber.transcribe.assert_not_called()
    assert a.brain.heard == [] and a.speaker.spoken == []
    assert events == [("duck", 0.3), ("restore",)] and a.state == "idle"


def test_pause_while_transcribing_means_no_answer():
    a, _, _, _ = make()
    a.transcriber.transcribe.side_effect = lambda audio: (a.set_paused(True), "close chrome")[1]
    a.run_turn()
    finish(a)
    assert a.brain.heard == [] and a.speaker.spoken == []
    assert a.state == "idle"


def test_quit_while_recording_drops_the_half_heard_request():
    a, _, _, _ = make(transcript="close chrome")
    a.recorder = lambda frames: (a.shutdown(), list(frames), np.ones(1600, np.int16))[-1]
    a.run_turn()
    finish(a)
    a.transcriber.transcribe.assert_not_called()
    assert a.brain.heard == [] and a.speaker.spoken == []


# --- a microphone that stops delivering audio ---------------------------------------------

def run_in_thread(fn, a, seconds=2.0):
    """Run `fn` on a thread. True if it finished in time (a turn left hanging is let go afterwards)."""
    t = threading.Thread(target=fn, daemon=True)
    t.start()
    t.join(timeout=seconds)
    finished = not t.is_alive()
    if not finished:
        a.shutdown()
    return finished


def test_a_microphone_gone_quiet_ends_the_turn_instead_of_hanging(caplog):
    # The headset's link drops: no frames at all arrive. The recorder counts its timeouts in audio
    # received, so it would wait for ever, "listening", with the music down.
    from jarvis.audio.recorder import record_utterance
    a, events, _, _ = make()
    a.mic_timeout_s = 0.05
    a.recorder = lambda frames: record_utterance(frames, start_timeout_s=0.5, vad=lambda w: 0.0)
    assert run_in_thread(a.run_turn, a)
    finish(a)
    assert a.state == "idle" and events == [("duck", 0.3), ("restore",)]
    a.transcriber.transcribe.assert_not_called()
    assert a.speaker.spoken == []
    assert [r.levelname for r in caplog.records if "microphone" in r.getMessage()] == ["WARNING"]


def test_a_microphone_that_dies_mid_sentence_is_not_answered():
    def rec(frames):
        for _ in frames:
            pass
        return np.ones(1600, np.int16)  # what had been caught when the frames stopped

    a, events, _, _ = make()
    a.mic_timeout_s = 0.05
    a.recorder = rec
    assert run_in_thread(a.run_turn, a)
    finish(a)
    a.transcriber.transcribe.assert_not_called()
    assert a.brain.heard == [] and a.speaker.spoken == []
    assert a.state == "idle" and events[-1] == ("restore",)


def test_a_microphone_gone_quiet_ends_listening_after_an_announcement():
    def rec(frames):
        for _ in frames:
            pass
        return None

    a, events, _, _ = make(followup_recorder=rec)
    a.mic_timeout_s = 0.05
    a.announce(DUE)
    assert run_in_thread(a.run_announcement, a)
    finish(a)
    assert a.speaker.spoken == DUE
    assert a.state == "idle" and events == [("duck", 0.3), ("restore",)]


def test_listening_goes_on_for_as_long_as_frames_keep_coming():
    # The limit is on time WITHOUT audio, not on how long a request may take.
    got = []

    def rec(frames):
        for f in frames:
            got.append(f)
            if len(got) == 12:
                return np.ones(1600, np.int16)
        return None

    def feed():
        assert wait_for(lambda: a.mic.queues)
        for _ in range(12):
            threading.Event().wait(0.05)
            a.mic.queues[0].put(np.zeros(1280, np.int16))

    a, _, _, _ = make()
    a.mic = FeedableMic()
    a.mic_timeout_s = 0.5  # 12 frames, 50 ms apart: longer than this in all
    a.recorder = rec
    threading.Thread(target=feed, daemon=True).start()
    assert run_in_thread(a.run_turn, a, seconds=5)
    assert len(got) == 12 and a.brain.heard == ["what's the weather"]


def test_microphone_timeout_is_a_few_seconds():
    from jarvis import assistant
    assert 2 <= assistant.MIC_TIMEOUT_S <= 5
    a, _, _, _ = make()
    assert a.mic_timeout_s == assistant.MIC_TIMEOUT_S


def test_follow_up_answer_can_be_stopped_by_voice():
    seen = []

    class B(FakeBrain):
        def respond(self, text, stop=None, result=None):
            seen.append(stop)
            yield from super().respond(text, stop, result)

    a, _, _, _ = make(brain=B(), followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "and tomorrow?"]
    a.run_turn()
    assert len(seen) == 2 and seen[0] is not seen[1]  # each answer gets a fresh stop event


# --- interface: publishing to the hub --------------------------------------------------

class FakeHub:
    def __init__(self):
        self.calls, self.replies = [], []

    def state(self, name):
        self.calls.append(("state", name))

    def user(self, text, source):
        self.calls.append(("user", text, source))
        return "u1"

    def reply(self, text, links, done, reply_id=None, unasked=False):
        self.calls.append(("reply", text, done))
        self.replies.append((text, links, done))
        return reply_id or "r1"

    def publish(self, event):
        self.calls.append(("publish", event["type"]))


def with_hub(**kw):
    a, events, sounds, wake = make(**kw)
    a.hub = FakeHub()
    return a, a.hub


def test_hub_gets_transcript_reply_and_states():
    a, hub = with_hub(brain=FakeBrain(("Sunny.", "Warm, sir.")))
    a.run_turn()
    finish(a)
    assert hub.calls[0] == ("state", "listening")
    assert ("user", "what's the weather", "voice") in hub.calls
    assert ("state", "thinking") in hub.calls and ("state", "speaking") in hub.calls
    assert hub.replies[-1] == ("Sunny. Warm, sir.", [], True)
    assert ("reply", "Sunny.", False) in hub.calls  # streamed as it is spoken
    assert hub.calls[-1] == ("state", "idle")


def test_reply_carries_brain_links():
    brain = FakeBrain(("Verstappen won.",))
    brain.last_links = [{"title": "BBC", "url": "https://bbc.co.uk", "kind": "web"}]
    a, hub = with_hub(brain=brain)
    a.run_turn()
    assert hub.replies[-1][1] == brain.last_links


def test_silent_music_reply_uses_silent_text():
    brain = FakeBrain(())
    brain.last_silent_text = "Paused"
    a, hub = with_hub(brain=brain)
    a.run_turn()
    assert hub.replies[-1] == ("Paused", [], True)


def test_follow_up_also_posted():
    a, hub = with_hub(followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "and tomorrow?"]
    a.run_turn()
    assert [c for c in hub.calls if c[0] == "user"] == [("user", "what's the weather", "voice"),
                                                       ("user", "and tomorrow?", "voice")]


def test_stop_and_end_phrases_not_posted():
    a, hub = with_hub(transcript="stop")
    a._interrupted = True
    a.run_turn()
    assert not [c for c in hub.calls if c[0] == "user"]
    a, hub = with_hub(followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "thanks"]
    a.run_turn()
    assert [c[1] for c in hub.calls if c[0] == "user"] == ["what's the weather"]


def test_interrupted_reply_still_finalised():
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, hub = with_hub(speaker=speaker, brain=FakeBrain(("One.", "Two.", "Three.")))
    a.run_turn()
    assert hub.replies[-1][2] is True and hub.replies[-1][0].startswith("One.")


def test_failed_turn_posts_apology():
    a, hub = with_hub(brain=FakeBrain(exc=RuntimeError("boom")))
    a.run_turn()
    assert hub.replies[-1][0] == APOLOGY


def test_level_publisher_throttles_but_always_sends_zero():
    from jarvis.assistant import _level_publisher
    hub = MagicMock()
    pub = _level_publisher(hub, every_s=10)
    pub(0.5)
    pub(0.6)   # too soon: dropped
    pub(0.0)   # silence always goes through
    assert [c.args[0]["level"] for c in hub.publish.call_args_list] == [0.5, 0.0]


def test_audio_mode_change_mid_answer_still_reenables_wake():
    # Review fix: speakers -> headset while talking must not leave the wake word off for good.
    from dataclasses import replace

    def switch(sp):
        a.config = replace(a.config, audio_mode="headset")

    speaker = FakeSpeaker(during=switch)
    a, _, _, wake = make(mode="speakers", speaker=speaker)
    a.run_turn()
    assert wake.set_enabled.call_args_list[-1].args == (True,)


def test_reply_uses_this_turns_result_not_shared_state():
    # Review fix: another turn may reset brain.last_links before we read them; respond() fills `result`.
    class B(FakeBrain):
        def respond(self, text, stop=None, result=None):
            yield "Verstappen won."
            if result is not None:
                result["links"] = [{"title": "BBC", "url": "https://bbc.co.uk", "kind": "web"}]
            self.last_links = []  # what a queued turn would do to the shared attribute

    a, hub = with_hub(brain=B())
    a.run_turn()
    assert hub.replies[-1][1] == [{"title": "BBC", "url": "https://bbc.co.uk", "kind": "web"}]


def test_interface_wires_voice_switching_even_if_server_fails(tmp_path, monkeypatch):
    import jarvis.web.server as server
    from jarvis.assistant import start_interface
    monkeypatch.setattr(server, "AllowedHosts", MagicMock())
    monkeypatch.setattr(server, "create_app", MagicMock())
    monkeypatch.setattr(server, "start_server", MagicMock(side_effect=OSError("port in use")))
    brain = MagicMock(on_switch=None, config=Config(), ollama=MagicMock())
    assert start_interface(Config(), tmp_path / "config.toml", MagicMock(), brain, None,
                           MagicMock(), MagicMock(), MagicMock()) is None
    assert brain.on_switch("local") == "Local mode, sir."
    brain.ollama.ensure.assert_called_once_with("qwen3:14b")


# --- reminders: speaking up when something is due --------------------------------------------------
DUE = ["Sir, your timer for 10 minutes is done."]


def test_announcement_is_shown_at_once_and_spoken_when_idle():
    heard = []
    a, events, sounds, _ = make(followup_recorder=lambda frames: heard.append(1))
    a.hub = FakeHub()
    a.announce(DUE)
    assert a.hub.replies == [(DUE[0], [], True)] and a.speaker.spoken == []  # shown before it is said
    a.run_announcement()
    finish(a)
    assert a.speaker.spoken == DUE
    sounds.reminder_tone.assert_called_once()
    assert events == [("duck", 0.3), ("restore",)]
    assert heard == [1]  # then listens for "snooze" or "thanks" like after an answer
    assert a.state == "idle" and a.brain.heard == []


def test_what_was_announced_is_passed_to_the_brain_for_a_reply():
    a, _, _, _ = make()
    a.announce(["Sir, your pasta timer is done.", "And a reminder: call mum."])
    a.run_announcement()
    assert a.brain.said == ["Sir, your pasta timer is done. And a reminder: call mum."]


def test_nothing_due_nothing_said():
    a, events, sounds, _ = make()
    a.run_announcement()
    assert a.speaker.spoken == [] and events == [] and not sounds.reminder_tone.called


def test_reply_after_announcement_is_answered():
    a, _, _, _ = make(followup_recorder=replies(True))
    a.transcriber.transcribe.return_value = "snooze"
    a.announce(DUE)
    a.run_announcement()
    finish(a)
    assert a.brain.heard == ["snooze"] and a.speaker.spoken == [*DUE, "Sunny, sir."]


def test_due_during_an_answer_is_said_after_it_before_listening_again():
    order = []

    class B(FakeBrain):
        def respond(self, text, stop=None, result=None):
            a.announce(DUE)  # comes due while Jarvis is thinking
            yield from super().respond(text, stop, result)

    a, _, sounds, _ = make(brain=B(), followup_recorder=lambda frames: order.append("listen"))
    sounds.reminder_tone.side_effect = lambda: order.append("tone")
    a.run_turn()
    finish(a)
    assert a.speaker.spoken == ["Sunny, sir.", *DUE]
    assert order == ["tone", "listen"]


def test_run_loop_speaks_what_is_due_when_idle():
    a, _, _, _ = make()
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    a.announce(DUE)
    for _ in range(100):
        if a.speaker.spoken:
            break
        threading.Event().wait(0.02)
    a.shutdown()
    t.join(timeout=2)
    assert a.speaker.spoken == DUE


def test_paused_holds_announcements_until_resumed():
    a, _, _, _ = make()
    a.set_paused(True)
    t = threading.Thread(target=a.run, daemon=True)
    t.start()
    a.announce(DUE)
    threading.Event().wait(0.5)
    assert a.speaker.spoken == []
    a.set_paused(False)
    for _ in range(100):
        if a.speaker.spoken:
            break
        threading.Event().wait(0.02)
    a.shutdown()
    t.join(timeout=2)
    assert a.speaker.spoken == DUE


def test_pause_during_an_announcement_keeps_the_rest_for_later():
    lines = ["Sir, your pasta timer is done.", "And a reminder: call mum."]
    heard = []
    speaker = FakeSpeaker(during=lambda sp: a.set_paused(True) if len(sp.spoken) == 1 else None)
    a, _, _, _ = make(speaker=speaker, followup_recorder=lambda frames: heard.append(1))
    a.announce(lines)
    a.run_announcement()
    assert speaker.spoken == lines[:1] and heard == []
    a.set_paused(False)
    a.run_announcement()
    assert speaker.spoken == [lines[0], *lines]  # said again in full after the pause


def test_watch_reminders_leaves_items_saved_while_paused(tmp_path):
    import time as _t

    from jarvis.assistant import watch_reminders
    from jarvis.reminders import Reminders
    clock = [_t.time()]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    a, _, _, _ = make()
    a.set_paused(True)
    clock[0] += 61
    watch_reminders(r, a, every_s=0.01)
    try:
        _t.sleep(0.1)
        assert a._due == [] and [i.text for i in Reminders(tmp_path / "r.json").items()] == ["pasta"]
        a.set_paused(False)
        for _ in range(200):
            if a._due:
                break
            _t.sleep(0.01)
        assert a._due == ["Sir, your pasta timer is done."]
    finally:
        r.stop()


def test_muted_mic_still_says_it_but_does_not_listen():
    heard = []
    a, _, _, _ = make(followup_recorder=lambda frames: heard.append(1))
    a.set_muted(True)
    a.announce(DUE)
    a.run_announcement()
    assert a.speaker.spoken == DUE and heard == []


def test_wake_word_interrupts_an_announcement_in_headset_mode():
    heard = []
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, _, _, _ = make(speaker=speaker, followup_recorder=lambda frames: heard.append(1))
    a.announce(["Sir, your pasta timer is done.", "And a reminder: call mum."])
    a.run_announcement()
    assert speaker.spoken == ["Sir, your pasta timer is done."]
    assert a.wake_event.is_set() and heard == []


def test_barge_in_on_an_announcement_leaves_the_music_down_for_the_turn_that_follows():
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, events, _, _ = make(speaker=speaker)
    a.announce(DUE)
    a.run_announcement()
    finish(a)
    assert a.wake_event.is_set()
    assert events == [("duck", 0.3)]  # no restore: the turn that follows does it


def test_speakers_mode_turns_wake_off_while_announcing():
    a, _, _, wake = make(mode="speakers")
    a.announce(DUE)
    a.run_announcement()
    wake.set_enabled.assert_any_call(False)
    assert wake.set_enabled.call_args_list[-1].args == (True,)


def test_several_announcements_are_said_together():
    a, _, sounds, _ = make()
    a.announce(["Sir, your pasta timer is done."])
    a.announce(["Sir, a reminder: call mum."])
    a.run_announcement()
    assert a.speaker.spoken == ["Sir, your pasta timer is done.", "Sir, a reminder: call mum."]
    sounds.reminder_tone.assert_called_once()


def test_watch_reminders_hands_due_items_to_the_voice_loop(tmp_path):
    import time as _t

    from jarvis.assistant import watch_reminders
    from jarvis.reminders import Reminders
    clock = [_t.time()]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    a, _, _, _ = make()
    clock[0] += 61
    watch_reminders(r, a, every_s=0.01)
    try:
        for _ in range(200):
            if a._due:
                break
            _t.sleep(0.01)
        assert a._due == ["Sir, your pasta timer is done."]
    finally:
        r.stop()


def test_watch_reminders_tells_the_phone_notifier_after_the_announcement(tmp_path):
    import time as _t

    from jarvis.assistant import watch_reminders
    from jarvis.reminders import Reminders
    clock = [_t.time()]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    a, _, _, _ = make()
    order = []
    a.announce = lambda lines: order.append("said")

    class Notifier:
        def due(self, items):
            order.append("phone")

        def held(self, items):
            order.append("held")

    clock[0] += 61
    watch_reminders(r, a, every_s=0.01, notifier=Notifier())
    try:
        for _ in range(200):
            if len(order) >= 2:
                break
            _t.sleep(0.01)
    finally:
        r.stop()
    assert order == ["said", "phone"]


def test_watch_reminders_tells_the_notifier_about_items_held_by_a_pause(tmp_path):
    import time as _t

    from jarvis.assistant import watch_reminders
    from jarvis.reminders import Reminders
    clock = [_t.time()]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    a, _, _, _ = make()
    a.set_paused(True)
    held = []
    notifier = type("N", (), {"due": lambda s, i: None, "held": lambda s, items: held.append(items)})()
    clock[0] += 61
    watch_reminders(r, a, every_s=0.01, notifier=notifier)
    try:
        for _ in range(200):
            if held:
                break
            _t.sleep(0.01)
    finally:
        r.stop()
    assert [i.text for i in held[0]] == ["pasta"] and a._due == []


def test_assistant_says_whether_it_is_muted():
    a, _, _, _ = make()
    assert a.muted is False
    a.set_muted(True)
    assert a.muted is True


def test_phone_notifier_for_the_voice_app_follows_the_live_setting():
    from types import SimpleNamespace

    from jarvis.assistant import phone_notifier
    sent = []
    a, _, _, _ = make()
    a.config = SimpleNamespace(phone_reminders="always")
    n = phone_notifier(SimpleNamespace(send=lambda t, b: sent.append(b)), a, lambda: 0.0)
    n.background = False
    from jarvis.reminders import Item
    n.due([Item("x", "reminder", "call mum", 1.0)])
    a.config = SimpleNamespace(phone_reminders="off")  # changed in the drawer meanwhile
    n.due([Item("y", "reminder", "call dad", 1.0)])
    assert sent == ["Reminder: call mum"]


def test_watch_mornings_gives_the_briefing_when_you_sit_down(tmp_path, monkeypatch):
    import time as _t
    from datetime import datetime
    from types import SimpleNamespace

    from jarvis import briefing
    from jarvis.assistant import watch_mornings
    asked = []
    monkeypatch.setattr(briefing, "today",
                        lambda config, reminders, calendar: asked.append((config, reminders, calendar))
                        or ["Good morning, sir."])
    a, _, _, _ = make()
    brain = SimpleNamespace(ctx=SimpleNamespace(config=a.config, reminders="the reminders",
                                                calendar="the calendar"))
    m = watch_mornings(tmp_path / "briefing.json", brain, a, idle_seconds=lambda: 2.0,
                       clock=lambda: datetime(2026, 12, 5, 8, 0), every_s=0.01)
    try:
        for _ in range(200):
            if a._due:
                break
            _t.sleep(0.01)
        _t.sleep(0.05)  # it ticks again: still once
        assert a._due == ["Good morning, sir."] and asked == [(a.config, "the reminders", "the calendar")]
        assert brain.ctx.mornings is m  # the tool marks an asked-for briefing as today's
    finally:
        m.stop()


# --- calendar: "no" to "Remove ..., sir?" -----------------------------------------------------
@pytest.mark.parametrize("mode", ["headset", "speakers"])
def test_an_end_phrase_with_a_removal_pending_says_kept_it(mode):
    a, _, _, wake = make(mode=mode, followup_recorder=replies(True, True))
    a.brain.pending = True
    a.transcriber.transcribe.side_effect = ["remove the presentation", "No thanks.", "should not be heard"]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["remove the presentation"]
    assert a.speaker.spoken == ["Sunny, sir.", "Kept it, sir."]
    assert a.brain.pending is False


QUESTION = "Remove presentation at 6 pm on Monday, sir?"


def test_stop_during_a_removal_question_drops_the_removal_silently():
    # Cut off, the question was never put: a "yes" to something else later must not remove the event.
    speaker = FakeSpeaker(during=lambda sp: a.stop_event.wait(2))
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain((QUESTION,)),
                      stop_recorder=says_once(np.ones(1600, np.int16)))
    a.brain.pending = True
    a.transcriber.transcribe.side_effect = ["remove the presentation", "Stop."]
    a.run_turn()
    finish(a)
    assert a.brain.pending is False
    assert speaker.spoken == [QUESTION]  # and no "Kept it, sir."


def test_barge_in_during_a_removal_question_drops_the_removal_silently():
    speaker = FakeSpeaker(during=lambda sp: a.on_wake())
    a, _, _, _ = make(speaker=speaker, brain=FakeBrain((QUESTION,)))
    a.brain.pending = True
    a.run_turn()
    finish(a)
    assert a.brain.pending is False
    assert speaker.spoken == [QUESTION] and a.wake_event.is_set()


def test_a_removal_question_heard_out_is_still_open_when_the_reply_comes():
    seen = []

    class B(FakeBrain):
        def respond(self, text, stop=None, result=None):
            seen.append((text, self.pending))
            yield from super().respond(text, stop, result)

    a, _, _, _ = make(brain=B((QUESTION,)), followup_recorder=replies(True))
    a.brain.pending = True
    a.transcriber.transcribe.side_effect = ["remove the presentation", "Yes."]
    a.run_turn()
    finish(a)
    assert seen == [("remove the presentation", True), ("Yes.", True)]


def test_cancel_with_a_removal_pending_is_a_no_to_the_question():
    a, _, _, _ = make(brain=FakeBrain((QUESTION,)), followup_recorder=replies(True, True))
    a.brain.pending = True
    a.transcriber.transcribe.side_effect = ["remove the presentation", "Cancel that.", "should not be heard"]
    a.run_turn()
    finish(a)
    assert a.brain.heard == ["remove the presentation"]
    assert a.speaker.spoken == [QUESTION, "Kept it, sir."] and a.brain.pending is False


def test_an_end_phrase_with_nothing_pending_says_nothing():
    a, _, _, _ = make(followup_recorder=replies(True))
    a.transcriber.transcribe.side_effect = ["what's the weather", "no"]
    a.run_turn()
    finish(a)
    assert a.speaker.spoken == ["Sunny, sir."]


def test_a_pending_removal_is_dropped_when_speaking_fails():
    class BrokenSpeaker:
        def speak(self, sentences, stop):
            next(iter(sentences))
            raise RuntimeError("playback error")

    brain = FakeBrain(("Remove the dentist, sir?",))
    brain.pending = True
    a, _, _, _ = make(speaker=BrokenSpeaker(), brain=brain)
    with pytest.raises(RuntimeError):
        a._answer("remove the dentist")
    assert brain.pending is False


def test_watch_games_switches_temporarily_and_hears_the_owner():
    import time
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from jarvis.assistant import watch_games

    service = MagicMock()
    service.config = SimpleNamespace(brain_mode="local", game_mode=True, game_processes=[])
    service.chats.private_open.return_value = False
    mode = watch_games(service, running=lambda: ["g.exe"], every_s=0.01)
    try:
        deadline = time.time() + 2
        while not service.switch_brain.called and time.time() < deadline:
            time.sleep(0.01)
        service.switch_brain.assert_called_with("api", temporary=True)
        assert callable(service.on_owner_switch)
        assert service.brain.playing == mode.playing  # the brain's prompt names the running game
    finally:
        mode.stop()  # the daemon thread must not outlive the test


def test_a_push_service_that_cannot_start_does_not_stop_jarvis(monkeypatch, tmp_path, caplog):
    import jarvis.push
    from jarvis.assistant import make_push

    def broken(data_dir):
        raise OSError("disk says no")

    monkeypatch.setattr(jarvis.push, "PushService", broken)
    with caplog.at_level("WARNING"):
        assert make_push(tmp_path) is None
    assert "phone reminders" in caplog.text


def test_make_push_gives_the_service_when_it_starts(tmp_path):
    from jarvis.assistant import make_push

    assert make_push(tmp_path).public_key()


# --- projects: the hub shows the open project's log from the start -----------------------------------------------

def test_app_start_opens_a_new_general_chat_with_the_project_closed(tmp_path):
    import json

    from jarvis.assistant import open_chats
    from jarvis.projects import Projects
    store = Projects(tmp_path); store.open("boat")
    (tmp_path / "history.jsonl").write_text(
        json.dumps({"id": "a", "role": "user", "text": "old", "time": 1}) + "\n", "utf-8")
    chats = open_chats(Config(data_dir=tmp_path), Projects(tmp_path))
    assert chats.current().project is None and not chats.current().saved
    assert not (tmp_path / "open_project.json").exists() and len(chats.listing()["items"]) >= 1


def test_open_hub_shows_the_new_chat_and_follows_switches(tmp_path):
    from jarvis.assistant import open_chats, open_hub
    from jarvis.projects import Projects
    chats = open_chats(Config(data_dir=tmp_path), Projects(tmp_path))
    hub = open_hub(Config(data_dir=tmp_path), chats)
    assert hub.chat == chats.current().id and hub.path == chats.history_path(chats.current().id)
    chats.start_new(None)
    assert hub.chat == chats.current().id


def test_a_voice_new_chat_phrase_starts_a_chat_says_it_and_shows_no_lines(tmp_path):
    from jarvis.chats import NEW_CHAT_SAID, Chats
    spoken = FakeSpeaker()
    a, _, _, _ = make(transcript="start a new chat", speaker=spoken)
    chats = Chats(tmp_path); chats.before_user("earlier")
    first = chats.current().id
    a.chats = chats
    published = []
    a._publish = lambda method, *args, **kw: published.append(method) if method in ("user", "reply") else None
    a.run_turn()
    assert chats.current().id != first and NEW_CHAT_SAID in spoken.spoken
    assert not published and a.brain.heard == []


def test_a_voice_question_three_hours_later_goes_into_a_new_chat(tmp_path):
    from jarvis.chats import QUIET_NEW_CHAT_S, Chats
    now = [1_800_000_000.0]
    a, _, _, _ = make()
    chats = Chats(tmp_path, clock=lambda: now[0]); chats.before_user("one")
    chats.add_exchange(chats.current().id, "one", "1.")
    first = chats.current().id
    now[0] += QUIET_NEW_CHAT_S + 5
    a.chats = chats
    a.run_turn()
    assert chats.current().id != first and a.brain.heard == ["what's the weather"]


def test_start_interface_gives_the_service_the_store_before_the_brain_exists(tmp_path, monkeypatch):
    import jarvis.web.server as server
    from jarvis.assistant import start_interface
    from jarvis.projects import Projects
    monkeypatch.setattr(server, "AllowedHosts", MagicMock())
    monkeypatch.setattr(server, "create_app", MagicMock())
    monkeypatch.setattr(server, "start_server", MagicMock())
    monkeypatch.setattr(server, "keep_refreshing", MagicMock())
    store = Projects(tmp_path); store.open("boat")
    assistant = MagicMock()
    start_interface(Config(data_dir=tmp_path), tmp_path / "config.toml", MagicMock(), None, None, assistant,
                    MagicMock(), MagicMock(), projects=store)
    assert assistant.service.project_store is store and assistant.service.projects()["open"] == "boat"
    assert assistant.service.project_tools is None and assistant.service.starting
