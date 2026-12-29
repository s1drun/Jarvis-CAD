"""A mechanism project: one folder under Documents\\Jarvis CAD holding every part, the assembly, the STLs and
project.json, the record of what was built (each part's cad_build steps and info, the assembly's steps).

Nothing is ever overwritten: a project name already used gets a new version folder ("Gearbox v2"), and a part
name used twice gets " (2)". project.json is written by the tools only, never by the model."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable

from jarvis.cad.geometry import CadError

PROJECT_FILE = "project.json"


def clean_name(value) -> str:
    """A name safe for a Windows file name: letters, digits, spaces, - ( ) . and _ only, at most 60 characters."""
    name = re.sub(r"[^\w \-().]", "", str(value or "").strip())[:60].strip(" .")
    name = re.sub(r" {2,}", " ", name)
    if not name:
        raise CadError("What should I call the file, sir?")
    return name


class Project:
    def __init__(self, name: str, folder: Path, exists: Callable[[str], bool] = os.path.exists) -> None:
        self.name = name
        self.folder = Path(folder)
        self._exists = exists
        self._parts: dict[str, dict] = {}
        self._assembly: list[dict] = []

    @classmethod
    def start(cls, root: Path, name: str, exists: Callable[[str], bool] = os.path.exists) -> "Project":
        """A new project folder root/<name>, or the next free '<name> v2', 'v3' ..."""
        clean = clean_name(name)
        root = Path(root)
        folder, n = root / clean, 1
        while exists(str(folder)):
            n += 1
            folder = root / f"{clean} v{n}"
        folder.mkdir(parents=True, exist_ok=False)
        return cls(clean, folder, exists)

    @classmethod
    def load(cls, folder: Path) -> "Project":
        data = json.loads((Path(folder) / PROJECT_FILE).read_text(encoding="utf-8"))
        p = cls(str(data["name"]), Path(folder))
        p._parts = dict(data.get("parts") or {})
        p._assembly = list(data.get("assembly") or [])
        return p

    def _unique(self, stem: str, ext: str) -> Path:
        target, n = self.folder / f"{stem}{ext}", 1
        taken = {str(v["file"]).lower() for v in self._parts.values()}
        while self._exists(str(target)) or str(target).lower() in taken:
            n += 1
            target = self.folder / f"{stem} ({n}){ext}"
        return target

    # Files are named after the FOLDER ("Gearbox v2 - Plate"): SolidWorks can't open two documents with the same
    # title at once (live 2026-12-08), and a rebuild's parts are often open next to the first version's.
    def part_path(self, part: str) -> Path:
        return self._unique(f"{self.folder.name} - {clean_name(part)}", ".SLDPRT")

    def assembly_path(self) -> Path:
        return self._unique(self.folder.name, ".SLDASM")

    def stl_path(self, part: str) -> Path:
        return self._unique(clean_name(part), ".stl")

    def add_part(self, part: str, steps: list[dict], info: dict, file: Path, standard: bool = False) -> None:
        self._parts[part] = {"file": str(file), "steps": list(steps), "info": dict(info), "standard": bool(standard)}

    def parts(self) -> dict[str, dict]:
        return dict(self._parts)

    def find(self, part) -> tuple[str, dict]:
        """A part by its name, any case; CadError listing the parts if there is none."""
        want = str(part or "").strip().lower()
        for name, value in self._parts.items():
            if name.lower() == want:
                return name, value
        known = ", ".join(self._parts) or "none yet"
        raise CadError(f"The project {self.name} has no part called {part or 'that'}, sir. Its parts: {known}.")

    def sim_material(self, part: str) -> str | None:
        """The material key remembered for a part's simulations (None: none, or not a part of this project)."""
        _, value = self._part_entry(part)
        return (value or {}).get("sim_material")

    def set_sim_material(self, part: str, key: str) -> None:
        """Remember a part's simulation material in its project.json entry, and save. Nothing when it isn't a part."""
        name, value = self._part_entry(part)
        if name is None:
            return
        value["sim_material"] = str(key)
        self.save()

    def _part_entry(self, part) -> tuple[str | None, dict | None]:
        want = str(part or "").strip().lower()
        for name, value in self._parts.items():
            if name.lower() == want:
                return name, value
        return None, None

    def set_assembly(self, steps: list[dict]) -> None:
        self._assembly = list(steps)

    def assembly_steps(self) -> list[dict]:
        return list(self._assembly)

    def save(self) -> None:
        data = {"name": self.name, "folder": str(self.folder), "parts": self._parts, "assembly": self._assembly}
        (self.folder / PROJECT_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
