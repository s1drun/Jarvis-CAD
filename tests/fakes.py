"""Scripted stand-in for anthropic.Anthropic: records requests, replays turns."""
from __future__ import annotations

import copy
from types import SimpleNamespace as NS


def text_block(t):
    return NS(type="text", text=t)


def tool_use(name, input=None, id=None):
    return NS(type="tool_use", name=name, input=input or {}, id=id or f"tu_{name}")


def server_search():
    return NS(type="server_tool_use", name="web_search", id="srv_1", input={"query": "x"})


class Turn:
    """One scripted model response: streamed text chunks + final content + stop_reason."""

    def __init__(self, chunks=(), content=None, stop_reason="end_turn", raise_exc=None, search=False,
                 raise_mid=None, usage=None):
        self.chunks = list(chunks)
        self.content = content if content is not None else ([text_block("".join(self.chunks))] if chunks else [])
        self.stop_reason = stop_reason
        self.raise_exc = raise_exc
        self.search = search
        self.raise_mid = raise_mid  # raised while streaming, after the chunks
        self.usage = usage  # the response's `usage` (None: one token in, one out)


class _Stream:
    def __init__(self, turn, model=None):
        self.turn, self.model = turn, model
        self.started = False  # the SDK has a snapshot from message_start, the first event

    def __enter__(self):
        if self.turn.raise_exc:
            raise self.turn.raise_exc
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        self.started = True
        if self.turn.search:
            yield NS(type="content_block_start", index=0, content_block=server_search())
        for c in self.turn.chunks:
            yield NS(type="text", text=c, snapshot="")
        if self.turn.raise_mid:
            raise self.turn.raise_mid

    def get_final_message(self):
        usage = self.turn.usage if self.turn.usage is not None else NS(input_tokens=1, output_tokens=1)
        return NS(content=self.turn.content, stop_reason=self.turn.stop_reason, usage=usage, model=self.model)

    @property
    def current_message_snapshot(self):
        """As the SDK's: an AssertionError before message_start; after it, the message as far as it came."""
        assert self.started
        return self.get_final_message()


def _unmarked(messages):
    """`messages` with the brain's cache mark taken off the last block (a str content is put back as it was)."""
    if not messages or isinstance(messages[-1]["content"], str):
        return messages
    last = messages[-1]
    blocks = last["content"]
    if not blocks or not isinstance(blocks[-1], dict) or "cache_control" not in blocks[-1]:
        return messages
    block = {k: v for k, v in blocks[-1].items() if k != "cache_control"}
    if len(blocks) == 1 and list(block) == ["type", "text"]:
        return messages[:-1] + [{**last, "content": block["text"]}]
    return messages[:-1] + [{**last, "content": list(blocks[:-1]) + [block]}]


class _Messages:
    def __init__(self, owner, beta):
        self.owner, self.beta = owner, beta

    def stream(self, **kwargs):
        base = copy.deepcopy({k: v for k, v in kwargs.items() if k != "messages"})
        self.owner.sent.append({**base, "messages": list(kwargs["messages"]), "beta": self.beta})  # as sent
        # `requests`: the same without the cache mark the brain puts on the last block (a transport hint), so a test
        # reads the conversation as the brain kept it; the mark itself is checked on `sent`.
        self.owner.requests.append({**base, "messages": _unmarked(list(kwargs["messages"])), "beta": self.beta})
        if not self.owner.turns:
            raise AssertionError("no scripted turn left")
        return _Stream(self.owner.turns.pop(0), model=kwargs.get("model"))


class FakeClient:
    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests: list[dict] = []
        self.sent: list[dict] = []
        self.messages = _Messages(self, beta=False)
        self.beta = NS(messages=_Messages(self, beta=True))


def follow_projects(hub, projects, general):
    """A test stand-in for hub mechanics tests: the hub shows the open project's own `history.jsonl` (the general
    log `general` when none is open). The app itself follows chats (`jarvis.web.hub.follow_chats`)."""
    from pathlib import Path

    from jarvis.chats import made_by_page

    def changed(_name):
        with hub.switching:
            name = projects.current()
            wanted = projects.history_path(name) if name else general
            if hub.path == Path(wanted) and hub.project == name:
                return
            hub.switch(wanted, name, turn=not made_by_page())

    projects.add_listener(changed)
