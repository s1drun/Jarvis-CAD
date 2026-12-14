import json

import pytest

from jarvis.cad.geometry import CadError
from jarvis.cad.project import Project, clean_name


def test_start_makes_the_folder_then_versions(tmp_path):
    a = Project.start(tmp_path, "Gearbox")
    b = Project.start(tmp_path, "Gearbox")
    c = Project.start(tmp_path, "Gearbox")
    assert [p.folder.name for p in (a, b, c)] == ["Gearbox", "Gearbox v2", "Gearbox v3"]
    assert all(p.folder.is_dir() for p in (a, b, c)) and c.name == "Gearbox"
    # files carry the version: SolidWorks can't have two documents with the same title open (live 2026-12-08)
    assert b.part_path("Plate").name == "Gearbox v2 - Plate.SLDPRT" and b.assembly_path().name == "Gearbox v2.SLDASM"


def test_part_names_are_cleaned_and_unique(tmp_path):
    p = Project.start(tmp_path, "Gearbox")
    first = p.part_path("Big gear: 45T?")
    assert first.name == "Gearbox - Big gear 45T.SLDPRT"
    p.add_part("Big gear: 45T?", [{"action": "new_part"}], {}, first)
    assert p.part_path("Big gear: 45T?").name == "Gearbox - Big gear 45T (2).SLDPRT"
    assert p.assembly_path().name == "Gearbox.SLDASM" and p.stl_path("Big gear").name == "Big gear.stl"


def test_a_name_with_nothing_left_is_refused():
    with pytest.raises(CadError, match="call"):
        clean_name("???")


def test_project_json_round_trip(tmp_path):
    p = Project.start(tmp_path, "Gearbox")
    f = p.part_path("Plate")
    p.add_part("Plate", [{"action": "new_part", "name": "Plate"}], {"kind": "plate"}, f)
    p.add_part("625 bearing", [], {"kind": "bearing"}, p.part_path("625 bearing"), standard=True)
    p.set_assembly([{"action": "new_assembly"}])
    p.save()
    data = json.loads((p.folder / "project.json").read_text(encoding="utf-8"))
    assert data["name"] == "Gearbox" and list(data["parts"]) == ["Plate", "625 bearing"]
    q = Project.load(p.folder)
    assert q.parts() == p.parts() and q.assembly_steps() == [{"action": "new_assembly"}]
    assert q.parts()["625 bearing"]["standard"] is True and q.parts()["Plate"]["file"] == str(f)
