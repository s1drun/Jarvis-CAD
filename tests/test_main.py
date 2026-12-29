from unittest.mock import MagicMock, patch

from jarvis.__main__ import run_setup, run_text_mode
from jarvis.config import load_config


class StubBrain:
    def __init__(self):
        self.heard, self.said = [], []

    def note_said(self, text):
        self.said.append(text)

    def respond(self, text):
        self.heard.append(text)
        yield "First sentence."
        yield "Second one."


def feed(*lines):
    it = iter(lines)

    def input_fn(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return input_fn


def test_text_mode_echoes_brain_sentences():
    brain, out = StubBrain(), []
    run_text_mode(brain, input_fn=feed("hello"), print_fn=out.append)
    assert brain.heard == ["hello"]
    assert out == ["jarvis> First sentence.", "jarvis> Second one."]


def test_text_mode_quit():
    brain, out = StubBrain(), []
    run_text_mode(brain, input_fn=feed("", "quit", "never"), print_fn=out.append)
    assert brain.heard == []


def test_text_mode_writes_the_last_claude_request_down_on_quit():
    from jarvis.usage import Usage
    brain = StubBrain()
    brain.usage = MagicMock(spec=Usage)
    run_text_mode(brain, input_fn=feed("hello", "quit"), print_fn=lambda *a: None)
    brain.usage.flush.assert_called_once()


def test_setup_saves_city(tmp_path, monkeypatch):
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "secret")
    cfg_path = tmp_path / "config.toml"
    sp = MagicMock()
    sp.current_user.return_value = {"display_name": "Alex"}
    client = MagicMock()
    with patch("jarvis.__main__.make_spotify", return_value=sp), \
         patch("jarvis.__main__.anthropic.Anthropic", return_value=client):
        run_setup(cfg_path, input_fn=feed("Tallinn"), print_fn=lambda *a: None)
    assert load_config(cfg_path).home_city == "Tallinn"
    sp.current_user.assert_called_once()
    assert client.messages.create.call_args.kwargs["model"] == "claude-haiku-5-5"


def test_setup_reports_missing_claude_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    out = []
    client = MagicMock()
    client.messages.create.side_effect = TypeError("Could not resolve authentication method")
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=client):
        run_setup(tmp_path / "config.toml", input_fn=feed("Tartu"), print_fn=out.append)
    text = "\n".join(map(str, out))
    assert "ant auth login" in text and "ANTHROPIC_API_KEY" in text
    assert "SPOTIFY_CLIENT_ID" in text


def test_claude_client_has_short_timeout():
    from jarvis.__main__ import make_claude_client
    c = make_claude_client()
    assert c.max_retries == 1
    assert c.timeout.read <= 30 and c.timeout.connect <= 5


def test_voice_mode_skips_spotify_without_cached_token(tmp_path, monkeypatch):
    from jarvis.__main__ import build_spotify
    from jarvis.config import Config
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "s")
    assert build_spotify(Config(data_dir=tmp_path)) is None


import subprocess  # noqa: E402

import pytest  # noqa: E402

from jarvis.__main__ import setup_tailscale  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_tailscale(monkeypatch, request):
    """Setup tests must never change the real Tailscale config on this PC."""
    if "setup_tailscale" not in request.node.name:
        monkeypatch.setattr("jarvis.__main__.setup_tailscale", lambda *a, **k: None)


def fake_run(stdout="", stderr="", code=0, exc=None):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if exc:
            raise exc
        return subprocess.CompletedProcess(cmd, code, stdout=stdout, stderr=stderr)
    run.calls = calls
    return run


def test_setup_tailscale_serves_the_port():
    out, run = [], fake_run(stdout="Available within your tailnet:\n\nhttps://pc.tail1234.ts.net/\n|-- proxy http://127.0.0.1:8765\n")
    setup_tailscale(8765, run=run, print_fn=out.append)
    assert run.calls[0][-3:] == ["serve", "--bg", "http://127.0.0.1:8765"]
    assert any("https://pc.tail1234.ts.net" in line for line in out)


def test_setup_tailscale_explains_https_step():
    out = []
    setup_tailscale(8765, run=fake_run(stderr="Serve is not enabled on your tailnet. To enable, visit:\n"
                                              "https://login.tailscale.com/f/serve?node=abc", code=1),
                    print_fn=out.append)
    text = "\n".join(out)
    assert "HTTPS" in text and "https://login.tailscale.com/f/serve?node=abc" in text


def test_setup_tailscale_waiting_for_approval_times_out_gracefully():
    out = []
    exc = subprocess.TimeoutExpired(["tailscale"], 10, output="To enable, visit:\nhttps://login.tailscale.com/f/serve?node=x\n")
    setup_tailscale(8765, run=fake_run(exc=exc), print_fn=out.append)
    assert "https://login.tailscale.com/f/serve?node=x" in "\n".join(out)


def test_setup_tailscale_missing_continues():
    out = []
    setup_tailscale(8765, run=fake_run(exc=FileNotFoundError("tailscale")), print_fn=out.append)
    assert "this PC only" in "\n".join(out)


def test_local_client_points_at_ollama():
    from jarvis.__main__ import make_local_client
    from jarvis.config import Config
    c = make_local_client(Config())
    assert str(c.base_url).rstrip("/") == "http://127.0.0.1:11434"
    assert c.max_retries == 0 and c.timeout.connect == 3.0 and c.timeout.read == 120.0


def test_build_brain_loads_local_model_only_in_local_mode(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.config import Config
    ollama = MagicMock()
    b = build_brain(Config(brain_mode="local", local_model="mistral-small:24b", data_dir=tmp_path), spotify=MagicMock(),
                    ollama=ollama)
    ollama.ensure.assert_called_once_with("mistral-small:24b")
    assert b.ollama is ollama and b.local_client is not None
    other = MagicMock()
    build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=other)
    other.ensure.assert_not_called()


# --- reminders ----------------------------------------------------------------------------------
import time  # noqa: E402

from jarvis.config import Config  # noqa: E402
from jarvis.reminders import Reminders  # noqa: E402


def test_build_brain_keeps_reminders_in_the_data_folder(tmp_path):
    from jarvis.__main__ import build_brain
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert b.ctx.reminders.path == tmp_path / "reminders.json"


def test_build_brain_keeps_memory_in_the_data_folder(tmp_path):
    from jarvis.__main__ import build_brain
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert b.ctx.memory.path == tmp_path / "memory.json"


def test_build_brain_gives_the_tools_their_store(tmp_path):
    import os
    from pathlib import Path

    from jarvis.__main__ import build_brain
    from jarvis.addons.store import Addons
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.addons, Addons)
    assert b.ctx.addons.root == Path(os.path.realpath(tmp_path))
    assert (tmp_path / "tools").is_dir() and (tmp_path / "skills").is_dir()


def test_build_brain_gives_cad_the_help_lookup_and_starts_its_index_only_when_asked(tmp_path, monkeypatch):
    from jarvis.__main__ import build_brain
    from jarvis.tools import cad_lookup
    started = []
    monkeypatch.setattr(cad_lookup.HelpIndex, "start", lambda self: started.append(self.db))
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert b.ctx.cad.lookup is not None and started == []  # tests never unpack the real help
    assert b.ctx.cad.run("cad_lookup", {"query": "rib"}) in (
        "I'm still reading SolidWorks' help, sir; ask again in a minute.",
        "SolidWorks' API help isn't installed on this PC, sir.")
    build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock(), start_help_index=True)
    assert started == [tmp_path / "solidworks_help.db"]


def test_text_mode_prints_what_comes_due_and_stops_watching(tmp_path):
    clock = [time.time()]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "tea")
    clock[0] += 60
    out = []

    def wait_then_quit(prompt=""):
        for _ in range(300):
            if out:
                break
            time.sleep(0.01)
        return "quit"

    brain = StubBrain()
    run_text_mode(brain, input_fn=wait_then_quit, print_fn=out.append, reminders=r, every_s=0.01)
    assert out == ["jarvis> Sir, your tea timer is done."]
    assert brain.said == ["Sir, your tea timer is done."]  # so a typed reply has its context
    r.add_timer(1)
    clock[0] += 5
    time.sleep(0.1)
    assert len(out) == 1  # no longer watching once text mode ends


def test_build_brain_can_control_the_pc(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.pc import PC
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.pc, PC)


def test_build_brain_can_look_at_the_screen(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.screen import Screen
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.screen, Screen)


def test_build_brain_offers_the_briefing(tmp_path):
    from jarvis.tools.registry import TOOLS
    assert any(t["name"] == "morning_briefing" and t["input_schema"]["properties"] == {} for t in TOOLS)


# --- Google Calendar ---------------------------------------------------------------------------
def _setup_with(tmp_path, monkeypatch, google: bool):
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    if google:
        monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
        monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    else:
        monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
        monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f"data_dir = '{(tmp_path / 'data').as_posix()}'\n")
    out = []
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=MagicMock()), \
         patch("jarvis.__main__.gcal.sign_in", return_value="Google Calendar connected.") as sign_in:
        run_setup(cfg_path, input_fn=feed("Tartu"), print_fn=out.append)
    return sign_in, "\n".join(map(str, out))


def test_setup_signs_in_to_google_when_configured(tmp_path, monkeypatch):
    sign_in, text = _setup_with(tmp_path, monkeypatch, google=True)
    sign_in.assert_called_once_with(tmp_path / "data" / "google_token.json")
    assert "Google Calendar connected." in text


def test_setup_explains_google_when_not_configured(tmp_path, monkeypatch):
    sign_in, text = _setup_with(tmp_path, monkeypatch, google=False)
    sign_in.assert_not_called()
    assert "GOOGLE_CLIENT_ID" in text and "docs/manual.md" in text


def test_setup_survives_a_failed_google_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    out = []
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=MagicMock()), \
         patch("jarvis.__main__.gcal.sign_in", side_effect=RuntimeError("closed the browser")), \
         patch("jarvis.__main__.setup_tailscale"):
        run_setup(tmp_path / "config.toml", input_fn=feed("Tartu"), print_fn=out.append)
    text = "\n".join(map(str, out))
    assert "Google sign-in failed" in text and "Setup done." in text


def test_build_brain_gives_the_tools_a_calendar(tmp_path, monkeypatch):
    from jarvis.__main__ import build_brain
    from jarvis.config import Config
    from jarvis.tools.calendar import Calendar
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.calendar, Calendar) and b.ctx.calendar.client is None


# --- whatever fails while starting ends up in the log -------------------------------------------
import logging  # noqa: E402
import threading  # noqa: E402
import sys  # noqa: E402

import jarvis.__main__ as jarvis_main  # noqa: E402


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    """main() on its own config and data folder; the log handler and thread hook it installs are put back."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "config.toml").write_text('home_city = "Tartu"\n', encoding="utf-8")
    monkeypatch.setattr(jarvis_main, "CONFIG_PATH", tmp_path / "config.toml")
    monkeypatch.setattr(jarvis_main, "_log_handler", None)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield tmp_path / "Jarvis" / "logs" / "jarvis.log"
    for handler in [h for h in root.handlers if h not in before]:
        root.removeHandler(handler)
        handler.close()
    root.setLevel(level)


def test_a_config_that_cannot_be_loaded_is_logged(log_file, monkeypatch):
    # Started by autostart (pythonw.exe) there is no console: the log is the only place a traceback can go.
    monkeypatch.setattr(jarvis_main, "load_config", MagicMock(side_effect=ValueError("Mic gain must be 1 to 20")))
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(return_value=0))
    assert jarvis_main.main([]) == 1
    text = log_file.read_text(encoding="utf-8")
    assert "Mic gain must be 1 to 20" in text and "Traceback" in text
    jarvis_main.run_voice.assert_not_called()


def test_a_failed_start_is_logged_and_exits_non_zero(log_file, monkeypatch, capsys):
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(side_effect=RuntimeError("no microphone")))
    assert jarvis_main.main([]) == 1
    text = log_file.read_text(encoding="utf-8")
    assert "no microphone" in text and "Traceback" in text
    err = capsys.readouterr().err  # from a console, say where to look
    assert "no microphone" in err and "jarvis.log" in err


def test_a_failed_start_is_logged_in_the_configs_data_folder(log_file, tmp_path, monkeypatch):
    (tmp_path / "config.toml").write_text(f"home_city = 'Tartu'\ndata_dir = '{(tmp_path / 'data').as_posix()}'\n",
                                          encoding="utf-8")
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(side_effect=RuntimeError("no microphone")))
    assert jarvis_main.main([]) == 1
    assert "no microphone" in (tmp_path / "data" / "logs" / "jarvis.log").read_text(encoding="utf-8")
    assert not log_file.exists() or "no microphone" not in log_file.read_text(encoding="utf-8")


def test_a_thread_that_dies_is_logged(log_file, monkeypatch):
    # e.g. the wake word models failing to load: the 'assistant' thread dies and Jarvis sits in the tray, deaf.
    def voice(config, minimized=False):
        def fail():
            raise RuntimeError("no wake model")
        worker = threading.Thread(target=fail, name="assistant")
        worker.start()
        worker.join()
        return 0

    monkeypatch.setattr(jarvis_main, "run_voice", voice)
    assert jarvis_main.main([]) == 0
    text = log_file.read_text(encoding="utf-8")
    assert "assistant" in text and "no wake model" in text and "Traceback" in text


# --- Spotify when Jarvis starts before the network is up ----------------------------------------
import json  # noqa: E402

import requests  # noqa: E402
from spotipy.exceptions import SpotifyOauthError  # noqa: E402
from spotipy.oauth2 import SpotifyOAuth  # noqa: E402

from jarvis.tools.spotify import SCOPES, SpotifyController  # noqa: E402


@pytest.mark.parametrize("failure", [requests.exceptions.ConnectionError("no network yet"),
                                     SpotifyOauthError("error: server_error", error="server_error")])
def test_spotify_stays_on_when_the_login_cannot_be_refreshed_at_start(tmp_path, monkeypatch, failure):
    # The saved login is over an hour old at nearly every start, so it is refreshed over the network there and
    # then. Failing at that (Wi-Fi not up yet at login) is not the same as never having logged in.
    from jarvis.__main__ import build_spotify
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "s")
    (tmp_path / "spotify_token.json").write_text(json.dumps(
        {"access_token": "old", "refresh_token": "r", "token_type": "Bearer", "scope": SCOPES,
         "expires_in": 3600, "expires_at": int(time.time()) - 7200}), encoding="utf-8")
    network_up = []

    def refresh(self, refresh_token):  # stands in for the request to Spotify's login server
        if not network_up:
            raise failure
        return {"access_token": "fresh", "refresh_token": refresh_token, "scope": SCOPES,
                "expires_at": int(time.time()) + 3600}

    monkeypatch.setattr(SpotifyOAuth, "refresh_access_token", refresh)
    spotify = build_spotify(Config(data_dir=tmp_path))
    assert isinstance(spotify, SpotifyController)
    network_up.append(True)  # and once the network is back, the next use logs in by itself
    auth = spotify.sp.auth_manager
    assert auth.validate_token(auth.cache_handler.get_cached_token())["access_token"] == "fresh"


def test_started_without_a_console_jarvis_gets_streams_libraries_can_write_to(log_file, monkeypatch):
    # pythonw.exe (desktop shortcut, autostart): sys.stdout/stderr are None, and Kokoro's import crashed on
    # logger.add(sys.stderr). Every library must find something it can write to.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    seen = {}

    def voice(config, minimized=False):
        print("a library printing", file=sys.stdout)
        sys.stderr.write("a library logging\n")
        seen["ok"] = True
        return 0

    monkeypatch.setattr(jarvis_main, "run_voice", voice)
    assert jarvis_main.main([]) == 0
    assert seen == {"ok": True}


def test_a_second_start_shows_the_running_jarvis_and_quits(monkeypatch):
    from jarvis import assistant, single
    from jarvis.config import Config

    monkeypatch.setattr(single, "claim", lambda: False)
    asked = []
    monkeypatch.setattr(single, "show_running", lambda port: asked.append(port) or True)
    monkeypatch.setattr(assistant, "run_voice_app", MagicMock(side_effect=AssertionError("second Jarvis started")))
    assert jarvis_main.run_voice(Config(web_port=8765)) == 0
    assert asked == [8765]


def test_the_first_start_runs_as_before(monkeypatch):
    from jarvis import assistant, single
    from jarvis.config import Config

    monkeypatch.setattr(single, "claim", lambda: True)
    monkeypatch.setattr(assistant, "run_voice_app", MagicMock(return_value=0))
    assert jarvis_main.run_voice(Config()) == 0
    assistant.run_voice_app.assert_called_once()


# --- the llama.cpp engine -------------------------------------------------------------------------
LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe",
             llama_args="-hf unsloth/Qwen4-35B-A3B-GGUF:UD-Q3_K_XL -c 32768")


def test_local_client_points_at_llama_server_with_the_same_timeouts():
    from jarvis.__main__ import make_local_client
    c = make_local_client(Config(**LLAMA, llama_url="http://127.0.0.1:9090"))
    assert str(c.base_url).rstrip("/") == "http://127.0.0.1:9090"
    assert c.max_retries == 0 and c.timeout.connect == 3.0 and c.timeout.read == 120.0


def test_make_local_engine_passes_the_projector_on():
    from jarvis.__main__ import make_local_engine
    assert make_local_engine(Config(**LLAMA)).mmproj == ""
    assert make_local_engine(Config(**LLAMA, llama_mmproj=r"C:\m\mmproj-BF16.gguf")).mmproj == r"C:\m\mmproj-BF16.gguf"


def test_make_local_engine_passes_the_unrestricted_addon_on():
    from jarvis.__main__ import make_local_engine
    e = make_local_engine(Config(**LLAMA, llama_lora=r"C:\m\u.gguf", llama_lora_scale=1.2, unrestricted=True))
    assert (e.lora, e.lora_scale, e.unrestricted) == (r"C:\m\u.gguf", 1.2, True)


def test_build_brain_uses_llama_server_with_an_ollama_for_vision(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.llama import LlamaServer
    from jarvis.ollama import Ollama
    b = build_brain(Config(data_dir=tmp_path, **LLAMA), spotify=MagicMock())
    assert isinstance(b.ollama, LlamaServer) and isinstance(b.ollama._vision, Ollama)
    assert b.ollama.url == "http://127.0.0.1:8081" and b.ollama.installed() == ["qwen3:14b"]


def test_build_brain_keeps_ollama_for_the_default_engine(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.ollama import Ollama
    assert isinstance(build_brain(Config(data_dir=tmp_path), spotify=MagicMock()).ollama, Ollama)


def test_build_brain_with_llama_starts_it_in_local_mode(tmp_path):
    from jarvis.__main__ import build_brain
    engine = MagicMock()
    build_brain(Config(data_dir=tmp_path, brain_mode="local", **LLAMA), spotify=MagicMock(), ollama=engine)
    engine.ensure.assert_called_once_with("qwen3:14b")


def test_build_brain_warms_the_local_model_once_llama_server_is_ready(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.config import Config
    from jarvis.llama import LlamaServer
    engine = MagicMock(spec=LlamaServer)
    b = build_brain(Config(brain_mode="local", data_dir=tmp_path), spotify=MagicMock(), ollama=engine)
    assert engine.on_ready == b.warm_up_soon  # llama-server's own thread hands it on and returns at once
    b.warm_up_soon = MagicMock()
    engine.on_retuned()  # unrestricted on or off: the prompt is read again, once the turn that asked is over
    b.warm_up_soon.assert_called_once_with(after_turn=True)


def test_build_brain_can_make_notes(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.config import Config
    from jarvis.tools.notes import Notes
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.notes, Notes)


# --- version, message boxes ---------------------------------------------------------------------
import tomllib  # noqa: E402


def test_version_flag_prints_the_one_version(capsys):
    import jarvis
    with pytest.raises(SystemExit) as e:
        jarvis_main.main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"jarvis {jarvis.__version__}" == "jarvis 0.1.0"


def test_pyproject_takes_the_version_from_the_package():
    data = tomllib.loads((jarvis_main.PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in data["project"] and "version" in data["project"]["dynamic"]
    assert data["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "jarvis.__version__"}


def test_a_failed_start_without_a_console_says_so_in_a_message_box(log_file, monkeypatch, message_boxes):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(side_effect=RuntimeError("no microphone")))
    assert jarvis_main.main([]) == 1
    assert len(message_boxes) == 1
    assert message_boxes[0].startswith("Jarvis could not start: no microphone.")
    assert "jarvis.log" in message_boxes[0]


def test_a_failed_start_from_a_console_shows_no_box(log_file, monkeypatch, message_boxes):
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(side_effect=RuntimeError("no microphone")))
    assert jarvis_main.main([]) == 1
    assert message_boxes == []


def test_tell_user_shows_a_box_only_without_a_console(monkeypatch, message_boxes, capsys):
    monkeypatch.setattr(jarvis_main, "_windowless", False)
    jarvis_main.tell_user("hello")
    assert message_boxes == [] and "hello" in capsys.readouterr().err
    monkeypatch.setattr(jarvis_main, "_windowless", True)
    jarvis_main.tell_user("hello")
    assert message_boxes == ["hello"]


# --- start modes ---------------------------------------------------------------------------------
def test_starting_jarvis_brings_autostart_up_to_date_and_passes_minimized(log_file, monkeypatch):
    from jarvis import autostart
    refreshed = []
    monkeypatch.setattr(autostart, "refresh_autostart", lambda: refreshed.append(True) or False)
    voice = MagicMock(return_value=0)
    monkeypatch.setattr(jarvis_main, "run_voice", voice)
    assert jarvis_main.main([]) == 0
    assert refreshed == [True] and voice.call_args.kwargs == {"minimized": False}
    assert jarvis_main.main(["--minimized"]) == 0
    assert voice.call_args.kwargs == {"minimized": True}


def test_a_failing_autostart_refresh_never_stops_jarvis(log_file, monkeypatch):
    from jarvis import autostart
    monkeypatch.setattr(autostart, "refresh_autostart", MagicMock(side_effect=OSError("read-only")))
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(return_value=0))
    assert jarvis_main.main([]) == 0
    assert "read-only" in log_file.read_text(encoding="utf-8")


def test_a_second_start_that_gets_no_answer_says_so(monkeypatch, message_boxes):
    from jarvis import assistant, single
    from jarvis.config import Config
    monkeypatch.setattr(single, "claim", lambda: False)
    monkeypatch.setattr(single, "show_running", lambda port: False)
    monkeypatch.setattr(assistant, "run_voice_app", MagicMock(side_effect=AssertionError("second Jarvis")))
    monkeypatch.setattr(jarvis_main, "_windowless", True)
    assert jarvis_main.run_voice(Config()) == 1
    assert message_boxes == [jarvis_main.NOT_ANSWERING]


def test_run_voice_passes_minimized_on(monkeypatch):
    from jarvis import assistant, single
    from jarvis.config import Config
    monkeypatch.setattr(single, "claim", lambda: True)
    monkeypatch.setattr(assistant, "run_voice_app", MagicMock(return_value=0))
    config = Config()
    jarvis_main.run_voice(config, minimized=True)
    assistant.run_voice_app.assert_called_once_with(config, minimized=True, tell=jarvis_main.tell_user)


def test_shortcut_flag_adds_and_removes(log_file, monkeypatch, capsys):
    from jarvis import shortcut
    calls = []
    monkeypatch.setattr(shortcut, "set_shortcut", lambda on: calls.append(on) or [])
    assert jarvis_main.main(["--shortcut", "on"]) == 0
    assert jarvis_main.main(["--shortcut", "off"]) == 0
    assert calls == [True, False]
    out = capsys.readouterr().out
    assert "Shortcut added to the Desktop and the Start menu." in out and "Shortcut removed." in out


@pytest.mark.parametrize("flag", ["on", "off"])
def test_shortcut_without_pywin32_says_what_to_install(log_file, monkeypatch, capsys, flag):
    # No pywin32: no traceback, no "could not start", a plain sentence and a non-zero exit. The import is made to
    # fail here, so the real Desktop and Start menu are never looked at.
    from jarvis import shortcut

    def no_pywin32(csidl):  # what `from win32com.shell import shell` raises when the package is not installed
        raise ModuleNotFoundError("No module named 'win32com'", name="win32com")
    monkeypatch.setattr(shortcut, "_shell_folder", no_pywin32)
    assert jarvis_main.main(["--shortcut", flag]) == 1
    err = capsys.readouterr().err
    assert "The shortcut needs pywin32. Run: .venv\\Scripts\\pip install pywin32" in err
    assert "could not start" not in err and "Traceback" not in err


def test_shortcut_failing_for_another_reason_is_still_reported_as_a_failed_start(log_file, monkeypatch, capsys):
    from jarvis import shortcut
    monkeypatch.setattr(shortcut, "set_shortcut", MagicMock(side_effect=FileNotFoundError("pythonw.exe is missing")))
    assert jarvis_main.main(["--shortcut", "on"]) == 1
    assert "pythonw.exe is missing" in capsys.readouterr().err


def test_starting_with_no_config_toml_uses_the_defaults_and_does_not_make_the_file(log_file, tmp_path, monkeypatch):
    # config.toml may leave git: a fresh checkout has none. Not at a console (autostart, the shortcut) there is
    # nobody to ask for a city, so Jarvis just starts on the defaults.
    (tmp_path / "config.toml").unlink()
    monkeypatch.setattr(jarvis_main, "run_voice", MagicMock(return_value=0))
    monkeypatch.setattr(jarvis_main.autostart, "refresh_autostart", lambda: False)
    monkeypatch.setattr(sys, "stdin", None)
    assert jarvis_main.main([]) == 0
    config = jarvis_main.run_voice.call_args.args[0]
    assert config.home_city is None and config.audio_mode == "headset" and config.brain_mode == "api"
    assert not (tmp_path / "config.toml").exists()


def test_setup_with_no_config_toml_creates_it_with_the_city(log_file, tmp_path, monkeypatch):
    (tmp_path / "config.toml").unlink()
    monkeypatch.setattr(jarvis_main, "run_setup", lambda path: jarvis_main.save_home_city(path, "Tartu"))
    assert jarvis_main.main(["--setup"]) == 0
    assert load_config(tmp_path / "config.toml").home_city == "Tartu"


# --- projects -----------------------------------------------------------------------------------

def test_build_brain_wires_projects_notes_and_cad(tmp_path):
    from jarvis.__main__ import build_brain
    from jarvis.projects import Projects
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.ctx.projects, Projects) and b.ctx.project_tools.store is b.ctx.projects
    b.ctx.cad.save_dir = lambda: tmp_path / "cad"  # never the real Documents
    b.ctx.project_tools.open("boat")
    assert b.ctx.notes.folder() == tmp_path / "projects" / "boat" / "notes"
    assert b.ctx.notes.place() == "in the project boat"
    b.ctx.project_tools.close()
    assert b.ctx.notes.place() == "on the desktop"


def test_build_brain_uses_the_store_it_is_given_and_restores_the_cad_tie(tmp_path, monkeypatch):
    from jarvis.__main__ import build_brain
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
    restored = []
    monkeypatch.setattr(ProjectTools, "restore", lambda self: restored.append(self))
    store = Projects(tmp_path)
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock(), projects=store)
    assert b.ctx.projects is store and restored == [b.ctx.project_tools]
    assert b.ctx.project_tools.cad is b.ctx.cad



def test_text_mode_builds_the_same_wired_brain(tmp_path):
    """--text calls build_brain(config, start_help_index=True): with no store given it makes one in the data folder,
    with the same project wiring as the voice app."""
    from jarvis.__main__ import build_brain
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert b.ctx.projects.folder("boat") == tmp_path / "projects" / "boat"
    assert b.ctx.project_tools is not None


def test_build_brain_gives_cad_the_script_route_in_the_data_folder(tmp_path):
    from pathlib import Path

    from jarvis.__main__ import build_brain
    b = build_brain(Config(data_dir=tmp_path, cad_python=r"D:\cq\python.exe"), spotify=MagicMock(),
                    ollama=MagicMock())
    scripts = b.ctx.cad.scripts
    assert scripts is not None and scripts.python == Path(r"D:\cq\python.exe")
    assert scripts._folder() == tmp_path / "cad_parts"


def test_build_brain_sets_up_the_simulate_tool(tmp_path):
    from jarvis.__main__ import build_brain
    brain = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert brain.ctx.simulate is not None
    assert brain.ctx.simulate.run({"action": "status"}) == "No test is running, sir."


def test_the_simulate_tool_knows_whether_the_local_model_is_loaded_here(tmp_path):
    from jarvis.__main__ import build_brain
    engine = MagicMock()
    brain = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=engine)
    engine.can_start.return_value, engine.running.return_value = True, True
    assert brain.ctx.simulate.local_model_up() is True
    engine.running.return_value = False
    assert brain.ctx.simulate.local_model_up() is False
    engine.can_start.return_value, engine.running.return_value = False, True  # another PC's engine: not ours
    assert brain.ctx.simulate.local_model_up() is False


def test_without_freecad_a_start_says_so_and_status_still_answers(tmp_path):
    from jarvis.__main__ import build_brain
    brain = build_brain(Config(data_dir=tmp_path, freecad_cmd=""), spotify=MagicMock(), ollama=MagicMock())
    assert brain.ctx.simulate.run({"action": "start", "kind": "strength"}) == "Simulations aren't set up on this PC, sir."
    assert brain.ctx.simulate.run({"action": "stop"}) == "No test is running, sir."


def test_text_mode_prints_a_finished_test_and_tells_the_brain():
    brain = MagicMock()
    brain.respond.return_value = []
    out = []
    inputs = iter(["quit"])
    run_text_mode(brain, input_fn=lambda _p: next(inputs), print_fn=out.append)
    brain.ctx.announce("It peaks at 18 MPa.", "c1")
    assert out == ["jarvis> It peaks at 18 MPa."]
    brain.note_exchange.assert_called_once_with("c1", "(the test finished)", "It peaks at 18 MPa.", said=True)
    assert brain.ctx.simulate.announce is brain.ctx.announce
