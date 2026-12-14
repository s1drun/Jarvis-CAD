"""Record one spoken request: start on speech, stop on silence (Silero VAD)."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable, Iterable

import numpy as np

from jarvis.audio.mic import FRAME, SAMPLE_RATE

log = logging.getLogger(__name__)

WINDOW = 512  # Silero VAD window at 16 kHz (32 ms)
WINDOW_S = WINDOW / SAMPLE_RATE
START_PROB = 0.5
CONTINUE_PROB = 0.35
PREROLL_S = 0.3

__all__ = ["FRAME", "SAMPLE_RATE", "preload_vad", "record_utterance", "silero_vad"]

_silero = None


def silero_vad() -> Callable[[np.ndarray], float]:
    """Speech probability for one 512-sample int16 window, using Silero VAD."""
    global _silero
    if _silero is None:
        from silero_vad import load_silero_vad

        _silero = load_silero_vad(onnx=True)
    import torch

    model = _silero

    def prob(window: np.ndarray) -> float:
        x = torch.from_numpy(window.astype(np.float32) / 32768.0)
        return float(model(x, SAMPLE_RATE).item())

    return prob


def preload_vad() -> bool:
    """Load Silero VAD now (Jarvis's start-up), so the first request after start does not wait for it. A failure
    is logged and never raised: record_utterance tries again on first use, as it did before. True if loaded."""
    try:
        silero_vad()
    except Exception:  # noqa: BLE001 - no worse than loading it on the first wake word
        log.exception("could not load the voice detector at start-up: it is tried again on the first request")
        return False
    return True


def record_utterance(frames: Iterable[np.ndarray], silence_s: float = 0.8, max_s: float = 15.0,
                     start_timeout_s: float = 5.0, vad: Callable[[np.ndarray], float] | None = None
                     ) -> np.ndarray | None:
    """Collect int16 audio from `frames` until the speaker stops. None if nobody spoke."""
    vad = vad or silero_vad()
    preroll: deque[np.ndarray] = deque(maxlen=max(1, int(PREROLL_S / WINDOW_S)))
    collected: list[np.ndarray] = []
    buf = np.zeros(0, dtype=np.int16)
    waited = 0.0
    silence = 0.0
    started = False

    for frame in frames:
        buf = np.concatenate([buf, np.asarray(frame, dtype=np.int16)])
        while len(buf) >= WINDOW:
            window, buf = buf[:WINDOW], buf[WINDOW:]
            p = vad(window)
            if not started:
                preroll.append(window)
                waited += WINDOW_S
                if p >= START_PROB:
                    started = True
                    collected = list(preroll)
                elif waited >= start_timeout_s:
                    return None
                continue
            collected.append(window)
            silence = silence + WINDOW_S if p < CONTINUE_PROB else 0.0
            if silence >= silence_s or len(collected) * WINDOW_S >= max_s:
                return np.concatenate(collected)
    return np.concatenate(collected) if started else None
