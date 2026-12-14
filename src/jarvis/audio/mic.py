"""One shared microphone stream, fanned out to whoever is listening; re-opened when the device goes away."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable

import numpy as np

from jarvis.audio import portaudio

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
FRAME = 1280  # 80 ms at 16 kHz: openWakeWord's preferred chunk

CHECK_S = 1.0  # the watchdog looks this often
STALL_S = 3.0  # no callback at all for this long: the stream is dead (a quiet room still delivers frames)
RETRY_S = 3.0  # while the device is away, a re-open is tried this far apart
UNDERFLOW_FATAL = 5  # this many callbacks in a row of made-up zeros (input underflow, all exact zeros): gone
LATE_CHECKS = 2.0  # a watchdog look this many check periods after the last one: it was starved itself (GIL held)
REINIT_EVERY = 3  # every this many failed re-opens, restart PortAudio once (a reconnected device is not listed before)
CLOSE_WAIT_S = 2.0  # close() waits this long for a re-open under way, never longer (Quit must stay fast)


def _open_input(device, callback):
    import sounddevice as sd

    return sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME, device=device,
                          callback=callback)


def _input_devices() -> list[tuple[int, str, str]]:
    """PortAudio's input devices as it lists them now: (index, name, host API name)."""
    import sounddevice as sd

    with portaudio.LOCK:  # not while PortAudio restarts
        hostapis = sd.query_hostapis()
        return [(d["index"], d["name"], hostapis[d["hostapi"]]["name"]) for d in sd.query_devices()
                if d["max_input_channels"] > 0]


def _reinit_portaudio() -> bool:
    """Restart PortAudio so that it lists the devices afresh. Not while sd.play() plays (speech, a chime): that
    sound would be cut off. False if it was not done. Safe to repeat after a failed start: a PortAudio that is
    down (sd._initialized == 0) is only started."""
    import sounddevice as sd

    with portaudio.LOCK:  # no sd.play/sd.stop between the check and the restart
        try:
            if sd.get_stream().active:
                return False
        except RuntimeError:
            pass  # nothing was ever played
        while sd._initialized > 0:  # reference-counted: down to zero, or the device list is not read again
            sd._terminate()
        sd._last_callback = None  # its stream died with PortAudio: the next sd.play()/sd.stop() must not touch it
        sd._initialize()
    return True


def _shut(stream) -> None:
    for step in ("abort", "close"):  # abort, not stop: nothing to drain, and a dead device may never drain
        try:
            getattr(stream, step)()
        except Exception:  # noqa: BLE001 - a stream that is already gone
            pass


_NOT_LISTED = object()


class MicStream:
    """The microphone, shared. A watchdog thread re-opens the stream when callbacks stop arriving, the stream
    stops, or PortAudio only makes up zeros; subscribers keep their queues throughout. Never on the audio thread."""

    def __init__(self, device: int | str | None = None, start_stream: bool = True, gain: float = 1.0,
                 stream_factory: Callable = _open_input, clock: Callable[[], float] = time.monotonic,
                 watch: bool = True, check_s: float = CHECK_S, reinit: Callable[[], bool] = _reinit_portaudio,
                 close_wait_s: float = CLOSE_WAIT_S, device_list: Callable[[], list] = _input_devices):
        self.device = device
        self.gain = gain
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()  # the subscribers (taken on the audio thread: held only briefly)
        self._open_lock = threading.Lock()  # opening and closing the stream (never on the audio thread)
        self._factory = stream_factory
        self._clock = clock
        self._reinit = reinit
        self._device_list = device_list
        self._check_s = check_s
        self._close_wait_s = close_wait_s
        self._closed = threading.Event()
        self._stream = None
        self._watcher: threading.Thread | None = None
        # Written by the audio thread (plain int/bool stores), read by the watchdog.
        self._frames = 0
        self._underflows = 0
        # The watchdog's own.
        self._seen = 0
        self._progress_at = 0.0
        self._lost_frames: int | None = None  # frame count when the mic was lost; None while it works
        self._failures = 0
        self._next_try = 0.0
        self._checked_at = 0.0
        # The microphone first opened (name, host API), and its index in PortAudio's current list (None: not listed
        # since the last PortAudio restart). Re-opens go to this one only: Jarvis never moves to another mic.
        self._identity: tuple[str, str] | None = None
        self._index: int | None = None
        if start_stream:
            self._stream = self._start(device)  # a microphone missing at start-up still fails the start, as before
            self._remember(self._stream)
            self._progress_at = self._checked_at = self._clock()
            if watch:
                self._watcher = threading.Thread(target=self._watch, name="mic-watch", daemon=True)
                self._watcher.start()

    def _start(self, device):
        stream = self._factory(device, self._callback)
        try:
            stream.start()
        except Exception:
            _shut(stream)
            raise
        return stream

    def _remember(self, stream) -> None:
        """Which microphone "default" was at the first open: its name and host API, from PortAudio's list."""
        index = getattr(stream, "device", None)
        if self.device is not None or not isinstance(index, int):
            return  # a device passed in is honoured as it is; unknown: re-opens use the default, as before
        try:
            for i, name, hostapi in self._device_list():
                if i == index:
                    self._identity, self._index = (name, hostapi), index
                    return
        except Exception as e:  # noqa: BLE001 - the microphone works: only re-opens are less exact
            log.debug("could not tell which microphone was opened: %s", e)

    def _target(self, restarted: bool):
        """The device to re-open, or _NOT_LISTED. After a PortAudio restart the indexes are new: look it up again."""
        if self.device is not None or self._identity is None:
            return self.device
        if restarted or self._index is None:
            self._index = None
            try:
                self._index = next((i for i, name, hostapi in self._device_list()
                                    if (name, hostapi) == self._identity), None)
            except Exception as e:  # noqa: BLE001 - tried again on the next re-open
                log.debug("could not list the microphones: %s", e)
        return _NOT_LISTED if self._index is None else self._index

    def _callback(self, indata, frames, time_info, status) -> None:
        self._frames += 1
        if status:
            log.debug("mic status: %s", status)
        # A dead device: flagged frames that are also exact zeros (PortAudio makes them up). A busy driver may flag
        # real sound, and a quiet room is never exact zeros: neither counts.
        made_up = getattr(status, "input_underflow", False) and not indata.any()
        self._underflows = self._underflows + 1 if made_up else 0
        frame = np.array(indata[:, 0], dtype=np.int16, copy=True)
        if self.gain != 1.0:  # a quiet mic, boosted for everyone listening; clipped, never wrapped
            frame = np.clip(frame.astype(np.float32) * self.gain, -32768, 32767).astype(np.int16)
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(frame)
            except queue.Full:
                pass  # a slow consumer drops audio instead of blocking the audio thread

    def subscribe(self, maxsize: int = 400) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    # --- the watchdog ---------------------------------------------------------------------------------------------

    def _watch(self) -> None:
        while not self._closed.wait(self._check_s):
            try:
                self.check()
            except Exception:  # noqa: BLE001 - the watchdog must outlive anything
                log.exception("microphone watchdog failed")

    def _trouble(self, now: float) -> str | None:
        stream = self._stream
        if stream is None:
            return "not open"
        if self._underflows >= UNDERFLOW_FATAL:
            return "device error"
        try:
            active = bool(stream.active)
        except Exception:  # noqa: BLE001 - a stream whose device is gone
            active = False
        if not active:
            return "stream stopped"
        if now - self._progress_at >= STALL_S:
            return "no audio"
        return None

    def check(self) -> None:
        """One look: is the stream alive? If not, re-open it (at most every RETRY_S). Run by the watchdog thread."""
        if self._closed.is_set():
            return
        now = self._clock()
        late = now - self._checked_at > LATE_CHECKS * self._check_s
        self._checked_at = now
        frames = self._frames
        if frames != self._seen or late:
            # Late: this thread was starved too (a C extension held the GIL, e.g. a model loading), so the audio
            # callback could not run either. That gap says nothing about the device: silence counts from now.
            if late and frames == self._seen:
                log.debug("microphone watchdog ran late: not counting the gap as silence")
            self._seen, self._progress_at = frames, now
        if self._lost_frames is not None and frames > self._lost_frames and self._trouble(now) is None:
            log.info("microphone is back")
            self._lost_frames, self._failures = None, 0
        reason = self._trouble(now)
        if reason is None or now < self._next_try:
            return
        if self._lost_frames is None:
            log.warning("microphone lost (%s): trying to re-open it every %.0f s", reason, RETRY_S)
            self._lost_frames = frames
        else:
            self._failures += 1
        self._next_try = now + RETRY_S
        self._reopen()

    def _reopen(self) -> None:
        with self._open_lock:
            if self._closed.is_set():
                return
            old, self._stream = self._stream, None
            if old is not None:
                _shut(old)
            restarted = False
            if self._failures and self._failures % REINIT_EVERY == 0:
                try:
                    restarted = bool(self._reinit())
                    if restarted:
                        log.debug("restarted PortAudio to list the devices again")
                except Exception as e:  # noqa: BLE001 - a plain re-open is still tried
                    restarted = True  # PortAudio may be half restarted: the old index is not trusted
                    log.debug("could not restart PortAudio: %s", e)
            target = self._target(restarted)
            if target is _NOT_LISTED:  # never another microphone: wait for this one, calmly
                log.debug("microphone %s (%s) is not listed yet", *self._identity)
                return
            try:
                stream = self._start(target)
            except Exception as e:  # noqa: BLE001 - the device is still away: tried again in RETRY_S
                log.debug("microphone not back yet: %s", e)
                return
            self._underflows = 0
            self._progress_at = self._clock()
            if self._closed.is_set():  # close() gave up waiting for this re-open: nothing may stay open
                _shut(stream)
                return
            self._stream = stream

    def close(self) -> None:
        self._closed.set()  # first: the watchdog ends, and a re-open under way closes what it opened
        if not self._open_lock.acquire(timeout=self._close_wait_s):
            log.warning("the microphone is still being re-opened: not waiting for it")
            return  # the re-open closes its stream itself when it ends; the watchdog then ends too
        try:
            stream, self._stream = self._stream, None
        finally:
            self._open_lock.release()
        if stream is not None:
            _shut(stream)
        watcher = self._watcher
        if watcher is not None and watcher is not threading.current_thread():
            watcher.join(timeout=self._close_wait_s)
