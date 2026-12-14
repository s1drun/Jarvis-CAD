"""Reminders and memory from the page: add a timer or a reminder, add or edit a fact (area D).

The functions take the service and are called on a worker thread by the routes; the stores tell the page through
their listeners. Refusals are ValueErrors with a sentence for the page (answered 400)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from jarvis import memory as mem
from jarvis import reminders as rem
from jarvis.web.api import read_json

MEMORY_OFF = "Memory isn't available right now."
REMINDERS_OFF = "Timers and reminders aren't available right now."
GONE = "That one is already gone"  # the same words as forgetting and cancelling
NOT_TEXT = "text must be a string"
TIMER_LENGTH = "A timer can run from 1 minute to 24 hours."
TIMER_NAME_TYPE = "name must be a string"
TIMER_NAME_LONG = "A timer's name can be up to 40 characters."
REMINDER_EMPTY = "Write what the reminder is for."
REMINDER_LONG = "A reminder can be up to 200 characters."
MAX_TIMER_NAME = 40
MAX_REMINDER = 200

# The store's sentences are for the AI or to say aloud; the page gets its own wording.
MEMORY_WORDS = {
    mem.EMPTY: "Write what Jarvis should remember.",
    mem.TOO_LONG: "That's too long: keep it to 200 characters.",
    mem.SECRET: "Jarvis doesn't keep passwords, PINs or codes: a memory file isn't the place for them.",
    mem.FULL: f"Jarvis can remember {mem.MAX_ITEMS} things at most: forget some first.",
    mem.DUPLICATE: "Jarvis already remembers that.",
}


def add_memory(service, text) -> dict:
    store = _memory(service, text)
    before = {f.id for f in store.items()}
    try:
        fact = store.add(text)
    except ValueError as e:
        raise ValueError(MEMORY_WORDS.get(str(e), str(e))) from None
    return {**fact.to_dict(), "added": fact.id not in before}


def edit_memory(service, fact_id: str, text) -> dict:
    store = _memory(service, text)
    try:
        fact = store.edit(fact_id, text)
    except ValueError as e:
        raise ValueError(MEMORY_WORDS.get(str(e), str(e))) from None
    if fact is None:
        raise ValueError(GONE)
    return fact.to_dict()


def add_timer(service, minutes, name) -> dict:
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not 1 <= minutes <= 1440:
        raise ValueError(TIMER_LENGTH)
    if name is not None and not isinstance(name, str):
        raise ValueError(TIMER_NAME_TYPE)
    name = (name or "").strip()
    if len(name) > MAX_TIMER_NAME:
        raise ValueError(TIMER_NAME_LONG)
    return _reminders(service).add_timer(minutes * 60, name or None).to_dict()


def add_reminder(service, text, date, time) -> dict:
    if not isinstance(text, str):
        raise ValueError(NOT_TEXT)
    text = " ".join(text.split())
    if not text:
        raise ValueError(REMINDER_EMPTY)
    if len(text) > MAX_REMINDER:
        raise ValueError(REMINDER_LONG)
    store = _reminders(service)
    due = rem.due_at(store.clock(), date, time)
    return store.add_reminder(text, due).to_dict()


def _memory(service, text):
    if not isinstance(text, str):
        raise ValueError(NOT_TEXT)
    if service.memory_store is None:
        raise ValueError(MEMORY_OFF)
    return service.memory_store


def _reminders(service):
    if service.reminders_store is None:
        raise ValueError(REMINDERS_OFF)
    return service.reminders_store


def router(service, hub) -> APIRouter:
    api = APIRouter()

    @api.post("/api/memories/add")
    async def memories_add(request: Request):
        data = await read_json(request)
        return await asyncio.to_thread(add_memory, service, data.get("text"))

    @api.post("/api/memories/{fact_id}/edit")
    async def memories_edit(fact_id: str, request: Request):
        data = await read_json(request)
        return await asyncio.to_thread(edit_memory, service, fact_id, data.get("text"))

    @api.post("/api/reminders/timer")
    async def reminders_timer(request: Request):
        data = await read_json(request)
        return await asyncio.to_thread(add_timer, service, data.get("minutes"), data.get("name"))

    @api.post("/api/reminders/reminder")
    async def reminders_reminder(request: Request):
        data = await read_json(request)
        return await asyncio.to_thread(add_reminder, service, data.get("text"), data.get("date"), data.get("time"))

    return api
