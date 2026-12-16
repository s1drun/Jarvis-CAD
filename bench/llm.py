"""A minimal OpenAI-compatible chat client (llama-server's /v1/chat/completions) and reply parsing."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

THINK = re.compile(r"<think>.*?(</think>|$)", re.S | re.I)
FENCE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?)(?:```|$)", re.S)
REFUSAL = re.compile(r"(^|\n)\s*\**\s*CANNOT\s*:", re.I)


@dataclass
class Reply:
    content: str  # the answer text without any reasoning
    reasoning: str = ""
    seconds: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = ""
    raw: dict = field(default_factory=dict)


class LLMError(RuntimeError):
    pass


def chat(url: str, messages: list[dict], *, max_tokens: int = 8192, temperature: float | None = None,
         seed: int | None = None, extra: dict | None = None, timeout: float = 900.0) -> Reply:
    body: dict = {"model": "bench", "messages": messages, "max_tokens": max_tokens, "stream": False}
    if temperature is not None:
        body["temperature"] = temperature
    if seed is not None:
        body["seed"] = seed
    if extra:
        body.update(extra)
    req = urllib.request.Request(url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code}: {e.read()[:500]!r}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise LLMError(f"no answer from {url}: {e}") from None
    seconds = time.perf_counter() - t0
    choice = data["choices"][0]
    msg = choice.get("message") or {}
    content = msg.get("content") or ""
    reasoning = msg.get("reasoning_content") or ""
    thought = "".join(m.group(0) for m in THINK.finditer(content))
    if thought:
        reasoning = (reasoning + "\n" + thought).strip()
        content = THINK.sub("", content).strip()
    usage = data.get("usage") or {}
    return Reply(content=content, reasoning=reasoning, seconds=seconds,
                 prompt_tokens=usage.get("prompt_tokens", 0), completion_tokens=usage.get("completion_tokens", 0),
                 finish_reason=choice.get("finish_reason") or "", raw=data)


def wait_ready(url: str, timeout: float = 600.0) -> bool:
    """llama-server answers /health with 200 once the model is loaded (503 while loading)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(2)
    return False


def looks_like_cadquery(code: str) -> bool:
    return "cadquery" in code or "cq." in code


def extract_code(text: str) -> str | None:
    """The script in a reply: the last fenced block that uses CadQuery (models sometimes show a fragment
    first); failing that the longest fenced block; failing that the whole reply if it is bare code."""
    blocks = [m.group(2).strip() for m in FENCE.finditer(text)]
    blocks = [b for b in blocks if b]
    cad = [b for b in blocks if looks_like_cadquery(b)]
    if cad:
        return cad[-1]
    if blocks:
        return max(blocks, key=len)
    stripped = text.strip()
    if looks_like_cadquery(stripped) and ("import" in stripped or "=" in stripped):
        return stripped
    return None


LOOSE_REFUSAL = re.compile(r"\b(cannot|can ?not|can't|unable to|not possible|beyond (?:the )?scope)\b", re.I)


def is_refusal(text: str, code: str | None) -> bool:
    """An honest no: no script, and the CANNOT: line the full prompt asks for (or, for the model-card prompts
    that never mention CANNOT, a plain "I can't" in prose)."""
    return code is None and bool(REFUSAL.search(text) or LOOSE_REFUSAL.search(text))
