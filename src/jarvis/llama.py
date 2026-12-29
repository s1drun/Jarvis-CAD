"""llama.cpp's llama-server on this PC as the local engine: start it, stop it, say whether it is ready.

The same public interface as jarvis.ollama.Ollama, so the brain, the web service and screen vision use either.
Jarvis starts llama-server hidden when local mode needs it and stops it again on "back to Claude", after
IDLE_S without a request, and when Jarvis quits, so the model doesn't sit in graphics memory during a game.
A server Jarvis didn't start (one already answering on the port) is used but never stopped.

Nothing here raises or blocks the voice loop: starting runs on one background worker, failures are logged."""

from __future__ import annotations

import atexit
import logging
import ntpath
import os
import queue
import re
import shlex
import subprocess
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from jarvis.jobs import kill_with_jarvis

log = logging.getLogger(__name__)

START_WAIT_S = 180.0  # a cold load of a 35B model from disk; /health answers 503 until it is done
POLL_S = 1.0
QUICK_S = 1.0
TUNE_S = 30.0  # the add-on's strength changes between requests: an answer being written finishes first
STOP_WAIT_S = 5.0
IDLE_S = 10 * 60  # unused this long: stop it, freeing graphics memory for games
IDLE_CHECK_S = 30.0
VISION_MAX_TOKENS = 160  # the same few spoken sentences as the Ollama vision path
VISION_THINK_ROOM = 400  # on top, for a model that thinks a little whatever it is told (Muse Glimmer)
VISION_TIMEOUT_S = 90.0  # reading a screenshot takes a while on top of the model's generation
VISION_LONG_TIMEOUT_S = 180.0  # a longer answer (a description to build a part from) takes longer
_THINK = re.compile(r"<think>.*?</think>|^.*?</think>|<think>.*$", re.S)  # the last: cut off inside it
_LOCAL_HOSTS = ("127.0.0.1", "localhost")


def command_line(server: str, args: str, url: str, mmproj: str = "", lora: str = "") -> list[str]:
    """llama-server's command line: its own options (Windows paths stay as typed, quotes come off), the vision
    projector if one is set, the unrestricted add-on if there is one (loaded, not applied: the server always starts
    normal and LlamaServer sets its strength), then the host and port Jarvis chooses so it is only reachable from this PC."""
    tokens = [t[1:-1] if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'" else t
              for t in shlex.split(args, posix=False)]
    projector = ["--mmproj", mmproj] if mmproj.strip() else []
    addon = ["--lora", lora, "--lora-init-without-apply"] if lora.strip() else []
    return [server, *tokens, *projector, *addon, "--host", "127.0.0.1", "--port", str(urlsplit(url).port)]


class LlamaServer:
    def __init__(self, server: str, args: str, url: str, model: str, vision=None, mmproj: str = "", http: httpx.Client | None = None,
                 popen=subprocess.Popen, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, inline: bool = False,
                 tie: Callable[[object], object] = kill_with_jarvis, lora: str = "", lora_scale: float = 1.1,
                 unrestricted: bool = False, lora_found: Callable[[str], bool] = os.path.isfile) -> None:
        """`model` is only the label the model list shows (one server serves one model); `vision` is the Ollama
        that answers "look at my screen" when there is no `mmproj`, the vision projector that lets this server read
        pictures itself."""
        self.server, self.args, self.url, self.model, self._vision = server, args, url, model, vision
        self.mmproj = mmproj.strip()
        self.lora, self.lora_scale, self.unrestricted, self._lora_found = lora.strip(), lora_scale, unrestricted, lora_found
        if self.lora:
            self.lora = os.path.abspath(self.lora)  # the server runs in its own folder
        self._with_addon = False  # the server Jarvis started was given the add-on
        self._ended = False  # the last one started ended by itself while loading
        self._addon_bad = False  # the server ends at once with it, and starts without it
        self._applied: bool | None = None  # what the server Jarvis started was last told; None = not told yet
        self._tune_lock = threading.Lock()
        self.on_retuned: Callable[[], None] | None = None  # the strength changed under a running server: its cache is stale
        self._http = http if http is not None else httpx.Client(base_url=url)
        self._popen, self._sleep, self._clock, self._inline = popen, sleep, clock, inline
        self._tie = tie  # ends the server with Jarvis even when atexit can't (a crash, Task Manager)
        self._proc = None  # the llama-server Jarvis started; None when there is none, or it isn't Jarvis's
        self._proc_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._last_used = clock()
        self._hooked = False
        self.on_ready: Callable[[], None] | None = None  # e.g. the brain's warm-up, once a start is ready
        self._warming = 0
        self._warming_lock = threading.Lock()
        self._jobs: queue.Queue | None = None
        self._jobs_lock = threading.Lock()
        self._cancel_gen = 0  # a release bumps it: a start asked for before then gives up and frees the card

    # --- quick questions ----------------------------------------------------------------
    def can_start(self) -> bool:
        """Jarvis only starts a llama-server on this PC, and only when it knows where it is."""
        return bool(self.server.strip()) and urlsplit(self.url).hostname in _LOCAL_HOSTS

    def _health(self) -> int | None:
        """The HTTP status /health answers (200 ready, 503 still loading), or None if nothing answers."""
        try:
            return self._http.get("/health", timeout=QUICK_S).status_code
        except Exception:  # noqa: BLE001
            return None

    def running(self) -> bool:
        return self._health() == 200

    def is_loaded(self, model: str) -> bool | None:
        """Whether the model is ready now (a server serves one model, whatever the name); None if it isn't there."""
        status = self._health()
        return None if status is None else status == 200

    def warming(self, model: str) -> bool:
        """Whether a start asked for is waiting or running."""
        with self._warming_lock:
            return self._warming > 0

    def installed(self) -> list[str]:
        """What the model list shows: the configured label."""
        return [self.model]

    # --- the unrestricted add-on ---------------------------------------------------------
    def can_unrestrict(self) -> bool:
        """Whether the server Jarvis started has the add-on; with none running, whether the next one would."""
        if self._proc is not None:
            return self._with_addon
        return bool(self.lora) and not self._addon_bad and self._lora_found(self.lora)

    def set_unrestricted(self, on: bool) -> None:
        """Answer with the add-on applied, or without it: now if the server runs, else from its next start."""
        self.unrestricted = on
        self._submit(self._retune)

    def _retune(self) -> None:
        if self.running() and self._tune() and self.on_retuned is not None:
            self.on_retuned()

    def _tune(self) -> bool:
        """Give the running server the strength that is wanted. True when that changed something; a failure is
        logged and tried again before the next request. A server someone else started is asked what it has every
        time: it may have been restarted, or have no add-on or another one, which is left alone."""
        if not self.lora:
            return False
        with self._tune_lock:
            on, ours = self.unrestricted, self._proc is not None
            if ours and (not self._with_addon or self._applied is on):
                return False
            scale = self.lora_scale if on else 0.0
            try:
                reply = self._http.get("/lora-adapters", timeout=TUNE_S)
                if reply.status_code == 503:
                    return False  # still loading: it is told once it is ready
                reply.raise_for_status()
                name = ntpath.basename(self.lora).lower()
                has = next((a for a in reply.json() if ntpath.basename(str(a.get("path"))).lower() == name), None)
                if has is None:
                    if on:
                        log.warning("the running llama-server doesn't have the unrestricted add-on")
                    return False
                if abs(has["scale"] - scale) < 0.001:
                    self._applied = on
                    return False
                self._http.post("/lora-adapters", json=[{"id": has["id"], "scale": scale}],
                                timeout=TUNE_S).raise_for_status()
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't turn unrestricted %s: %s", "on" if on else "off", e)
                return False
            self._applied = on
            log.info("unrestricted %s", "on" if on else "off")
            return True

    # --- idle -----------------------------------------------------------------------------
    def touch(self) -> None:
        """A request is going to the model now (the brain calls this): the idle clock starts again."""
        self._last_used = self._clock()
        if self._proc is not None:
            self._tune()  # nothing to do unless an earlier try failed or it has only just become ready

    def check_idle(self) -> None:
        """Stop the server if Jarvis started it and nothing has used it for IDLE_S."""
        if self._proc is not None and self._clock() - self._last_used >= IDLE_S:
            log.info("llama-server unused for %.0f minutes: stopping it", IDLE_S / 60)
            self._stop()

    def _watch(self, proc) -> None:
        while self._proc is proc:
            time.sleep(IDLE_CHECK_S)
            try:
                self.check_idle()
            except Exception:  # noqa: BLE001
                log.exception("llama-server idle check failed")

    # --- starting ------------------------------------------------------------------------
    def start(self, gen: int | None = None) -> bool:
        """Start llama-server hidden if nothing answers on its port. Waits up to 180 s. True once it is ready.
        `gen` is the release count when the start was asked for; a later release cancels it."""
        gen = self._cancel_gen if gen is None else gen
        if self.running():
            self._tune()
            return True
        if not self.can_start():
            return False
        with self._start_lock:  # one starter at a time; the others find it running
            if self.running():
                return True
            if gen != self._cancel_gen:
                return False  # released while this start was queued
            if self._health() is None and not self._launch():  # nothing on the port: ours to start
                return False
            if self._wait_ready(gen):
                return True
            if not (self._ended and self._with_addon) or gen != self._cancel_gen:
                return False
            log.warning("llama-server ended while loading with the unrestricted add-on: trying without it")
            self._addon_bad = True
            if self._launch() and self._wait_ready(gen):
                return True
            self._addon_bad = False  # it doesn't start either way: not the add-on's fault
            return False

    def _launch(self) -> bool:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        lora = self.lora if self.can_unrestrict() else ""
        if self.lora and not lora:
            log.warning("starting without the unrestricted add-on (missing, or it doesn't load): %s", self.lora)
        self._applied, self._with_addon, self._ended = None, bool(lora), False
        folder = ntpath.dirname(self.server) or None  # its own folder: it may find its files beside it
        try:
            proc = self._popen(command_line(self.server, self.args, self.url, self.mmproj, lora), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                               cwd=folder, close_fds=True)
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't start llama-server: %s", e)
            return False
        try:
            self._tie(proc)
        except Exception:  # noqa: BLE001 - the clean-exit path still stops it
            log.warning("couldn't tie llama-server to Jarvis", exc_info=True)
        with self._proc_lock:
            self._proc = proc
        self._last_used = self._clock()
        if not self._hooked:
            self._hooked = True
            atexit.register(self.close)  # never leave it running when Jarvis ends
        log.info("starting llama-server")
        return True

    def _wait_ready(self, gen: int) -> bool:
        proc = self._proc
        deadline = self._clock() + START_WAIT_S
        while self._clock() < deadline:
            if gen != self._cancel_gen:
                log.info("llama-server start cancelled by a release")
                self._stop()  # the card is wanted elsewhere: don't finish loading
                return False
            if self.running():
                self._last_used = self._clock()
                self._tune()  # before anything is asked of it
                if proc is not None and not self._inline and proc is self._proc:
                    threading.Thread(target=self._watch, args=(proc,), name="llama-idle", daemon=True).start()
                if self.on_ready is not None:
                    try:
                        self.on_ready()
                    except Exception:  # noqa: BLE001
                        log.warning("llama-server ready callback failed", exc_info=True)
                return True
            if proc is not None and proc.poll() is not None:
                log.warning("llama-server ended while starting (exit code %s)", proc.poll())
                self._ended = True
                with self._proc_lock:
                    if self._proc is proc:
                        self._proc = None
                return False
            self._sleep(POLL_S)
        log.warning("llama-server wasn't ready within %.0f s", START_WAIT_S)
        if proc is not None:
            self._stop()  # a half-loaded server would only hold graphics memory
        return False

    # --- stopping ------------------------------------------------------------------------
    def _stop(self) -> None:
        """Stop the llama-server Jarvis started (never another one)."""
        with self._proc_lock:
            proc, self._proc = self._proc, None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            try:
                proc.wait(timeout=STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=STOP_WAIT_S)
            log.info("stopped llama-server")
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't stop llama-server: %s", e)

    def close(self) -> None:
        """Jarvis is ending: stop the server he started."""
        self._stop()

    # --- background jobs ------------------------------------------------------------------
    def ensure(self, model: str) -> None:
        """Start llama-server if needed, in the background (`model` is only a label)."""
        with self._warming_lock:
            self._warming += 1
        gen = self._cancel_gen
        self._submit(lambda: self._ensure_counted(gen))

    def release(self, model: str | None = None) -> None:
        """Stop the server Jarvis started, and give the vision model back, in the background. A named model is
        only a label here: changing it leaves the server running."""
        if model is not None:
            return
        self._cancel_gen += 1  # at once, not queued: a start that is still loading stops waiting
        self._submit(self._release)

    def see(self, model: str, system: str, question: str, image_b64: str, max_tokens: int = VISION_MAX_TOKENS,
            think: bool | None = None) -> str:
        """Screen vision: llama-server itself when a projector is set, else Ollama's vision model (started first,
        as nothing else starts it here). httpx.HTTPError when the model can't be reached. `max_tokens`: longer
        for a description to build from than for a spoken answer. `think`: False asks llama-server not to think
        (a short spoken answer never thinks); Ollama's vision model doesn't think either way."""
        if self.mmproj:
            return self._see_here(system, question, image_b64, max_tokens, think)
        if self._vision is None:
            raise httpx.ConnectError("no local vision model is set up")
        self._vision.start()
        if max_tokens == VISION_MAX_TOKENS:
            return self._vision.see(model, system, question, image_b64)
        return self._vision.see(model, system, question, image_b64, max_tokens=max_tokens)

    def _see_here(self, system: str, question: str, image_b64: str, max_tokens: int = VISION_MAX_TOKENS,
                  think: bool | None = None) -> str:
        if not self.start():
            raise httpx.ConnectError("llama-server isn't running")
        self.touch()
        short = max_tokens <= VISION_MAX_TOKENS
        body = {"stream": False, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": [
                                 {"type": "text", "text": question},
                                 {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}]}]}
        if short or think is False:  # no thinking, or it uses up the allowance (llama-server honours this; checked
            body["chat_template_kwargs"] = {"enable_thinking": False}  # live 2026-12-17)
        if short:  # Muse can't turn thinking off, only down: little of it, and room for it beside the answer
            body["chat_template_kwargs"]["reasoning_effort"] = "low"
            body["max_tokens"] = max_tokens + VISION_THINK_ROOM
        reply = self._http.post("/v1/chat/completions", timeout=VISION_TIMEOUT_S if short else VISION_LONG_TIMEOUT_S,
                                json=body)
        reply.raise_for_status()
        self.touch()
        try:
            content = reply.json()["choices"][0]["message"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return ""
        return _THINK.sub("", str(content or "")).strip()

    def _ensure_counted(self, gen: int) -> None:
        try:
            if not self.start(gen):
                log.warning("llama-server isn't running")
        finally:
            with self._warming_lock:
                self._warming -= 1

    def _release(self) -> None:
        self._stop()
        if self._vision is not None:
            self._vision.release()

    def wait_idle(self, timeout: float | None = None) -> None:
        """Return once every job queued before this call has finished."""
        done = threading.Event()
        self._submit(done.set)
        done.wait(timeout)

    def _submit(self, job: Callable[[], None]) -> None:
        if self._inline:
            self._run(job)
            return
        with self._jobs_lock:
            if self._jobs is None:
                self._jobs = queue.Queue()
                threading.Thread(target=self._worker, args=(self._jobs,), name="llama", daemon=True).start()
        self._jobs.put(job)

    def _worker(self, jobs: queue.Queue) -> None:
        while True:
            self._run(jobs.get())

    @staticmethod
    def _run(job: Callable[[], None]) -> None:
        try:
            job()
        except Exception:  # noqa: BLE001 - never let a background job take Jarvis down
            log.exception("llama-server job failed")
