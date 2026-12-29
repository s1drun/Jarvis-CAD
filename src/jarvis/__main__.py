"""Command line: `python -m jarvis [--text] [--setup] [--autostart on|off]`."""

from __future__ import annotations

import argparse
import logging
import os
import re
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests
from spotipy.exceptions import SpotifyOauthError

from jarvis import __version__
from jarvis.addons.store import Addons
from jarvis.config import Config, load_config, save_home_city
from jarvis import autostart, msgbox
from jarvis.llama import LlamaServer
from jarvis.ollama import Ollama
from jarvis import gcal, winapi
from jarvis.memory import Memory
from jarvis.pc import PC
from jarvis.private import Scrub
from jarvis.projects import Projects
from jarvis.screen import Screen
from jarvis.sentences import PageText
from jarvis.reminders import Reminders, announcement
from jarvis.tools.cad import Cad, api_types
from jarvis.tools.cad_lookup import CadLookup, HelpIndex
from jarvis.tools.cad_script import FOLDER_NAME as CAD_PARTS, CadScript
from jarvis.cad.mech import PrintSettings
from jarvis.tools.calendar import Calendar
from jarvis.tools.notes import Notes, _desktop
from jarvis.tools.projects import ProjectTools
from jarvis.tools.registry import ToolContext
from jarvis.sim.runner import Runner
from jarvis.tools.simulate import DONE_USER, Simulate
from jarvis.tools.spotify import SpotifyController, make_auth, make_spotify
from jarvis.usage import Usage, drain, record_message

def __getattr__(name: str):
    """`anthropic` (1.5 s of imports) is loaded when something first uses it, not when Jarvis starts: the window
    is up before the Claude client is built. This keeps `jarvis.__main__.anthropic` working for anyone who patches it."""
    if name == "anthropic":
        import anthropic

        return anthropic
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.toml"

CLAUDE_HELP = "Run `ant auth login`, or put ANTHROPIC_API_KEY in .env"
SPOTIFY_HELP = ("Spotify isn't set up: create an app at https://developer.spotify.com/dashboard with redirect URI "
                "http://127.0.0.1:8888/callback, then put SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET in .env")
NOT_ANSWERING = ("Jarvis is already running but isn't answering. Quit it from its tray icon, or end pythonw.exe in "
                 "Task Manager, then start Jarvis again.")
GOOGLE_HELP = ("Google Calendar isn't set up: follow 'Google Calendar' in docs/manual.md, put GOOGLE_CLIENT_ID and "
               "GOOGLE_CLIENT_SECRET in .env, then run setup again.")


SHORTCUT_NEEDS_PYWIN32 = "The shortcut needs pywin32. Run: .venv\\Scripts\\pip install pywin32"
START_FAILED = "Jarvis could not start: {reason}. The details are in {log}."

_log_handler: RotatingFileHandler | None = None
_windowless = False  # started without a console (pythonw.exe): messages go in a box, not on stderr


def tell_user(text: str) -> None:
    """Say something to the person who started Jarvis: a message box without a console, else stderr."""
    if _windowless:
        msgbox.show(text)
    elif sys.stderr:
        print(text, file=sys.stderr)


def setup_logging(config: Config) -> None:
    """Log to logs/jarvis.log in the data folder. Called a second time (once the config is read), it moves the
    log to that config's data folder."""
    global _log_handler
    log_dir = config.data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(Scrub())  # while a private chat is open, a line keeps its wording and loses its values
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if _log_handler is not None:
        root.removeHandler(_log_handler)
        _log_handler.close()
    _log_handler = handler


def _log_thread_failure(args) -> None:
    """A thread that dies (say the wake word models won't load) must leave a trace in the log too."""
    if args.exc_type is not SystemExit:
        logging.getLogger(__name__).error("thread %s stopped on an error", getattr(args.thread, "name", "?"),
                                          exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.__excepthook__(args)


def _spotify_configured() -> bool:
    return bool(os.environ.get("SPOTIFY_CLIENT_ID") and os.environ.get("SPOTIFY_CLIENT_SECRET"))


def make_claude_client() -> anthropic.Anthropic:
    import anthropic

    # Voice needs quick failure: SDK default is a 10-minute timeout with 2 retries.
    return anthropic.Anthropic(timeout=anthropic.Timeout(20.0, connect=3.0), max_retries=1)


def build_spotify(config: Config) -> SpotifyController | None:
    """Spotify for normal runs. Needs a login token from `--setup`; never opens a browser itself."""
    if not _spotify_configured():
        return None
    token_path = config.data_dir / "spotify_token.json"
    try:
        if make_auth(token_path).get_cached_token() is None:
            logging.getLogger(__name__).warning("Spotify not logged in; run `python -m jarvis --setup`")
            return None
    except (requests.RequestException, SpotifyOauthError) as e:
        # There is a saved login; only refreshing it failed (it is over an hour old at nearly every start, and
        # the network may not be up yet). Spotify stays on: the next use refreshes it again.
        logging.getLogger(__name__).warning("Spotify login not refreshed yet, it is tried again on use: %s", e)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning("Spotify token unreadable: %s", e)
        return None
    return SpotifyController(make_spotify(token_path))


def make_local_client(config: Config) -> anthropic.Anthropic:
    """The local engine's Claude-compatible endpoint (Ollama's, or llama-server's). A cold model load takes
    ~47 s, so a long read timeout; no retries (the brain restarts a stopped engine itself)."""
    import anthropic

    url = config.llama_url if config.local_engine == "llama" else config.ollama_url
    return anthropic.Anthropic(base_url=url, api_key="ollama",
                               timeout=anthropic.Timeout(120.0, connect=3.0), max_retries=0)


def make_local_engine(config: Config) -> Ollama | LlamaServer:
    """What starts, stops and loads the local model: Ollama, or llama-server (screen vision: its own projector if set, else an Ollama)."""
    if config.local_engine == "llama":
        return LlamaServer(config.llama_server, config.llama_args, config.llama_url, config.local_model,
                           vision=Ollama(config.ollama_url), mmproj=config.llama_mmproj, lora=config.llama_lora,
                           lora_scale=config.llama_lora_scale, unrestricted=config.unrestricted)
    return Ollama(config.ollama_url)


def build_brain(config: Config, spotify: SpotifyController | None = None, ollama: Ollama | LlamaServer | None = None,
                reminders: Reminders | None = None, start_help_index: bool = False,
                projects: Projects | None = None, chats=None) -> Brain:
    """`start_help_index`: build the index of SolidWorks' API help in the background now, if it's missing or older
    than the help (Jarvis starting up; tests leave it off). `projects`: the store the page's hub already follows
    (the voice app makes it first); --text gets its own, in the same data folder."""
    from jarvis.brain import Brain

    reminders = reminders if reminders is not None else Reminders(config.data_dir / "reminders.json")
    projects = projects if projects is not None else Projects(config.data_dir)
    notes = Notes(folder=lambda: projects.notes_folder() or _desktop(),
                  place=lambda: f"in the project {name}" if (name := projects.current()) else "on the desktop")
    help_index = HelpIndex(config.data_dir / "solidworks_help.db")
    if start_help_index:
        help_index.start()
    ctx = ToolContext(spotify=spotify if spotify is not None else build_spotify(config), config=config,
                      reminders=reminders, memory=Memory(config.data_dir / "memory.json"), pc=PC(winapi.backend()),
                      screen=Screen(), calendar=Calendar(gcal.connect(config.data_dir / "google_token.json"), config=config),
                      cad=Cad(settings=PrintSettings.from_config(config), api_types=api_types(config.data_dir),
                              lookup=CadLookup(help_index.db, ready=help_index.ready,
                                               installed=help_index.installed, failed=help_index.failed),
                              script=CadScript(folder=lambda: config.data_dir / CAD_PARTS,
                                               python=Path(config.cad_python))),
                      notes=notes, projects=projects, chats=chats)
    ctx.simulate = Simulate(config=config, cad=ctx.cad, runner=Runner(),
                            project_root=lambda: ctx.cad.project.folder if projects.current() and ctx.cad.project else None,
                            shared_root=lambda: config.data_dir / CAD_PARTS,
                            jobs_root=lambda: config.data_dir / "sim_jobs",
                            chat_now=lambda: chats.current().id if chats is not None else None,
                            active_part=lambda: ctx.cad.active_part())
    ctx.addons = Addons(config.data_dir)  # own tools and skills: makes tools/ and skills/, never raises
    ctx.project_tools = ProjectTools(projects, ctx.cad)
    ctx.project_tools.restore()  # the open project's CAD project is the current one again (never raises)
    ollama = ollama if ollama is not None else make_local_engine(config)  # brain.ollama: either engine
    brain = Brain(make_claude_client(), config, ctx, local_client=make_local_client(config), ollama=ollama,
                  usage=Usage(config.data_dir / "usage.json"))
    # a test that ran short of memory names the local model only when it is loaded on this PC
    ctx.simulate.local_model_up = lambda: ollama.can_start() and ollama.running()
    if isinstance(ollama, LlamaServer):
        ollama.on_ready = brain.warm_up_soon  # the first local answer doesn't wait to read the prompt
        ollama.on_retuned = lambda: brain.warm_up_soon(after_turn=True)
    if config.brain_mode == "local":
        ollama.ensure(config.local_model)  # start the engine and load the model in the background
    return brain


def run_text_mode(brain, input_fn=input, print_fn=print, reminders: Reminders | None = None,
                  every_s: float = 1.0) -> None:
    def say_done(text: str, chat_id=None) -> None:  # a finished simulation
        # As Jarvis's own words at the next turn, however late (a "you just said" note alone lapses after five
        # minutes and sits in the user's message, where Claude took it for his words and disowned it).
        brain.note_exchange(chat_id, DONE_USER, text, said=True)  # one call: a turn takes both or neither
        print_fn(f"jarvis> {text}")

    ctx = getattr(brain, "ctx", None)
    if ctx is not None:
        ctx.announce = say_done
        if getattr(ctx, "simulate", None) is not None:
            ctx.simulate.announce = say_done

    def say_due(items) -> None:
        lines = announcement(items, reminders.clock())
        brain.note_said(" ".join(lines))  # so a typed reply has something to refer to
        for line in lines:
            print_fn(f"jarvis> {line}")

    if reminders is not None:  # timers and reminders are printed as they come due
        reminders.start(say_due, every_s=every_s)
    try:
        while True:
            try:
                line = input_fn("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                return
            if line.lower() in ("quit", "exit"):
                return
            if not line:
                continue
            page = ""  # a guide's body: printed line by line as it is written, without the name in front
            for sentence in brain.respond(line):
                if not isinstance(sentence, PageText):
                    if page:  # the guide's last line, before the words that follow it
                        print_fn(page)
                        page = ""
                    print_fn(f"jarvis> {sentence}")
                    continue
                *whole, page = (page + sentence).split("\n")
                for text in whole:
                    print_fn(text)
            if page:
                print_fn(page)
    finally:
        if reminders is not None:
            reminders.stop()
        drain(getattr(brain, "usage", None))  # the last request's count is written on the store's own thread


def run_setup(config_path: Path, input_fn=input, print_fn=print) -> None:
    print_fn("Jarvis setup")
    city = ""
    while not city:
        city = input_fn("Which city do you live in (for weather)? ").strip()
    save_home_city(config_path, city)
    config = load_config(config_path)
    print_fn(f"Home city set to {city}.")

    if _spotify_configured():
        print_fn("Opening Spotify login in your browser (only needed once)...")
        try:
            me = make_spotify(config.data_dir / "spotify_token.json", open_browser=True).current_user()
            print_fn(f"Spotify connected as {me.get('display_name') or me.get('id')}.")
        except Exception as e:  # noqa: BLE001 - report and continue setup
            print_fn(f"Spotify login failed: {e}")
    else:
        print_fn(SPOTIFY_HELP)

    if gcal.configured():
        print_fn("Opening Google sign-in in your browser for the calendar (only needed once)...")
        try:
            print_fn(gcal.sign_in(config.data_dir / "google_token.json"))
        except Exception as e:  # noqa: BLE001 - report and continue setup
            print_fn(f"Google sign-in failed: {e}")
    else:
        print_fn(GOOGLE_HELP)

    import anthropic

    try:
        response = anthropic.Anthropic().messages.create(
            model=config.model_default, max_tokens=16,
            messages=[{"role": "user", "content": "Say OK."}])
        store = Usage(config.data_dir / "usage.json")
        record_message(store, config.model_default, response)  # never raises
        drain(store)  # written on the store's own thread, and this process ends right after setup
        print_fn("Claude connected.")
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, TypeError) as e:
        print_fn(f"Claude credentials not working ({e}). {CLAUDE_HELP}")
    except anthropic.APIError as e:
        print_fn(f"Couldn't reach Claude: {e}")
    setup_tailscale(config.web_port, print_fn=print_fn)
    print_fn("Setup done.")


TAILSCALE_EXE = r"C:\Program Files\Tailscale\tailscale.exe"
HTTPS_HELP = ("To open Jarvis on your phone and laptop, Tailscale needs HTTPS turned on once: in the Tailscale "
              "admin console, open DNS and enable HTTPS Certificates, then run setup again.")


def setup_tailscale(port: int, run=subprocess.run, print_fn=print) -> None:
    """Publish the interface on the tailnet with `tailscale serve` (it persists across reboots). Never raises."""
    target = f"http://127.0.0.1:{port}"
    result = None
    for exe in ("tailscale", TAILSCALE_EXE):
        try:
            result = run([exe, "serve", "--bg", target], capture_output=True, text=True, timeout=10,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            break
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired as e:  # it waits while asking for HTTPS to be enabled
            output = "".join(x if isinstance(x, str) else (x or b"").decode(errors="ignore")
                             for x in (e.output, e.stderr))
            print_fn(HTTPS_HELP)
            for url in re.findall(r"https://login\.tailscale\.com/\S+", output):
                print_fn(f"Or approve it here: {url}")
            return
        except (OSError, subprocess.SubprocessError) as e:
            print_fn(f"Couldn't set up Tailscale ({e}). The interface works on this PC only.")
            return
    if result is None:
        print_fn("Tailscale not found, so the interface works on this PC only.")
        return
    output = (result.stdout or "") + (result.stderr or "")
    address = re.search(r"https://[\w.-]+\.ts\.net", output)
    if result.returncode == 0 and address:
        print_fn(f"Phone/laptop (with Tailscale on): {address.group(0)}")
        return
    print_fn(HTTPS_HELP)
    for url in re.findall(r"https://login\.tailscale\.com/\S+", output):
        print_fn(f"Or approve it here: {url}")


def run_voice(config: Config, minimized: bool = False) -> int:
    from jarvis import single

    if not single.claim():  # already running: show that one instead of starting a second, deaf-to-quit copy
        shown = single.show_running(config.web_port)
        logging.getLogger(__name__).info("Jarvis is already running%s", "; showed its window" if shown else "")
        if not shown:
            tell_user(NOT_ANSWERING)
            return 1
        return 0
    from jarvis.assistant import run_voice_app  # heavy audio imports only in voice mode

    return run_voice_app(config, minimized=minimized, tell=tell_user)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jarvis", description="Hey Jarvis voice assistant")
    parser.add_argument("--text", action="store_true", help="type instead of talking (no mic/speakers)")
    parser.add_argument("--setup", action="store_true", help="set home city and log in to Spotify/Claude")
    parser.add_argument("--autostart", choices=["on", "off"], help="start Jarvis when Windows starts")
    parser.add_argument("--shortcut", choices=["on", "off"],
                        help="add or remove the Jarvis shortcut on the Desktop and in the Start menu")
    parser.add_argument("--minimized", action="store_true",
                        help="start with the window minimized (Windows uses this at login)")
    parser.add_argument("--version", action="version", version=f"jarvis {__version__}")
    args = parser.parse_args(argv)

    global _windowless
    _windowless = _give_streams_when_windowless()
    # Before anything that can fail, a config.toml that can't be read included: started by autostart
    # (pythonw.exe) there is no console, so the log is the only place an error can go.
    setup_logging(Config())
    threading.excepthook = _log_thread_failure
    try:
        return _start(args)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).exception("Jarvis stopped on an error")
        tell_user(START_FAILED.format(reason=e, log=_log_handler.baseFilename))
        return 1


def _give_streams_when_windowless() -> bool:
    """Started by pythonw.exe (desktop shortcut, autostart) sys.stdout/stderr are None, and libraries that write
    to them crash on import (Kokoro does logger.add(sys.stderr)). Give them somewhere harmless to write."""
    replaced = False
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            replaced = True
    return replaced


def _start(args: argparse.Namespace) -> int:
    config = load_config(CONFIG_PATH)
    if args.autostart:
        from jarvis.autostart import set_autostart

        set_autostart(args.autostart == "on")
        print(f"Autostart {args.autostart}.")
        return 0
    if args.shortcut:
        from jarvis import shortcut

        try:
            shortcut.set_shortcut(args.shortcut == "on")
        except ModuleNotFoundError as e:
            if (e.name or "").split(".")[0] not in ("win32com", "pythoncom", "pywintypes", "win32api"):
                raise
            tell_user(SHORTCUT_NEEDS_PYWIN32)
            return 1
        print("Shortcut added to the Desktop and the Start menu." if args.shortcut == "on" else "Shortcut removed.")
        return 0
    if args.setup or (config.home_city is None and sys.stdin and sys.stdin.isatty()):
        run_setup(CONFIG_PATH)
        config = load_config(CONFIG_PATH)
        if args.setup:
            return 0
    setup_logging(config)
    if args.text:
        brain = build_brain(config, start_help_index=True)
        try:
            run_text_mode(brain, reminders=brain.ctx.reminders)
        finally:
            getattr(brain.ollama, "close", lambda: None)()  # a llama-server Jarvis started ends with him
        return 0
    try:
        autostart.refresh_autostart()
    except Exception:  # noqa: BLE001 - an old script stays as it is; Jarvis starts anyway
        logging.getLogger(__name__).exception("could not bring autostart up to date")
    return run_voice(config, minimized=args.minimized)


if __name__ == "__main__":
    sys.exit(main())
