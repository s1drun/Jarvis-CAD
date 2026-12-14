"""The project tool: open, close or list the user's projects (the store is jarvis.projects.Projects)."""

from __future__ import annotations

import base64
import io
import logging
from datetime import datetime
from pathlib import Path

from jarvis.cad.project import PROJECT_FILE, Project, clean_name
from jarvis.projects import Projects
from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

NAMES = ("project", "project_picture")

OPENED = "Opened the project {name}, sir."
MADE = "Made a new project called {name}, sir."
SWITCHED = "Closed the project {old}. "
ALREADY = "The project {name} is already open, sir."
CLOSED = "Closed the project {name}, sir; back to the general chat."
NONE_OPEN = "No project is open, sir."
NO_PROJECTS = "You have no projects yet, sir. Say open project and a name to start one."
ADOPTED = " It uses the CAD project {folder} in Documents, Jarvis CAD."
BAD_ACTION = "I can open, close or list projects, sir."
NO_PICTURES = "The project {name} has no pictures yet, sir."
PICK = "The project {name} has {count}, sir: pick {span}."
UNREADABLE_PICTURE = "Picture {n} of the project {name} can't be read, sir."


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _count(n: int) -> str:
    return "one picture" if n == 1 else f"{n} pictures"


def _sent(p: dict) -> str:
    """", sent Friday 11 December at 14:02, about what hull is this" for one picture's index line."""
    said = ""
    when = p.get("time")
    if isinstance(when, (int, float)) and not isinstance(when, bool):
        try:
            t = datetime.fromtimestamp(when)
            said = f", sent {t:%A} {t.day} {t:%B} at {t:%H:%M}"
        except (OverflowError, OSError, ValueError):
            pass
    question = str(p.get("question") or "").strip().rstrip(" .?!").strip()
    return said + (f", about {question}" if question else "")


def _is_picture(data: bytes) -> bool:
    """A JPEG that opens: anything else would make Claude refuse the whole request."""
    if not data.startswith(b"\xff\xd8"):
        return False
    try:
        from PIL import Image  # in the voice extra, as in jarvis.picture
    except ImportError:
        return True
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            return image.format == "JPEG"
    except Exception:  # noqa: BLE001 - whatever a damaged file makes Pillow raise
        return False


class ProjectTools:
    def __init__(self, store: Projects, cad=None):
        self.store = store
        self.cad = cad
        if cad is not None:
            cad.project_name = store.current
            cad.on_project_started = self._cad_started

    def _cad_started(self, folder: Path) -> None:
        name = self.store.current()
        if name is not None:
            self.store.set_cad_folder(name, folder)

    def _tie_cad(self, name: str) -> Path | None:
        """Make CAD's open project the one this project uses; the folder adopted by this call, if any."""
        if self.cad is None:
            return None
        adopted = None
        try:
            folder = self.store.cad_folder(name)
            if folder is None or not folder.is_dir():
                folder = None
                guess = self.cad.save_dir() / clean_name(name)
                if guess.is_dir():
                    folder = adopted = guess
                    self.store.set_cad_folder(name, folder)
            if folder is None:
                self.cad.use_project(None)
            elif (folder / PROJECT_FILE).is_file():
                self.cad.use_project(Project.load(folder))
            else:
                self.cad.use_project(Project(folder.name, folder))
        except Exception:  # noqa: BLE001 - a CAD problem never stops a project from opening
            log.exception("Could not tie the CAD project to %s", name)
            adopted = None
            try:
                self.cad.use_project(None)
            except Exception:  # noqa: BLE001
                log.exception("Could not clear the CAD project")
        return adopted

    def restore(self) -> None:
        """Tie CAD to the project open at start; never raises."""
        try:
            name = self.store.current()
            if name is not None:
                self._tie_cad(name)
        except Exception:  # noqa: BLE001
            log.exception("Could not restore the CAD tie")

    def run(self, name: str, args: dict) -> str | list[dict]:
        if name == "project":
            action = args.get("action")
            if action == "open":
                return self.open(args.get("name") or "")
            if action == "close":
                return self.close()
            if action == "list":
                return self.listing()
            raise ValueError(BAD_ACTION)
        if name == "project_picture":
            return self.picture(args.get("number"))
        raise ValueError(BAD_ACTION)

    def open(self, name: str) -> str:
        stored = self.store.find(name)
        if stored is not None and self.store.current() == stored:
            return ALREADY.format(name=stored)
        stored, created, before = self.store.open(name)
        said = (SWITCHED.format(old=before) if before else "") + (MADE if created else OPENED).format(name=stored)
        adopted = self._tie_cad(stored)
        if adopted is not None:
            said += ADOPTED.format(folder=adopted.name)
        return Changed(said)  # switched, made or opened: the whole sentence

    def close(self) -> str:
        was = self.store.close()
        if was is None:
            return NONE_OPEN
        if self.cad is not None:
            self.cad.use_project(None)
        return Changed(CLOSED.format(name=was))

    def listing(self) -> str:
        snap = self.store.snapshot()
        names = [i["name"] for i in snap["items"]]
        if not names:
            return NO_PROJECTS
        count = "one project" if len(names) == 1 else f"{len(names)} projects"
        said = f"You have {count}, sir, most recent first: {_join(names)}."
        if snap["open"]:
            said += f" {snap['open']} is open."
        return said

    def picture(self, number) -> str | list[dict]:
        """With no number, the open project's pictures in one sentence; with one, that picture and a line about it.
        Every problem is a ValueError with a plain sentence (never a path)."""
        name = self.store.current()
        if name is None:
            raise ValueError(NONE_OPEN)
        pics = sorted(self.store.pictures(name), key=lambda p: p["n"])
        if not pics:
            raise ValueError(NO_PICTURES.format(name=name))
        if number is None:
            items = "; ".join(f"{p['n']}{_sent(p)}" for p in pics)
            return f"The project {name} has {_count(len(pics))}, sir: {items}."
        found = None
        if isinstance(number, int) and not isinstance(number, bool):
            found = next((p for p in pics if p["n"] == number), None)
        if found is None:
            last = pics[-1]["n"]
            span = "1" if last == 1 else f"1 to {last}"
            raise ValueError(PICK.format(name=name, count=_count(len(pics)), span=span))
        try:
            data = self.store.picture_bytes(name, found["n"])
        except ValueError:
            data = b""
        if not _is_picture(data):
            log.warning("Picture %s of project %s is missing or damaged", found["n"], name)
            raise ValueError(UNREADABLE_PICTURE.format(n=found["n"], name=name))
        return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(data).decode("ascii")}},
                {"type": "text", "text": f"Picture {found['n']} of the project {name}{_sent(found)}."}]
