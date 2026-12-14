import queue
from pathlib import Path

import numpy as np

from jarvis.audio.mic import MicStream
from jarvis.audio.wake import WakeListener


class FakeModel:
    def __init__(self, scores):
        self.scores = list(scores)

    def predict(self, frame):
        return {"hey_jarvis_v0.1": self.scores.pop(0) if self.scores else 0.0}


def run(scores, times, enabled=True):
    fired = []
    t = iter(times)
    w = WakeListener(mic=None, threshold=0.5, on_wake=lambda: fired.append(1),
                     model=FakeModel(scores), clock=lambda: next(t))
    w.set_enabled(enabled)
    for _ in scores:
        w.process(np.zeros(1280, dtype=np.int16))
    return len(fired)


def test_wake_refractory():
    # fires at t=0, ignored at 0.08..1.2 (within 1.5 s), fires again at 2.0
    assert run([0.9, 0.9, 0.9, 0.1, 0.9], [0.0, 0.08, 1.2, 1.5, 2.0]) == 2


def test_wake_below_threshold_never_fires():
    assert run([0.2, 0.49, 0.3], [0, 1, 2]) == 0


def test_wake_disabled_never_fires():
    assert run([0.9, 0.9], [0, 5], enabled=False) == 0


def test_mic_fans_out_frames_to_subscribers():
    mic = MicStream(start_stream=False)
    a, b = mic.subscribe(), mic.subscribe()
    mic._callback(np.ones((1280, 1), dtype=np.int16), 1280, None, None)
    assert a.get_nowait().shape == (1280,)
    assert b.get_nowait().shape == (1280,)
    mic.unsubscribe(b)
    mic._callback(np.ones((1280, 1), dtype=np.int16), 1280, None, None)
    assert not a.empty()
    try:
        b.get_nowait()
        assert False, "unsubscribed queue got a frame"
    except queue.Empty:
        pass


import pytest  # noqa: E402


@pytest.mark.slow
def test_real_model_fires_on_hey_jarvis_clip():
    from pathlib import Path

    import soundfile as sf

    clip, _ = sf.read(Path(__file__).parents[1] / "fixtures" / "hey_jarvis.wav", dtype="int16")
    sig = np.concatenate([np.zeros(16000, np.int16), clip, np.zeros(16000, np.int16)])
    fired = []
    w = WakeListener(mic=None, threshold=0.5, on_wake=lambda: fired.append(1))
    from jarvis.audio.wake import load_wake_models
    w.model = load_wake_models(None)  # no extra folder: the pretrained "Hey Jarvis" alone
    for i in range(0, len(sig) - 1280 + 1, 1280):
        w.process(sig[i:i + 1280])
    assert fired == [1]


class FakeLoader:
    """Stands in for openWakeWord: records what it was asked to load; any path containing 'bad' fails."""

    def __init__(self):
        self.calls = []

    def __call__(self, models):
        self.calls.append(list(models))
        if any(Path(m).name == "bad.onnx" for m in models):
            raise ValueError("not a model")
        return {"models": list(models)}


def test_no_wakewords_folder_loads_only_hey_jarvis(tmp_path):
    from jarvis.audio.wake import load_wake_models
    loader = FakeLoader()
    assert load_wake_models(tmp_path / "wakewords", loader=loader) == {"models": ["hey_jarvis"]}
    assert load_wake_models(None, loader=loader) == {"models": ["hey_jarvis"]}


def test_extra_onnx_files_load_beside_hey_jarvis(tmp_path):
    from jarvis.audio.wake import load_wake_models
    (tmp_path / "hey_clanker.onnx").write_bytes(b"x")
    (tmp_path / "hey_other.onnx").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("ignore me")
    model = load_wake_models(tmp_path, loader=FakeLoader())
    assert model["models"] == ["hey_jarvis", str(tmp_path / "hey_clanker.onnx"), str(tmp_path / "hey_other.onnx")]


def test_a_bad_model_is_skipped_with_a_warning(tmp_path, caplog):
    from jarvis.audio.wake import load_wake_models
    (tmp_path / "bad.onnx").write_bytes(b"x")
    (tmp_path / "hey_clanker.onnx").write_bytes(b"x")
    with caplog.at_level("WARNING"):
        model = load_wake_models(tmp_path, loader=FakeLoader())
    assert model["models"] == ["hey_jarvis", str(tmp_path / "hey_clanker.onnx")]
    assert "bad.onnx" in caplog.text


def test_the_log_names_the_word_that_fired(caplog):
    class TwoWords:
        def predict(self, frame):
            return {"hey_jarvis_v0.1": 0.1, "hey_clanker": 0.8}

    w = WakeListener(mic=None, threshold=0.5, on_wake=lambda: None, model=TwoWords(), clock=lambda: 0.0)
    with caplog.at_level("INFO"):
        w.process(np.zeros(1280, dtype=np.int16))
    assert "wake word hey_clanker (score 0.80)" in caplog.text


def test_load_reads_the_models_once_and_start_reuses_them(monkeypatch):
    import queue, types
    from jarvis.audio import wake
    loads = []
    monkeypatch.setattr(wake, "load_wake_models", lambda extra: loads.append(extra) or {"m": 1})
    mic = types.SimpleNamespace(subscribe=lambda: queue.Queue(), unsubscribe=lambda q: None)
    w = wake.WakeListener(mic, 0.5, on_wake=lambda: None)
    w.load(); w.load(); w.start(); w.stop()
    assert len(loads) == 1
