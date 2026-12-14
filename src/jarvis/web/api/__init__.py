"""The page's routes, one module per feature area, each giving `router(service, hub)` (`site.router` also takes the
static folder). The import goes one way only: the server module imports these, never the other way round; what a
router needs from it comes as an argument or from a leaf module (`jarvis.web.errors`)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import Request

from jarvis.web.errors import Conflict, TooBig

JSON_CAP = 256 * 1024  # the largest JSON body a page route reads (a new note is at most 20,000 characters)
TOO_MUCH = "That's too much to send at once, sir."


async def capped(request: Request, limit: int) -> bytes:
    """The request body, refused (TooBig) as soon as it says or turns out to be over `limit` bytes."""
    try:
        if int(request.headers.get("content-length") or 0) > limit:
            raise TooBig(TOO_MUCH)
    except ValueError:
        pass
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise TooBig(TOO_MUCH)
        chunks.append(chunk)
    return b"".join(chunks)


async def read_json(request: Request) -> dict:
    """The request's JSON body, which must be an object (ValueError, answered 400, otherwise) of at most JSON_CAP
    bytes (TooBig, answered 413, otherwise)."""
    raw = await capped(request, JSON_CAP)
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("Expected a JSON body") from None
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


BUSY = "Jarvis is in the middle of an answer, sir; try again when he's done."
FOLDING = "Jarvis is still tidying up after his last answer, sir; try again in a moment."


@contextmanager
def held_still(service) -> Iterator[None]:
    """No turn and no fold runs, and none can start, inside the block; Conflict(BUSY) if a turn runs or waits,
    Conflict(FOLDING) if only a project fold (folding old exchanges into a record) runs."""
    brain = service.brain
    if brain is None:  # still starting: no turn can run
        yield
        return
    why: list[str] = []
    with brain.quiet(why) as still:
        if not still:
            raise Conflict(FOLDING if why == ["fold"] else BUSY)
        yield
