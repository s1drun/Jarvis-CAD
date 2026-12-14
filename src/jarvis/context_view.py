"""What fills a request to the model: the parts of one request, as shown to the user ("Context 23K / 80K").

The brain measures each request as it is built (estimated, with the budget's own estimator) and fills in the real
input count the model reports afterwards. Held in memory only; nothing here is saved or sent to a model."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

# The parts, in the order they are shown. `chat` is this chat's own messages.
LABELS = {"instructions": "Instructions", "memories": "Memories", "project": "Project summary",
          "summary": "Chat summary", "tools": "Tools", "chat": "This chat"}


@dataclass(frozen=True)
class ContextPart:
    key: str
    label: str
    tokens: int
    count: int | None = None  # facts, tools or exchanges, where that means something


@dataclass(frozen=True)
class ContextSnapshot:
    chat: str | None
    mode: str  # "api" or "local"
    limit: int | None  # the tokens a conversation may fill; None: Ollama keeps a window of turns instead
    parts: list[ContextPart] = field(default_factory=list)  # estimated while built; scaled once a real count is known
    estimated: int = 0  # the parts' estimated sum
    real: int | None = None  # the input count the model reported for this request

    @property
    def total(self) -> int:
        return self.real if self.real else self.estimated

    @property
    def is_estimate(self) -> bool:
        return not self.real

    def with_real(self, real: int | None) -> "ContextSnapshot":
        """The same request with the model's own input count: the parts are scaled to add up to it."""
        if not real or real <= 0 or self.estimated <= 0:
            return self
        scaled = [replace(p, tokens=round(p.tokens * real / self.estimated)) for p in self.parts]
        drift = real - sum(p.tokens for p in scaled)
        if drift and scaled:
            biggest = max(range(len(scaled)), key=lambda i: scaled[i].tokens)
            scaled[biggest] = replace(scaled[biggest], tokens=scaled[biggest].tokens + drift)
        return replace(self, parts=scaled, real=real)

    def event(self) -> dict:
        """The `context` event the page gets."""
        return {"type": "context", "chat": self.chat, "mode": self.mode, "limit": self.limit, "total": self.total,
                "estimated": self.is_estimate,
                "parts": [{"key": p.key, "label": p.label, "tokens": p.tokens, "count": p.count} for p in self.parts]}


def build(chat: str | None, mode: str, limit: int | None, tokens: dict[str, int], counts: dict[str, int]) -> ContextSnapshot:
    """A snapshot from estimated tokens by part key. Instructions, tools and the chat always show; memories, the
    project's summary and the chat's summary only when there is one."""
    always = ("instructions", "tools", "chat")
    parts = [ContextPart(key, LABELS[key], max(0, tokens.get(key, 0)), counts.get(key))
             for key in LABELS if key in always or tokens.get(key, 0) > 0]
    return ContextSnapshot(chat, mode, limit, parts, sum(p.tokens for p in parts))


def real_input(usage) -> int | None:
    """The input tokens a response says it read: fresh + cache read + cache written (llama: the prompt tokens).
    None when it says nothing usable."""
    def number(name: str) -> int:
        value = getattr(usage, name, None)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    if usage is None or not isinstance(getattr(usage, "input_tokens", None), int):
        return None
    total = number("input_tokens") + number("cache_read_input_tokens") + number("cache_creation_input_tokens")
    return total or None
