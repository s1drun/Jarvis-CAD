"""cad_assembly: put a project's parts together in a SolidWorks assembly. Millimetres in, metres to the adapter.

Steps run in order and stop at the first failure, like cad_build. A part placed more than once is named with a
number from the second time on ("Pin", "Pin 2"); later steps (on_shaft, mesh) use those names."""

from __future__ import annotations

import logging
import math
import re
import shutil
from fractions import Fraction
from pathlib import Path

from jarvis.cad.geometry import CadError
from jarvis.cad.standard import bearing_steps, motor_steps
from jarvis.cad.units import mm_text as _mm, number as _number, present as _present, to_m as _m
from jarvis.tools.cad import NOT_ACCEPTED, SAVE_FAILED
from jarvis.tools.outcome import Changed, steps_mark

log = logging.getLogger(__name__)

ACTIONS = ("new_assembly", "place", "standard", "on_shaft", "mesh", "check", "save", "export_stl")
MAX_STEPS = 80
SCRIPT_PART = ("{part} was built from a script, sir: open it in SolidWorks and save it as a part, then I can put it "
               "in the assembly.")


def _at(value) -> tuple[float, float, float]:
    """[x, y, z] in mm (default the origin)."""
    if not _present(value):
        return (0.0, 0.0, 0.0)
    try:
        v = list(value)[:3]
        if len(v) != 3:
            raise TypeError
        return tuple(_number({"v": c}, "v", "position", positive=False) for c in v)  # type: ignore[return-value]
    except (TypeError, ValueError):
        raise CadError("I need the position as x, y and z in millimetres, sir.") from None


def _flag(a: dict, key: str) -> bool:
    return str(a.get(key)).strip().lower() == "true"


def _ratio(teeth_a: int, teeth_b: int) -> str:
    """How many turns of a make one of b, as 'p to q' in lowest terms."""
    f = Fraction(int(teeth_b), int(teeth_a))
    return f"{f.numerator} to {f.denominator}"


def _where(at) -> str:
    return ", ".join(_mm(v) for v in at)


class Assembler:
    """The assembly of the Cad's open project. Remembers the assembly's title, where each part was placed (as
    component names) and the steps that worked (written to project.json on save)."""

    def __init__(self, cad) -> None:
        self.cad = cad
        self._title: str | None = None
        self._placed: dict[str, list[str]] = {}  # part name -> component names, in placing order
        self._spots: dict[str, tuple] = {}  # component -> where it was placed, mm
        self._steps: list[dict] = []
        self._project = None

    # --- running ------------------------------------------------------------------------------------------

    def run(self, app, a: dict) -> str:
        project = self.cad.project
        if project is None:
            raise CadError("Start a project first, sir, with new_project.")
        if project is not self._project:  # a new project: a new assembly
            self._project, self._title, self._placed, self._steps, self._spots = project, None, {}, [], {}
        steps = a.get("steps")
        if not _present(steps):
            return self._step(app, a)
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            raise CadError("I couldn't read those steps, sir; each one needs an action.")
        if len(steps) > MAX_STEPS:
            raise CadError(f"That is more than {MAX_STEPS} steps, sir; let's do it in two goes.")
        said = []
        for i, step in enumerate(steps, 1):
            try:
                said.append(self._step(app, step))
            except Exception as e:  # noqa: BLE001 - a COM error in step N is that step failing, not the batch lost
                if not isinstance(e, CadError):
                    log.exception("cad_assembly step %d failed", i)
                reason = str(e) if isinstance(e, CadError) else NOT_ACCEPTED
                what = str(step.get("action") or "?").replace("_", " ")
                done = f"{i - 1} of {len(steps)} steps are done" if i > 1 else "nothing of it is done"
                return steps_mark(said, (" ".join(said) + f" Step {i} ({what}) didn't work: {reason} I stopped "
                                         f"there; {done}.").strip(), stopped=True)
        return steps_mark(said, " ".join(said) + f" All {len(steps)} steps are done, sir.")

    def _asm(self, app):
        if self._title is None:
            raise CadError("Start the assembly first, sir, with new_assembly.")
        return app.assembly(self._title)

    def _step(self, app, a: dict) -> str:
        action = str(a.get("action") or "").strip().lower()
        if action not in ACTIONS:
            raise CadError(f"I can do these assembly steps, sir: {', '.join(x.replace('_', ' ') for x in ACTIONS)}.")
        said = getattr(self, "_" + action)(app, a)
        if action not in ("check", "save", "export_stl"):
            self._steps.append(dict(a))
        return said

    # --- steps --------------------------------------------------------------------------------------------

    def _new_assembly(self, app, a: dict) -> str:
        unsaved = self.cad.unsaved()
        if unsaved:
            raise CadError(f"{unsaved[0]} isn't saved in the project yet, sir: finish it, or start it again with "
                           f"new_part {unsaved[0]}.")
        self.cad.close_built(app)
        asm = app.new_assembly()
        self._title, self._placed, self._steps, self._spots = asm.title, {}, [], {}
        return Changed("Started an assembly, sir.")

    def _name_for(self, part: str) -> str:
        n = len(self._placed.get(part, []))
        return part if n == 0 else f"{part} {n + 1}"

    def _put(self, app, part: str, file: str, at, turns: bool, flip: bool) -> str:
        asm = self._asm(app)
        if turns and not any(self._placed.values()):
            raise CadError("The first part placed stays fixed, sir: put the frame in first.")
        name = self._name_for(part)
        comp = asm.insert(file, tuple(_m(v) for v in at))
        at_m = tuple(_m(v) for v in at)
        try:
            if turns:
                asm.turn_on_axis(comp, at_m, flip)
            else:
                asm.fix(comp, at_m, flip)
        except CadError as e:  # half-mated: taken out again with its mates, so a retry doesn't leave a stray copy
            try:
                asm.remove(comp)
                then = f" I took {name} out again."
            except CadError:
                then = f" It's still in the assembly as {comp}, half lined up; delete it in SolidWorks."
            raise CadError(str(e) + then) from None
        self._placed.setdefault(part, []).append(comp)
        self._spots[comp] = tuple(at)
        how = " on an axis; it turns" if turns else ", fixed"
        return Changed(f"Placed {name} at {_where(at)} mm{', upside down,' if flip and turns else ''}"                f"{', upside down' if flip and not turns else ''}{how}, sir.")

    def _place(self, app, a: dict) -> str:
        part, info = self.cad.project.find(a.get("part"))
        if (info.get("info") or {}).get("kind") == "script":
            raise CadError(SCRIPT_PART.format(part=part))
        return self._put(app, part, info["file"], _at(a.get("at")), _flag(a, "turns"), _flag(a, "flip"))

    def _standard(self, app, a: dict) -> str:
        kind = str(a.get("kind") or "").strip().lower()
        if kind not in ("bearing", "motor"):
            raise CadError("A stand-in is a bearing or a motor, sir.")
        part, steps = (bearing_steps(a.get("name"), self.cad.settings) if kind == "bearing"
                       else motor_steps(a.get("name")))
        if part not in self.cad.project.parts():
            said = self.cad.build_standard(app, steps)
            if part not in self.cad.project.parts():
                raise CadError(f"I couldn't build the {part} stand-in: {said}")
            self.cad.close_built(app, only=part)
        info = self.cad.project.parts()[part]
        return self._put(app, part, info["file"], _at(a.get("at")), _flag(a, "turns"), _flag(a, "flip"))

    def _component(self, ref) -> str:
        """'Pin' -> the first Pin placed, 'Pin 2' -> the second."""
        text = str(ref or "").strip()
        for part, comps in self._placed.items():
            if part.lower() == text.lower():
                return comps[0]
            m = re.fullmatch(re.escape(part) + r" (\d+)", text, re.I)
            if m and 1 <= int(m.group(1)) <= len(comps):
                return comps[int(m.group(1)) - 1]
        placed = ", ".join(self._friendly_list()) or "nothing yet"
        raise CadError(f"Nothing called {text or 'that'} is placed, sir. Placed: {placed}.")

    def _friendly_list(self) -> list[str]:
        return [part if i == 0 else f"{part} {i + 1}" for part, comps in self._placed.items()
                for i in range(len(comps))]

    def _friendly(self, comp: str) -> str:
        for part, comps in self._placed.items():
            if comp in comps:
                i = comps.index(comp)
                return part if i == 0 else f"{part} {i + 1}"
        prefix = f"{self.cad.project.folder.name} - "
        bare = re.sub(r"-\d+$", "", comp)
        return bare[len(prefix):] if bare.startswith(prefix) else bare

    def _on_shaft(self, app, a: dict) -> str:
        part, shaft = self._component(a.get("part")), self._component(a.get("shaft"))
        (xp, _, zp), (xs, _, zs) = self._spots[part], self._spots[shaft]
        if math.hypot(xp - xs, zp - zs) > 0.01:
            raise CadError(f"{self._friendly(part)} isn't on {self._friendly(shaft)}'s axis, sir; place it at the "
                           f"same x and z ({_mm(xs)}, {_mm(zs)} mm) to turn with it.")
        self._asm(app).turn_together(part, shaft)
        return Changed(f"{self._friendly(part)} now turns with {self._friendly(shaft)}, sir.")

    def _part_of(self, comp: str) -> str:
        return next(part for part, comps in self._placed.items() if comp in comps)

    def _mesh(self, app, a: dict) -> str:
        """Two gears built with the gear shape turn together at their teeth's ratio. Their axes have to be the
        centre distance apart (checked here: a wrong distance makes the gears clash or not touch)."""
        comps = [self._component(a.get("gear_a")), self._component(a.get("gear_b"))]
        names = [self._friendly(c) for c in comps]
        gears = []
        for comp, name in zip(comps, names):
            info = self.cad.project.parts()[self._part_of(comp)].get("info") or {}
            if info.get("kind") == "gears":
                teeth = " and ".join(str(t) for t, _ in info["gears"])
                raise CadError(f"{name} has {len(info['gears'])} gears, sir ({teeth} teeth); I only mesh a part with "
                               f"one gear. Build each gear as its own part and join them with on_shaft.")
            if info.get("kind") != "gear":
                raise CadError(f"{name} isn't a gear I built, sir; only parts made with the gear shape mesh.")
            gears.append((int(info["teeth"]), float(info["module"])))
        (za, ma), (zb, mb) = gears
        if abs(ma - mb) > 1e-9:
            raise CadError(f"{names[0]} and {names[1]} have different modules, {ma:g} and {mb:g} mm, sir; gears "
                           f"only mesh with the same module.")
        (xa, _, za_), (xb, _, zb_) = self._spots[comps[0]], self._spots[comps[1]]
        apart, needed = math.hypot(xb - xa, zb_ - za_), ma * (za + zb) / 2
        if abs(apart - needed) > 0.01:
            raise CadError(f"{names[0]} and {names[1]} are {_mm(apart)} mm apart, sir; they mesh at {_mm(needed)} "
                           f"mm (cad_calc gear_pair). Place them that far apart.")
        self._asm(app).gear_mate(comps[0], comps[1], za, zb)
        return Changed(f"{names[0]} and {names[1]} mesh, {_ratio(za, zb)}, sir.")

    def _check(self, app, a: dict) -> str:
        found = self._asm(app).interferences()
        if not found:
            return "No clashes, sir."
        out = [f"{self._friendly(x)} and {self._friendly(y)} overlap by {_mm(v * 1e9)} mm³" for x, y, v in found]
        return "; ".join(out) + ", sir."

    def _save(self, app, a: dict) -> str:
        asm = self._asm(app)
        target = self.cad.project.assembly_path()
        asm.save_as(str(target))
        self._title = asm.title
        try:
            self.cad.project.set_assembly(self._steps)
            self.cad.project.save()
        except Exception:  # noqa: BLE001 - the assembly file is saved; the project's own file is not
            log.exception("saving the project after its assembly failed")
            return Changed(f"Saved the assembly as {target.name}." + SAVE_FAILED, partial=True)
        return Changed(f"Saved the assembly as {target.name}, sir.")

    def _export_stl(self, app, a: dict) -> str:
        project = self.cad.project
        n = 0
        for name, info in project.parts().items():
            if info.get("standard"):
                continue
            if (info.get("info") or {}).get("kind") == "script":  # a script part isn't opened: its run wrote the STL
                own = Path(info["file"]).with_suffix(".stl")
                if not own.is_file():
                    raise CadError(f"{name}'s STL file is missing from its folder, sir.")
                shutil.copyfile(own, project.stl_path(name))
                n += 1
                continue
            part = app.open_part(info["file"])
            try:
                part.export(str(project.stl_path(name)))
            finally:
                app.close(part.title)  # opened only for its export
            n += 1
        if self._title is not None:
            app.assembly(self._title)
        said = f"Exported {n} STL file{'s' if n != 1 else ''} to {project.folder.name}, sir."
        return Changed(said) if n else said  # only stand-ins: no file was written
