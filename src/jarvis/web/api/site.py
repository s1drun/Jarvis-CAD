"""The site itself (area E): the build id and the read-only list of built-in tools."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from jarvis import tool_areas
from jarvis.web.static_files import build_id


def router(service, hub, static: Path) -> APIRouter:
    """`static`: the page's folder (the only router that needs it; never imported from the server module)."""
    r = APIRouter()

    # Plain `def` routes run on the worker pool: the build id stats files, and the first tools call imports the registry.
    @r.get("/api/build")
    def build() -> dict:
        return {"build": build_id(static)}

    @r.get("/api/tools/builtin")
    def builtin_tools() -> dict:
        return {"builtin": tool_areas.builtin()}

    return r
