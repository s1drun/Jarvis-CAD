import numpy as np
import pytest

from jarvis.audio.mic import MicStream


def feed(gain, samples):
    mic = MicStream(start_stream=False, gain=gain)
    q = mic.subscribe()
    mic._callback(np.array(samples, dtype=np.int16).reshape(-1, 1), len(samples), None, None)
    return q.get_nowait()


def test_gain_one_leaves_the_audio_alone():
    assert feed(1.0, [100, -200, 3000]).tolist() == [100, -200, 3000]


def test_gain_makes_the_audio_louder():
    out = feed(8.0, [100, -200, 1300])
    assert out.dtype == np.int16
    assert out.tolist() == [800, -1600, 10400]


def test_boosted_audio_is_clipped_not_wrapped():
    assert feed(8.0, [10000, -10000]).tolist() == [32767, -32768]


# --- the microphone re-opens itself -------------------------------------------------------------------------------

import logging  # noqa: E402
import threading  # noqa: E402

from jarvis.audio import mic as mic_mod  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeStream:
    def __init__(self, callback):
        self.callback = callback
        self.active = False
        self.closed = False

    def start(self):
        self.active = True

    def abort(self):
        self.active = False

    def stop(self):
        self.active = False

    def close(self):
        self.closed = True

    def frame(self, value=0, status=None):
        self.callback(np.full((1280, 1), value, dtype=np.int16), 1280, None, status)


class Devices:
    """Stands in for sounddevice: opens FakeStreams, or fails while the device is away."""

    def __init__(self, fail=0):
        self.fail = fail
        self.streams: list[FakeStream] = []
        self.attempts = []

    def __call__(self, device, callback):
        self.attempts.append(device)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("Error opening InputStream: Device unavailable")
        s = FakeStream(callback)
        self.streams.append(s)
        return s


class Underflow:
    input_underflow = True

    def __bool__(self):
        return True


def no_reinit():
    return False  # never the real PortAudio


def make(devices, **kw):
    clock = Clock()
    kw.setdefault("reinit", no_reinit)
    m = MicStream(stream_factory=devices, clock=clock, watch=False, **kw)
    return m, clock


def tick(m, clock, seconds, feed=None, step=1.0):
    """Let `seconds` pass, the watchdog looking once a second; `feed()` delivers audio each second."""
    end = clock.t + seconds
    while clock.t < end - 1e-9:
        clock.t += step
        if feed is not None:
            feed()
        m.check()


def test_frames_stop_then_the_stream_is_reopened_and_subscribers_hear_again(caplog):
    devices = Devices()
    m, clock = make(devices)
    q = m.subscribe()
    devices.streams[0].frame(1)
    assert q.get_nowait()[0] == 1
    with caplog.at_level(logging.INFO, logger="jarvis.audio.mic"):
        tick(m, clock, 5)  # the headset went to sleep: no callbacks at all
        assert len(devices.streams) == 2 and devices.streams[0].closed
        devices.streams[1].frame(2)
        tick(m, clock, 1, feed=lambda: devices.streams[-1].frame(2))
    assert q.get_nowait()[0] == 2  # the same subscription, nothing done on the listener's side
    lines = [r.getMessage() for r in caplog.records]
    assert sum("lost" in line for line in lines) == 1 and sum("back" in line for line in lines) == 1


def test_a_failing_reopen_retries_calmly_and_recovers(caplog):
    devices = Devices()
    m, clock = make(devices)
    q = m.subscribe()
    devices.fail = 4  # the device is away for a while
    times = []
    with caplog.at_level(logging.DEBUG, logger="jarvis.audio.mic"):
        orig_attempts = len(devices.attempts)
        for _ in range(40):
            clock.t += 1.0
            before = len(devices.attempts)
            m.check()
            if len(devices.attempts) > before:
                times.append(clock.t)
            if devices.streams[-1] is not devices.streams[0] and devices.streams[-1].active:
                devices.streams[-1].frame(3)
    assert len(devices.attempts) - orig_attempts == len(times) == 5  # four failures, then it opened
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert all(g >= mic_mod.RETRY_S for g in gaps)  # calm: a few seconds apart, never a busy loop
    assert q.get_nowait()[0] == 3
    warnings = [r for r in caplog.records if r.levelno >= logging.INFO]
    assert [("lost" in r.getMessage(), "back" in r.getMessage()) for r in warnings] == [(True, False), (False, True)]


def test_close_during_the_retry_wait_ends_the_watchdog_at_once():
    devices = Devices()
    m = MicStream(stream_factory=devices, check_s=30.0, reinit=no_reinit)  # a long wait: only close() can end it quickly
    devices.fail = 10**6
    assert m._watcher is not None and m._watcher.is_alive()
    m.close()
    m._watcher.join(timeout=2)
    assert not m._watcher.is_alive()
    before = len(devices.attempts)
    m.check()  # a check that was already under way finds the microphone closed: no more re-opens, ever
    assert len(devices.attempts) == before


def test_a_status_error_triggers_a_reopen():
    devices = Devices()
    m, clock = make(devices)
    for _ in range(mic_mod.UNDERFLOW_FATAL):
        devices.streams[0].frame(0, status=Underflow())  # PortAudio makes up zeros: the device is gone
    clock.t += 1.0
    m.check()
    assert len(devices.streams) == 2


def test_quiet_frames_do_not_reopen():
    devices = Devices()
    m, clock = make(devices)
    tick(m, clock, 20, feed=lambda: [devices.streams[0].frame(0) for _ in range(12)])  # a silent room
    assert len(devices.streams) == 1 and not devices.streams[0].closed


def test_a_stopped_stream_is_reopened():
    devices = Devices()
    m, clock = make(devices)
    devices.streams[0].active = False  # PortAudio stopped it after a device error
    tick(m, clock, 1)
    assert len(devices.streams) == 2 and devices.streams[1].active


def test_the_sound_system_is_restarted_only_after_plain_reopens_fail_and_only_when_nothing_plays():
    devices = Devices()
    restarts, playing = [], [True]

    def reinit():
        if playing[0]:
            return False  # speech or a chime is playing: restarting PortAudio would cut it off
        restarts.append(len(devices.attempts))
        return True

    m, clock = make(devices, reinit=reinit)
    devices.fail = 10**6
    tick(m, clock, 3 + mic_mod.RETRY_S * mic_mod.REINIT_EVERY)
    assert restarts == []  # still playing: only plain re-opens
    playing[0] = False
    tick(m, clock, mic_mod.RETRY_S * mic_mod.REINIT_EVERY)
    assert len(restarts) == 1 and restarts[0] > 2  # never on the first, plain re-open


def test_close_does_not_wait_for_a_reopen_that_hangs():
    started, release = threading.Event(), threading.Event()
    devices = Devices()

    def slow(device, callback):
        if devices.streams:
            started.set()
            release.wait(5)  # opening a vanished device may block in the driver
        return devices(device, callback)

    clock = Clock()
    m = MicStream(stream_factory=slow, clock=clock, watch=False, close_wait_s=0.2, reinit=no_reinit)
    devices.streams[0].active = False
    t = threading.Thread(target=m.check, daemon=True)
    t.start()
    assert started.wait(5)
    m.close()  # returns after close_wait_s, never deadlocks
    release.set()
    t.join(5)
    assert not t.is_alive()
    assert all(s.closed for s in devices.streams)  # the stream opened after Quit is closed again


def test_close_closes_the_stream_and_stops_the_watchdog():
    devices = Devices()
    m = MicStream(stream_factory=devices, reinit=no_reinit)
    m.close()
    assert devices.streams[0].closed
    m._watcher.join(timeout=2)
    assert not m._watcher.is_alive()


def test_underflow_flags_on_frames_that_carry_sound_never_reopen(caplog):
    devices = Devices()
    m, clock = make(devices)
    with caplog.at_level(logging.DEBUG, logger="jarvis.audio.mic"):
        tick(m, clock, 20, feed=lambda: [devices.streams[0].frame(7, status=Underflow()) for _ in range(12)])
    assert len(devices.streams) == 1 and not devices.streams[0].closed  # a busy driver that flags, a working mic
    assert any("status" in r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG)


class Machine:
    """Stands in for PortAudio's device list: it only changes when PortAudio is restarted."""

    def __init__(self, plugged):
        self.plugged = list(plugged)  # what is really there, in the order PortAudio would list it
        self.listed = list(plugged)  # what PortAudio knows
        self.opened: list[str] = []
        self.streams: list[FakeStream] = []

    def devices(self):
        return [(i, name, "Windows WASAPI") for i, name in enumerate(self.listed)]

    def open(self, device, callback):
        index = 0 if device is None else device  # "default": the first one listed
        name = self.listed[index] if index < len(self.listed) else None
        if name not in self.plugged:
            raise RuntimeError("Error opening InputStream: Device unavailable")
        s = FakeStream(callback)
        s.device = index
        self.opened.append(name)
        self.streams.append(s)
        return s

    def restart(self):
        self.listed = list(self.plugged)
        return True


def test_jarvis_never_moves_to_another_microphone_and_comes_back_to_its_own(caplog):
    machine = Machine(["Headset Mic", "Webcam Mic"])
    m, clock = make(machine.open, reinit=machine.restart, device_list=machine.devices)
    assert machine.opened == ["Headset Mic"]
    machine.plugged.remove("Headset Mic")  # unplugged: after a restart the webcam is listed first, the default
    with caplog.at_level(logging.INFO, logger="jarvis.audio.mic"):
        tick(m, clock, 3 + mic_mod.RETRY_S * mic_mod.REINIT_EVERY * 3)
        assert machine.listed == ["Webcam Mic"]  # PortAudio was restarted
        assert machine.opened == ["Headset Mic"]  # and still nothing else was opened: it waits calmly
        machine.plugged.append("Headset Mic")  # back, now listed second
        tick(m, clock, mic_mod.RETRY_S * mic_mod.REINIT_EVERY * 2,
             feed=lambda: machine.streams[-1].frame(3) if machine.streams[-1].active else None)
    assert machine.opened == ["Headset Mic", "Headset Mic"] and machine.streams[-1].device == 1
    lines = [r.getMessage() for r in caplog.records if r.levelno >= logging.INFO]
    assert sum("lost" in line for line in lines) == 1 and sum("back" in line for line in lines) == 1


def test_a_device_passed_in_is_always_the_one_reopened():
    machine = Machine(["Webcam Mic", "Headset Mic"])
    m, clock = make(machine.open, device=1, reinit=machine.restart, device_list=machine.devices)
    machine.plugged.remove("Headset Mic")
    tick(m, clock, 3 + mic_mod.RETRY_S * mic_mod.REINIT_EVERY * 2)
    assert machine.opened == ["Headset Mic"]


def test_a_late_watchdog_does_not_count_its_own_delay_as_silence():
    devices = Devices()
    m, clock = make(devices)
    devices.streams[0].frame(1)
    clock.t += 1.0
    m.check()  # the frame is seen on time
    clock.t += 5.0  # a model load held the GIL: neither the callback nor the watchdog could run
    m.check()
    assert len(devices.streams) == 1  # the gap says nothing about the device
    tick(m, clock, mic_mod.STALL_S + 1)  # silence the watchdog really saw, on time
    assert len(devices.streams) == 2
