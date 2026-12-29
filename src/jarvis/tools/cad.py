"""The CAD tools: cad_status, cad_build, cad_export. Millimetres in, metres to the adapter (jarvis.cad.solidworks).

Every result is a sentence for the user ("Extruded 20 mm, sir.") or, for cad_status, JSON for the model. Problems
(no pywin32, SolidWorks not running, no part open, a bad number) come back as one clear line, never as an error.

Coordinates are always the part's own, in millimetres, Y up. A sketch's points are the two model axes of its
plane: top/bottom [x, z], front/back [x, y], right/left [z, y] (jarvis.cad.geometry.PLANE_AXES_TEXT)."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from jarvis.cad import solidworks
from jarvis.cad.fasteners import (_TAP_DRILL, along_axis, nearest_face, printed_thread_advice,
                                  thread_fits, thread_size)
from jarvis.cad.geometry import PLANE_AXES_TEXT, CadError, edge_selector, holes, pick_face, standard_note
from jarvis.cad.mech import PrintSettings
from jarvis.cad.project import Project, clean_name
from jarvis.sim.source import SwPartInfo
from jarvis.tools.cad_calc import calc
from jarvis.tools.cad_script import AWAY_QUEUED, OPENED_IN_SW, STILL_OPENING
from jarvis.cad.shapes import to_prims
from jarvis.cad.units import mm_text as _mm, number as _number, present as _present, to_m as _m
from jarvis.tools.outcome import Changed, same_mark, steps_mark


if TYPE_CHECKING:
    from jarvis.cad.typelib import TypeInfo
    from jarvis.tools.cad_lookup import CadLookup
    from jarvis.tools.cad_script import CadScript

log = logging.getLogger(__name__)

NAMES = ("cad_status", "cad_build", "cad_export", "cad_assembly", "cad_calc", "cad_api", "cad_lookup", "cad_view",
         "cad_script")
SW_STILL_OPENING = (" SolidWorks is still busy opening the part before, so I didn't open this one there; it's in the "
                    "files.")
SW_STARTING = " SolidWorks is still starting up, so I didn't open the part there; it's in the files."
SIM_SW_BUSY = ("SolidWorks is still busy (opening a part, or an earlier call hasn't returned), sir, so I can't take "
               "the part from it now; try again in a moment.")
SIM_SW_STARTING = "SolidWorks is still starting up, sir, so I can't take the part from it yet; try again in a moment."
SIM_WAIT_S = 30.0  # how long the simulation waits for SolidWorks to answer one call (a hung one never holds a turn)
OPEN_WAIT_S = 30.0  # how long a finished cad_script part waits for SolidWorks to open it (an import dialog can hang)
VIEW_NOTE = "The part open in SolidWorks, seen from the isometric view (Y up)."
NOT_ACCEPTED = "SolidWorks didn't accept that, sir."  # an error that isn't a CadError (a COM error), as a sentence
SAVE_FAILED = " But I couldn't save it in the project, sir."  # built, and then the save raised
ACTIONS = ("new_project", "new_part", "sketch", "sketch_rectangle", "sketch_circle", "extrude", "cut", "revolve", "hole", "fillet",
           "chamfer", "shell", "plane", "axis", "helix", "sweep", "loft", "thread",
           "cosmetic_thread", "hole_wizard", "rib", "draft", "dome",
           "text", "pattern", "mirror", "set_dimension", "material", "save", "undo", "delete")
MAX_HOLES = 50
MAX_STEPS = 80
_PLANES = ("front", "top", "right")
_WIZARD_KINDS = {"tapped": "tapped", "tap": "tapped", "threaded": "tapped", "counterbore": "counterbore",
                 "counterbored": "counterbore", "cbore": "counterbore", "countersink": "countersink",
                 "countersunk": "countersink", "csk": "countersink", "clearance": "clearance", "plain": "clearance"}
_SIDES = ("top", "bottom", "front", "back", "left", "right")
_FEATURES_SHOWN = 60
_DIMENSIONS_SHOWN = 80
_FORMATS = {"step": ".step", "stp": ".step", "stl": ".stl", "pdf": ".pdf"}
_BUILD_KINDS = {"part"}
_SAVE_FOLDER = "Jarvis CAD"  # under the user's Documents


def _plane(value, default: str) -> str:
    """'top plane' -> 'top'; 'the left face' -> 'left face'; 'Plane1' stays 'Plane1'."""
    if not _present(value):
        return default
    raw = str(value).strip()
    s = re.sub(r"\b(?:the|a|plane|on)\b", "", raw.lower())
    words = set(re.sub(r"[^a-z ]", " ", s).split())
    face = bool(words & {"face", "surface", "side"})
    for side in _SIDES:
        if side in words and face:
            return f"{side} face"
    for plane in _PLANES:
        if plane in words and not face:
            return plane
    if re.fullmatch(r"[A-Za-z][\w -]{0,40}\d*", raw) and re.search(r"\d", raw):
        return raw  # a plane of the tree by its name: "Plane1"
    raise CadError("I can sketch on the front, top or right plane, on a plane I made (like Plane1), or on a face: "
                   "top, bottom, front, back, left or right, sir.")


def _near(value):
    """An optional model point [x, y, z] in mm -> metres, to choose between faces that look the same way."""
    if not _present(value):
        return None
    try:
        return tuple(_m(_number({"v": v}, "v", "point near the face", positive=False)) for v in list(value)[:3])
    except TypeError:
        raise CadError("I couldn't read the point near the face, sir; I need x, y and z in millimetres.") from None


def _named(name) -> str:
    """' (Sketch4)' after what a step made, so later steps can name it; nothing when the name is unknown."""
    return f" ({name})" if isinstance(name, str) and name else ""


def _points3(value, n: int, say: str) -> list[tuple[float, float, float]]:
    """Exactly `n` model points [x, y, z] in mm -> metres, or CadError(`say`)."""
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise CadError(say)
    out = []
    for q in value:
        if not isinstance(q, (list, tuple)) or len(q) != 3:
            raise CadError(say)
        out.append(tuple(_m(_number({"v": v}, "v", "point", positive=False)) for v in q))
    return out


def _positions(value) -> list[tuple[float, float]]:
    if not isinstance(value, (list, tuple)) or not value:
        raise CadError("Where should the holes go, sir? Give me their positions in millimetres.")
    if len(value) > MAX_HOLES:
        raise CadError(f"That is more than {MAX_HOLES} holes, sir; I'll do them in smaller batches.")
    out = []
    for p in value:
        try:
            if isinstance(p, dict):
                x, y = p.get("x"), p.get("y")
            else:
                x, y = p[0], p[1]
            out.append((_number({"v": x}, "v", "hole position", positive=False),
                        _number({"v": y}, "v", "hole position", positive=False)))
        except (TypeError, IndexError, KeyError):
            raise CadError("I couldn't read those hole positions, sir; I need two numbers for each.") from None
    return out


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _flag(a: dict, key: str) -> bool:
    return str(a.get(key)).strip().lower() == "true"


def _degrees(a: dict, key: str, default: float) -> float:
    if not _present(a.get(key)):
        return default
    try:
        v = float(a[key])
    except (TypeError, ValueError):
        raise CadError("I couldn't read that angle as a number of degrees, sir.") from None
    if not 0 < v <= 360:
        raise CadError("The angle has to be more than 0 and at most 360 degrees, sir.")
    return v


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


_SKETCH_TYPES = {"ProfileFeature", "3DProfileFeature"}
_CURVE_TYPES = _SKETCH_TYPES | {"Helix"}


def _curve(part, value, none_say: str) -> str:
    """A sketch or helix of the part by name (any case), or 'last' / 'previous': the newest or second newest."""
    curves = [n for n, t in part.features() if t in _CURVE_TYPES]
    key = value.strip() if isinstance(value, str) else ""
    if key.lower() in ("last", "previous"):
        i = 1 if key.lower() == "last" else 2
        if len(curves) < i:
            raise CadError(none_say)
        return curves[-i]
    for name in part.feature_names():
        if name.lower() == key.lower():
            return name
    there = f" There are {_and(curves)}." if curves else ""
    raise CadError(f"There is no sketch or curve called {key or 'that'}, sir.{there}")
_AXIS_Y_WORDS = re.compile(r"\s*(?:the\s+)?(?:(?:part'?s\s+)?y(?:\s*axis)?|axis\s*y)\s*", re.I)


def api_types(data_dir: Path) -> Callable[[], "TypeInfo"]:
    """SolidWorks' installed type libraries, read when cad_api is first used and cached in `data_dir`."""
    def load() -> "TypeInfo":
        from jarvis.cad import typelib
        return typelib.load(typelib.DEFAULT_PATHS, data_dir / "solidworks_api.json")
    return load


NO_SOLID_NOTE = "The part has no solid yet."  # cad_status's note; the brain reads it as a build not finished


def _file_key(path: str) -> str:
    """A file's path as compared: SolidWorks gives the real path (solidworks.real_path), the project the one it
    wrote, and case and slashes may differ."""
    return os.path.normcase(os.path.normpath(os.path.realpath(path)))


class Cad:
    """The CAD tools over a connector (solidworks.connect; a fake in tests). Remembers, per open document, which
    features each thing built made, so "undo that" removes a whole hole and not half of it."""

    def __init__(self, connect: Callable[[], object] = solidworks.connect,
                 exists: Callable[[str], bool] = os.path.exists,
                 save_dir: Callable[[], Path] = lambda: Path.home() / "Documents" / _SAVE_FOLDER,
                 settings: PrintSettings = PrintSettings(),
                 api_types: Callable[[], "TypeInfo"] | None = None,
                 interface_of: Callable[[object], str] | None = None,
                 lookup: "CadLookup | None" = None, script: "CadScript | None" = None,
                 desktop_live: Callable[[], bool] = lambda: solidworks.desktop_live(), poll_s: float = 15.0) -> None:
        self._desktop_live = desktop_live

        def guarded() -> object:
            # No SolidWorks call while the PC is locked or the remote session is disconnected: an import then never
            # returned and the next call crashed SolidWorks (live 2026-12-17).
            if not desktop_live():
                raise CadError(solidworks.AWAY)
            return connect()

        self._connect = guarded
        # Parts built while the user was away, opened in SolidWorks when the desktop is back (oldest first; a newer
        # version of a part replaces its older one). Kept in memory only: a restart forgets them (they're in files).
        self.queued: list[Path] = []
        self._poll_s = poll_s
        self._poller: threading.Thread | None = None
        self._queue_lock = threading.Lock()
        self.lookup = lookup
        self.scripts = script  # cad_script: a whole part from one CadQuery script (None: not set up)
        if script is not None and script.show is None:
            script.show = self._show_step
        if script is not None and script.before_keep is None:
            script.before_keep = self._save_open_parts
        if script is not None and script.project_root is None:
            script.project_root = self._script_root
        if script is not None and script.on_kept is None:
            script.on_kept = self._record_script_part
        if script is not None and script.name_taken is None:
            script.name_taken = self._part_name_taken
        # The SolidWorks documents cad_script opened this session (title -> the .SLDPRT in its part folder): saved
        # before the next part is opened, so a crash while importing never loses changes made to them.
        self._sw_opened: dict[str, Path] = {}
        self._opening: threading.Thread | None = None  # the import running in SolidWorks, if it hasn't returned
        self._sim_worker: threading.Thread | None = None  # the simulation's last call into SolidWorks
        self._not_opened: set[str] = set()  # part names not to open: a document of that name is open, not Jarvis's
        self._exists = exists
        self._save_dir = save_dir
        self.project_name: Callable[[], str | None] = lambda: None  # the open Jarvis project's name, if any
        self.on_project_started: Callable[[Path], None] | None = None  # told the folder of each new CAD project
        self.settings = settings
        # Per document, what each step of mine did, newest last: (what, the features it made) for a step that built,
        # or (what, [], how to set it back) for a change of a dimension or the material, which "undo" sets back.
        self._history: dict[str, list[tuple]] = {}
        # The open project: its parts by document title, the steps each was built with, which are not saved yet,
        # and the parts a cad_build call touched (saved when the call ends well).
        self.project: Project | None = None
        self._project_titles: dict[str, str] = {}
        self._project_steps: dict[str, list[dict]] = {}
        self._project_info: dict[str, dict] = {}
        self._unsaved: set[str] = set()
        self._touched: list[tuple[object, str]] = []
        self._standard: set[str] = set()  # stand-in parts (bought): never exported for printing
        self._new_plane: str | None = None  # the plane the step just before made, for a sketch that names none
        from jarvis.tools.cad_assembly import Assembler  # here: cad_assembly imports this module's helpers
        self.assembler = Assembler(self)
        from jarvis.tools.cad_api import CadApi
        self.api = CadApi(self, api_types or (lambda: (_ for _ in ()).throw(CadError(
            "SolidWorks commands aren't set up, sir."))), interface_of)

    def script(self, args: dict, failed_before: int = 0, last_part: str | None = None) -> str:
        """cad_script: needs no SolidWorks (a running one shows the part). `failed_before`: the failed cad_script
        runs of this part so far (the brain counts them)."""
        if self.scripts is None:
            return "CadQuery scripts aren't set up, sir."
        try:
            return self.scripts.run(args if isinstance(args, dict) else {}, failed_before, last_part)
        except CadError as e:
            return str(e)
        except Exception:  # noqa: BLE001 - a failure must be a sentence, not a crashed turn
            log.exception("cad_script failed")
            return "The cad_script tool failed on my side, sir."

    def _script_root(self) -> Path | None:
        """Where cad_script saves: None with no Jarvis project current (the shared parts folder); else the open
        CAD project's folder, made and tied now (once) when the project has none yet."""
        if self.project_name() is None:
            return None
        if self.project is None:
            self._start_project({})
        return self.project.folder

    def _part_name_taken(self, name: str) -> bool:
        return self.project is not None and (name in self.project.parts() or name in self._project_steps)

    def _record_script_part(self, stem: str, step: Path) -> None:
        """A part cad_script kept in the open CAD project's folder, noted in its project.json (kind "script")."""
        if self.project is None:
            return
        self.project.add_part(stem, [], {"kind": "script"}, step)
        self._project_steps[stem] = []  # known to cad_build's duplicate-name check
        self._project_info[stem] = {"kind": "script"}
        self.project.save()

    def _show_step(self, path: Path) -> str:
        """Open a finished part's STEP in a running SolidWorks (never starting one), on its own thread with its own
        COM set-up, waiting at most OPEN_WAIT_S: an import dialog in SolidWorks never holds the turn."""
        said: list[str] = []
        if path.stem in self._not_opened:
            self._not_opened.discard(path.stem)
            return ""
        if not self._desktop_live():
            self._queue(path)
            return AWAY_QUEUED
        if self._import_pending():
            # live 2026-12-17: a second import while one hadn't returned crashed SolidWorks 2026 (twice)
            return SW_STILL_OPENING

        def work() -> None:
            try:
                app = self._connect()
                ready = getattr(app, "ready", None)
                if callable(ready) and not ready():
                    said.append(SW_STARTING)
                    return
                part = app.open_import(str(path))
                title = getattr(part, "title", None)
                if isinstance(title, str) and title:
                    self._sw_opened[title] = path.with_suffix(".SLDPRT")
                said.append(OPENED_IN_SW)
            except CadError as e:
                if str(e) in (solidworks.NOT_RUNNING, solidworks.PYWIN32_MISSING):
                    said.append(" SolidWorks isn't running, so the part is only in the files.")
                else:
                    said.append(f" SolidWorks didn't open it: {e}")
            except Exception:  # noqa: BLE001 - a COM error: the files are there either way
                log.exception("couldn't open %s in SolidWorks", path)
                said.append(" SolidWorks didn't open it, but the files are there.")

        worker = threading.Thread(target=work, name="cad-open", daemon=True)
        self._opening = worker
        worker.start()
        worker.join(OPEN_WAIT_S)
        return said[0] if said else STILL_OPENING

    def _queue(self, path: Path) -> None:
        with self._queue_lock:
            self.queued = [p for p in self.queued if p.stem != path.stem] + [path]
            if self._poller is None or not self._poller.is_alive():
                self._poller = threading.Thread(target=self._open_queued, name="cad-queue", daemon=True)
                self._poller.start()

    def _open_queued(self) -> None:
        """Wait for the user's desktop, then open the queued parts in SolidWorks one at a time, oldest first, each
        when SolidWorks is ready and no import is running; ends when the queue is empty."""
        while True:
            with self._queue_lock:
                if not self.queued:
                    self._poller = None
                    return
                path = self.queued[0]
            time.sleep(self._poll_s)
            if not self._desktop_live() or self._import_pending():
                continue
            try:
                app = self._connect()
                ready = getattr(app, "ready", None)
                if callable(ready) and not ready():
                    continue
            except Exception:  # noqa: BLE001 - not running yet, or away again: wait
                continue
            with self._queue_lock:
                if not self.queued or self.queued[0] != path:
                    continue  # the queue changed while waiting (a newer version replaced it): look again
                self.queued.pop(0)
            if not path.exists():
                continue  # moved on (a newer version replaced it)
            self._save_open_parts(path.stem)
            if path.stem in self._not_opened:
                self._not_opened.discard(path.stem)
                continue
            self._opening = threading.current_thread()
            try:
                part = app.open_import(str(path))
                title = getattr(part, "title", None)
                if isinstance(title, str) and title:
                    self._sw_opened[title] = path.with_suffix(".SLDPRT")
            except Exception:  # noqa: BLE001 - the files are there either way
                log.exception("couldn't open the queued %s in SolidWorks", path)
            finally:
                self._opening = None

    def _import_pending(self) -> bool:
        """An import into SolidWorks hasn't returned, or a simulation call into it hung: no other call goes in."""
        return any(t is not None and t.is_alive() for t in (self._opening, self._sim_worker))

    def _save_open_parts(self, stem: str = "") -> str:
        """Before a new part is opened (live 2026-12-17: SolidWorks crashed importing a STEP and an unsaved part it
        had open was lost): save each part cad_script opened this session that has unsaved changes, as .SLDPRT in
        its part folder; never a document Jarvis didn't open (those are only mentioned). A sentence per thing done,
        each starting with a space; "" when there was nothing to do or SolidWorks isn't running.
        A document already open under the new part's name (`stem`) is closed when Jarvis opened it (saved first),
        or else the new part isn't opened there: live 2026-12-17, SolidWorks 2026 crashed importing Boat.step with
        an unsaved Boat.SLDPRT open."""
        said: list[str] = []
        if self._import_pending():
            return ""  # SolidWorks is still in the last import: no calls into it now

        def work() -> None:
            try:
                app = self._connect()
            except Exception:  # noqa: BLE001 - not running (or no pywin32): nothing to save
                return
            saved = []
            for title, target in list(self._sw_opened.items()):
                if not target.parent.is_dir():
                    continue
                try:
                    state = app.save_if_dirty(title, str(target))
                except Exception:  # noqa: BLE001 - say so, and go on opening the new part
                    log.warning("couldn't save %s before opening a new part", title, exc_info=True)
                    said.append(f" I couldn't save your changes to {title} first.")
                    continue
                if state == "saved":
                    saved.append(title)
                elif state == "gone":
                    del self._sw_opened[title]
            for title in saved:
                said.append(f" Before opening it, I saved your changes to {title} in its part folder.")
            failed = {t for t in self._sw_opened if f" I couldn't save your changes to {t} first." in said}
            try:
                clash = [t for t in app.open_titles() if _doc_stem(t) == stem.lower()] if stem else []
            except Exception:  # noqa: BLE001 - can't tell: opened as before
                log.warning("couldn't list the documents open in SolidWorks", exc_info=True)
                clash = []
            for title in clash:
                if title in self._sw_opened and title not in failed:
                    try:
                        app.close(title)
                        del self._sw_opened[title]
                        said.append(f" I closed the old {title} in SolidWorks to open the new version.")
                        continue
                    except Exception:  # noqa: BLE001 - then it stays, and the new one isn't opened
                        log.warning("couldn't close %s", title, exc_info=True)
                self._not_opened.add(stem)
                said.append(f" {title} is already open in SolidWorks and Jarvis didn't open it, so the new part "
                            "isn't opened there (two documents of one name can crash SolidWorks); it's in the files."
                            if title not in self._sw_opened else
                            f" The old {title} is still open in SolidWorks, so the new version isn't opened there; "
                            "it's in the files.")
            try:
                others = [t for t in app.unsaved_titles() if t not in self._sw_opened]
            except Exception:  # noqa: BLE001 - only a note
                others = []
            for title in others:
                said.append(f" Unsaved changes in {title} were left alone: Jarvis didn't open it.")

        worker = threading.Thread(target=work, name="cad-save", daemon=True)
        worker.start()
        worker.join(OPEN_WAIT_S)
        return "".join(said)

    def run(self, name: str, args: dict) -> str:
        a = args if isinstance(args, dict) else {}
        if name == "cad_script":
            return self.script(a)
        try:
            if name == "cad_calc":  # numbers only: no SolidWorks needed
                return calc(a, self.settings)
            if name == "cad_lookup":  # SolidWorks' help, offline: no SolidWorks needed either
                if self.lookup is None:
                    return "SolidWorks' API help isn't set up, sir."
                return self.lookup.run(a)
            if self._import_pending():
                # as the simulation's calls: a call into SolidWorks while a STEP import hasn't returned (or a call
                # that hung) can crash it (live 2026-12-17)
                return SIM_SW_BUSY
            app = self._connect()
            if name == "cad_status":
                return self._status(app)
            if name == "cad_view":
                return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                     "data": app.active_doc().view()}},
                        {"type": "text", "text": VIEW_NOTE}]
            if name == "cad_build":
                self._new_plane = None  # a plane only steers a sketch in the same build
                return self._build(app, a)
            if name == "cad_export":
                return self._export(app, a)
            if name == "cad_assembly":
                return self.assembler.run(app, a)
            if name == "cad_api":
                return self.api.run(app, a)
            raise KeyError(name)
        except CadError as e:
            return str(e)
        except KeyError:
            raise
        except Exception:  # noqa: BLE001 - a COM error must be a sentence, not a crashed turn
            log.exception("%s failed", name)
            return NOT_ACCEPTED

    # --- cad_status -----------------------------------------------------------------------------------

    def _status(self, app) -> str:
        try:
            part = app.active_doc()
        except solidworks.NoDocument:  # told apart from "not running": a build carries on with a new part
            return f"{solidworks.NO_DOCUMENT} A build starts a new part itself."
        info: dict = {"name": part.title, "type": part.kind, "units": part.units() or "unknown",
                      "coordinates": "the part's own, in mm, Y up (the top plane's normal). A sketch's points are "
                                     f"the two model axes of its plane: {PLANE_AXES_TEXT}."}
        info["features"] = [{"name": n, "type": t} for n, t in part.features()[:_FEATURES_SHOWN]]
        if self.project is not None:
            info["project"] = {"name": self.project.name, "folder": str(self.project.folder),
                               "parts": list(self.project.parts()), "assembly": bool(self.project.assembly_steps())}
        if part.kind == "part":
            planes = part.planes()
            if planes:
                info["planes_made"] = planes
            dims = part.dimensions()[:_DIMENSIONS_SHOWN]
            if dims:
                info["dimensions"] = {n: (f"{round(math.degrees(v), 3):g} deg" if ang else f"{_mm(v * 1000)} mm")
                                      for n, v, ang in dims}
            box = part.bounding_box()
            if box is None:
                info["note"] = NO_SOLID_NOTE
            else:
                lo, hi = box
                info["size_mm"] = {axis: round((hi[i] - lo[i]) * 1000, 2) for i, axis in enumerate("xyz")}
                info["bounding_box_mm"] = {"min": [round(v * 1000, 2) for v in lo],
                                           "max": [round(v * 1000, 2) for v in hi]}
                found = holes(part.faces(), box)
                info["holes"] = [{"diameter_mm": h.diameter_mm, "centre_mm": list(h.centre_mm),
                                  "axis": [round(c, 3) for c in h.axis],
                                  "distance_to_nearest_edge_mm": h.edge_distance_mm, "remark": h.note}
                                 for h in found]
            mass = part.mass_properties()
            if mass:
                info["mass_kg"] = round(mass["mass"], 4)
                info["volume_mm3"] = round(mass["volume"] * 1e9, 1)
                info["surface_area_mm2"] = round(mass["surface_area"] * 1e6, 1)
                info["centre_of_mass_mm"] = [round(c * 1000, 2) for c in mass["centre_of_mass"]]
            info["material"] = part.material() or "not set"
            info["not_measured"] = ("Wall thickness, inside corners and overhangs are not measured; judge them "
                                    "from the features and sizes, and say so when unsure. No simulation.")
        elif part.kind == "drawing":
            info["note"] = "A drawing is open: it can be exported to PDF."
        return json.dumps(info, ensure_ascii=False)

    # --- cad_export -----------------------------------------------------------------------------------

    def _export(self, app, a: dict) -> str:
        fmt = str(a.get("format") or "").strip().lower().lstrip(".")
        ext = _FORMATS.get(fmt)
        if ext is None:
            raise CadError("I can export STEP, STL, or a drawing as PDF, sir.")
        part = app.active_doc()
        if ext == ".pdf" and part.kind != "drawing":
            raise CadError("PDF is for a drawing, sir, and the open document isn't one.")
        if ext != ".pdf" and part.kind == "drawing":
            raise CadError("The open document is a drawing, sir; I can export that to PDF.")
        if ext == ".stl" and part.kind == "assembly":
            raise CadError("I can export an assembly as STEP, sir, but not as STL.")
        return Changed(f"Exported {os.path.basename(self.export_file(part, ext))} next to the file, sir.")

    def export_file(self, part, ext: str) -> str:
        """Export `part` next to its saved file in the format of `ext` (.step, .stl, .pdf), never overwriting (a new
        name "(2)", "(3)" ... instead); the path written."""
        path = part.path
        if not path:
            raise CadError("Save the file first, sir (I can: say what to call it); I export next to the saved file.")
        folder, base = os.path.split(path)
        stem = os.path.splitext(base)[0]
        target, n = os.path.join(folder, stem + ext), 1
        while self._exists(target):  # never overwrite: a new name instead
            n += 1
            target = os.path.join(folder, f"{stem} ({n}){ext}")
        part.export(target)
        return target

    # --- simulation: the part's document, never starting SolidWorks ------------------------------------

    def _sim_call(self, work: Callable[[object], object],
                  on_late: Callable[[object], None] | None = None) -> object:
        """Run `work(app)` for the simulation the way every other SolidWorks path is guarded: never while an import
        (or an earlier call that hung) hasn't returned, never while the desktop is away, never into a SolidWorks
        still starting; on its own thread (its own COM set-up) waited for at most SIM_WAIT_S, so a hung SolidWorks
        never holds Jarvis's turn. CadError with a sentence when SolidWorks can't be asked now. `on_late(value)` is
        run on the worker when `work` returns after the caller stopped waiting (to undo what nobody now expects)."""
        if self._import_pending():
            raise CadError(SIM_SW_BUSY)
        if not self._desktop_live():
            raise CadError(solidworks.AWAY)
        box: dict = {}
        handover = threading.Lock()  # the worker's answer and the caller giving up on it never cross

        def run() -> None:
            try:
                app = self._connect()
                ready = getattr(app, "ready", None)
                if callable(ready) and not ready():
                    raise CadError(SIM_SW_STARTING)
                value = work(app)
            except BaseException as e:  # noqa: BLE001 - handed to the caller's thread
                with handover:
                    box["error"] = e
                return
            with handover:
                late = box.get("gave_up", False)
                box["value"] = value
            if late and on_late is not None:
                try:
                    on_late(value)
                except Exception:  # noqa: BLE001 - a clean-up on a worker nobody waits for: logged only
                    log.exception("couldn't undo a SolidWorks call that finished after the wait")


        worker = threading.Thread(target=run, name="cad-sim", daemon=True)
        self._sim_worker = worker
        worker.start()
        worker.join(SIM_WAIT_S)
        with handover:
            if "value" not in box and "error" not in box:
                box["gave_up"] = True
        if box.get("gave_up"):
            log.warning("SolidWorks didn't answer the simulation's call within %s s", SIM_WAIT_S)
            raise CadError(SIM_SW_BUSY)
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def sim_part(self, sldprt: Path) -> SwPartInfo:
        """Whether the part's document is open in a running SolidWorks, its material and whether it has unsaved
        changes. `open` is False when SolidWorks isn't running, the desktop is locked, an import is pending,
        SolidWorks is still starting or doesn't answer in time, or the document isn't open; nothing is started."""
        closed = SwPartInfo(False, None, False)

        def work(app) -> SwPartInfo:
            part = app.document(Path(sldprt).name)
            if part is None:
                return closed
            return SwPartInfo(True, part.material(), part.title in set(app.unsaved_titles()))

        try:
            return self._sim_call(work)
        except Exception:  # noqa: BLE001 - not running, locked, busy or a COM error: treated as not open
            return closed

    def active_part(self) -> Path | None:
        """The saved SolidWorks part in front, or None on any error or when SolidWorks can't be asked now (guarded
        as `_sim_call`; never starts SolidWorks)."""
        def work(app) -> Path | None:
            path = app.active_doc().path
            return Path(path) if path else None

        try:
            return self._sim_call(work)
        except Exception:  # noqa: BLE001 - not running, locked, busy, nothing open
            return None

    def export_step(self, sldprt: Path) -> Path:
        """Export the open document of `sldprt` as a STEP next to it, never overwriting; the path written. CadError
        when SolidWorks can't be asked now (`_sim_call`) or hasn't got the part open."""
        def work(app) -> Path:
            part = app.document(Path(sldprt).name)
            if part is None:
                raise CadError(f"SolidWorks hasn't got {Path(sldprt).name} open, sir.")
            return Path(self.export_file(part, ".step"))

        def late(path) -> None:
            # he was told SolidWorks was busy, so this STEP was never used: remove it. export_file only ever writes
            # a name that wasn't there, so the file is this export's own, never one of his.
            log.info("removing %s: its export finished after the simulation stopped waiting", path)
            Path(path).unlink(missing_ok=True)

        return self._sim_call(work, on_late=late)

    # --- cad_build ------------------------------------------------------------------------------------

    def _build(self, app, a: dict) -> str:
        self._touched = []
        steps = a.get("steps")
        if not _present(steps):
            try:
                said = self._step(app, a)
            except CadError as e:
                raise CadError(str(e) + self._not_saved()) from None
            note, saved = self._save_touched()
            return same_mark(said, said + note, partial=not saved)  # the save note joins the step's sentence
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            raise CadError("I couldn't read those steps, sir; each one needs an action and its sizes.")
        if len(steps) > MAX_STEPS:
            raise CadError(f"That is more than {MAX_STEPS} steps, sir; let's build it in parts.")
        said = []
        for i, step in enumerate(steps, 1):
            try:
                said.append(self._step(app, step))
            except Exception as e:  # noqa: BLE001 - a COM error in step N is that step failing, not the batch lost
                if not isinstance(e, CadError):
                    log.exception("cad_build step %d failed", i)
                reason = str(e) if isinstance(e, CadError) else NOT_ACCEPTED
                what = str(step.get("action") or "?").replace("_", " ")
                done = f"{i - 1} of {len(steps)} steps are built" if i > 1 else "nothing of it is built"
                return steps_mark(said, (" ".join(said) + f" Step {i} ({what}) didn't work: {reason} I stopped there; "
                                         f"{done}." + self._not_saved()).strip(), stopped=True)
        note, saved = self._save_touched()
        return steps_mark(said, " ".join(said) + f" All {len(steps)} steps are built, sir." + note, stopped=not saved)

    # --- projects -------------------------------------------------------------------------------------

    def save_dir(self) -> Path:
        return self._save_dir()

    def use_project(self, project: Project | None) -> None:
        """Make this CAD project the open one (None: none), with what it already holds."""
        self.project = project
        self._project_titles, self._project_steps, self._project_info = {}, {}, {}
        self._unsaved, self._standard = set(), set()
        if project is not None:
            for name, part in project.parts().items():
                self._project_steps[name] = list(part.get("steps") or [])
                self._project_info[name] = dict(part.get("info") or {})
                if part.get("standard"):
                    self._standard.add(name)

    def _start_project(self, a: dict) -> str:
        self.use_project(Project.start(self._save_dir(), self.project_name() or a.get("name"), exists=self._exists))
        if self.on_project_started is not None:
            try:
                self.on_project_started(self.project.folder)
            except Exception:  # noqa: BLE001 - the CAD project is started either way
                log.exception("Could not tell the project about its CAD folder")
        return f"Started the project {self.project.folder.name} in Documents, {_SAVE_FOLDER}, sir."

    def close_built(self, app, only: str | None = None) -> None:
        """Close the project parts I built and saved (their files are in the project; the assembly inserts from
        them), so SolidWorks doesn't fill up with windows. Never an unsaved part, never one this call still has
        to save, never a document that isn't a project part of mine."""
        busy = {n for _, n in self._touched}
        for title, name in list(self._project_titles.items()):
            if name in self._unsaved or name in busy or (only is not None and name != only):
                continue
            app.close(title)
            del self._project_titles[title]
            self._history.pop(title, None)

    def unsaved(self) -> list[str]:
        """The project parts started but not yet saved (a batch that failed before its end)."""
        return sorted(self._unsaved)

    def build_standard(self, app, steps: list[dict]) -> str:
        """Build a stand-in part into the project (it is saved like any part, and marked as bought)."""
        name = str(steps[0].get("name"))
        self._standard.add(name)
        return self._build(app, {"steps": steps})

    def _record(self, part, step: dict) -> None:
        """A step that worked on a project part: kept with the part, and the part is saved when the call ends."""
        name = self._project_part(part)
        if name is None:
            return
        self._project_steps[name].append(dict(step))
        gears = self._gears(self._project_steps[name])
        if len(gears) == 1:  # the part is a gear: the assembly's mesh step needs its teeth and module
            self._project_info[name] = {"kind": "gear", "teeth": gears[0][0], "module": gears[0][1]}
        elif gears:  # a compound gear: mesh can't tell which one is meant
            self._project_info[name] = {"kind": "gears", "gears": [list(g) for g in gears]}
        else:
            self._project_info.pop(name, None)
        if all(n != name for _, n in self._touched):  # by name: every ActiveDoc is a new COM wrapper
            self._touched.append((part, name))

    def _project_part(self, part) -> str | None:
        """The project part name of an open document: one I built or opened this session by its title, else one he
        opened himself, by its file (live 2026-12-18: hull_v3, opened by hand, was made stronger and its steps
        never reached project.json). The latter isn't taken into _project_titles: close_built never closes his
        own window."""
        name = self._project_titles.get(part.title)
        if name is not None or self.project is None:
            return name
        path = getattr(part, "path", "") or ""
        if not path:
            return None
        want = _file_key(path)
        for name, value in self.project.parts().items():
            if value.get("file") and _file_key(str(value["file"])) == want and name not in self._unsaved:
                return name
        return None

    def _gears(self, steps: list[dict]) -> list[tuple[int, float]]:
        """The gear shapes a part's recorded steps leave in it, in order: each step that adds features adds its
        gears, an undo takes the newest step's away again (as the undo history does). An undo that skipped steps
        whose features were gone, or a delete that emptied steps, is recorded with the steps it dropped, counted
        from the newest (`dropped`), and drops the same ones here."""
        stack: list[list[tuple[int, float]]] = []
        for step in steps:
            action = str(step.get("action") or "").strip().lower()
            if action in ("undo", "delete"):
                dropped = step.get("dropped", [1] if action == "undo" else [])
                for back in sorted({int(d) for d in dropped if isinstance(d, (int, float))}, reverse=True):
                    if 0 < back <= len(stack):
                        del stack[-back]
            elif action in ("set_dimension", "material"):
                stack.append([])  # a change: what an undo straight after it sets back
            elif action not in ("new_part", "save"):
                stack.append([(int(float(s["teeth"])),
                               float(s["module"]) if _present(s.get("module")) else float(self.settings.module))
                              for s in step.get("shapes") or [] if isinstance(s, dict)
                              and str(s.get("type") or "").strip().lower() == "gear"])
        return [g for gs in stack for g in gs]

    def _not_saved(self) -> str:
        new = [n for _, n in self._touched if n in self._unsaved]
        self._touched = []
        return "".join(f" {n} isn't saved in the project yet." for n in new)

    def _save_touched(self) -> tuple[str, bool]:
        """Save the project parts this call built on: (what to add to the reply, whether every save worked). A save
        that raises (after the build worked) is logged and said as SAVE_FAILED: the build stays and is still told."""
        try:
            return self._save_each(), True
        except Exception:  # noqa: BLE001 - what was built is built; the reply must still say so
            log.exception("saving the built parts failed")
            return SAVE_FAILED, False
        finally:
            self._touched = []

    def _save_each(self) -> str:
        out = []
        for part, name in self._touched:
            if name in self._unsaved:
                target = self.project.part_path(name)
                old = part.title
                part.save_as(str(target))
                self._project_titles.pop(old, None)
                self._project_titles[part.title] = name
                self._history[part.title] = self._history.pop(old, [])
                self._unsaved.discard(name)
                self.project.add_part(name, self._project_steps[name], self._project_info.get(name, {}), target,
                                      standard=name in self._standard)
                out.append(f" Saved as {target.name} in the project.")
            else:
                part.save()
                old = self.project.parts()[name]
                self.project.add_part(name, self._project_steps[name], self._project_info.get(name, {}),
                                      Path(old["file"]), standard=name in self._standard)
                out.append(f" Saved {Path(old['file']).name}.")
        if self._touched:
            self.project.save()
        return "".join(out)

    def _step(self, app, a: dict) -> str:
        action = str(a.get("action") or "").strip().lower()
        if action not in ACTIONS:
            raise CadError(f"I can do these steps, sir: {', '.join(x.replace('_', ' ') for x in ACTIONS)}.")
        if _present(a.get("face")) and not _present(a.get("plane")):
            # a face named as "face" is where it goes (live: ignored, a rib's line fell to the top plane)
            a = {**a, "plane": a["face"]}
        fresh, self._new_plane = self._new_plane, None
        if fresh and action in ("sketch", "sketch_rectangle", "sketch_circle") and not _present(a.get("plane")):
            # a sketch straight after a new plane goes on it (live: a hull's sections all fell on the top plane)
            a = {**a, "plane": fresh}
        if (action == "plane" and not _present(a.get("points")) and not _present(a.get("angle"))
                and _present(a.get("offset")) and _number(a, "offset", "plane's offset", positive=False) == 0):
            # the plane itself: no new one (live: a hull's middle section at 0 was refused, and the recovery
            # took three rounds); nothing is built, so there is nothing to undo either
            base = _plane(a.get("plane"), "top")
            self._new_plane = base
            target = _target(base)
            return f"{target[0].upper()}{target[1:]} itself is at 0 mm, sir; the next sketch goes on it."
        if action == "new_project":
            self.close_built(app)
            return Changed(self._start_project(a))
        if action == "new_part":
            name = None
            if self.project is not None:
                if not _present(a.get("name")):
                    raise CadError("What should I call this part, sir? Every part in a project needs a name.")
                name = str(a["name"]).strip()
                again = name in self._unsaved  # its first try failed and never reached the project
                if name in self._project_steps and not again:
                    raise CadError(f"The project already has a part called {name}, sir; give this one another name.")
                self.close_built(app)
            part = app.new_part()
            self._history[part.title] = []
            said = "Started a new part, sir."
            if name is not None:
                if again:  # the first try is forgotten, and left open: it was never saved, so it isn't closed
                    for title in [t for t, n in self._project_titles.items() if n == name]:
                        del self._project_titles[title]
                    self._project_info.pop(name, None)
                    said += f" The first try at {name} stays open in SolidWorks, unsaved and outside the project."
                self._project_titles[part.title] = name
                self._project_steps[name] = []
                self._unsaved.add(name)
                self._record(part, a)
            return Changed(said)
        try:
            part, started = app.active_doc(), ""
        except solidworks.NoDocument:
            # SolidWorks open with nothing in it: a build starts its own part (live: local mode stopped, saying
            # nothing was open). Not for a change to what isn't there, nor a project part, which needs its name.
            if action in ("undo", "set_dimension", "material", "save", "delete"):
                raise
            if self.project is not None:
                raise CadError(f"{solidworks.NO_DOCUMENT} In a project, start the part with new_part and its "
                               f"name.") from None
            part, started = app.new_part(), "Started a new part, sir. "
            self._history[part.title] = []
        said = self._in_part(part, action, a)
        return Changed(started + said) if started else said

    def _in_part(self, part, action: str, a: dict) -> str:
        """A step in the open part (every one that returns built or changed something: a refusal raises)."""
        if part.kind not in _BUILD_KINDS:
            raise CadError(f"The open document is a{'n' if part.kind[0] in 'ae' else ''} {part.kind}, sir; "
                           f"I only build in parts.")
        steps = self._history.setdefault(part.title, [])
        if action == "undo":
            return self._undo(part, steps, a)
        if action == "delete":
            return self._delete(part, steps, a)
        if action == "save" and self._project_part(part) is not None:
            raise CadError(f"{self._project_part(part)} is a part of the project, sir; the project saves it "
                           f"itself, in {self.project.folder.name}.")
        if action in ("set_dimension", "material", "save"):
            # changes, not new features: undo sets a dimension or the material back (live 2026-12-18: an undo after
            # "walls to 8 mm" deleted the step before it instead, and the walls stayed 8 mm)
            back = self._set_back(part, action, a)
            said = self._change(part, action, a)
            if action != "save":
                steps.append(back)
                self._record(part, a)
            return Changed(said)  # a dimension set, a material given or the part saved (a refusal raises)
        before = set(part.feature_names())
        said, what = self._do(part, action, a)
        made = [n for n in part.feature_names() if n not in before]
        steps.append((what, made))
        self._record(part, a)
        return Changed(said)  # every step of the _do family built something (a refusal raises)

    def _undo(self, part, steps: list[tuple], a: dict) -> str:
        """Take back my newest step: delete the features it made, or set back the dimension or material it changed.
        A step whose features are all gone already (deleted by hand, by cad_api or by delete) is skipped, never said
        as undone. With nothing of mine left, the newest modelling feature goes (after a restart, "undo that")."""
        have = set(part.feature_names())
        i = len(steps)  # steps[i:] are gone already; they leave the history only when this undo works
        while i and steps[i - 1][1] and not any(n in have for n in steps[i - 1][1]):
            i -= 1
        gone = len(steps) - i
        record = dict(a, dropped=list(range(1, gone + 2))) if gone else a  # as _gears replays it
        if i:
            entry = steps[i - 1]
            if len(entry) > 2:  # a change: set it back
                said = entry[2]()  # a CadError (a material can't be taken off) leaves every step as it was
                del steps[i - 1:]
                self._record(part, record)
                return Changed(said)
            what, names = entry[0], entry[1]
        else:
            feats = part.features()
            if not feats:
                raise CadError("There's nothing to undo, sir.")
            what, names = "last step", [feats[-1][0]]
        part.delete_features(names)
        del steps[max(i - 1, 0):]
        self._record(part, record)
        return Changed(f"Undid the {what}, sir.")

    def _set_back(self, part, action: str, a: dict) -> tuple:
        """The undo entry of a change, read before it is made: (what, [], a call that sets it back and says so)."""
        if action == "set_dimension":
            name = str(a.get("name") or "").strip()
            old = {n: (v, ang) for n, v, ang in part.dimensions()}.get(name)
            if old is None:
                return ("change", [], lambda: "")  # the change refuses it itself
            value, angle = old
            said = (f"{_mm(round(math.degrees(value), 6))} degrees" if angle else f"{_mm(round(value * 1000, 6))} mm")

            def dim_back() -> str:
                part.set_dimension(name, value)
                return f"Undid the change of {name}, sir: it is {said} again."
            return (f"change of {name}", [], dim_back)
        if action == "material":
            old = part.material()

            def material_back() -> str:
                if not old:
                    raise CadError("The part had no material before, sir, and I can't take one off; name the one "
                                   "it should have instead.")
                part.set_material(old)
                return f"Undid the change of material, sir: it is {old} again."
            return ("change of material", [], material_back)
        return ("save", [], lambda: "")

    def _delete(self, part, steps: list[tuple], a: dict) -> str:
        """Remove features by name with their sketches (to replace an old section after building a new one: undo
        only takes back my newest step). Every name is checked first; nothing is removed if one is wrong. Steps of
        mine whose features are all gone leave the undo history."""
        wanted = a.get("features")
        wanted = [wanted] if isinstance(wanted, str) else wanted
        if not isinstance(wanted, list) or not wanted or not all(isinstance(n, str) and n.strip() for n in wanted):
            raise CadError("Which features should I remove, sir? Give their names; cad_status lists them.")
        tree = part.feature_names()
        by_lower = {n.lower(): n for n in tree}
        names, missing = [], []
        for n in wanted:
            found = by_lower.get(n.strip().lower())
            if found is None:
                missing.append(n.strip())
            elif found not in names:
                names.append(found)
        if missing:
            feats = [n for n, _ in part.features()][:_FEATURES_SHOWN]
            there = f" The part has {_and(feats)}." if feats else ""
            raise CadError(f"There is no feature called {_and(missing)}, sir; I removed nothing.{there}")
        part.delete_features(names)
        have = set(part.feature_names())
        kept = [not s[1] or any(n in have for n in s[1]) for s in steps]
        # which steps left, counted from the newest, so the project's gear info (_gears) drops the same ones
        dropped = [len(steps) - i for i, k in enumerate(kept) if not k]
        steps[:] = [s for s, k in zip(steps, kept) if k]
        self._record(part, dict(a, dropped=dropped))
        return Changed(f"Removed {_and(names)}, sir. A removal can't be undone by me.")

    def _do(self, part, action: str, a: dict) -> tuple[str, str]:
        """Run one step that adds features; returns (what to say, what undo calls it)."""
        if action == "sketch":
            on = _plane(a.get("plane"), "top")
            prims = to_prims(a.get("shapes"), self.settings)
            name = part.sketch(on, prims, _near(a.get("near")))
            n = len(a.get("shapes") or [])
            return (f"Sketched {_count(n, 'shape')} on {_target(on)}{_named(name)}, sir.", "sketch")
        if action == "sketch_rectangle":
            w, h = _number(a, "width", "width"), _number(a, "height", "height")
            cx, cy = _number(a, "x", "x position", False, 0.0), _number(a, "y", "y position", False, 0.0)
            on = _plane(a.get("plane"), "top")
            name = part.sketch(on, to_prims([{"type": "rectangle", "width": w, "height": h, "center": [cx, cy],
                                              "angle": a.get("angle")}]), _near(a.get("near")))
            return (f"Sketched a {_mm(w)} by {_mm(h)} mm rectangle on {_target(on)}{_named(name)}, sir.", "rectangle")
        if action == "sketch_circle":
            d = _number(a, "diameter", "diameter")
            x, y = _number(a, "x", "x position", False, 0.0), _number(a, "y", "y position", False, 0.0)
            on = _plane(a.get("plane"), "top")
            name = part.sketch(on, to_prims([{"type": "circle", "diameter": d, "center": [x, y]}]),
                               _near(a.get("near")))
            return (f"Sketched a {_mm(d)} mm circle on {_target(on)}{_named(name)}, sir.", "circle")
        if action == "extrude":
            direction = str(a.get("direction") or "one").strip().lower()
            if direction in ("through", "through_all", "through all") or a.get("through") is True:
                raise CadError("Through everything is for cuts, sir; an extrusion needs a depth.")
            depth = _number(a, "depth", "depth")
            both = direction in ("both", "both_ways", "symmetric", "midplane", "mid_plane")
            part.extrude(_m(depth), both=both, reverse=_flag(a, "reverse"))
            return (f"Extruded {_mm(depth)} mm{' both ways' if both else ''}, sir.", "extrusion")
        if action == "cut":
            if _through(a):
                part.cut(None, reverse=_flag(a, "reverse"))
                return ("Cut through everything, sir.", "cut")
            depth = _number(a, "depth", "depth")
            part.cut(_m(depth), reverse=_flag(a, "reverse"))
            return (f"Cut {_mm(depth)} mm deep, sir.", "cut")
        if action == "revolve":
            angle = _degrees(a, "angle", 360.0)
            cut = _flag(a, "cut")
            part.revolve(math.radians(angle), cut=cut)
            turn = "all the way round" if angle == 360 else f"{_mm(angle)} degrees"
            return (f"{'Cut' if cut else 'Revolved'} the sketch {turn}, sir.", "revolve")
        if action == "hole":
            return self._hole(part, a)
        if action in ("fillet", "chamfer"):
            key, label = ("radius", "radius") if action == "fillet" else ("distance", "chamfer distance")
            size = _number(a, key, label)
            which = edge_selector(a.get("edges") or "all")
            edges = part.edges_for(which)
            if action == "fillet":
                part.fillet(_m(size), edges)
                return (f"Rounded {_count(len(edges), 'edge')} with a {_mm(size)} mm radius, sir.", "fillet")
            part.chamfer(_m(size), edges)
            return (f"Chamfered {_count(len(edges), 'edge')} by {_mm(size)} mm, sir.", "chamfer")
        if action == "shell":
            t = _number(a, "thickness", "wall thickness")
            face = re.sub(r"\b(?:the|face|surface|side)\b", "", str(a.get("open_face") or "top").lower()).strip()
            if face not in _SIDES:
                raise CadError("I can leave the top, bottom, front, back, left or right face open, sir.")
            part.shell(_m(t), face, _near(a.get("near")))
            return (f"Shelled to a {_mm(t)} mm wall with the {face} open, sir.", "shell")
        if action == "axis":
            pts = a.get("points")
            if _present(pts):
                pts = _points3(pts, 2, "An axis needs two points, [x, y, z] mm each, sir, or near a round face.")
                return (f"Made {part.axis(*pts)}, sir.", "axis")
            if _present(a.get("near")):
                return (f"Made {part.axis_of(_near(a.get('near')))}, sir.", "axis")
            raise CadError("An axis needs two points, [x, y, z] mm each, sir, or near a round face.")
        if action == "helix":
            sketch = _curve(part, a.get("sketch") if _present(a.get("sketch")) else "last",
                            "Sketch a circle first, sir: a helix winds around one.")
            pitch = _number(a, "pitch", "helix's pitch")
            if _present(a.get("turns")):
                turns = _number(a, "turns", "number of turns")
            elif _present(a.get("height")):
                turns = _number(a, "height", "helix's height") / pitch
            else:
                raise CadError("A helix needs turns or a height, sir.")
            start = math.radians(_number(a, "start", "start angle", False, 0.0))
            name = part.helix(sketch, _m(pitch), turns, start, _flag(a, "clockwise"))
            return (f"Made {name}, {_mm(turns)} turn{'' if turns == 1 else 's'} at {_mm(pitch)} mm pitch, sir.",
                    "helix")
        if action == "sweep":
            if not _present(a.get("profile")) or not _present(a.get("path")):
                raise CadError("A sweep needs a profile and a path, sir: sketch or helix names, or last.")
            none = "There is no sketch to sweep yet, sir."
            profile, path = _curve(part, a.get("profile"), none), _curve(part, a.get("path"), none)
            cut = _flag(a, "cut")
            part.sweep(profile, path, cut)
            return (f"Swept {'a cut of ' if cut else ''}{profile} along {path}, sir.", "sweep")
        if action == "loft":
            names = a.get("profiles")
            if not isinstance(names, list) or len(names) < 2:
                raise CadError("A loft needs at least two profiles, sir: sketch names, in order.")
            profiles = [_curve(part, n, "There is no sketch to loft yet, sir.") for n in names]
            cut = _flag(a, "cut")
            part.loft(profiles, cut)
            return (f"Lofted {'a cut ' if cut else ''}between {_and(profiles)}, sir.", "loft")
        if action == "hole_wizard":
            return self._hole_wizard(part, a)
        if action in ("rib", "draft", "dome", "text"):
            return self._detail(part, action, a)
        if action in ("thread", "cosmetic_thread"):
            return self._thread(part, action, a)
        if action == "plane" and _present(a.get("points")):
            pts = _points3(a.get("points"), 3, "A plane through points needs three points, [x, y, z] mm each, sir.")
            self._new_plane = part.plane_through(pts)
            return (f"Made {self._new_plane} through the three points, sir.", "plane")
        if action == "plane" and _present(a.get("angle")):
            base = _plane(a.get("plane"), "top")
            about = a.get("around")
            if not isinstance(about, str) or not about.strip() or about.strip().lower() == "y":
                raise CadError("An angled plane turns about an axis, sir: give around, like Axis1.")
            ang = _number(a, "angle", "plane's angle", positive=False)
            name = self._new_plane = part.plane_at_angle(base, about.strip(), math.radians(ang), _near(a.get("near")))
            return (f"Made {name}, {_mm(abs(ang))} degrees to {_target(base)} about {about.strip()}, sir.", "plane")
        if action == "plane":
            base = _plane(a.get("plane"), "top")
            offset = _number(a, "offset", "plane's offset", positive=False)
            if offset == 0:
                raise CadError("The new plane needs an offset other than zero, sir.")
            name = self._new_plane = part.plane(base, _m(offset), _near(a.get("near")))
            side = ", on the other side" if offset < 0 else ""
            return (f"Made {name}, {_mm(abs(offset))} mm from {_target(base)}{side}, sir.", "plane")
        if action == "pattern":
            return self._pattern(part, a)
        if action == "mirror":
            feats = self._copy_features(part, a.get("features"))
            on = _plane(a.get("plane"), "right")
            if on.endswith("face"):
                raise CadError("I can mirror about a plane, sir: front, top, right or one I made.")
            part.mirror(feats, on)
            return (f"Mirrored {_and(feats)} about {_target(on)}, sir.", "mirror")
        raise CadError("I can't do that step yet, sir.")  # pragma: no cover - ACTIONS is checked above

    def _detail(self, part, action: str, a: dict) -> tuple[str, str]:
        """Rib, draft, dome and text."""
        if action == "rib":
            sketch = _curve(part, a.get("sketch") if _present(a.get("sketch")) else "last",
                            "Sketch the rib's line first, sir.")
            t = _number(a, "thickness", "rib's thickness")
            part.rib(sketch, _m(t), a.get("both") is not False, _flag(a, "flip"))
            return (f"Added a {_mm(t)} mm rib from {sketch}, sir.", "rib")
        if action == "draft":
            neutral = _face_word(a.get("neutral"), "bottom")
            wanted = a.get("faces")
            if isinstance(wanted, list) and len(wanted) == 1 and isinstance(wanted[0], str):
                wanted = wanted[0]  # live: Claude sent ['sides']
            if isinstance(wanted, str) and re.sub(r"\b(?:all|the)\b", "", wanted.lower()).strip() in ("sides", "side"):
                faces = ["sides"]  # the adapter finds them, round ones too (a revolve has no front face)
            elif _present(wanted):
                faces = [_face_word(w, None) for w in ([wanted] if isinstance(wanted, str) else list(wanted))]
            else:
                raise CadError("Which faces to draft, sir? Name them, like front face, or say sides.")
            angle = _number(a, "angle", "draft angle in degrees")
            n = part.draft(faces, neutral, math.radians(angle), _near(a.get("near")))
            return (f"Drafted {_count(n, 'face')} {_mm(angle)} degrees from the {neutral}, sir.", "draft")
        if action == "dome":
            face = _face_word(a.get("face") or a.get("plane"), "top")
            h = _number(a, "height", "dome's height")
            part.dome(face, _m(h), _near(a.get("near")))
            return (f"Domed the {face} {_mm(h)} mm, sir.", "dome")
        words = str(a.get("text") or "").strip()
        if not words:
            raise CadError("What should it say, sir?")
        if len(words) > 60:
            raise CadError("That text is longer than 60 characters, sir; I keep engravings short.")
        on = _plane(a.get("plane"), "top face")
        near = _near(a.get("near"))
        h = _number(a, "height", "text height", True, 8.0)
        depth = _number(a, "depth", "text depth", True, 1.0)
        if _present(a.get("center")):
            c = _positions([a.get("center")])[0]
            center = (_m(c[0]), _m(c[1]))
        else:
            center = _face_middle(part, on, near)
        emboss = _flag(a, "emboss")
        part.text(on, words, _m(h), center, math.radians(_number(a, "angle", "text angle", False, 0.0)), _m(depth),
                  emboss, near)
        if emboss:
            return (f'Raised "{words}" {_mm(depth)} mm, sir.', "text")
        return (f'Engraved "{words}" {_mm(depth)} mm deep, sir.', "text")

    def _hole_wizard(self, part, a: dict) -> tuple[str, str]:
        """Hole Wizard holes for a metric screw: tapped, counterbore, countersink or clearance."""
        kind = _WIZARD_KINDS.get(re.sub(r"[\s_-]+", " ", str(a.get("kind") or "")).strip().lower())
        if kind is None:
            raise CadError("I can make tapped, counterbore, countersink or clearance holes, sir.")
        if not _present(a.get("size")):
            raise CadError("Which size, sir? A metric screw size, like M4.")
        t = thread_size(str(a.get("size")))
        size = t.name.split("x")[0]
        spots = _positions(a.get("positions"))
        on = _plane(a.get("plane"), "top face")
        depth = None if _through(a) or not _present(a.get("depth")) else _number(a, "depth", "hole depth")
        part.hole_wizard(on, _near(a.get("near")), [(_m(x), _m(y)) for x, y in spots], kind, size,
                         _m(depth) if depth else None)
        how = f"{_mm(depth)} mm deep" if depth else "through"
        return (f"Made {len(spots)} {size} {kind} hole{'' if len(spots) == 1 else 's'} {how}, sir.",
                "hole" if len(spots) == 1 else "holes")

    def _thread(self, part, action: str, a: dict) -> tuple[str, str]:
        """A real or cosmetic metric thread on the round face it fits (a shank of its size, or a hole between its
        minor diameter and its nominal one), near `near` when several fit."""
        size = a.get("size") if _present(a.get("size")) else None
        dia = _number(a, "diameter", "thread's diameter") if _present(a.get("diameter")) else None
        pitch = _number(a, "pitch", "thread's pitch") if _present(a.get("pitch")) else None
        t = thread_size(size, dia, pitch)
        length = None
        if _present(a.get("length")) and not _flag(a, "full"):
            length = _number(a, "length", "thread's length")
        if part.bounding_box() is None:
            raise CadError("There is no solid to work on yet, sir. Extrude a sketch first.")
        fits = thread_fits(part.round_faces(), t)
        if not fits:
            tap = _TAP_DRILL.get(t.name)
            hole = f"{_mm(tap)} mm (the tap drill)" if tap else f"{_mm(t.diameter - 1.0825 * t.pitch)} mm"
            raise CadError(f"There's no round face an {t.name} thread fits, sir: a shank needs to be "
                           f"{_mm(t.diameter)} mm across, a hole {hole}.")
        near = _near(a.get("near"))
        face, inside = nearest_face(fits, near) if near else max(fits, key=lambda fit: along_axis(fit[0]))
        how_long = f"for {_mm(length)} mm" if length else "all the way"
        if action == "cosmetic_thread":
            part.cosmetic_thread(face, near, t, _m(length) if length else None, inside)
            return (f"Marked an {t.name} cosmetic thread, {how_long.removeprefix('for ')}, sir.", "cosmetic thread")
        advice = printed_thread_advice(t, inside)
        if advice and not _flag(a, "anyway"):
            raise CadError(advice)
        part.thread(face, near, t, _m(length) if length else None, inside)
        where = "the hole" if inside else f"the {_mm(face.cyl_radius * 2000)} mm shank"
        return (f"Threaded {where} {t.name} {how_long}, sir.", "thread")

    def _copy_features(self, part, value) -> list[str]:
        """The features a pattern or mirror copies: names, or "last" (what my previous step made, minus its
        sketch)."""
        if not _present(value) or (isinstance(value, str) and value.strip().lower() in ("last", "last step", "that")):
            steps = self._history.get(part.title) or []
            if not steps:
                raise CadError("There's no last step of mine to copy, sir; name the features (cad_status lists "
                               "them).")
            types = dict(part.features())
            built = [s for s in steps if s[1]]  # a dimension or material change made nothing to copy
            names = [n for n in (built[-1][1] if built else []) if n in types and types[n] not in _SKETCH_TYPES]
            if not names:
                raise CadError("My last step made nothing solid to copy, sir; name the features.")
            return names
        names = [value] if isinstance(value, str) else value
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
            raise CadError("Which features should I copy, sir? Give their names, or last for my last step.")
        known = set(part.feature_names())
        for n in names:
            if n.strip() not in known:
                raise CadError(f"There is no feature called {n.strip()}, sir. cad_status lists them.")
        return [n.strip() for n in names]

    def _pattern(self, part, a: dict) -> tuple[str, str]:
        n = a.get("count")
        if isinstance(n, str) and re.fullmatch(r"\s*\d+\s*", n):
            n = int(n)
        if isinstance(n, bool) or not isinstance(n, (int, float)) or int(n) != n or not 2 <= n <= 360:
            raise CadError("A pattern needs a whole number of copies from 2 to 360, sir; the original counts as one.")
        n = int(n)
        around, step = a.get("around"), a.get("step")
        if _present(around):
            if not _AXIS_Y_WORDS.fullmatch(str(around)):
                raise CadError("I can only pattern around the part's Y axis, sir.")
            angle = _degrees(a, "angle", 360.0)
            feats = self._copy_features(part, a.get("features"))
            part.pattern_circular(feats, n, math.radians(angle))
            over = "" if angle == 360 else f" over {angle:g} degrees"
            return (f"Patterned {_and(feats)} into {n}{over} around the Y axis, sir.", "pattern")
        if _present(step):
            if not isinstance(step, (list, tuple)) or len(step) != 3:
                raise CadError("A pattern's step is three numbers, sir: x, y and z in millimetres.")
            mm = [_number({"v": v}, "v", "pattern's step", positive=False) for v in step]
            length = math.sqrt(sum(v * v for v in mm))
            if length < 1e-6:
                raise CadError("That step has no length, sir.")
            feats = self._copy_features(part, a.get("features"))
            part.pattern_linear(feats, n, tuple(_m(v) for v in mm))
            return (f"Patterned {_and(feats)} into {n}, {_mm(length)} mm apart, sir.", "pattern")
        raise CadError("A pattern goes around the part's Y axis (around: y) or along a step ([x, y, z] in mm), sir.")

    def _change(self, part, action: str, a: dict) -> str:
        if action == "set_dimension":
            name = str(a.get("name") or "").strip()
            known = {n: ang for n, _, ang in part.dimensions()}
            if name not in known:
                raise CadError(f"There is no dimension called {name or 'that'}, sir. cad_status lists them.")
            if known[name]:
                v = _degrees(a, "value", float("nan"))
                part.set_dimension(name, math.radians(v))
                return f"Set {name} to {_mm(v)} degrees, sir."
            v = _number(a, "value", f"new value of {name}")
            part.set_dimension(name, _m(v))
            return f"Set {name} to {_mm(v)} mm, sir."
        if action == "material":
            name = str(a.get("name") or "").strip()
            if not name:
                raise CadError("Which material, sir?")
            part.set_material(name)
            return f"The part is {name} now, sir."
        folder = self._save_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stem = clean_name(a.get("name"))
        target, n = folder / f"{stem}.SLDPRT", 1
        while self._exists(str(target)):  # never overwrite
            n += 1
            target = folder / f"{stem} ({n}).SLDPRT"
        old = part.title
        part.save_as(str(target))
        self._history[part.title] = self._history.pop(old, [])
        return f"Saved it as {target.name} in Documents, {_SAVE_FOLDER}, sir."

    def _hole(self, part, a: dict) -> tuple[str, str]:
        d = _number(a, "diameter", "hole diameter")
        spots = _positions(a.get("positions"))
        on = _plane(a.get("plane"), "top face")
        through = _through(a)
        depth = None if through else _number(a, "depth", "hole depth")
        before = set(part.feature_names())
        part.sketch(on, to_prims([{"type": "circle", "diameter": d, "center": [x, y]} for x, y in spots]),
                    _near(a.get("near")))
        try:
            part.cut(None if through else _m(depth), reverse=_flag(a, "reverse"))
        except CadError:  # take the sketch back out: a failed hole leaves nothing behind
            part.delete_features([n for n in part.feature_names() if n not in before])
            raise
        n = _count(len(spots), "hole")
        text = f"Cut {n} of {_mm(d)} mm, {'through' if through else _mm(depth) + ' mm deep'}, sir."
        note = standard_note(d)
        if note:
            text += f" Note that {_mm(d)} mm is {note}."
        return (text, "hole" if len(spots) == 1 else "holes")


def _face_word(value, default: str | None) -> str:
    """'top', 'the top face', 'Top' -> 'top face'."""
    side = re.sub(r"\b(?:the|face|surface|side)\b", "", str(value or default or "").lower()).strip()
    if side not in _SIDES:
        raise CadError("I know the top, bottom, front, back, left and right faces, sir.")
    return f"{side} face"


_PLANE_POINT = {"top": (0, 2), "bottom": (0, 2), "front": (0, 1), "back": (0, 1), "right": (2, 1), "left": (2, 1)}


def _face_middle(part, on: str, near) -> tuple[float, float]:
    """The middle of a face in its plane's two model axes (metres); a plane's origin otherwise."""
    if not on.endswith("face"):
        return (0.0, 0.0)
    box = part.bounding_box()
    if box is None:
        raise CadError("There is no solid to work on yet, sir. Extrude a sketch first.")
    face = pick_face(part.faces(), box, on, near)
    i, j = _PLANE_POINT[on.split()[0]]
    return tuple((face.box_min[k] + face.box_max[k]) / 2 for k in (i, j))  # type: ignore[return-value]


def _through(a: dict) -> bool:
    """'through all' said as a flag or as the direction."""
    d = str(a.get("direction") or "").strip().lower()
    return str(a.get("through")).lower() == "true" or d in ("through", "through_all", "through all", "all")


def _target(on: str) -> str:
    """How a result names where it worked: 'the top face', 'the top plane', 'Plane1'."""
    if on.endswith("face"):
        return f"the {on}"
    return f"the {on} plane" if on in _PLANES else on


def _doc_stem(title: str) -> str:
    """A SolidWorks document's title without its extension, lower case: "Boat.SLDPRT" -> "boat"."""
    t = title.strip().lower()
    return t[:-len(".sldprt")] if t.endswith(".sldprt") else t
