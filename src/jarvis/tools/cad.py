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
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from jarvis.cad import solidworks
from jarvis.cad.fasteners import (_TAP_DRILL, along_axis, nearest_face, printed_thread_advice,
                                  thread_fits, thread_size)
from jarvis.cad.geometry import PLANE_AXES_TEXT, CadError, edge_selector, holes, pick_face, standard_note
from jarvis.cad.mech import PrintSettings
from jarvis.cad.project import Project, clean_name
from jarvis.tools.cad_calc import calc
from jarvis.cad.shapes import to_prims
from jarvis.cad.units import mm_text as _mm, number as _number, present as _present, to_m as _m
from jarvis.tools.outcome import Changed, same_mark, steps_mark


if TYPE_CHECKING:
    from jarvis.cad.typelib import TypeInfo
    from jarvis.tools.cad_lookup import CadLookup

log = logging.getLogger(__name__)

NAMES = ("cad_status", "cad_build", "cad_export", "cad_assembly", "cad_calc", "cad_api", "cad_lookup", "cad_view")
VIEW_NOTE = "The part open in SolidWorks, seen from the isometric view (Y up)."
NOT_ACCEPTED = "SolidWorks didn't accept that, sir."  # an error that isn't a CadError (a COM error), as a sentence
SAVE_FAILED = " But I couldn't save it in the project, sir."  # built, and then the save raised
ACTIONS = ("new_project", "new_part", "sketch", "sketch_rectangle", "sketch_circle", "extrude", "cut", "revolve", "hole", "fillet",
           "chamfer", "shell", "plane", "axis", "helix", "sweep", "loft", "thread",
           "cosmetic_thread", "hole_wizard", "rib", "draft", "dome",
           "text", "pattern", "mirror", "set_dimension", "material", "save", "undo")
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


class Cad:
    """The CAD tools over a connector (solidworks.connect; a fake in tests). Remembers, per open document, which
    features each thing built made, so "undo that" removes a whole hole and not half of it."""

    def __init__(self, connect: Callable[[], object] = solidworks.connect,
                 exists: Callable[[str], bool] = os.path.exists,
                 save_dir: Callable[[], Path] = lambda: Path.home() / "Documents" / _SAVE_FOLDER,
                 settings: PrintSettings = PrintSettings(),
                 api_types: Callable[[], "TypeInfo"] | None = None,
                 interface_of: Callable[[object], str] | None = None,
                 lookup: "CadLookup | None" = None) -> None:
        self._connect = connect
        self.lookup = lookup
        self._exists = exists
        self._save_dir = save_dir
        self.project_name: Callable[[], str | None] = lambda: None  # the open Jarvis project's name, if any
        self.on_project_started: Callable[[Path], None] | None = None  # told the folder of each new CAD project
        self.settings = settings
        self._history: dict[str, list[tuple[str, list[str]]]] = {}  # per document: (what, features it made)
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

    def run(self, name: str, args: dict) -> str:
        a = args if isinstance(args, dict) else {}
        try:
            if name == "cad_calc":  # numbers only: no SolidWorks needed
                return calc(a, self.settings)
            if name == "cad_lookup":  # SolidWorks' help, offline: no SolidWorks needed either
                if self.lookup is None:
                    return "SolidWorks' API help isn't set up, sir."
                return self.lookup.run(a)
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
        part = app.active_doc()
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
                info["note"] = "The part has no solid yet."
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
        return Changed(f"Exported {os.path.basename(target)} next to the file, sir.")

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
        name = self._project_titles.get(part.title)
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

    def _gears(self, steps: list[dict]) -> list[tuple[int, float]]:
        """The gear shapes a part's recorded steps leave in it, in order: each step that adds features adds its
        gears, an undo takes the newest step's away again (as the undo history does)."""
        stack: list[list[tuple[int, float]]] = []
        for step in steps:
            action = str(step.get("action") or "").strip().lower()
            if action == "undo":
                if stack:
                    stack.pop()
            elif action not in ("new_part", "set_dimension", "material", "save"):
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
        part = app.active_doc()
        if part.kind not in _BUILD_KINDS:
            raise CadError(f"The open document is a{'n' if part.kind[0] in 'ae' else ''} {part.kind}, sir; "
                           f"I only build in parts.")
        steps = self._history.setdefault(part.title, [])
        if action == "undo":
            if steps:
                what, names = steps.pop()
            else:  # nothing of Jarvis's left: the newest modelling feature
                feats = part.features()
                if not feats:
                    raise CadError("There's nothing to undo, sir.")
                what, names = "last step", [feats[-1][0]]
            part.delete_features(names)
            self._record(part, a)
            return Changed(f"Undid the {what}, sir.")
        if action == "save" and part.title in self._project_titles:
            raise CadError(f"{self._project_titles[part.title]} is a part of the project, sir; the project saves it "
                           f"itself, in {self.project.folder.name}.")
        if action in ("set_dimension", "material", "save"):
            said = self._change(part, action, a)  # changes, not new features: nothing to undo by deleting
            if action != "save":
                self._record(part, a)
            return Changed(said)  # a dimension set, a material given or the part saved (a refusal raises)
        before = set(part.feature_names())
        said, what = self._do(part, action, a)
        made = [n for n in part.feature_names() if n not in before]
        steps.append((what, made))
        self._record(part, a)
        return Changed(said)  # every step of the _do family built something (a refusal raises)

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
            names = [n for n in steps[-1][1] if n in types and types[n] not in _SKETCH_TYPES]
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
