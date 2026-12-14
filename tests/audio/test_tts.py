import threading

import numpy as np

from jarvis.audio.tts import Speaker


class FakePlayer:
    def __init__(self, on_play=None):
        self.played, self.stopped, self.on_play = [], 0, on_play

    def play(self, audio, sample_rate):
        self.played.append(audio)
        if self.on_play:
            self.on_play(len(self.played))

    def is_playing(self):
        return False

    def stop(self):
        self.stopped += 1


def fake_synth(text):
    return np.full(10, len(text), dtype=np.float32)


def test_speak_calls_play_per_sentence():
    player = FakePlayer()
    sp = Speaker("bm_daniel", synth=fake_synth, player=player)
    assert sp.speak(["Hello sir.", "All good."], threading.Event()) is True
    assert [int(a[0]) for a in player.played] == [len("Hello sir."), len("All good.")]


def test_speak_interrupt_returns_false():
    stop = threading.Event()
    player = FakePlayer(on_play=lambda n: stop.set() if n == 1 else None)
    sp = Speaker("bm_daniel", synth=fake_synth, player=player)
    assert sp.speak(["One.", "Two.", "Three."], stop) is False
    assert len(player.played) == 1
    assert player.stopped >= 1


def test_speak_pulls_sentences_lazily_from_generator():
    pulled = []

    def gen():
        for s in ["A.", "B."]:
            pulled.append(s)
            yield s

    sp = Speaker("bm_daniel", synth=fake_synth, player=FakePlayer())
    assert sp.speak(gen(), threading.Event()) is True
    assert pulled == ["A.", "B."]


def test_speak_survives_generator_error():
    def gen():
        yield "Fine."
        raise RuntimeError("brain exploded")

    player = FakePlayer()
    sp = Speaker("bm_daniel", synth=fake_synth, player=player)
    try:
        sp.speak(gen(), threading.Event())
        raised = False
    except RuntimeError:
        raised = True
    assert raised  # the error reaches the caller (assistant speaks its apology)
    assert len(player.played) == 1


import pytest  # noqa: E402


@pytest.mark.slow
def test_kokoro_daniel_synthesizes_speech():
    from jarvis.audio.tts import kokoro_synth

    audio = kokoro_synth("bm_daniel")("Good evening, sir.")
    assert audio.dtype == np.float32 and 0.5 < len(audio) / 24_000 < 5


def test_interrupt_closes_sentence_generator():
    closed = []

    def gen():
        try:
            yield "One."
            yield "Two."
        finally:
            closed.append(True)

    stop = threading.Event()
    player = FakePlayer(on_play=lambda n: stop.set())
    Speaker("bm_daniel", synth=fake_synth, player=player).speak(gen(), stop)
    for _ in range(50):
        if closed:
            break
        threading.Event().wait(0.02)
    assert closed == [True]


class BrokenPlayer(FakePlayer):
    """The sound output is gone (the headset switched off): play() raises."""

    def play(self, audio, sample_rate):
        raise OSError("no output device")


def tts_threads():
    return {t for t in threading.enumerate() if t.name == "tts" and t.is_alive()}


@pytest.mark.parametrize("count", [3, 6])
def test_playback_error_ends_the_producer_and_lets_go_of_the_sentences(count, caplog):
    # The sentences come from the brain, which holds its lock until they are closed: a producer thread
    # left running after the error would keep every later question waiting on "thinking".
    lock = threading.Lock()

    def gen():
        with lock:
            for i in range(count):
                yield f"Sentence {i}."

    before = tts_threads()
    sp = Speaker("bm_daniel", synth=fake_synth, player=BrokenPlayer())
    with pytest.raises(OSError):
        sp.speak(gen(), threading.Event())
    for _ in range(50):
        if not lock.locked() and tts_threads() <= before:
            break
        threading.Event().wait(0.02)
    assert not lock.locked()
    assert tts_threads() <= before  # the producer thread has finished
    assert "playback failed" in caplog.text


def test_synthesis_error_ends_the_producer_and_lets_go_of_the_sentences():
    lock = threading.Lock()

    def gen():
        with lock:
            for i in range(6):
                yield f"Sentence {i}."

    def synth(text):
        if text == "Sentence 1.":
            raise RuntimeError("kokoro fell over")
        return fake_synth(text)

    before = tts_threads()
    player = FakePlayer()
    with pytest.raises(RuntimeError):
        Speaker("bm_daniel", synth=synth, player=player).speak(gen(), threading.Event())
    for _ in range(50):
        if not lock.locked() and tts_threads() <= before:
            break
        threading.Event().wait(0.02)
    assert not lock.locked()
    assert tts_threads() <= before
    assert len(player.played) == 1


# --- interface: live voice switch and speaking level ---------------------------------

def test_set_voice_used_for_next_sentence(monkeypatch):
    import jarvis.audio.tts as tts
    used = []

    def fake_kokoro(get_voice, device="cuda"):
        return lambda text: (used.append(get_voice()), np.zeros(10, np.float32))[1]

    monkeypatch.setattr(tts, "kokoro_synth", fake_kokoro)
    sp = Speaker("bm_daniel", player=FakePlayer())
    sp.speak(["One."], threading.Event())
    sp.set_voice("bm_george")
    sp.speak(["Two."], threading.Event())
    assert used == ["bm_daniel", "bm_george"]


class PlayingPlayer(FakePlayer):
    """Reports 'playing' for a few polls after each play()."""

    def __init__(self, polls=4):
        super().__init__()
        self.polls, self.left = polls, 0

    def play(self, audio, sample_rate):
        super().play(audio, sample_rate)
        self.left = self.polls

    def is_playing(self):
        self.left -= 1
        return self.left >= 0


def loud_synth(text):
    return np.full(24_000, 0.5, dtype=np.float32)  # one second at half scale


def test_levels_reported_and_zero_at_end():
    levels = []
    sp = Speaker("bm_daniel", synth=loud_synth, player=PlayingPlayer(), on_level=levels.append)
    assert sp.speak(["Hello."], threading.Event())
    assert len(levels) >= 2
    assert all(0.0 <= v <= 1.0 for v in levels)
    assert max(levels) > 0.5 and levels[-1] == 0.0


def test_level_zero_when_stopped():
    levels, stop = [], threading.Event()
    player = PlayingPlayer(polls=50)
    sp = Speaker("bm_daniel", synth=loud_synth, player=player, on_level=lambda v: (levels.append(v), stop.set()))
    assert not sp.speak(["Hello."], stop)
    assert levels[-1] == 0.0


def test_level_callback_errors_ignored():
    def boom(v):
        raise RuntimeError("page gone")

    sp = Speaker("bm_daniel", synth=loud_synth, player=PlayingPlayer(), on_level=boom)
    assert sp.speak(["Hello."], threading.Event())


# --- GPU voice with CPU fallback, and the timing log -----------------------------------

class _FakeKokoro:
    """Stands in for kokoro.KPipeline: records the device; fails on cuda when told to."""
    devices: list = []
    fail_cuda = False

    def __init__(self, lang_code, device):
        _FakeKokoro.devices.append(device)
        if device == "cuda" and _FakeKokoro.fail_cuda:
            raise RuntimeError("CUDA out of memory")

    def __call__(self, text, voice):
        yield None, None, np.zeros(5, np.float32)


def _fake_kokoro_module(monkeypatch, fail_cuda):
    import sys
    import types
    _FakeKokoro.devices, _FakeKokoro.fail_cuda = [], fail_cuda
    monkeypatch.setitem(sys.modules, "kokoro", types.SimpleNamespace(KPipeline=_FakeKokoro))


def test_kokoro_uses_the_asked_device(monkeypatch):
    from jarvis.audio.tts import kokoro_synth
    _fake_kokoro_module(monkeypatch, fail_cuda=False)
    kokoro_synth("bm_daniel", "cuda")("Hi.")
    kokoro_synth("bm_daniel", "cpu")("Hi.")
    assert _FakeKokoro.devices == ["cuda", "cpu"]


def test_kokoro_falls_back_to_cpu_when_cuda_fails(monkeypatch, caplog):
    from jarvis.audio.tts import kokoro_synth
    _fake_kokoro_module(monkeypatch, fail_cuda=True)
    with caplog.at_level("WARNING"):
        synth = kokoro_synth("bm_daniel", "cuda")
    assert _FakeKokoro.devices == ["cuda", "cpu"]
    assert len(synth("Hi.")) == 5
    assert "CPU" in caplog.text


def test_speaker_passes_its_tts_device(monkeypatch):
    import jarvis.audio.tts as tts
    seen = []
    monkeypatch.setattr(tts, "kokoro_synth", lambda voice, device="cuda": (seen.append(device), fake_synth)[1])
    Speaker("bm_daniel", player=FakePlayer(), device="cpu").load()
    assert seen == ["cpu"]


def test_speak_logs_time_to_first_audio(caplog):
    with caplog.at_level("INFO", logger="jarvis.audio.tts"):
        Speaker("bm_daniel", synth=fake_synth, player=FakePlayer()).speak(["One.", "Two."], threading.Event())
    lines = [r.getMessage() for r in caplog.records if "first audio after" in r.getMessage()]
    assert len(lines) == 1 and lines[0].endswith(" s")


def test_the_voice_loads_once_when_a_preview_asks_while_start_up_loads_it(monkeypatch):
    # Start-up loads the voice in its own thread now; a voice preview from the page may call speak() meanwhile.
    from jarvis.audio import tts
    building, release, built = threading.Event(), threading.Event(), []

    def slow_kokoro(voice, device="cuda"):
        built.append(device)
        building.set()
        release.wait(5)
        return fake_synth
    monkeypatch.setattr(tts, "kokoro_synth", slow_kokoro)
    sp = Speaker("bm_daniel", player=FakePlayer())
    starting = threading.Thread(target=sp.load)
    starting.start()
    assert building.wait(5)
    preview = threading.Thread(target=sp.speak, args=(["Hello."], threading.Event()))
    preview.start()
    release.set()
    starting.join(5)
    preview.join(5)
    assert built == ["cuda"]
