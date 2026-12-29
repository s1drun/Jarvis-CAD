import json
import subprocess
import threading
import time
from unittest.mock import MagicMock

import httpx

from jarvis.ollama import Ollama

URL = "http://127.0.0.1:11434"


class FakeOllamaServer:
    """Stands in for Ollama behind httpx.MockTransport: records requests, answers from simple state."""

    def __init__(self, up=True, loaded=(), installed=()):
        self.up, self.loaded, self.installed = up, list(loaded), list(installed)
        self.requests = []
        self.chat_status, self.chat_reply = 200, {"message": {"role": "assistant", "content": " A quest log, sir. "}}

    def handler(self, request):
        if not self.up:
            raise httpx.ConnectError("refused", request=request)
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        models = {"/api/ps": self.loaded, "/api/tags": self.installed}
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.30.10"})
        if request.url.path in models:
            return httpx.Response(200, json={"models": [{"name": n, "model": n} for n in models[request.url.path]]})
        if request.url.path == "/api/generate":
            return httpx.Response(200, json={"done": True})
        if request.url.path == "/api/chat":
            return httpx.Response(self.chat_status, json=self.chat_reply)
        return httpx.Response(404)

    def posts(self):
        return [b for _, path, b in self.requests if path == "/api/generate"]


def make(server, url=URL, popen=None, which=lambda name: "C:/ollama/ollama.exe", **kw):
    http = httpx.Client(base_url=url, transport=httpx.MockTransport(server.handler))
    popen = popen or MagicMock()
    kw.setdefault("sleep", lambda s: None)
    return Ollama(url, http=http, popen=popen, which=which, inline=True, **kw), popen


def starts_server(server):
    return MagicMock(side_effect=lambda *a, **k: setattr(server, "up", True))


def test_running_and_down():
    assert make(FakeOllamaServer())[0].running() is True
    assert make(FakeOllamaServer(up=False))[0].running() is False


def test_is_loaded_matches_tags_and_untagged_names():
    o, _ = make(FakeOllamaServer(loaded=["qwen3:14b", "llama3:latest"]))
    assert o.is_loaded("qwen3:14b") is True
    assert o.is_loaded("llama3") is True
    assert o.is_loaded("mistral-small:24b") is False
    assert make(FakeOllamaServer(up=False))[0].is_loaded("qwen3:14b") is None


def test_installed_skips_embedding_models_and_is_empty_when_down():
    o, _ = make(FakeOllamaServer(installed=["qwen3:14b", "nomic-embed-text:latest", "mistral-small:24b"]))
    assert o.installed() == ["qwen3:14b", "mistral-small:24b"]
    assert make(FakeOllamaServer(up=False))[0].installed() == []


def test_ensure_when_running_only_preloads():
    server = FakeOllamaServer()
    o, popen = make(server)
    o.ensure("qwen3:14b")
    assert server.posts() == [{"model": "qwen3:14b"}]  # no keep_alive of our own
    popen.assert_not_called()


def test_ensure_starts_ollama_hidden_when_down():
    server = FakeOllamaServer(up=False)
    o, popen = make(server, popen=starts_server(server))
    o.ensure("qwen3:14b")
    args, kwargs = popen.call_args
    assert args[0] == ["C:/ollama/ollama.exe", "serve"]
    assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert kwargs["stdout"] == subprocess.DEVNULL and kwargs["env"]["OLLAMA_HOST"] == "127.0.0.1:11434"
    assert server.posts() == [{"model": "qwen3:14b"}]


def test_start_gives_up_after_15_seconds():
    t = [0.0]
    o, popen = make(FakeOllamaServer(up=False), sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
    assert o.start() is False
    assert popen.call_count == 1 and 15 <= t[0] <= 16


def test_never_starts_a_remote_ollama():
    o, popen = make(FakeOllamaServer(up=False), url="http://192.168.1.5:11434")
    assert o.can_start() is False and o.start() is False
    popen.assert_not_called()


def test_start_uses_install_path_when_not_on_path(tmp_path, monkeypatch):
    exe = tmp_path / "Programs" / "Ollama" / "ollama.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    server = FakeOllamaServer(up=False)
    o, popen = make(server, popen=starts_server(server), which=lambda name: None)
    assert o.start() is True
    assert popen.call_args.args[0] == [str(exe), "serve"]


def test_missing_ollama_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    o, popen = make(FakeOllamaServer(up=False), which=lambda name: None)
    assert o.start() is False
    o.ensure("qwen3:14b")  # logged, not raised
    popen.assert_not_called()
    o2, _ = make(FakeOllamaServer(up=False), popen=MagicMock(side_effect=OSError("denied")))
    assert o2.start() is False


def test_release_unloads_only_models_jarvis_loaded():
    server = FakeOllamaServer(loaded=["someone-elses:7b"])
    o, _ = make(server)
    o.ensure("qwen3:14b")
    o.ensure("mistral-small:24b")
    server.requests.clear()
    o.release()
    assert sorted(b["model"] for b in server.posts()) == ["mistral-small:24b", "qwen3:14b"]
    assert all(b["keep_alive"] == 0 for b in server.posts())
    server.requests.clear()
    o.release()
    o.release("someone-elses:7b")
    assert server.posts() == []


def test_release_one_model():
    server = FakeOllamaServer()
    o, _ = make(server)
    o.ensure("qwen3:14b")
    o.ensure("mistral-small:24b")
    server.requests.clear()
    o.release("qwen3:14b")
    assert server.posts() == [{"model": "qwen3:14b", "keep_alive": 0}]


def test_warming_from_ensure_until_the_load_finishes():
    gate, server = threading.Event(), FakeOllamaServer()

    def slow(request):
        if request.url.path == "/api/generate":
            gate.wait(5)
        return server.handler(request)

    http = httpx.Client(base_url=URL, transport=httpx.MockTransport(slow))
    o = Ollama(URL, http=http, popen=MagicMock(), which=lambda name: "x")
    assert o.warming("qwen3:14b") is False
    o.ensure("qwen3:14b")
    assert o.warming("qwen3:14b") is True and o.warming("mistral-small:24b") is False
    gate.set()
    for _ in range(200):
        if not o.warming("qwen3:14b"):
            break
        time.sleep(0.01)
    assert o.warming("qwen3:14b") is False


def test_failed_load_is_not_warming(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    o, _ = make(FakeOllamaServer(up=False), which=lambda name: None)
    o.ensure("qwen3:14b")
    assert o.warming("qwen3:14b") is False


def test_background_jobs_run_in_order_without_blocking():
    gate, server = threading.Event(), FakeOllamaServer()

    def slow(request):
        if request.url.path == "/api/generate" and b"keep_alive" not in request.content:
            gate.wait(5)
        return server.handler(request)

    http = httpx.Client(base_url=URL, transport=httpx.MockTransport(slow))
    o = Ollama(URL, http=http, popen=MagicMock(), which=lambda name: "x")
    o.ensure("qwen3:14b")  # returns at once although the preload is stuck
    o.release()
    assert server.posts() == []
    gate.set()
    for _ in range(200):
        if len(server.posts()) == 2:
            break
        time.sleep(0.01)
    assert server.posts() == [{"model": "qwen3:14b"}, {"model": "qwen3:14b", "keep_alive": 0}]


# --- screen vision ------------------------------------------------------------------------------
import pytest  # noqa: E402

from jarvis.ollama import ModelMissing  # noqa: E402


def test_see_asks_the_vision_model_about_the_picture():
    server = FakeOllamaServer()
    ollama, _ = make(server)
    assert ollama.see("qwen2.5vl:7b", "You are Jarvis.", "what quest is this?", "QUJD") == "A quest log, sir."
    method, path, body = server.requests[-1]
    assert (method, path) == ("POST", "/api/chat")
    assert body["model"] == "qwen2.5vl:7b" and body["stream"] is False
    assert body["keep_alive"] == "60s"  # the graphics memory goes back to a game soon
    assert body["options"] == {"num_predict": 160}  # a few spoken sentences, not an essay read aloud
    assert body["messages"] == [{"role": "system", "content": "You are Jarvis."},
                                {"role": "user", "content": "what quest is this?", "images": ["QUJD"]}]


def test_see_with_the_model_not_downloaded():
    server = FakeOllamaServer()
    server.chat_status, server.chat_reply = 404, {"error": "model 'qwen2.5vl:7b' not found, try pulling it first"}
    ollama, _ = make(server)
    with pytest.raises(ModelMissing):
        ollama.see("qwen2.5vl:7b", "You are Jarvis.", "what is this?", "QUJD")


def test_see_with_ollama_down():
    ollama, _ = make(FakeOllamaServer(up=False))
    with pytest.raises(httpx.HTTPError):
        ollama.see("qwen2.5vl:7b", "You are Jarvis.", "what is this?", "QUJD")


def test_see_can_ask_for_a_longer_answer():
    server = FakeOllamaServer()
    ollama, _ = make(server)
    ollama.see("qwen2.5vl:7b", "s", "q", "QUJD", max_tokens=1500)
    assert server.requests[-1][2]["options"] == {"num_predict": 1500}
