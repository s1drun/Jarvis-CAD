"""Jarvis's voice: Kokoro text-to-speech (graphics card, or CPU), interruptible."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Iterable

import numpy as np

from jarvis.audio import portaudio

log = logging.getLogger(__name__)

SAMPLE_RATE = 24_000
POLL_S = 0.05
_DONE = object()


class SoundDevicePlayer:
    def play(self, audio: np.ndarray, sample_rate: int) -> None:
        import sounddevice as sd

        with portaudio.LOCK:  # never inside the microphone's PortAudio restart; sd.play returns at once
            sd.play(audio, sample_rate)
        self._until = time.monotonic() + len(audio) / sample_rate

    def is_playing(self) -> bool:
        return time.monotonic() < getattr(self, "_until", 0.0)

    def stop(self) -> None:
        import sounddevice as sd

        with portaudio.LOCK:
            sd.stop()
        self._until = 0.0


def kokoro_synth(voice: str | Callable[[], str], device: str = "cuda") -> Callable[[str], np.ndarray]:
    """Kokoro synthesis. `voice` may be a getter, read on every call, so the voice can change live."""
    from kokoro import KPipeline

    try:
        pipeline = KPipeline(lang_code="b", device=device)  # "b" = British English
    except Exception as e:  # noqa: BLE001 - no CUDA build of torch, out of memory, ...
        if device == "cpu":
            raise
        log.warning("Kokoro on %s failed (%s); using CPU instead", device, e)
        pipeline = KPipeline(lang_code="b", device="cpu")
    get_voice = voice if callable(voice) else (lambda: voice)

    def synth(text: str) -> np.ndarray:
        chunks = [np.asarray(audio, dtype=np.float32) for _, _, audio in pipeline(text, voice=get_voice())]
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)

    return synth


class Speaker:
    def __init__(self, voice: str, synth: Callable[[str], np.ndarray] | None = None, player=None,
                 on_level: Callable[[float], None] | None = None, device: str = "cuda"):
        self.voice = voice
        self.device = device
        self._synth = synth
        self.player = player or SoundDevicePlayer()
        self.on_level = on_level  # loudness 0..1 while speaking (the interface's reactor pulses with it)
        self._load_lock = threading.Lock()  # start-up loads the voice in its own thread; a preview may ask too

    def load(self) -> None:
        with self._load_lock:
            if self._synth is None:
                self._synth = kokoro_synth(lambda: self.voice, self.device)

    def set_voice(self, voice: str) -> None:
        """Use `voice` from the next sentence on."""
        self.voice = voice

    def _level(self, value: float) -> None:
        if self.on_level is None:
            return
        try:
            self.on_level(value)
        except Exception:  # noqa: BLE001 - the interface must never break speech
            log.debug("level callback failed", exc_info=True)

    def _level_at(self, audio: np.ndarray, started: float) -> None:
        """Report the loudness of what is being heard right now."""
        if self.on_level is None or not len(audio):
            return
        i = int((time.monotonic() - started) * SAMPLE_RATE)
        window = audio[min(i, len(audio) - 1): i + int(POLL_S * SAMPLE_RATE)]
        rms = float(np.sqrt(np.mean(np.square(window)))) if len(window) else 0.0
        self._level(min(1.0, rms * 4))

    def speak(self, sentences: Iterable[str], stop: threading.Event) -> bool:
        """Speak sentences as they arrive. False if `stop` was set. Re-raises errors from `sentences`."""
        self.load()
        began = time.monotonic()
        heard = False
        audio_q: queue.Queue = queue.Queue(maxsize=2)
        error: list[BaseException] = []
        gone = threading.Event()  # the playback loop below has ended: nobody takes audio any more

        def over() -> bool:
            return stop.is_set() or gone.is_set()

        def produce():
            try:
                for sentence in sentences:
                    if over():
                        return
                    audio = self._synth(sentence)
                    while not over():
                        try:
                            audio_q.put(audio, timeout=POLL_S)
                            break
                        except queue.Full:
                            continue
            except BaseException as e:  # noqa: BLE001 - handed to the caller below
                error.append(e)
            finally:
                close = getattr(sentences, "close", None)
                if close:  # release whatever the producer holds (e.g. the brain's turn)
                    try:
                        close()
                    except Exception:  # noqa: BLE001
                        log.exception("closing sentence stream failed")
                while True:
                    try:
                        audio_q.put(_DONE, timeout=POLL_S)
                        return
                    except queue.Full:
                        if over():
                            return

        worker = threading.Thread(target=produce, name="tts", daemon=True)
        worker.start()
        try:
            while True:
                if stop.is_set():
                    self.player.stop()
                    return False
                try:
                    item = audio_q.get(timeout=POLL_S)
                except queue.Empty:
                    continue
                if item is _DONE:
                    break
                if len(item):
                    self.player.play(item, SAMPLE_RATE)
                    if not heard:
                        heard = True
                        log.info("first audio after %.2f s", time.monotonic() - began)
                started = time.monotonic()
                while self.player.is_playing():
                    if stop.is_set():
                        self.player.stop()
                        return False
                    self._level_at(item, started)
                    time.sleep(POLL_S)
            if stop.is_set():
                self.player.stop()
                return False
        except Exception:
            log.exception("playback failed")  # the caller hears of it too; the producer must not be left waiting
            raise
        finally:
            gone.set()
            self._level(0.0)
            worker.join(timeout=0.5)
        if error:
            raise error[0]
        return True
