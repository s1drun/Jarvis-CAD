"""cad_script parts built while a Jarvis project is open are saved in that project's CAD folder."""

import json
from pathlib import Path

from fake_cad import FakeApp, FakeAssembly
from jarvis.cad.project import Project
from jarvis.projects import Projects
from jarvis.tools.cad import Cad
from jarvis.tools.cad_assembly import SCRIPT_PART
from jarvis.tools.cad_script import CadScript
from jarvis.tools.projects import ProjectTools
from test_cad_script_tool import PLATE, SCRIPT, FakeRunner


def plate_args(name):
    return {"name": name, "script": SCRIPT, "size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5, "count": 4}]}


class Rig:
    def __init__(self, tmp_path, project, cad_folder, runs=4):
        self.tmp = tmp_path
        self.runner = FakeRunner(*[{"ok": True, "metrics": PLATE}] * runs)
        self.script = CadScript(folder=lambda: tmp_path / "data" / "cad_parts", python=Path("C:/cq/python.exe"),
                                runner=self.runner, show=lambda p: "")
        self.app = FakeApp(None)
        self.app.asm = FakeAssembly()
        self.cad = Cad(connect=lambda: self.app, save_dir=lambda: tmp_path / "Jarvis CAD", script=self.script)
        self.store = Projects(tmp_path / "projects")
        ProjectTools(self.store, self.cad)
        if project is not None:
            self.store.open(project)
            if cad_folder is not None:
                cad_folder.mkdir(parents=True)
                self.store.set_cad_folder(project, cad_folder)
                self.cad.use_project(Project(cad_folder.name, cad_folder))

    def build(self, name, last_part=None):
        return self.cad.script(plate_args(name), 0, last_part)


def rig(tmp_path, project="Rover", cad_folder="unset"):
    if cad_folder == "unset":
        cad_folder = tmp_path / "Jarvis CAD" / "Rover" if project else None
    return Rig(tmp_path, project, cad_folder)


def test_with_a_project_open_the_part_is_saved_in_its_cad_folder(tmp_path):
    r = rig(tmp_path)
    r.build("Plate")
    root = tmp_path / "Jarvis CAD" / "Rover"
    assert (root / "Plate" / "Plate.step").is_file()
    assert not (tmp_path / "data" / "cad_parts" / "Plate").exists()
    data = json.loads((root / "project.json").read_text(encoding="utf-8"))
    assert data["parts"]["Plate"]["info"] == {"kind": "script"}
    assert data["parts"]["Plate"]["file"].endswith("Plate.step")


def test_two_parts_in_a_new_project_share_one_new_cad_folder(tmp_path):
    r = rig(tmp_path, cad_folder=None)
    r.build("Plate")
    r.build("Lid")
    folders = [p for p in (tmp_path / "Jarvis CAD").iterdir() if p.is_dir()]
    assert [f.name for f in folders] == ["Rover"]
    assert (folders[0] / "Plate").is_dir() and (folders[0] / "Lid").is_dir()
    assert r.store.cad_folder("Rover") == folders[0]


def test_without_a_project_parts_go_to_cad_parts_as_before(tmp_path):
    r = rig(tmp_path, project=None)
    r.build("Plate")
    assert (tmp_path / "data" / "cad_parts" / "Plate" / "Plate.step").is_file()
    assert not (tmp_path / "Jarvis CAD").exists()


def test_the_same_name_again_updates_the_part_inside_the_project(tmp_path):
    r = rig(tmp_path)
    r.build("Plate")
    r.build("Plate", last_part="Plate")
    root = tmp_path / "Jarvis CAD" / "Rover"
    assert (root / "Plate" / "Plate.step").is_file() and (root / "Plate - previous" / "Plate.step").is_file()
    data = json.loads((root / "project.json").read_text(encoding="utf-8"))
    assert list(data["parts"]) == ["Plate"]


def test_a_failing_project_root_falls_back_to_cad_parts(tmp_path):
    r = rig(tmp_path)

    def broken():
        raise OSError("disk")
    r.script.project_root = broken
    r.build("Plate")
    assert (tmp_path / "data" / "cad_parts" / "Plate").is_dir()
    assert not (tmp_path / "Jarvis CAD" / "Rover" / "Plate").exists()


def script_part_rig(tmp_path):
    r = rig(tmp_path)
    r.build("Plate")
    return r


def test_cad_assembly_refuses_a_script_part_with_a_sentence(tmp_path):
    r = script_part_rig(tmp_path)
    r.cad.run("cad_assembly", {"action": "new_assembly"})
    said = r.cad.run("cad_assembly", {"action": "place", "part": "Plate"})
    assert said == SCRIPT_PART.format(part="Plate")
    assert not any(k[0] == "insert" for k in r.app.asm.calls)


def test_export_stl_copies_a_script_parts_own_stl_and_never_opens_its_step(tmp_path):
    r = script_part_rig(tmp_path)
    said = r.cad.run("cad_assembly", {"action": "export_stl"})
    assert not any(isinstance(c, tuple) and c[0] == "open_part" for c in r.app.calls)
    assert "Exported 1 STL file" in said
    project = r.cad.project
    assert project.stl_path("Plate").parent == project.folder
    exported = project.folder / "Plate.stl"
    assert exported.read_bytes() == (project.folder / "Plate" / "Plate.stl").read_bytes()


def test_a_script_part_named_like_a_built_part_gets_the_next_free_name(tmp_path):
    r = rig(tmp_path)
    sldprt = r.cad.project.folder / "Rover - Plate.SLDPRT"
    r.cad.project.add_part("Plate", [{"action": "new_part", "name": "Plate"}], {"kind": "plate"}, sldprt)
    r.cad.use_project(r.cad.project)  # as after a restart: the built part is known to Cad
    said = r.build("Plate")
    root = tmp_path / "Jarvis CAD" / "Rover"
    assert (root / "Plate (2)" / "Plate (2).step").is_file() and not (root / "Plate").exists()
    assert "Built Plate (2)" in said
    parts = json.loads((root / "project.json").read_text(encoding="utf-8"))["parts"]
    assert parts["Plate"]["file"] == str(sldprt) and parts["Plate"]["steps"]
    assert parts["Plate (2)"]["info"] == {"kind": "script"}


def test_cad_build_cannot_reuse_a_script_parts_name(tmp_path):
    r = rig(tmp_path)
    r.build("Plate")
    said = r.cad.run("cad_build", {"action": "new_part", "name": "Plate"})
    assert "already has a part called Plate" in said
    parts = json.loads((tmp_path / "Jarvis CAD" / "Rover" / "project.json").read_text(encoding="utf-8"))["parts"]
    assert parts["Plate"]["info"] == {"kind": "script"}
