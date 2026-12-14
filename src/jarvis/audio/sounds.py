"""Short UI tones, generated with numpy (no asset files)."""

from __future__ import annotations

import numpy as np

from jarvis.audio import portaudio

SAMPLE_RATE = 24_000


def _tone(freqs: list[float], seconds: float, volume: float = 0.25) -> np.ndarray:
    n = int(SAMPLE_RATE * seconds / len(freqs))
    t = np.arange(n) / SAMPLE_RATE
    parts = []
    for f in freqs:
        env = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)  # 10 ms fade in/out: no clicks
        parts.append(np.sin(2 * np.pi * f * t) * env)
    return (np.concatenate(parts) * volume).astype(np.float32)


def chime_wave() -> np.ndarray:
    return _tone([880.0, 1320.0], 0.16)


def followup_wave() -> np.ndarray:
    return _tone([1320.0], 0.08, volume=0.12)  # a soft blip: "still listening"


def reminder_wave() -> np.ndarray:
    return _tone([1046.5, 1318.5, 1568.0, 2093.0], 0.5, volume=0.3)  # a rising bell: "something is due"


def error_wave() -> np.ndarray:
    return _tone([330.0, 220.0], 0.2)


def _play(wave: np.ndarray) -> None:
    try:
        import sounddevice as sd

        with portaudio.LOCK:  # never inside the microphone's PortAudio restart
            sd.play(wave, SAMPLE_RATE)  # non-blocking
    except Exception:  # noqa: BLE001 - a missing beep must never break anything
        pass


def chime() -> None:
    _play(chime_wave())


def followup_tone() -> None:
    _play(followup_wave())


def error_tone() -> None:
    _play(error_wave())


def reminder_tone() -> None:
    _play(reminder_wave())
