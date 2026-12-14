"""Window first, models after: the starting thread and the order run_voice_app does things in."""

import threading
import time
from unittest.mock import MagicMock

from jarvis.assistant import LOAD_FAILED, finish_starting
from jarvis.web.hub import Hub


def recorder():
    hub, log = Hub(None), []
    hub.add_client(lambda e: log.append(("event", e["loading"], e["ready"], e["error"])))
    return hub, log


def test_each_step_is_announced_before_it_runs_then_ready_then_greeting():
    hub, log = recorder()
    steps = [(n, lambda n=n: log.append(("ran", n))) for n in ("speech recognition", "the voice", "the wake word")]
    assert finish_starting(hub, steps, then=lambda: log.append(("then",)), log_file="L") is True
    assert log == [("event", "speech recognition", False, None), ("ran", "speech recognition"),
                   ("event", "the voice", False, None), ("ran", "the voice"),
                   ("event", "the wake word", False, None), ("ran", "the wake word"),
                   ("event", None, True, None), ("then",)]


def test_a_step_that_fails_stops_the_start_and_says_why():
    hub, log = recorder()
    told = []
    def boom():
        raise RuntimeError("CUDA out of memory")
    steps = [("speech recognition", lambda: None), ("the voice", boom),
             ("the wake word", lambda: log.append(("ran", "wake")))]
    ok = finish_starting(hub, steps, then=lambda: log.append(("then",)), log_file="C:/d/logs/jarvis.log",
                         tell=told.append)
    msg = LOAD_FAILED.format(what="the voice", log="C:/d/logs/jarvis.log")
    assert ok is False and told == [msg]
    assert log[-1] == ("event", None, False, msg)
    assert ("ran", "wake") not in log and ("then",) not in log


def test_quit_during_start_stops_loading_and_never_greets():
    hub, log = recorder()
    quit_ = []
    steps = [("speech recognition", lambda: quit_.append(True)), ("the voice", lambda: log.append(("ran", "voice")))]
    assert finish_starting(hub, steps, then=lambda: log.append(("then",)), log_file="L",
                           cancelled=lambda: bool(quit_)) is False
    assert ("ran", "voice") not in log and ("then",) not in log
    assert hub.current_startup()["error"] is None


def test_the_window_opens_while_the_models_load(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    from jarvis import assistant as A
    from jarvis.config import Config
    window_open, greeted, loaded = threading.Event(), threading.Event(), {}

    class FakeTranscriber:
        def __init__(self, *a, **kw): pass
        def load(self): loaded["window_was_open"] = window_open.wait(5)
    class FakeSpeaker:
        def __init__(self, *a, **kw): pass
        def load(self): pass
        def speak(self, lines, stop): greeted.set(); return True
    class FakeWake:
        def __init__(self, *a, **kw): pass
        def load(self): pass
        def start(self): pass
        def stop(self): pass
        def set_enabled(self, on): pass
    monkeypatch.setattr("jarvis.audio.stt.Transcriber", FakeTranscriber)
    monkeypatch.setattr("jarvis.audio.tts.Speaker", FakeSpeaker)
    monkeypatch.setattr("jarvis.audio.wake.WakeListener", FakeWake)
    monkeypatch.setattr("jarvis.audio.mic.MicStream", MagicMock())
    monkeypatch.setattr("jarvis.audio.recorder.preload_vad", lambda: True)  # never the real model
    monkeypatch.setattr(jm, "build_spotify", lambda c: None)
    monkeypatch.setattr(jm, "build_brain", MagicMock())
    monkeypatch.setattr(A, "make_push", lambda d: None)
    monkeypatch.setattr(A, "start_interface", lambda *a, **kw: "http://127.0.0.1:8765")
    for name in ("watch_games", "watch_reminders", "watch_mornings"):
        monkeypatch.setattr(A, name, MagicMock())
    monkeypatch.setattr("jarvis.tray.run_tray", MagicMock())
    monkeypatch.setattr("jarvis.single.release", MagicMock())
    seen = {}
    def fake_window(url, start_visible, on_ready, minimized=True):
        seen["minimized"] = minimized
        window_open.set()
        on_ready(MagicMock())
        seen["greeted"] = greeted.wait(5)
        return True
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    assert A.run_voice_app(Config(data_dir=tmp_path)) == 0
    assert loaded["window_was_open"] is True    # the model loaded after the window was up
    assert seen == {"minimized": False, "greeted": True}


# --- gaps the plan left open --------------------------------------------------------------------------------------

class Harness:
    """run_voice_app with every model, device and service faked. `load_voice` stands in for loading the voice."""

    def __init__(self, tmp_path, monkeypatch, load_voice=lambda: None, speak=None):
        import jarvis.__main__ as jm
        from jarvis import assistant as A
        from jarvis.config import Config
        self.A, self.config, self.monkeypatch = A, Config(data_dir=tmp_path), monkeypatch
        self.told_once = threading.Event()
        self.told, self.spoken, self.loaded, self.wake_started = [], [], [], threading.Event()
        self.tray = threading.Event()
        self.assistant = None
        self.hub = None
        h = self

        class FakeTranscriber:
            def __init__(self, *a, **kw): pass
            def load(self): h.loaded.append("speech recognition")
        class FakeSpeaker:
            def __init__(self, *a, **kw): pass
            def load(self): h.loaded.append("the voice"); load_voice()
            def speak(self, lines, stop):
                if speak is not None:
                    return speak(lines, stop)
                h.spoken.extend(lines)
                return True
        class FakeWake:
            def __init__(self, *a, **kw): pass
            def load(self): h.loaded.append("the wake word")
            def start(self): h.wake_started.set()
            def stop(self): pass
            def set_enabled(self, on): pass
        self.events = []  # what Quit did, in order
        def fake_interface(config, path, hub, brain, spotify, assistant, *a, **kw):
            h.hub = hub
            assistant.stop_interface = lambda: h.events.append("server stopped")
            return "http://127.0.0.1:8765"
        def fake_tray(assistant, open_ui, on_quit, address):
            h.assistant = assistant
            h.tray.set()
        monkeypatch.setattr("jarvis.audio.stt.Transcriber", FakeTranscriber)
        monkeypatch.setattr("jarvis.audio.tts.Speaker", FakeSpeaker)
        monkeypatch.setattr("jarvis.audio.wake.WakeListener", FakeWake)
        monkeypatch.setattr("jarvis.audio.mic.MicStream", MagicMock())
        self.detector_after = []  # what had loaded when the voice detector was loaded
        monkeypatch.setattr("jarvis.audio.recorder.preload_vad", lambda: h.detector_after.append(list(h.loaded)) or True)
        monkeypatch.setattr(jm, "build_spotify", lambda c: None)
        monkeypatch.setattr(jm, "build_brain", MagicMock())
        monkeypatch.setattr(A, "make_push", lambda d: None)
        monkeypatch.setattr(A, "prefetch_tailnet_name", lambda: (lambda: None))  # never the real tailscale
        monkeypatch.setattr(A, "start_interface", fake_interface)
        for name in ("watch_games", "watch_reminders", "watch_mornings"):
            monkeypatch.setattr(A, name, MagicMock())
        monkeypatch.setattr("jarvis.tray.run_tray", fake_tray)
        monkeypatch.setattr("jarvis.single.release", lambda: h.events.append("released"))

    def run(self, while_open, start=None):
        """Run Jarvis; `while_open()` is what happens while the window is up, then the user quits."""
        def fake_window(url, start_visible, on_ready, minimized=True):
            on_ready(MagicMock())
            assert self.tray.wait(5)
            while_open()
            self.assistant.shutdown()  # the tray's Quit: shutdown first, then the window closes
            return True
        self.monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
        if start is not None:
            return start()
        return self.A.run_voice_app(self.config, tell=lambda text: (self.told.append(text), self.told_once.set()))


def test_a_model_that_fails_leaves_jarvis_open_says_why_and_never_greets(tmp_path, monkeypatch):
    def boom():
        raise RuntimeError("CUDA out of memory")
    h = Harness(tmp_path, monkeypatch, load_voice=boom)
    snaps = []
    def while_open():
        assert h.told_once.wait(5)
        snaps.append(h.hub.current_startup())
    assert h.run(while_open) == 0
    msg = LOAD_FAILED.format(what="the voice", log=tmp_path / "logs" / "jarvis.log")
    assert h.told == [msg]
    assert snaps == [{"type": "startup", "ready": False, "loading": None, "error": msg}]
    assert h.loaded == ["speech recognition", "the voice"] and h.spoken == []
    assert not h.wake_started.is_set()  # the voice loop never ran: nothing listens for "Hey Jarvis"


def test_quit_while_a_model_loads_ends_jarvis_without_a_greeting(tmp_path, monkeypatch):
    loading, release = threading.Event(), threading.Event()
    def slow_voice():
        loading.set()
        release.wait(5)
    h = Harness(tmp_path, monkeypatch, load_voice=slow_voice)
    def while_open():
        assert loading.wait(5)
        threading.Timer(0.2, release.set).start()  # the load ends a moment after Quit
    assert h.run(while_open) == 0
    assert h.loaded == ["speech recognition", "the voice"]  # not the wake word after Quit
    assert h.spoken == [] and not h.wake_started.is_set()


def test_a_greeting_that_fails_does_not_leave_jarvis_deaf(tmp_path, monkeypatch):
    def no_sound(lines, stop):
        raise OSError("no output device")
    h = Harness(tmp_path, monkeypatch, speak=no_sound)
    def while_open():
        assert h.wake_started.wait(5)
    assert h.run(while_open) == 0
    assert h.wake_started.is_set()
    assert h.hub.current_startup()["ready"] is True


def test_no_greeting_when_paused_while_the_models_loaded(tmp_path, monkeypatch):
    loading, release = threading.Event(), threading.Event()
    def slow_voice():
        loading.set()
        release.wait(5)
    h = Harness(tmp_path, monkeypatch, load_voice=slow_voice)
    def while_open():
        assert loading.wait(5)
        h.assistant.set_paused(True)  # tray "Pause" during the start
        release.set()
        assert h.wake_started.wait(5)  # the loop runs (paused), so "Resume" works
    assert h.run(while_open) == 0
    assert h.spoken == []


def test_a_model_that_fails_under_pythonw_says_why_in_a_box(tmp_path, monkeypatch):
    # `python -m jarvis` runs __main__.py as the module "__main__", not "jarvis.__main__". Here a second copy of
    # it stands in for that: it is the one that knows there is no console, so its message box must be used.
    import importlib.util
    import types
    import jarvis.__main__ as jm
    from jarvis import single
    spec = importlib.util.spec_from_file_location("jarvis_started_as_main", jm.__file__)
    started = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(started)
    boxes = []
    started._windowless = True
    started.msgbox = types.SimpleNamespace(show=boxes.append)
    monkeypatch.setattr(single, "claim", lambda: True)
    def boom():
        raise RuntimeError("CUDA out of memory")
    h = Harness(tmp_path, monkeypatch, load_voice=boom)
    def while_open():
        for _ in range(50):
            if boxes or h.told:
                break
            threading.Event().wait(0.1)
    assert h.run(while_open, start=lambda: started.run_voice(h.config)) == 0
    assert boxes == [LOAD_FAILED.format(what="the voice", log=tmp_path / "logs" / "jarvis.log")]


def test_reminders_and_mornings_run_even_when_a_model_fails(tmp_path, monkeypatch):
    # The page and the phone still hear of due reminders: only the voice is missing.
    def boom():
        raise RuntimeError("CUDA out of memory")
    h = Harness(tmp_path, monkeypatch, load_voice=boom)
    assert h.run(lambda: h.told_once.wait(5)) == 0
    assert h.told
    assert h.A.watch_reminders.call_count == 1 and h.A.watch_mornings.call_count == 1


def test_a_reminder_due_while_the_models_load_is_said_after_the_greeting(tmp_path, monkeypatch):
    loading, release, said = threading.Event(), threading.Event(), threading.Event()
    def slow_voice():
        loading.set()
        release.wait(5)
    h = Harness(tmp_path, monkeypatch, load_voice=slow_voice)
    watched = []
    monkeypatch.setattr(h.A, "watch_reminders", lambda reminders, assistant, **kw: watched.append(assistant))
    def say_due(self):
        h.spoken.extend(self._take_due())
        said.set()
    monkeypatch.setattr(h.A.Assistant, "run_announcement", say_due)
    def while_open():
        assert loading.wait(5)
        assert watched, "reminders are not being watched while the models load"
        watched[0].announce(["Your tea is ready, sir."])  # the voice is not loaded yet: queued, not said
        assert h.spoken == []
        release.set()
        assert said.wait(5)
    assert h.run(while_open) == 0
    assert h.spoken == [h.A.GREETING, "Your tea is ready, sir."]


def test_quit_while_a_model_loads_frees_the_way_for_a_new_start_at_once(tmp_path, monkeypatch):
    # A start right after Quit must not find a dying Jarvis that answers "shown" and then vanishes.
    loading, after_quit = threading.Event(), []
    h = None
    def slow_voice():
        loading.set()
        for _ in range(50):  # the load goes on after Quit, as a real one would
            if "released" in h.events:
                break
            threading.Event().wait(0.1)
        after_quit.extend(h.events)
    h = Harness(tmp_path, monkeypatch, load_voice=slow_voice)
    assert h.run(lambda: loading.wait(5)) == 0
    assert after_quit == ["server stopped", "released"]  # both while the model was still loading; port first


# --- the brain is built after the window is up ------------------------------------------------------------------

def test_the_brain_is_built_after_the_window_is_up_and_given_to_the_interface(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    window_up, built = threading.Event(), {}
    brain = MagicMock()

    def slow_brain(config, spotify=None, **kw):
        built["window_was_up"] = window_up.wait(5)  # the old order built it first, before the window could open
        return brain
    h = Harness(tmp_path, monkeypatch)
    service = MagicMock(config=h.config)
    monkeypatch.setattr(jm, "build_brain", slow_brain)
    monkeypatch.setattr(jm, "build_spotify", lambda c: "spotify")
    interface = h.A.start_interface
    def interface_with_service(config, path, hub, brain_, spotify_, assistant, *a, **kw):
        built["brain_at_start"] = (brain_, spotify_, assistant.brain)
        assistant.service = service
        return interface(config, path, hub, brain_, spotify_, assistant, *a, **kw)
    monkeypatch.setattr(h.A, "start_interface", interface_with_service)
    def fake_tray(assistant, open_ui, on_quit, address):
        h.assistant = assistant
        window_up.set()
        h.tray.set()
    monkeypatch.setattr("jarvis.tray.run_tray", fake_tray)
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    assert built["window_was_up"] is True
    assert built["brain_at_start"] == (None, None, None)  # nothing built yet when the interface started
    service.attach.assert_called_once_with(brain, "spotify", built_with=h.config)
    assert h.assistant.brain is brain and h.assistant.spotify == "spotify"
    assert h.A.watch_reminders.call_count == 1 and h.A.watch_mornings.call_count == 1
    assert h.A.watch_games.call_count == 1
    assert h.loaded == ["speech recognition", "the voice", "the wake word"]


def test_start_up_events_keep_their_order_with_the_brain_step(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    seen = []
    def while_open():
        assert h.wake_started.wait(5)
    import jarvis.web.hub as hubmod
    real_startup = hubmod.Hub.startup
    def spy(self, **kw):
        seen.append((kw.get("loading"), kw.get("ready"), kw.get("error")))
        return real_startup(self, **kw)
    monkeypatch.setattr(hubmod.Hub, "startup", spy)
    assert h.run(while_open) == 0
    assert seen == [("speech recognition", None, None), ("speech recognition", None, None), ("the voice", None, None),
                    ("the wake word", None, None), (None, True, None)]


def test_a_brain_that_cannot_be_built_says_why_and_leaves_jarvis_open(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(jm, "build_brain", MagicMock(side_effect=RuntimeError("no key")))
    assert h.run(lambda: h.told_once.wait(5)) == 0
    assert h.told == [LOAD_FAILED.format(what="his brain", log=tmp_path / "logs" / "jarvis.log")]
    assert not h.wake_started.is_set() and h.spoken == []  # never ready, never greets


def test_a_brain_that_cannot_be_built_is_told_to_the_interface_in_the_same_words(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    h = Harness(tmp_path, monkeypatch)
    service = MagicMock(config=h.config)
    monkeypatch.setattr(jm, "build_brain", MagicMock(side_effect=RuntimeError("no key")))
    interface = h.A.start_interface
    def interface_with_service(config, path, hub, brain_, spotify_, assistant, *a, **kw):
        assistant.service = service
        return interface(config, path, hub, brain_, spotify_, assistant, *a, **kw)
    monkeypatch.setattr(h.A, "start_interface", interface_with_service)
    assert h.run(lambda: h.told_once.wait(5)) == 0
    service.fail.assert_called_once_with(LOAD_FAILED.format(what="his brain", log=tmp_path / "logs" / "jarvis.log"))
    service.attach.assert_not_called()


def test_quit_while_the_brain_is_built_closes_what_it_started_and_watches_nothing(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    building, release = threading.Event(), threading.Event()
    brain = MagicMock()
    def slow_brain(config, spotify=None, **kw):
        building.set()
        release.wait(5)
        return brain
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(jm, "build_brain", slow_brain)
    def while_open():
        assert building.wait(5)
        threading.Timer(0.2, release.set).start()
    assert h.run(while_open) == 0
    for _ in range(50):
        if brain.ollama.close.called:
            break
        threading.Event().wait(0.1)
    brain.ollama.close.assert_called()
    assert h.A.watch_reminders.call_count == 0


def test_the_tailnet_name_is_looked_up_ahead_and_again_on_refresh(monkeypatch):
    import jarvis.web.server as server
    from jarvis import assistant as A
    names = iter(["pc.tail1.ts.net", "other.ts.net"])
    calls = []
    def fake_lookup():
        calls.append(threading.current_thread().name)
        return next(names)
    monkeypatch.setattr(server, "tailscale_dns_name", fake_lookup)
    lookup = A.prefetch_tailnet_name()
    assert lookup() == "pc.tail1.ts.net" and calls == ["tailnet"]  # the first answer came from the thread
    assert lookup() == "other.ts.net" and len(calls) == 2  # the refresh asks again


# --- the window first: nothing heavy begins until it has reported ready ---------------------------------------

def test_nothing_heavy_begins_before_the_window_reports_ready(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    h = Harness(tmp_path, monkeypatch)
    seen = {}
    window_ready = threading.Event()
    def brain_started(config, spotify=None, **kw):
        seen["window_ready_when_brain_began"] = window_ready.is_set()
        return MagicMock()
    monkeypatch.setattr(jm, "build_brain", brain_started)
    def fake_window(url, start_visible, on_ready, minimized=True):
        threading.Event().wait(0.4)  # a slow window: an ungated start would have begun long before
        seen["models_loaded_when_window_ready"] = list(h.loaded)
        window_ready.set()
        on_ready(MagicMock())
        assert h.tray.wait(5)
        assert h.wake_started.wait(5)
        h.assistant.shutdown()
        return True
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    assert h.A.run_voice_app(h.config) == 0
    assert seen == {"models_loaded_when_window_ready": [], "window_ready_when_brain_began": True}


def test_the_brain_is_built_while_the_models_load_and_ready_waits_for_both(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    brain_began, release = threading.Event(), threading.Event()
    def slow_brain(config, spotify=None, **kw):
        brain_began.set()
        release.wait(5)
        return MagicMock()
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(jm, "build_brain", slow_brain)
    state = {}
    def while_open():
        assert brain_began.wait(5)
        for _ in range(50):  # the models do not wait for the brain
            if h.loaded == ["speech recognition", "the voice", "the wake word"]:
                break
            threading.Event().wait(0.05)
        state["loaded_while_brain_builds"] = list(h.loaded)
        state["ready_early"] = h.hub.current_startup()["ready"]
        release.set()
        assert h.wake_started.wait(5)
    assert h.run(while_open) == 0
    assert state == {"loaded_while_brain_builds": ["speech recognition", "the voice", "the wake word"],
                     "ready_early": False}


def test_no_window_to_wait_for_starts_at_once(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(h.A, "WINDOW_WAIT_S", 30.0)
    def fake_window(url, start_visible, on_ready, minimized=True):
        return False  # no pywebview: the tray alone
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    def tray_alone(assistant, open_ui, on_quit=None, address=None):
        h.assistant = assistant
        assert h.wake_started.wait(5)  # ready well before the 30 s wait would have ended
        assistant.shutdown()
    monkeypatch.setattr("jarvis.tray.run_tray", tray_alone)
    assert h.A.run_voice_app(h.config) == 0
    assert h.loaded == ["speech recognition", "the voice", "the wake word"]


def test_a_window_that_never_reports_is_waited_for_only_a_short_while(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(h.A, "WINDOW_WAIT_S", 0.3)
    def fake_window(url, start_visible, on_ready, minimized=True):
        assert h.wake_started.wait(5)  # Jarvis got ready although the window never called on_ready
        h.assistant = h.A_assistant
        h.assistant.shutdown()
        return True
    orig = h.A.Assistant
    class Spy(orig):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            h.A_assistant = self
    monkeypatch.setattr(h.A, "Assistant", Spy)
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    assert h.A.run_voice_app(h.config) == 0


def test_quit_while_waiting_for_the_window_does_not_hang(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(h.A, "WINDOW_WAIT_S", 30.0)
    spied = {}
    orig = h.A.Assistant
    class Spy(orig):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            spied["a"] = self
    monkeypatch.setattr(h.A, "Assistant", Spy)
    def fake_window(url, start_visible, on_ready, minimized=True):
        spied["a"].shutdown()  # Quit before the window ever reported ready
        return True
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    import time
    t = time.monotonic()
    assert h.A.run_voice_app(h.config) == 0
    assert time.monotonic() - t < 5
    assert h.loaded == [] and h.spoken == []


def test_quit_while_waiting_for_the_window_builds_nothing(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr(h.A, "WINDOW_WAIT_S", 30.0)
    started = []
    monkeypatch.setattr(jm, "build_spotify", lambda c: started.append("spotify"))
    monkeypatch.setattr(jm, "build_brain", lambda *a, **kw: started.append("brain"))
    spied = {}
    orig = h.A.Assistant
    class Spy(orig):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            spied["a"] = self
    monkeypatch.setattr(h.A, "Assistant", Spy)
    def fake_window(url, start_visible, on_ready, minimized=True):
        spied["a"].shutdown()  # Quit before the window ever reported ready
        return True
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    assert h.A.run_voice_app(h.config) == 0
    time.sleep(0.5)  # a brain thread that was started anyway would have begun by now
    assert started == [] and not [t for t in threading.enumerate() if t.name == "brain"]


# --- projects: in place before the first page connects; the tools come with the brain ------------------------------

def test_the_hub_and_the_interface_have_a_new_chat_with_no_project_before_the_brain(tmp_path, monkeypatch):
    import jarvis.__main__ as jm
    from jarvis.projects import Projects
    Projects(tmp_path).open("boat")
    seen = {}
    h = Harness(tmp_path, monkeypatch)
    def fake_interface(config, path, hub, brain, spotify, assistant, *a, **kw):
        seen["hub_project"], seen["store"], seen["brain"] = hub.project, kw.get("projects"), brain
        seen["chat"] = hub.chat
        h.hub = hub
        assistant.stop_interface = lambda: None
        return "http://127.0.0.1:8765"
    monkeypatch.setattr(h.A, "start_interface", fake_interface)
    build = MagicMock()
    monkeypatch.setattr(jm, "build_brain", build)
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    assert seen["hub_project"] is None and seen["brain"] is None and seen["chat"]
    assert seen["store"].current() is None  # every start opens a new general chat, the project closed
    assert build.call_args.kwargs["projects"] is seen["store"]  # one store: the hub follows what the brain opens


def test_the_harness_never_runs_the_real_tailscale(tmp_path, monkeypatch):
    import jarvis.web.server as server
    ran = []
    monkeypatch.setattr(server.subprocess, "run", lambda *a, **kw: ran.append(a))
    h = Harness(tmp_path, monkeypatch)
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    time.sleep(0.2)  # a lookup in its own thread
    assert ran == []


def test_the_brain_is_built_with_the_settings_as_they_are_when_it_is_built(tmp_path, monkeypatch):
    import dataclasses

    import jarvis.__main__ as jm
    h = Harness(tmp_path, monkeypatch)
    now = dataclasses.replace(h.config, brain_mode="local")  # changed on the page while the models loaded
    service = MagicMock(config=now)
    seen = {}
    brain = MagicMock()
    def build(config, spotify=None, **kw):
        seen["config"] = config
        return brain
    monkeypatch.setattr(jm, "build_brain", build)
    interface = h.A.start_interface
    def interface_with_service(config, path, hub, brain_, spotify_, assistant, *a, **kw):
        assistant.service = service
        return interface(config, path, hub, brain_, spotify_, assistant, *a, **kw)
    monkeypatch.setattr(h.A, "start_interface", interface_with_service)
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    assert seen["config"] is now
    service.attach.assert_called_once_with(brain, None, built_with=now)  # whatever changes after: attach applies it


def test_the_voice_detector_loads_in_the_wake_word_step_with_no_label_of_its_own(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    seen = []
    import jarvis.web.hub as hubmod
    real_startup = hubmod.Hub.startup
    def spy(self, **kw):
        seen.append(kw.get("loading"))
        return real_startup(self, **kw)
    monkeypatch.setattr(hubmod.Hub, "startup", spy)
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    assert h.detector_after == [["speech recognition", "the voice", "the wake word"]]  # once, right after the wake word
    assert [s for s in seen if s] == ["speech recognition", "speech recognition", "the voice", "the wake word"]
    assert h.wake_started.is_set()  # the start went on to the voice loop


def test_a_voice_detector_that_fails_to_load_does_not_stop_the_start(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    monkeypatch.setattr("jarvis.audio.recorder.preload_vad", lambda: False)  # failed, logged: tried again on use
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    assert h.wake_started.is_set() and h.told == []


def test_quit_writes_the_last_claude_request_down_but_never_waits_long(tmp_path, monkeypatch):
    """The usage store writes on its own thread; Quit gives it a short, bounded time to finish."""
    import jarvis.__main__ as jm
    from jarvis.usage import Usage
    h = Harness(tmp_path, monkeypatch)
    brain = MagicMock()
    brain.usage = MagicMock(spec=Usage)
    monkeypatch.setattr(jm, "build_brain", MagicMock(return_value=brain))
    assert h.run(lambda: h.wake_started.wait(5)) == 0
    brain.usage.flush.assert_called_once_with(h.A.USAGE_WAIT_S)
    assert 0 < h.A.USAGE_WAIT_S <= 3


# --- the window token (tools and skills, spec 12.1): only Jarvis's own window gets it ------------------------------

def _recording_interface(h, seen):
    def fake_interface(config, path, hub, brain, spotify, assistant, *a, **kw):
        h.hub = hub
        seen["pc_token"] = kw.get("pc_token")
        assistant.stop_interface = lambda: None
        return "http://127.0.0.1:8765"
    return fake_interface


def test_the_window_gets_the_token_and_the_server_knows_it(tmp_path, monkeypatch):
    import re
    h = Harness(tmp_path, monkeypatch)
    seen = {}
    monkeypatch.setattr(h.A, "start_interface", _recording_interface(h, seen))

    def fake_window(url, start_visible, on_ready, minimized=True):
        seen["url"] = url
        on_ready(MagicMock())
        assert h.tray.wait(5)
        h.assistant.shutdown()
        return True
    monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
    assert h.A.run_voice_app(h.config) == 0
    found = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/#pc=([A-Za-z0-9_-]{43})", seen["url"])
    assert found is not None, seen["url"]
    assert int(found.group(1)) == h.config.web_port
    assert found.group(2) == seen["pc_token"]


def test_each_start_makes_a_new_token(tmp_path, monkeypatch):
    tokens = []
    for _ in range(2):
        h = Harness(tmp_path, monkeypatch)
        seen = {}
        monkeypatch.setattr(h.A, "start_interface", _recording_interface(h, seen))

        def fake_window(url, start_visible, on_ready, minimized=True, h=h):
            on_ready(MagicMock())
            assert h.tray.wait(5)
            h.assistant.shutdown()
            return True
        monkeypatch.setattr("jarvis.web.window.open_window_loop", fake_window)
        assert h.A.run_voice_app(h.config) == 0
        tokens.append(seen["pc_token"])
    assert tokens[0] != tokens[1]


def test_start_interface_hands_the_token_to_create_app(tmp_path, monkeypatch):
    from jarvis import assistant as A
    from jarvis.config import Config
    create_app = MagicMock()
    monkeypatch.setattr("jarvis.web.server.create_app", create_app)
    monkeypatch.setattr("jarvis.web.server.start_server", MagicMock())
    monkeypatch.setattr("jarvis.web.server.keep_refreshing", MagicMock())
    monkeypatch.setattr("jarvis.web.service.JarvisService", MagicMock())
    address = A.start_interface(Config(data_dir=tmp_path), tmp_path / "config.toml", MagicMock(), None, None,
                                MagicMock(), None, None, tailnet=lambda: None, pc_token="tok")
    assert address == "http://127.0.0.1:8765"
    assert create_app.call_count == 1
    assert create_app.call_args.kwargs["pc_token"] == "tok"
    create_app.reset_mock()
    A.start_interface(Config(data_dir=tmp_path), tmp_path / "config.toml", MagicMock(), None, None,
                      MagicMock(), None, None, tailnet=lambda: None)
    assert create_app.call_args.kwargs.get("pc_token") is None


def test_the_browser_fallback_never_gets_the_token(tmp_path, monkeypatch):
    h = Harness(tmp_path, monkeypatch)
    seen = {}
    monkeypatch.setattr(h.A, "start_interface", _recording_interface(h, seen))
    monkeypatch.setattr("jarvis.web.window.open_window_loop",
                        lambda url, start_visible, on_ready, minimized=True: False)  # no pywebview: no window
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)

    def fake_tray(assistant, open_ui=None, address=None, **kw):
        seen["open_ui"] = open_ui
        open_ui()  # the tray's "Open" item
        assistant.show_ui()  # a second start of Jarvis, or /api/window/show
        assistant.shutdown()
    monkeypatch.setattr("jarvis.tray.run_tray", fake_tray)
    assert h.A.run_voice_app(h.config) == 0
    assert seen["pc_token"]  # the server still has a token: no browser tab can ever match it
    assert opened == ["http://127.0.0.1:8765", "http://127.0.0.1:8765"]
    assert all("#pc=" not in url and seen["pc_token"] not in url for url in opened)
