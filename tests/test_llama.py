import logging
import subprocess
from unittest.mock import MagicMock

import httpx
import pytest

from jarvis.llama import LlamaServer

URL = "http://127.0.0.1:8081"
EXE = r"C:\llama\llama-server.exe"
ARGS = ("-hf unsloth/Qwen4-35B-A3B-GGUF:UD-Q3_K_XL --load-mode mmap --lazy-mode on --temp 1.0 --top-p 0.95 "
        "--top-k 20 --min-p 0.0 --parallel 1 -c 32768")
LABEL = "unsloth/Qwen4-35B-A3B-GGUF:UD-Q3_K_XL"


@pytest.fixture(autouse=True)
def no_real_exit_hooks(monkeypatch):
    """Nothing a test starts may be left registered to run when pytest itself exits."""
    registered = []
    monkeypatch.setattr("jarvis.llama.atexit.register", registered.append)
    return registered


class FakeHealth:
    """llama-server's /health behind httpx.MockTransport: 'down' (refused), 'loading' (503) or 'ok' (200)."""

    def __init__(self, state="down"):
        self.state, self.paths = state, []

    def handler(self, request):
        self.paths.append(request.url.path)
        if self.state == "down":
            raise httpx.ConnectError("refused", request=request)
        if request.url.path != "/health":
            return httpx.Response(404)
        return httpx.Response(200 if self.state == "ok" else 503, json={"status": self.state})


class FakeProc:
    def __init__(self, on_wait=None):
        self.returncode, self.terminated, self.killed, self._on_wait = None, False, False, on_wait

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 1

    def kill(self):
        self.killed = True
        self.returncode = 1

    def wait(self, timeout=None):
        if self._on_wait:
            self._on_wait(self)
        return self.returncode


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def make(health=None, *, exe=EXE, args=ARGS, url=URL, vision=None, popen=None, clock=None, mmproj="", **kw):
    health = health or FakeHealth()
    http = httpx.Client(base_url=url, transport=httpx.MockTransport(health.handler))
    clock = clock or Clock()
    kw.setdefault("tie", lambda proc: None)  # never the real Windows job in tests
    server = LlamaServer(exe, args, url, LABEL, vision=vision, mmproj=mmproj, http=http, popen=popen or MagicMock(),
                         sleep=clock.sleep, clock=clock, inline=True, **kw)
    return server, health, clock


def launching(health, proc=None, after_polls=2):
    """A popen that starts the fake server: it answers 503 (loading) for a few health checks, then 200."""
    proc = proc or FakeProc()
    polls = {"n": 0}
    original = health.handler

    def handler(request):
        if health.state == "loading":
            polls["n"] += 1
            if polls["n"] > after_polls:
                health.state = "ok"
        return original(request)

    health.handler = handler

    def popen(*a, **k):
        health.state = "loading"
        return proc
    return MagicMock(side_effect=popen), proc


# --- quick questions ---------------------------------------------------------------------------
def test_running_is_health_200_and_loading_is_not_running_yet():
    assert make(FakeHealth("ok"))[0].running() is True
    assert make(FakeHealth("loading"))[0].running() is False
    assert make(FakeHealth("down"))[0].running() is False


def test_is_loaded_follows_health():
    assert make(FakeHealth("ok"))[0].is_loaded(LABEL) is True
    assert make(FakeHealth("loading"))[0].is_loaded(LABEL) is False
    assert make(FakeHealth("down"))[0].is_loaded(LABEL) is None


def test_installed_is_the_configured_label():
    assert make()[0].installed() == [LABEL]


def test_can_start_needs_a_path_and_a_local_url():
    assert make()[0].can_start() is True
    assert make(exe="")[0].can_start() is False
    assert make(url="http://192.168.1.5:8081")[0].can_start() is False


# --- starting ---------------------------------------------------------------------------------
def test_start_builds_the_command_line_from_the_owners_values():
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen)
    assert server.start() is True
    args, kwargs = popen.call_args
    assert args[0] == [EXE, "-hf", LABEL, "--load-mode", "mmap", "--lazy-mode", "on", "--temp", "1.0", "--top-p",
                       "0.95", "--top-k", "20", "--min-p", "0.0", "--parallel", "1", "-c", "32768",
                       "--host", "127.0.0.1", "--port", "8081"]
    assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert kwargs["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
    assert kwargs["stdin"] == kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
    assert kwargs["cwd"] == r"C:\llama"


def test_start_keeps_windows_paths_and_unquotes_quoted_ones():
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen, args=r'--model "D:\my models\q.gguf" --mmproj D:\m\p.gguf -c 4096')
    server.start()
    cmd = popen.call_args.args[0]
    assert cmd[1:7] == ["--model", r"D:\my models\q.gguf", "--mmproj", r"D:\m\p.gguf", "-c", "4096"]


def test_start_waits_while_the_model_loads():
    health = FakeHealth()
    popen, _ = launching(health, after_polls=5)
    server, _, clock = make(health, popen=popen)
    assert server.start() is True and server.running() and clock.t > 0


def test_start_uses_a_server_that_is_already_up_and_never_stops_it():
    server, _, _ = make(FakeHealth("ok"))
    assert server.start() is True
    server._popen.assert_not_called()
    server.release()
    server.close()
    server.check_idle()  # nothing here is Jarvis's to stop
    server._popen.assert_not_called()


def test_start_waits_for_a_server_someone_else_is_loading():
    health = FakeHealth("loading")
    popen, _ = launching(health)
    health.state = "loading"
    server, _, _ = make(health, popen=popen)
    assert server.start() is True
    popen.assert_not_called()  # the port is taken; starting another would fail


def test_start_gives_up_when_the_process_exits_early_and_logs_why(caplog):
    health = FakeHealth()
    proc = FakeProc()
    proc.returncode = 3
    server, _, _ = make(health, popen=MagicMock(return_value=proc))
    with caplog.at_level(logging.WARNING, logger="jarvis.llama"):
        assert server.start() is False
    assert "3" in caplog.text


def test_start_gives_up_after_180_seconds_and_does_not_leave_it_running():
    health = FakeHealth()
    proc = FakeProc()

    def popen(*a, **k):
        health.state = "loading"  # loads for ever
        return proc

    server, _, clock = make(health, popen=MagicMock(side_effect=popen))
    assert server.start() is False
    assert 180 <= clock.t <= 182 and proc.terminated


def test_start_never_raises_when_the_exe_is_missing(caplog):
    server, _, _ = make(popen=MagicMock(side_effect=FileNotFoundError("nope")))
    assert server.start() is False


def test_never_starts_without_a_path_or_a_remote_url():
    for kw in ({"exe": ""}, {"url": "http://192.168.1.5:8081"}):
        server, _, _ = make(**kw)
        assert server.start() is False
        server._popen.assert_not_called()


def test_ensure_starts_in_the_background_and_warming_covers_it():
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen)
    seen = []
    inner = popen.side_effect
    popen.side_effect = lambda *a, **k: (seen.append(server.warming(LABEL)), inner(*a, **k))[1]
    assert server.warming(LABEL) is False
    server.ensure(LABEL)
    assert seen == [True] and server.warming(LABEL) is False and server.running()


# --- stopping ---------------------------------------------------------------------------------
def started(**kw):
    health = FakeHealth()
    popen, proc = launching(health)
    server, _, clock = make(health, popen=popen, **kw)
    assert server.start()
    return server, health, proc, popen, clock


def test_release_stops_a_server_jarvis_started():
    server, _, proc, _, _ = started()
    server.release()
    assert proc.terminated and not proc.killed


def test_release_of_one_model_leaves_the_server_alone():
    server, _, proc, _, _ = started()
    server.release("some-other-label")
    assert not proc.terminated


def test_stop_kills_what_does_not_end_when_asked():
    health = FakeHealth()
    stubborn = FakeProc()
    stubborn.terminate = lambda: setattr(stubborn, "terminated", True)  # ignores it

    def wait(timeout=None):
        if not stubborn.killed:
            raise subprocess.TimeoutExpired("llama-server", timeout)

    stubborn.wait = wait
    popen, _ = launching(health, proc=stubborn)
    server, _, _ = make(health, popen=popen)
    server.start()
    server.release()
    assert stubborn.terminated and stubborn.killed


def test_close_stops_it_once_and_hooks_into_exit(no_real_exit_hooks):
    server, _, proc, _, _ = started()
    assert no_real_exit_hooks == [server.close]
    server.close()
    server.close()
    assert proc.terminated


def test_a_stopped_server_is_started_again_by_the_next_start():
    server, health, proc, popen, _ = started()
    server.release()
    health.state = "down"
    assert server.start() is True
    assert popen.call_count == 2


# --- idle -------------------------------------------------------------------------------------
def test_idle_for_ten_minutes_stops_it():
    server, _, proc, _, clock = started()
    clock.t += 9 * 60
    server.check_idle()
    assert not proc.terminated
    clock.t += 60
    server.check_idle()
    assert proc.terminated


def test_each_use_pushes_the_idle_stop_back():
    server, _, proc, _, clock = started()
    clock.t += 9 * 60
    server.touch()
    clock.t += 9 * 60
    server.check_idle()
    assert not proc.terminated
    clock.t += 2 * 60
    server.check_idle()
    assert proc.terminated


def test_the_idle_stop_is_followed_by_a_clean_restart():
    server, health, proc, popen, clock = started()
    clock.t += 11 * 60
    server.check_idle()
    health.state = "down"
    assert server.running() is False and server.is_loaded(LABEL) is None  # the brain restarts it on connect failure
    assert server.start() is True and popen.call_count == 2


# --- vision stays on Ollama ---------------------------------------------------------------------
def test_see_goes_to_the_ollama_and_starts_it_first():
    vision = MagicMock()
    vision.see.return_value = "A quest log, sir."
    server, _, _ = make(vision=vision)
    assert server.see("qwen2.5vl:7b", "sys", "what is this?", "b64") == "A quest log, sir."
    vision.start.assert_called_once()
    vision.see.assert_called_once_with("qwen2.5vl:7b", "sys", "what is this?", "b64")


def test_see_without_an_ollama_is_a_can_t_reach_error():
    server, _, _ = make()
    with pytest.raises(httpx.HTTPError):
        server.see("m", "s", "q", "b64")


def test_release_everything_also_gives_the_vision_model_back():
    vision = MagicMock()
    server, _, _ = make(vision=vision)
    server.release()
    vision.release.assert_called_once_with()



def test_a_started_server_dies_with_jarvis_even_if_he_crashes():
    # atexit doesn't run on a crash or Task Manager: Windows ends the server with Jarvis instead.
    health = FakeHealth()
    health.state = "down"
    tied = []
    proc = FakeProc()
    server, *_ = make(health, popen=lambda *a, **kw: proc, tie=tied.append)
    server._launch()
    assert tied == [proc]


def test_a_failing_tie_does_not_stop_the_start():
    health = FakeHealth()
    health.state = "down"

    def boom(proc):
        raise OSError("no job objects")

    server, *_ = make(health, popen=lambda *a, **kw: FakeProc(), tie=boom)
    assert server._launch() is True


# --- vision in llama-server itself (a projector is set) ------------------------------------------
MMPROJ = r"C:\models\mmproj-BF16.gguf"


class VisionHealth(FakeHealth):
    """/health plus /v1/chat/completions; every chat request is kept."""

    def __init__(self, state="ok", reply=None, status=200):
        super().__init__(state)
        self.requests, self.reply, self.status = [], reply, status

    def handler(self, request):
        if request.url.path == "/v1/chat/completions" and self.state == "ok":
            self.paths.append(request.url.path)
            self.requests.append(request)
            return httpx.Response(self.status, json=self.reply)
        return super().handler(request)


def answer(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_command_line_adds_the_projector_before_host_and_port():
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen, mmproj=MMPROJ)
    server.start()
    cmd = popen.call_args[0][0]
    assert cmd[-6:] == ["--mmproj", MMPROJ, "--host", "127.0.0.1", "--port", "8081"]


def test_command_line_without_a_projector_is_unchanged():
    from jarvis.llama import command_line
    assert "--mmproj" not in command_line(EXE, ARGS, URL)
    assert command_line(EXE, "-c 1", URL, MMPROJ) == [EXE, "-c", "1", "--mmproj", MMPROJ, "--host", "127.0.0.1",
                                                      "--port", "8081"]


def test_see_with_a_projector_asks_llama_server_and_leaves_ollama_alone():
    import json
    health = VisionHealth(reply=answer("A quest log, sir."))
    vision = MagicMock()
    server, _, clock = make(health, vision=vision, mmproj=MMPROJ)
    clock.t = 100.0
    assert server.see("qwen2.5vl:7b", "sys", "what is this?", "QUJD") == "A quest log, sir."
    vision.start.assert_not_called()
    vision.see.assert_not_called()
    (request,) = health.requests
    body = json.loads(request.content)
    assert request.method == "POST" and request.extensions["timeout"]["read"] == 60.0
    assert body["max_tokens"] == 160 and body["stream"] is False
    assert body["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": [
            {"type": "text", "text": "what is this?"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}]}]
    assert server._last_used == 100.0  # the idle clock restarted


def test_see_with_a_projector_starts_the_server_first():
    health = FakeHealth()
    popen, _ = launching(health)
    health.reply, health.status, health.requests = answer("Fine."), 200, []
    original = health.handler

    def handler(request):
        if request.url.path == "/v1/chat/completions":
            health.requests.append(request)
            return httpx.Response(200, json=health.reply)
        return original(request)

    health.handler = handler
    server, _, _ = make(health, popen=popen, mmproj=MMPROJ)
    assert server.see("m", "s", "q", "QUJD") == "Fine." and popen.call_count == 1 and len(health.requests) == 1


def test_see_strips_a_think_block_and_trims():
    health = VisionHealth(reply=answer("<think>\nhmm, a screen\n</think>\n\n  Visual Studio, sir.  \n"))
    server, _, _ = make(health, mmproj=MMPROJ)
    assert server.see("m", "s", "q", "b") == "Visual Studio, sir."


def test_see_strips_a_think_block_that_was_cut_off_before_it_closed():
    for text in ("<think>hmm, a screen with code", "Visual Studio.<think>and then I wonder", "<think>"):
        health = VisionHealth(reply=answer(text))
        server, _, _ = make(health, mmproj=MMPROJ)
        said = server.see("m", "s", "q", "b")
        assert "think" not in said and "hmm" not in said and "wonder" not in said
    assert said == ""


def test_see_with_a_projector_but_no_server_is_a_can_t_reach_error():
    server, _, _ = make(FakeHealth(), exe="", mmproj=MMPROJ)  # nothing answers and it can't be started
    with pytest.raises(httpx.HTTPError):
        server.see("m", "s", "q", "b")


def test_see_with_a_projector_server_error_is_an_http_error():
    health = VisionHealth(reply={"error": "boom"}, status=500)
    server, _, _ = make(health, mmproj=MMPROJ)
    with pytest.raises(httpx.HTTPError):
        server.see("m", "s", "q", "b")


@pytest.mark.parametrize("reply", [{}, {"choices": []}, {"choices": [{"message": {}}]}])
def test_see_with_an_odd_reply_says_nothing_rather_than_crashing(reply):
    server, _, _ = make(VisionHealth(reply=reply), mmproj=MMPROJ)
    assert server.see("m", "s", "q", "b") == ""


def test_a_release_queued_behind_a_long_start_cancels_the_start():
    proc, health = FakeProc(), FakeHealth("down")

    def popen(*a, **k):
        health.state = "loading"
        return proc

    server, _, clock = make(health, popen=MagicMock(side_effect=popen))
    queued = []
    server._submit = queued.append  # the worker is busy with this very start: the release can only queue

    def sleep(seconds):
        clock.t += seconds
        if clock.t >= 3 and not queued:
            server.release()  # a game started mid-load

    server._sleep = sleep
    assert server.start() is False
    assert proc.terminated and clock.t < 10  # stopped at once, not after the 180 s wait
    assert server._proc is None


def test_an_ensure_after_a_release_starts_normally_again():
    server, health, clock = make(FakeHealth("down"), popen=MagicMock(return_value=FakeProc()))
    server.release()
    health.state = "ok"
    server.ensure("m")
    assert server.start() is True


def test_a_start_that_becomes_ready_calls_on_ready_once():
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen)
    called = []
    server.on_ready = lambda: called.append(1)
    assert server.start() is True and called == [1]
    assert server.start() is True and called == [1]  # already up: no second warm-up


def test_an_on_ready_that_fails_is_logged_and_the_start_still_counts(caplog):
    health = FakeHealth()
    popen, _ = launching(health)
    server, _, _ = make(health, popen=popen)

    def boom():
        raise RuntimeError("nope")
    server.on_ready = boom
    assert server.start() is True
    assert "ready callback failed" in caplog.text
