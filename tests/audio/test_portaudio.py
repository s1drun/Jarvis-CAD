"""PortAudio's global state (sd.play's stream, the restart) is touched by one thread at a time. A fake sounddevice
stands in throughout: no real sound system, no real device."""

import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis.audio import mic as mic_mod
from jarvis.audio import sounds
from jarvis.audio.tts import SoundDevicePlayer


class FakeSD:
    """Just enough of sounddevice 0.5.6: a reference-counted PortAudio, sd.play's last stream, events in order."""

    def __init__(self):
        self._initialized = 1  # import sounddevice initialises PortAudio once
        self._last_callback = None
        self.events: list[str] = []
        self.hold_in = None  # "play", "stop" or "terminate": that step waits for `release`
        self.entered, self.release = threading.Event(), threading.Event()
        self.fail_init = 0

    def _hold(self, step):
        if self.hold_in == step:
            self.entered.set()
            assert self.release.wait(5)

    def play(self, data, samplerate):
        self.events.append("play-start")
        self.stop()
        self._hold("play")  # between opening the new stream and setting _last_callback
        self._last_callback = SimpleNamespace(stream=SimpleNamespace(active=True))
        self.events.append("play-end")

    def stop(self):
        self._hold("stop")
        if self._last_callback:
            self._last_callback.stream.active = False

    def get_stream(self):
        if self._last_callback:
            return self._last_callback.stream
        raise RuntimeError("play()/rec()/playrec() was not called yet")

    def _terminate(self):
        if self._initialized == 0:
            raise RuntimeError("Error terminating PortAudio: PortAudio not initialized")
        self._hold("terminate")
        self._initialized -= 1
        self.events.append("terminate")

    def _initialize(self):
        if self.fail_init:
            self.fail_init -= 1
            raise RuntimeError("Error initializing PortAudio")
        self._initialized += 1
        self.events.append("initialize")


@pytest.fixture
def sd(monkeypatch):
    fake = FakeSD()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    return fake


def _speech():
    SoundDevicePlayer().play(np.zeros(2400, dtype=np.float32), 24_000)


def _chime():
    sounds._play(sounds.chime_wave())


@pytest.mark.parametrize("play", [_speech, _chime], ids=["speech", "chime"])
def test_a_restart_waits_for_a_play_under_way_and_then_leaves_the_sound_alone(sd, play):
    sd.hold_in = "play"
    player = threading.Thread(target=play, daemon=True)
    player.start()
    assert sd.entered.wait(5)  # inside sd.play: the new stream is open, _last_callback not yet set
    result = []
    restart = threading.Thread(target=lambda: result.append(mic_mod._reinit_portaudio()), daemon=True)
    restart.start()
    restart.join(0.3)
    assert restart.is_alive()  # it waits: it must not free the stream sd.play is about to start
    assert "terminate" not in sd.events
    sd.release.set()
    player.join(5)
    restart.join(5)
    assert result == [False]  # the sound now plays: the restart is skipped, nothing is cut off
    assert sd.events == ["play-start", "play-end"]


@pytest.mark.parametrize("step", [_speech, _chime, lambda: SoundDevicePlayer().stop()],
                         ids=["speech", "chime", "stop"])
def test_sound_waits_for_a_restart_under_way(sd, step):
    sd.hold_in = "terminate"
    restart = threading.Thread(target=mic_mod._reinit_portaudio, daemon=True)
    restart.start()
    assert sd.entered.wait(5)
    other = threading.Thread(target=step, daemon=True)
    other.start()
    other.join(0.3)
    assert other.is_alive()  # never on a half-restarted PortAudio
    sd.release.set()
    restart.join(5)
    other.join(5)
    assert sd.events[:2] == ["terminate", "initialize"]


def test_a_restart_with_nothing_playing_restarts_and_forgets_the_dead_stream(sd):
    sd._last_callback = SimpleNamespace(stream=SimpleNamespace(active=False))  # a chime that has finished
    assert mic_mod._reinit_portaudio() is True
    assert sd.events == ["terminate", "initialize"]
    assert sd._initialized == 1 and sd._last_callback is None


def test_a_failed_initialise_is_recovered_by_a_later_restart(sd):
    sd.fail_init = 1
    with pytest.raises(RuntimeError, match="initializing"):
        mic_mod._reinit_portaudio()
    assert sd._initialized == 0 and sd._last_callback is None  # PortAudio is down now
    assert mic_mod._reinit_portaudio() is True  # only initialised: terminating it again would fail
    assert sd._initialized == 1
    assert sd.events == ["terminate", "initialize"]
