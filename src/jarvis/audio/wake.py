"""Wake words with openWakeWord (CPU): the pretrained 'Hey Jarvis' plus any extra .onnx models in a folder."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

REFRACTORY_S = 1.5


def _load_models(models: list[str]):
    import openwakeword
    from openwakeword.model import Model

    try:
        return Model(wakeword_models=models, inference_framework="onnx")
    except Exception:  # noqa: BLE001 - first run: the pretrained model isn't downloaded yet
        if "hey_jarvis" not in models:
            raise
        openwakeword.utils.download_models(model_names=["hey_jarvis"])
        return Model(wakeword_models=models, inference_framework="onnx")


def load_wake_models(extra_dir: Path | None, loader: Callable[[list[str]], object] = _load_models):
    """'Hey Jarvis' plus every *.onnx in extra_dir; a file that won't load is skipped with a warning."""
    extras = []
    if extra_dir is not None and extra_dir.is_dir():
        for path in sorted(extra_dir.glob("*.onnx")):
            try:
                loader([str(path)])
            except Exception as e:  # noqa: BLE001 - a broken model must not cost "Hey Jarvis"
                log.warning("skipping wake word model %s: %s", path.name, e)
                continue
            extras.append(str(path))
    if extras:
        log.info("extra wake words: %s", ", ".join(Path(e).stem for e in extras))
    return loader(["hey_jarvis", *extras])


class WakeListener:
    def __init__(self, mic, threshold: float, on_wake: Callable[[], None], model=None,
                 clock: Callable[[], float] = time.monotonic, extra_dir: Path | None = None):
        self.mic = mic
        self.threshold = threshold
        self.on_wake = on_wake
        self.model = model
        self.clock = clock
        self.extra_dir = extra_dir
        self._enabled = True
        self._last_fire: float | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled and self.model is not None and hasattr(self.model, "reset"):
            self.model.reset()

    def process(self, frame: np.ndarray) -> None:
        scores = self.model.predict(frame)
        name, score = max(scores.items(), key=lambda kv: kv[1]) if scores else ("", 0.0)
        if not self._enabled or score < self.threshold:
            return
        now = self.clock()
        if self._last_fire is not None and now - self._last_fire < REFRACTORY_S:
            return
        self._last_fire = now
        log.info("wake word %s (score %.2f)", name, score)
        self.on_wake()

    def load(self) -> None:
        """Read the wake word models (once); Jarvis's start-up does this before the voice loop starts."""
        if self.model is None:
            self.model = load_wake_models(self.extra_dir)

    def start(self) -> None:
        self.load()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="wake", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        q = self.mic.subscribe()
        try:
            while not self._stop.is_set():
                try:
                    frame = q.get(timeout=0.2)
                except Exception:  # noqa: BLE001 - queue.Empty
                    continue
                try:
                    self.process(frame)
                except Exception:  # noqa: BLE001 - never let the wake thread die
                    log.exception("wake word processing failed")
        finally:
            self.mic.unsubscribe(q)
