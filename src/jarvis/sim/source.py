"""Which part, which STEP, which material a test runs on.

The part: the one named; else the one built or opened last in this conversation (when it belongs to the current
project); else the SolidWorks part open in front; else the newest in the project's CAD folder; with no project open,
the newest in the shared parts folder (marked, so the reply names it), and with none there the question "No project is
open" (live check 2026-12-18). The STEP: a SolidWorks part with its document open gets a fresh STEP when it has unsaved changes or the STEP
is missing or older than the .SLDPRT; with SolidWorks closed an old or missing STEP is never tested quietly, it is a
question. Jarvis never starts SolidWorks for this."""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from jarvis.sim import materials
from jarvis.sim.materials import Material
from jarvis.sim.study import Ask

# The folder suffixes cad_script gives a near miss and an updated part's version before (tools/cad_script.py).
_SKIP_SUFFIXES = (" - not accepted", " - previous")
_SKIP_PREFIXES = (".work-", ".old-")

ASK_PART = "Which part should I test, sir? I can't find one in this project."
ASK_NO_PROJECT = "No project is open, sir — which part should I test?"
# What the model may pass as `part` for "this part": no name, so the usual order picks it.
_NOT_A_NAME = {"this", "this part", "this one", "it", "that", "that part", "the part", "current part",
               "the current part", "last part", "the last part"}
ASK_NAMED = "I can't find a part called {name}, sir. The parts here: {names}."
ASK_OLD_STEP = ("The STEP of the {part} is older than your last SolidWorks save. Should I test that older version, "
                "or wait until SolidWorks is open?")
ASK_NO_STEP = "There is no STEP of the {part}, and SolidWorks isn't open to make one. Should I wait until it is?"


@dataclass(frozen=True)
class SwPartInfo:
    open: bool
    material: str | None
    dirty: bool


@dataclass(frozen=True)
class PartRef:
    name: str
    folder: Path
    step: Path | None
    sldprt: Path | None
    source: str  # "solidworks" (frame sw) or "cad_script" (frame cq; may have a .SLDPRT saved later too)
    newest_shared: bool = False  # no project open: picked as the newest of the shared folder (the reply names it)


def _mtime(path: Path | None) -> float:
    try:
        return path.stat().st_mtime if path is not None else 0.0
    except OSError:
        return 0.0


def _newest(paths) -> Path | None:
    return max(paths, key=_mtime, default=None)


def _counts(folder: str) -> bool:
    low = folder.lower()
    return not (low.endswith(_SKIP_SUFFIXES) or low.startswith(_SKIP_PREFIXES))


def _steps_of(folder: Path, stem: str) -> list[Path]:
    """`<stem>.step` and `<stem> (n).step` in `folder`, any case."""
    pattern = re.compile(rf"^{re.escape(stem)}( \(\d+\))?\.step$", re.IGNORECASE)
    try:
        return [p for p in folder.iterdir() if p.is_file() and pattern.match(p.name)]
    except OSError:
        return []


def _file_in(folder: Path, name: str) -> Path | None:
    """The file called `name` (any case) in `folder`, or None."""
    try:
        return next((p for p in folder.iterdir() if p.is_file() and p.name.lower() == name.lower()), None)
    except OSError:
        return None


def _sldprt_in(folder: Path, stem: str) -> Path | None:
    return _file_in(folder, f"{stem}.sldprt")


def project_parts(root: Path) -> list[PartRef]:
    """The parts under a CAD folder, sorted by name (any case): SolidWorks parts (`<folder> - <name>.SLDPRT` in the
    folder, their STEP beside them) and cad_script part folders (`<name>/<name>.step`). A `<name>.SLDPRT` saved in
    that folder later brings the SolidWorks rule for which STEP to use; the folder stays "cad_script" (its frame,
    "top as built") while it still holds the script cad_script built it from (`<name>.py`), else it is a SolidWorks
    part."""
    root = Path(root)
    parts: list[PartRef] = []
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    prefix = f"{root.name} - ".lower()
    for entry in entries:
        if entry.is_file() and entry.suffix.lower() == ".sldprt":
            name = entry.stem[len(prefix):] if entry.stem.lower().startswith(prefix) else entry.stem
            parts.append(PartRef(name, root, _newest(_steps_of(root, entry.stem)), entry, "solidworks"))
        elif entry.is_dir() and _counts(entry.name):
            step = _newest(_steps_of(entry, entry.name))
            sldprt = _sldprt_in(entry, entry.name)
            if step is None and sldprt is None:
                continue
            script = _file_in(entry, f"{entry.name}.py")
            source = "solidworks" if sldprt is not None and script is None else "cad_script"
            parts.append(PartRef(entry.name, entry, step, sldprt, source))
    return sorted(parts, key=lambda p: p.name.lower())


def _modified(part: PartRef) -> float:
    return max(_mtime(part.step), _mtime(part.sldprt))


def _same_file(a: Path | None, b: Path | None) -> bool:
    if a is None or b is None:
        return False
    return str(a).replace("\\", "/").rstrip("/").lower() == str(b).replace("\\", "/").rstrip("/").lower()


def find_part(*, named: str | None, last_built: str | None, project_root: Path | None, shared_root: Path,
              active: Callable[[], Path | None] | Path | None = None) -> PartRef:
    """The part to test (spec "Which part, which file"); Ask when there is none or the named one isn't there.
    `active`: the SolidWorks part in front, or a callable giving it, called only when no named or last-built part
    matched (asking SolidWorks is a COM call)."""
    root = Path(project_root) if project_root is not None else Path(shared_root)
    parts = project_parts(root)
    want = str(named or "").strip().lower()
    if want in _NOT_A_NAME:
        want = ""
    if want:
        for part in parts:
            stem = part.sldprt.stem if part.sldprt is not None else part.name
            if want in (part.name.lower(), f"{root.name} - {part.name}".lower(), stem.lower()):
                return part
        names = ", ".join(p.name for p in parts) or "none yet"
        raise Ask(ASK_NAMED.format(name=str(named).strip(), names=names))
    built = str(last_built or "").strip().lower()
    if built:
        for part in parts:
            if part.name.lower() == built:
                return part
    if active is not None and project_root is not None:
        if callable(active):
            active = active()
        for part in parts if active is not None else ():
            if _same_file(part.sldprt, active):
                return part
    if not parts:
        raise Ask(ASK_PART if project_root is not None else ASK_NO_PROJECT)
    newest = max(parts, key=_modified)
    return newest if project_root is not None else dataclasses.replace(newest, newest_shared=True)


def choose_step(part: PartRef, info: SwPartInfo | None, export: Callable[[], Path]) -> Path:
    """The STEP to test. `export()` makes a fresh one from the open SolidWorks document (never overwriting)."""
    if part.sldprt is None:  # a cad_script part: its STEP is the part
        if part.step is None:
            raise Ask(ASK_NO_STEP.format(part=part.name))
        return part.step
    stale = part.step is None or _mtime(part.step) < _mtime(part.sldprt)
    if info is not None and info.open:
        return export() if info.dirty or stale else part.step
    if part.step is None:
        raise Ask(ASK_NO_STEP.format(part=part.name))
    if stale:
        raise Ask(ASK_OLD_STEP.format(part=part.name))
    return part.step


def choose_material(part_name: str, said: str | None, sw_name: str | None, remembered: str | None) -> Material:
    """The material: what was said (words I don't know are a question), else the SolidWorks part's material (one
    that maps to none of mine is a question), else the one remembered for the part, else a question."""
    if said and said.strip():
        found = materials.find(said)
        if found is None:
            raise Ask(materials.ASK_MATERIAL.format(part=part_name))
        return found
    if sw_name and sw_name.strip():
        found = materials.from_solidworks(sw_name)
        if found is None:
            raise Ask(materials.ASK_SW_MATERIAL.format(part=part_name, name=sw_name.strip()))
        return found
    if remembered and remembered.strip():
        found = materials.find(remembered)
        if found is not None:
            return found
    raise Ask(materials.ASK_MATERIAL.format(part=part_name))
