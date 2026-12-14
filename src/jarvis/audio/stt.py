"""Speech-to-text with faster-whisper (local)."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

# Things Whisper likes to "hear" in silence or noise.
HALLUCINATIONS = {"thank you.", "thank you", "thanks for watching!", "thanks for watching.", "you", "you.",
                  "bye.", "bye", "thank you for watching.", "."}


def clean_transcript(text: str) -> str | None:
    t = (text or "").strip()
    if len(t) < 2 or t.lower() in HALLUCINATIONS:
        return None
    return t


CUDA_RETRY_S = 3.0  # a cuda load that fails right after the local engine stopped is tried once more after this

_dll_dirs_added = False


def add_cuda_dll_dirs() -> None:
    """Let Windows find the CUDA DLLs that pip installed (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    global _dll_dirs_added
    if _dll_dirs_added or sys.platform != "win32":
        return
    _dll_dirs_added = True
    for root in map(Path, sys.path):
        nvidia = root / "nvidia"
        if not nvidia.is_dir():
            continue
        for bin_dir in nvidia.glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


def _whisper_factory(name: str, device: str, compute_type: str):
    if device == "cuda":
        add_cuda_dll_dirs()
    from faster_whisper import WhisperModel

    return WhisperModel(name, device=device, compute_type=compute_type)


class Transcriber:
    def __init__(self, model: str, device: str, model_factory=_whisper_factory, sleep=time.sleep):
        self.model_name = model
        self.device = device
        self.compute_type = "float16" if device == "cuda" else "int8"
        self._factory = model_factory
        self._sleep = sleep
        self._model = None
        # Guards _model/model_name/device/compute_type/_target. Never held while a model is built for move_to or run.
        self._lock = threading.RLock()
        self._target = (model, device)  # the model and device wanted (differ from the current ones while a move loads)
        self._mover: threading.Thread | None = None
        self._cpu_build = threading.Lock()

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                self._model = self._factory(self.model_name, self.device, self.compute_type)

    def move_to(self, device: str, model: str | None = None) -> None:
        """Run the speech model (`model`, or the one wanted so far) on `device` from now on, without blocking.

        The new model loads in a background thread while the old one keeps transcribing; when it is ready the two are
        swapped under the lock and the old one dropped. A failed load leaves things as they are (cuda -> stay on cpu)."""
        with self._lock:
            wanted = (model or self._target[0], device)
            if wanted == self._target:
                return
            self._target = wanted
            if wanted == (self.model_name, self.device):
                return  # a move still loading is now unwanted: it checks _target before swapping
            if self._model is None:  # nothing loaded yet: load() will build the right one
                self.model_name, self.device = wanted
                self.compute_type = "float16" if device == "cuda" else "int8"
                return
            if self._mover is not None:
                return  # a load is running: it looks at _target when it finishes and acts on this wish then
            self._start_move(wanted)

    def _start_move(self, target: tuple[str, str]) -> None:
        self._mover = threading.Thread(target=self._move_loop, args=(target,), name="stt-move", daemon=True)
        self._mover.start()

    def wait_moved(self, timeout: float | None = None) -> None:
        mover = self._mover
        if mover is not None:
            mover.join(timeout)

    def _move_loop(self, target: tuple[str, str]) -> None:
        """One load at a time: when it ends, go on to whatever model and device are wanted by then."""
        while True:
            try:
                self._move(target)
            except Exception:  # noqa: BLE001
                log.exception("speech model move failed")
            with self._lock:
                if self._target == (self.model_name, self.device):
                    self._mover = None
                    return
                target = self._target

    def _move(self, target: tuple[str, str]) -> None:
        name, device = target
        compute_type = "float16" if device == "cuda" else "int8"
        try:
            try:
                new = self._factory(name, device, compute_type)
            except Exception as e:  # noqa: BLE001
                if device != "cuda":
                    raise
                # The card may still be letting go of the local engine's memory: once more after a short wait.
                log.info("speech model could not load on cuda (%s); trying once more in %.0f s", e, CUDA_RETRY_S)
                self._sleep(CUDA_RETRY_S)
                with self._lock:
                    if self._target != target:
                        return
                new = self._factory(name, device, compute_type)
        except Exception as e:  # noqa: BLE001
            log.warning("speech model %s could not load on %s (%s); staying with %s on %s", name, device, e,
                        self.model_name, self.device)
            with self._lock:
                if self._target == target:
                    self._target = (self.model_name, self.device)
            return
        with self._lock:
            if self._target != target:
                return  # asked for something else meanwhile: drop the new model
            # The old one is freed once idle.
            self._model, self.model_name, self.device, self.compute_type = new, name, device, compute_type
        log.info("speech model on %s (%s)", device, name)

    def _switch_to_cpu(self, reason: Exception, failed) -> None:
        with self._cpu_build:  # one build at a time, and never inside _lock (the service's settings lock is above it)
            with self._lock:
                if self._model is not failed:
                    return  # another thread already replaced it
            log.warning("Whisper on GPU failed (%s); using CPU instead", reason)
            model = self._factory(self.model_name, "cpu", "int8")
            with self._lock:
                self._model, self.device, self.compute_type = model, "cpu", "int8"
                self._target = (self.model_name, "cpu")

    def _run(self, model, samples: np.ndarray) -> str:
        segments, _ = model.transcribe(samples, language="en", vad_filter=False, beam_size=1,
                                       condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments)

    def transcribe(self, audio: np.ndarray) -> str | None:
        started = time.perf_counter()
        samples = audio.astype(np.float32) / 32768.0 if audio.dtype == np.int16 else audio.astype(np.float32)
        self.load()
        with self._lock:
            model, device = self._model, self.device  # a swap meanwhile leaves this one alive until we are done
        try:
            text = self._run(model, samples)
        except RuntimeError as e:
            if device != "cuda":
                raise
            self._switch_to_cpu(e, model)
            with self._lock:
                model = self._model
            text = self._run(model, samples)
        result = clean_transcript(text)
        log.info("heard in %.2f s", time.perf_counter() - started)
        log.info("heard: %r -> %r", text, result)
        return result
