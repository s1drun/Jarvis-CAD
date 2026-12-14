"""The cad_lookup tool: SolidWorks' own API help, offline (jarvis.cad.api_help), and the index of it, built in the
background at start when it is missing or older than the help files."""

from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from jarvis.cad import api_help

log = logging.getLogger(__name__)

HELP_DIR = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api")
HELP_FILES = [HELP_DIR / "sldworksapi.chm", HELP_DIR / "swconst.chm"]


class HelpIndex:
    """The help index at `db`, made from `chms` by `decompile` in a scratch folder that is cleared afterwards."""

    def __init__(self, db: Path, chms: list[Path] = HELP_FILES,
                 decompile: Callable[[Path, Path], None] = api_help.hh_decompile,
                 scratch: Path | None = None) -> None:
        self.db = Path(db)
        self._chms = [Path(c) for c in chms]
        self._decompile = decompile
        self._scratch = Path(scratch) if scratch is not None else self.db.with_name("solidworks_help_pages")
        self._failed = False

    def installed(self) -> bool:
        return all(c.is_file() for c in self._chms)

    def ready(self) -> bool:
        return self.db.is_file()

    def failed(self) -> bool:
        return self._failed

    def _stale(self) -> bool:
        if not self.db.is_file():
            return True
        return self.db.stat().st_mtime < max(c.stat().st_mtime for c in self._chms)

    def start(self) -> threading.Thread | None:
        """Build in a daemon thread when the index is missing or older than the help; None when there's nothing
        to do (up to date, or no help installed). The old index stays usable until the new one replaces it."""
        if not self.installed() or not self._stale():
            return None
        thread = threading.Thread(target=self._build, name="solidworks-help-index", daemon=True)
        thread.start()
        return thread

    def _build(self) -> None:
        t = time.monotonic()
        try:
            n = api_help.build(self._chms, self.db, self._decompile, self._scratch)
            log.info("SolidWorks API help index: %d entries in %.0f s", n, time.monotonic() - t)
        except Exception:  # noqa: BLE001 - a missing hh.exe or a bad file must not take Jarvis down
            self._failed = True
            log.exception("couldn't build the SolidWorks API help index")
        finally:
            shutil.rmtree(self._scratch, ignore_errors=True)


class CadLookup:
    def __init__(self, db: Path, ready: Callable[[], bool], installed: Callable[[], bool] = lambda: True,
                 failed: Callable[[], bool] = lambda: False) -> None:
        self._db = Path(db)
        self._ready = ready
        self._installed = installed
        self._failed = failed

    def run(self, a: dict) -> str:
        query = str(a.get("query") or "").strip()
        if not query:
            return "What should I look up, sir? A command or a few words, like rib or hole wizard."
        if not self._ready():
            if not self._installed():
                return "SolidWorks' API help isn't installed on this PC, sir."
            if self._failed():
                return "I couldn't read SolidWorks' API help, sir; the log says why."
            return "I'm still reading SolidWorks' help, sir; ask again in a minute."
        entries = api_help.search(self._db, query)
        if not entries:
            return f"SolidWorks' API help has nothing on {query}, sir."
        return api_help.format_entries(entries)
