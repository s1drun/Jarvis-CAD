"""Ollama on this PC: start it, load and unload models, list what's installed.

Nothing here raises or blocks the voice loop: failures are logged, and loading/unloading runs on one background
worker in the order asked, so an unload asked for right after a load runs once the load has finished."""

from __future__ import annotations

import logging
import os
import queue
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

START_WAIT_S = 15.0
QUICK_S = 1.0  # questions Ollama answers at once, or not at all
LOAD_S = 180.0  # a cold load from disk took ~47 s; allow for a busy disk
UNLOAD_S = 10.0
VISION_KEEP_ALIVE = "60s"  # a vision model shares the graphics card with qwen3 and games: give it back soon
VISION_MAX_TOKENS = 160  # a few spoken sentences; the answer is read out as it is
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class ModelMissing(LookupError):
    """The model isn't downloaded in Ollama."""


def _full_name(name: str) -> str:
    """Ollama lists an untagged model as name:latest."""
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


class Ollama:
    def __init__(self, url: str, http: httpx.Client | None = None, popen=subprocess.Popen, which=shutil.which,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 inline: bool = False) -> None:
        self.url = url
        self._http = http if http is not None else httpx.Client(base_url=url)
        self._popen, self._which, self._sleep, self._clock = popen, which, sleep, clock
        self._inline = inline
        self._ours: set[str] = set()  # models Jarvis loaded this session: the only ones it unloads
        self._warming: dict[str, int] = {}  # model -> preloads asked for and not yet finished
        self._ours_lock = threading.Lock()
        self._start_lock = threading.Lock()
        self._jobs: queue.Queue | None = None
        self._jobs_lock = threading.Lock()

    # --- quick questions ----------------------------------------------------------------
    def can_start(self) -> bool:
        """Jarvis only starts an Ollama on this PC."""
        return urlsplit(self.url).hostname in _LOCAL_HOSTS

    def running(self) -> bool:
        try:
            return self._http.get("/api/version", timeout=QUICK_S).status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def is_loaded(self, model: str) -> bool | None:
        """Whether `model` is in memory now; None if Ollama doesn't answer."""
        try:
            models = self._http.get("/api/ps", timeout=QUICK_S).raise_for_status().json().get("models") or []
        except Exception:  # noqa: BLE001
            return None
        wanted = _full_name(model)
        return any(_full_name(m.get("name") or m.get("model") or "") == wanted for m in models)

    def warming(self, model: str) -> bool:
        """Whether a preload of `model` is waiting or running (Ollama may already list a model while loading it)."""
        with self._ours_lock:
            return self._warming.get(_full_name(model), 0) > 0

    def installed(self) -> list[str]:
        """Chat models Ollama has downloaded (embedding models left out); [] if Ollama doesn't answer."""
        try:
            models = self._http.get("/api/tags", timeout=QUICK_S).raise_for_status().json().get("models") or []
            names = [m.get("name") or m.get("model") for m in models]
            return [n for n in names if n and "embed" not in n.lower()]
        except Exception:  # noqa: BLE001
            return []

    # --- starting ------------------------------------------------------------------------
    def start(self) -> bool:
        """Start `ollama serve` hidden if it isn't running. Waits up to 15 s. True once it answers."""
        if self.running():
            return True
        if not self.can_start():
            return False
        with self._start_lock:  # one starter at a time; the others find it running
            if self.running():
                return True
            exe = self._executable()
            if exe is None:
                log.warning("Ollama not found on PATH or in its install folder")
                return False
            parts = urlsplit(self.url)
            env = {**os.environ, "OLLAMA_HOST": f"{parts.hostname}:{parts.port or 11434}"}
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            try:
                self._popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags, env=env, close_fds=True)
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't start Ollama: %s", e)
                return False
            log.info("starting Ollama")
            deadline = self._clock() + START_WAIT_S
            while self._clock() < deadline:
                if self.running():
                    return True
                self._sleep(0.5)
            log.warning("Ollama didn't answer within %.0f s", START_WAIT_S)
            return False

    def _executable(self) -> str | None:
        found = self._which("ollama")
        if found:
            return found
        base = os.environ.get("LOCALAPPDATA")
        installed = Path(base) / "Programs" / "Ollama" / "ollama.exe" if base else None
        return str(installed) if installed is not None and installed.exists() else None

    # --- loading and unloading (background) -------------------------------------------------
    def ensure(self, model: str) -> None:
        """Start Ollama if needed and load `model`, in the background."""
        key = _full_name(model)
        with self._ours_lock:
            self._warming[key] = self._warming.get(key, 0) + 1
        self._submit(lambda: self._ensure_counted(model, key))

    def release(self, model: str | None = None) -> None:
        """Unload, in the background, every model Jarvis loaded (or just `model`, if Jarvis loaded it)."""
        self._submit(lambda: self._release(model))

    def see(self, model: str, system: str, question: str, image_b64: str, max_tokens: int = VISION_MAX_TOKENS,
            think: bool | None = None) -> str:
        """Ask a vision model about one picture, through Ollama's own chat API. ModelMissing if it isn't
        downloaded; httpx.HTTPError if Ollama can't be reached. `max_tokens`: longer for a description to build
        from than for a spoken answer."""
        with self._ours_lock:
            self._ours.add(model)  # switching back to Claude unloads it too
        reply = self._http.post("/api/chat", timeout=LOAD_S, json={
            "model": model, "stream": False, "keep_alive": VISION_KEEP_ALIVE,
            "options": {"num_predict": max_tokens},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": question, "images": [image_b64]}]})
        if reply.status_code == 404:
            raise ModelMissing(model)
        reply.raise_for_status()
        return str((reply.json().get("message") or {}).get("content") or "").strip()

    def _ensure_counted(self, model: str, key: str) -> None:
        try:
            self._ensure(model)
        finally:
            with self._ours_lock:
                self._warming[key] -= 1
                if not self._warming[key]:
                    del self._warming[key]

    def _ensure(self, model: str) -> None:
        if not self.start():
            log.warning("not loading %s: Ollama isn't running", model)
            return
        with self._ours_lock:
            self._ours.add(model)  # before the request, so a release queued behind it includes it
        try:
            # No keep_alive: Ollama's own idle timeout unloads it, freeing graphics memory for games.
            self._http.post("/api/generate", json={"model": model}, timeout=LOAD_S).raise_for_status()
            log.info("loaded %s", model)
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't load %s: %s", model, e)

    def _release(self, model: str | None) -> None:
        with self._ours_lock:  # decided now, after every earlier job has run
            if model is None:
                chosen, self._ours = sorted(self._ours), set()
            elif model in self._ours:
                chosen = [model]
                self._ours.discard(model)
            else:
                chosen = []
        for name in chosen:
            try:
                self._http.post("/api/generate", json={"model": name, "keep_alive": 0},
                                timeout=UNLOAD_S).raise_for_status()
                log.info("unloaded %s", name)
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't unload %s: %s", name, e)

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
                threading.Thread(target=self._worker, args=(self._jobs,), name="ollama", daemon=True).start()
        self._jobs.put(job)

    def _worker(self, jobs: queue.Queue) -> None:
        while True:
            self._run(jobs.get())

    @staticmethod
    def _run(job: Callable[[], None]) -> None:
        try:
            job()
        except Exception:  # noqa: BLE001 - never let a background job take Jarvis down
            log.exception("Ollama job failed")
