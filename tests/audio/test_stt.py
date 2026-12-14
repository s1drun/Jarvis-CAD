from pathlib import Path

import numpy as np
import pytest

from jarvis.audio.stt import Transcriber, clean_transcript

FIXTURE = Path(__file__).parents[1] / "fixtures" / "whats_the_weather.wav"


@pytest.mark.parametrize("raw", ["", "  ", "Thank you.", "thanks for watching!", "You", " bye. ", "a"])
def test_hallucination_filtered(raw):
    assert clean_transcript(raw) is None


def test_real_text_kept():
    assert clean_transcript("  What's the weather?  ") == "What's the weather?"


def test_compute_type_by_device():
    assert Transcriber("small.en", "cuda").compute_type == "float16"
    assert Transcriber("small.en", "cpu").compute_type == "int8"


@pytest.mark.slow
def test_transcribe_fixture_contains_weather():
    import soundfile as sf

    audio, _ = sf.read(FIXTURE, dtype="int16")
    text = Transcriber("small.en", "cuda").transcribe(audio)
    assert text and "weather" in text.lower()


@pytest.mark.slow
def test_transcribe_silence_returns_none():
    assert Transcriber("small.en", "cuda").transcribe(np.zeros(16000, dtype=np.int16)) is None


class _BoomModel:
    def transcribe(self, *a, **k):
        raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")


class _OkModel:
    def transcribe(self, *a, **k):
        from types import SimpleNamespace
        return iter([SimpleNamespace(text=" What's the weather?")]), None


def test_cuda_failure_falls_back_to_cpu():
    made = []

    def factory(name, device, compute_type):
        made.append((device, compute_type))
        return _BoomModel() if device == "cuda" else _OkModel()

    t = Transcriber("small.en", "cuda", model_factory=factory)
    assert t.transcribe(np.ones(16000, dtype=np.int16)) == "What's the weather?"
    assert made == [("cuda", "float16"), ("cpu", "int8")]
    assert t.device == "cpu"


# --- move_to: change the speech model's device without blocking ---------------------------------
import logging
import threading
from types import SimpleNamespace


class _TaggedModel:
    def __init__(self, device):
        self.device = device

    def transcribe(self, *a, **k):
        return iter([SimpleNamespace(text=f" heard on {self.device}")]), None


def _tagged_transcriber(device="cuda", gate=None, fail=()):
    made = []

    def factory(name, dev, compute_type):
        made.append((name, dev, compute_type))
        if gate is not None and made[1:]:  # the first load (at start) is never held up
            gate.wait(5)
        if dev in fail:
            raise RuntimeError("no such device")
        return _TaggedModel(dev)

    return Transcriber("large-v3-turbo", device, model_factory=factory), made


AUDIO = np.ones(16000, dtype=np.int16)


def test_move_to_current_device_does_nothing():
    t, made = _tagged_transcriber("cuda")
    t.load()
    t.move_to("cuda")
    assert made == [("large-v3-turbo", "cuda", "float16")]


def test_move_before_load_just_changes_the_device():
    t, made = _tagged_transcriber("cuda")
    t.move_to("cpu")
    assert made == [] and t.transcribe(AUDIO) == "heard on cpu"
    assert made == [("large-v3-turbo", "cpu", "int8")]


def test_old_model_keeps_hearing_until_the_new_one_is_ready_then_swaps():
    gate = threading.Event()
    t, made = _tagged_transcriber("cuda", gate=gate)
    t.load()
    t.move_to("cpu")
    assert t.transcribe(AUDIO) == "heard on cuda" and t.device == "cuda"  # new one still loading
    gate.set()
    t.wait_moved(5)
    assert t.device == "cpu" and t.compute_type == "int8"
    assert t.transcribe(AUDIO) == "heard on cpu"
    assert made == [("large-v3-turbo", "cuda", "float16"), ("large-v3-turbo", "cpu", "int8")]


def test_move_back_while_loading_cancels_the_swap():
    gate = threading.Event()
    t, _ = _tagged_transcriber("cuda", gate=gate)
    t.load()
    t.move_to("cpu")
    t.move_to("cuda")
    gate.set()
    t.wait_moved(5)
    assert t.device == "cuda" and t.transcribe(AUDIO) == "heard on cuda"


def test_failed_cuda_load_stays_on_cpu():
    t, _ = _tagged_transcriber("cpu", fail=("cuda",))
    t.load()
    t.move_to("cuda")
    t.wait_moved(5)
    assert t.device == "cpu" and t.transcribe(AUDIO) == "heard on cpu"
    t.move_to("cuda")  # asking again tries again, nothing is stuck
    t.wait_moved(5)
    assert t.device == "cpu"


def test_failed_cpu_load_keeps_the_old_model():
    t, _ = _tagged_transcriber("cuda", fail=("cpu",))
    t.load()
    t.move_to("cpu")
    t.wait_moved(5)
    assert t.device == "cuda" and t.transcribe(AUDIO) == "heard on cuda"


def test_transcribing_while_moving_back_and_forth_never_fails():
    t, _ = _tagged_transcriber("cuda")
    t.load()
    errors, stop = [], threading.Event()

    def hear():
        while not stop.is_set():
            try:
                assert t.transcribe(AUDIO) in ("heard on cuda", "heard on cpu")
            except Exception as e:  # noqa: BLE001
                errors.append(e)

    workers = [threading.Thread(target=hear) for _ in range(3)]
    for w in workers:
        w.start()
    for i in range(40):
        t.move_to("cpu" if i % 2 == 0 else "cuda")
    t.wait_moved(5)
    stop.set()
    for w in workers:
        w.join(5)
    assert errors == []


def test_move_logs_the_device(caplog):
    t, _ = _tagged_transcriber("cuda")
    t.load()
    with caplog.at_level(logging.INFO, logger="jarvis.audio.stt"):
        t.move_to("cpu")
        t.wait_moved(5)
    assert "speech model on cpu" in caplog.text


def test_transcribe_logs_how_long_it_took(caplog):
    t, _ = _tagged_transcriber("cpu")
    with caplog.at_level(logging.INFO, logger="jarvis.audio.stt"):
        t.transcribe(AUDIO)
    assert "heard in " in caplog.text and " s" in caplog.text


def test_failed_cuda_load_is_retried_once_after_a_short_delay():
    made, slept = [], []

    def factory(name, dev, compute_type):
        made.append(dev)
        if dev == "cuda" and made.count("cuda") == 1:
            raise RuntimeError("card still busy")  # the engine has not let go yet
        return _TaggedModel(dev)

    t = Transcriber("large-v3-turbo", "cpu", model_factory=factory, sleep=slept.append)
    t.load()
    t.move_to("cuda")
    t.wait_moved(5)
    assert t.device == "cuda" and made == ["cpu", "cuda", "cuda"] and len(slept) == 1


def test_cuda_load_failing_twice_gives_up_on_cpu():
    made = []

    def factory(name, dev, compute_type):
        made.append(dev)
        if dev == "cuda":
            raise RuntimeError("no card")
        return _TaggedModel(dev)

    t = Transcriber("large-v3-turbo", "cpu", model_factory=factory, sleep=lambda s: None)
    t.load()
    t.move_to("cuda")
    t.wait_moved(5)
    assert t.device == "cpu" and made == ["cpu", "cuda", "cuda"]


def test_asking_again_while_a_load_runs_starts_no_second_load():
    gate = threading.Event()
    t, made = _tagged_transcriber("cuda", gate=gate)
    t.load()
    t.move_to("cpu")
    t.move_to("cuda")  # changed its mind...
    t.move_to("cpu")  # ...and back: still only the one load
    gate.set()
    t.wait_moved(5)
    assert t.device == "cpu" and len(made) == 2


def test_cpu_fallback_builds_the_model_outside_the_lock():
    class Boom:
        def transcribe(self, *a, **k):
            raise RuntimeError("cuda out of memory")

    free = []

    def factory(name, dev, compute_type):
        if dev == "cuda":
            return Boom()
        other = threading.Thread(target=lambda: free.append(t._lock.acquire(timeout=1)) or t._lock.release())
        other.start()
        other.join(3)
        return _TaggedModel(dev)

    t = Transcriber("large-v3-turbo", "cuda", model_factory=factory)
    assert t.transcribe(AUDIO) == "heard on cpu"
    assert free == [True]  # another thread could take the lock while the CPU model was being built


# --- a different model per brain mode: large on the card, medium on the processor -------------------
def test_move_to_another_model_loads_it_in_the_background_and_swaps():
    gate = threading.Event()
    t, made = _tagged_transcriber("cuda", gate=gate)
    t.load()
    t.move_to("cpu", model="medium.en")
    assert t.model_name == "large-v3-turbo" and t.transcribe(AUDIO) == "heard on cuda"  # still loading
    gate.set()
    t.wait_moved(5)
    assert t.model_name == "medium.en" and t.device == "cpu" and t.transcribe(AUDIO) == "heard on cpu"
    assert made[-1] == ("medium.en", "cpu", "int8")


def test_another_model_on_the_same_device_is_loaded_too():
    t, made = _tagged_transcriber("cpu")
    t.load()
    t.move_to("cpu", model="medium.en")
    t.wait_moved(5)
    assert t.model_name == "medium.en" and made == [("large-v3-turbo", "cpu", "int8"), ("medium.en", "cpu", "int8")]


def test_the_same_model_and_device_loads_nothing():
    t, made = _tagged_transcriber("cuda")
    t.load()
    t.move_to("cuda", model="large-v3-turbo")
    t.wait_moved(5)
    assert len(made) == 1


def test_a_move_without_a_model_keeps_the_wanted_model():
    t, made = _tagged_transcriber("cuda")
    t.load()
    t.move_to("cpu", model="medium.en")
    t.wait_moved(5)
    t.move_to("cuda")
    t.wait_moved(5)
    assert (t.model_name, t.device) == ("medium.en", "cuda") and made[-1] == ("medium.en", "cuda", "float16")


def test_another_model_before_load_is_the_one_loaded():
    t, made = _tagged_transcriber("cuda")
    t.move_to("cpu", model="medium.en")
    assert made == [] and t.transcribe(AUDIO) == "heard on cpu"
    assert made == [("medium.en", "cpu", "int8")]


def test_switching_back_while_another_model_loads_keeps_the_first():
    gate = threading.Event()
    t, _ = _tagged_transcriber("cuda", gate=gate)
    t.load()
    t.move_to("cpu", model="medium.en")
    t.move_to("cuda", model="large-v3-turbo")
    gate.set()
    t.wait_moved(5)
    assert (t.model_name, t.device) == ("large-v3-turbo", "cuda")


def test_a_model_that_fails_to_load_keeps_the_old_one():
    made = []

    def factory(name, dev, compute_type):
        made.append(name)
        if name == "medium.en":
            raise RuntimeError("not downloaded")
        return _TaggedModel(dev)

    t = Transcriber("large-v3-turbo", "cuda", model_factory=factory)
    t.load()
    t.move_to("cpu", model="medium.en")
    t.wait_moved(5)
    assert (t.model_name, t.device) == ("large-v3-turbo", "cuda") and t.transcribe(AUDIO) == "heard on cuda"
