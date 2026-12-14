"""How the page's files are served: always asked for again (`no-cache`, so a 304 is cheap), and a build id that
changes whenever any of them does."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

NO_CACHE = {"Cache-Control": "no-cache"}


class PageFiles(StaticFiles):
    """The files under /static."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        # A 304 is built from the file's own headers by Starlette; both kinds carry no-cache.
        response.headers["Cache-Control"] = "no-cache"
        return response


def page(path: Path, media_type: str | None = None) -> FileResponse:
    """A page file served from a plain route (/ and the manifest)."""
    return FileResponse(path, media_type=media_type, headers=dict(NO_CACHE))


def build_id(static: Path) -> str:
    """12 hex characters naming this build of the page's files (path, size and time of each file)."""
    lines = []
    root = Path(static)
    if root.is_dir():
        for path in root.rglob("*"):
            try:
                if not path.is_file():
                    continue
                st = path.stat()
            except OSError:
                continue
            lines.append((path.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns))
    digest = hashlib.sha256()
    for rel, size, mtime in sorted(lines):
        digest.update(f"{rel}\0{size}\0{mtime}\n".encode())
    return digest.hexdigest()[:12]
