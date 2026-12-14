from pathlib import Path

import numpy as np
import pytest

from jarvis.audio.recorder import FRAME, SAMPLE_RATE, record_utterance

FIXTURE = Path(__file__).parents[1] / "fixtures" / "whats_the_weather.wav"


def energy_vad(window: np.ndarray) -> float:
    return 1.0 if np.abs(window.astype(np.int32)).mean() > 500 else 0.0


def frames(*segments):
    """segments: (seconds, loud?) -> list of 80 ms int16 frames."""
    out = []
    rng = np.random.default_rng(0)
    for seconds, loud in segments:
        for _ in range(int(round(seconds * SAMPLE_RATE / FRAME))):
            out.append((rng.normal(0, 3000, FRAME) if loud else np.zeros(FRAME)).astype(np.int16))
    return out


def test_recorder_stops_after_silence():
    src = frames((0.4, False), (1.0, True), (3.0, False))
    consumed = []

    def gen():
        for f in src:
            consumed.append(f)
            yield f

    audio = record_utterance(gen(), vad=energy_vad)
    assert audio is not None and audio.dtype == np.int16
    secs = len(audio) / SAMPLE_RATE
    assert 1.0 <= secs <= 1.0 + 0.8 + 0.3 + 0.1  # speech + silence tail + pre-roll + one frame
    assert len(consumed) * FRAME / SAMPLE_RATE <= 0.4 + 1.0 + 0.8 + 0.16  # stopped early, didn't read all 3 s


def test_recorder_none_when_no_speech():
    assert record_utterance(iter(frames((6.0, False))), vad=energy_vad, start_timeout_s=5.0) is None


def test_recorder_none_when_stream_ends_silent():
    assert record_utterance(iter(frames((1.0, False))), vad=energy_vad) is None


def test_recorder_caps_at_max():
    audio = record_utterance(iter(frames((20.0, True))), vad=energy_vad, max_s=15.0)
    assert audio is not None
    assert len(audio) / SAMPLE_RATE <= 15.0 + 0.1


@pytest.mark.slow
def test_recorder_with_real_silero_on_speech_fixture():
    import soundfile as sf

    speech, sr = sf.read(FIXTURE, dtype="int16")
    assert sr == SAMPLE_RATE
    silence = np.zeros(SAMPLE_RATE * 2, dtype=np.int16)
    sig = np.concatenate([silence[: SAMPLE_RATE // 2], speech, silence])
    chunks = [sig[i:i + FRAME] for i in range(0, len(sig) - FRAME + 1, FRAME)]
    audio = record_utterance(iter(chunks))
    assert audio is not None
    assert len(audio) >= 0.6 * len(speech)


# --- the voice detector loads at start-up -------------------------------------------------------------------------

import sys  # noqa: E402
import types  # noqa: E402

from jarvis.audio import recorder as rec  # noqa: E402


class FakeSilero:
    """Stands in for the silero_vad package: counts loads; its model says 'speech' for loud windows."""

    def __init__(self, fail=0):
        self.loads = 0
        self.fail = fail
        self.module = types.ModuleType("silero_vad")
        self.module.load_silero_vad = self.load

    def load(self, onnx=True):
        self.loads += 1
        if self.fail:
            self.fail -= 1
            raise OSError("model file is locked")

        class Model:
            def __call__(self, x, sr):
                loud = float(x.abs().mean()) > 500 / 32768
                return types.SimpleNamespace(item=lambda: 1.0 if loud else 0.0)
        return Model()


def fake_silero(monkeypatch, **kw):
    fake = FakeSilero(**kw)
    monkeypatch.setitem(sys.modules, "silero_vad", fake.module)
    monkeypatch.setattr(rec, "_silero", None)
    return fake


def test_the_detector_loaded_at_start_up_is_the_one_record_utterance_uses(monkeypatch):
    fake = fake_silero(monkeypatch)
    assert rec.preload_vad() is True
    assert fake.loads == 1
    audio = record_utterance(iter(frames((0.4, False), (1.0, True), (1.0, False))))  # no vad given: the loaded one
    assert audio is not None
    assert fake.loads == 1  # not loaded again on the first wake word


def test_a_detector_that_fails_at_start_up_is_tried_again_on_first_use(monkeypatch, caplog):
    fake = fake_silero(monkeypatch, fail=1)
    assert rec.preload_vad() is False  # logged, never raised: the start goes on as before
    assert "voice detector" in caplog.text
    assert record_utterance(iter(frames((0.4, False), (1.0, True), (1.0, False)))) is not None
    assert fake.loads == 2
