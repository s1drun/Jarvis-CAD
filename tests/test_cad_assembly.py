import json

from fake_cad import FakeApp, FakeAssembly
from jarvis.tools.cad import Cad

PLATE = [{"action": "new_part", "name": "Plate"},
         {"action": "sketch_rectangle", "plane": "top", "width": 80, "height": 40},
         {"action": "extrude", "depth": 5}]
WHEEL = [{"action": "new_part", "name": "Wheel"}, {"action": "sketch_circle", "diameter": 30},
         {"action": "extrude", "depth": 5}]


def project(tmp_path, clashes=()):
    app = FakeApp(None)
    app.asm = FakeAssembly(clashes=clashes)
    c = Cad(connect=lambda: app, save_dir=lambda: tmp_path / "Jarvis CAD")
    c.run("cad_build", {"action": "new_project", "name": "Gearbox"})
    c.run("cad_build", {"steps": PLATE})
    c.run("cad_build", {"steps": WHEEL})
    return c, app


def assemble(c, *steps):
    return c.run("cad_assembly", {"steps": list(steps)})


def test_assembly_needs_a_project(tmp_path):
    c = Cad(connect=lambda: FakeApp(None), save_dir=lambda: tmp_path)
    assert c.run("cad_assembly", {"action": "new_assembly"}) == "Start a project first, sir, with new_project."


def test_first_place_must_be_fixed(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Wheel", "turns": True})
    assert "The first part placed stays fixed, sir: put the frame in first." in said
    assert not any(k[0] == "turn_on_axis" for k in app.asm.calls)


def test_place_unknown_part_lists_the_parts(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Gear"})
    assert "The project Gearbox has no part called Gear, sir. Its parts: Plate, Wheel." in said


def test_fixed_and_turning_parts_are_placed_in_metres(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate", "at": [0, 0, 0]},
                    {"action": "place", "part": "Wheel", "at": [20, 6, 0], "turns": True})
    assert said == ("Started an assembly, sir. Placed Plate at 0, 0, 0 mm, fixed, sir. Placed Wheel at 20, 6, 0 mm "
                    "on an axis; it turns, sir. All 3 steps are done, sir.")
    calls = [k for k in app.asm.calls if k[0] in ("fix", "turn_on_axis")]
    assert calls == [("fix", "Gearbox - Plate-1", (0.0, 0.0, 0.0), False),
                     ("turn_on_axis", "Gearbox - Wheel-1", (0.02, 0.006, 0.0), False)]


def test_a_part_placed_twice_is_named_with_a_number(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Wheel", "at": [20, 6, 0], "turns": True},
                    {"action": "place", "part": "Wheel", "at": [20, 12, 0], "turns": True},
                    {"action": "on_shaft", "part": "Wheel 2", "shaft": "Wheel"})
    assert "Placed Wheel 2 at 20, 12, 0 mm" in said and "Wheel 2 now turns with Wheel, sir." in said
    assert ("turn_together", "Gearbox - Wheel-2", "Gearbox - Wheel-1") in app.asm.calls


def test_on_shaft_needs_the_same_axis(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Wheel", "at": [20, 6, 0], "turns": True},
                    {"action": "place", "part": "Wheel", "at": [-20, 6, 0], "turns": True},
                    {"action": "on_shaft", "part": "Wheel 2", "shaft": "Wheel"})
    assert ("Wheel 2 isn't on Wheel's axis, sir; place it at the same x and z (20, 0 mm) to turn with it."
            in said)
    assert not any(k[0] == "turn_together" for k in app.asm.calls)


def test_standard_bearing_is_built_once_and_placed(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "standard", "kind": "bearing", "name": "625", "at": [20, 5, 0]},
                    {"action": "standard", "kind": "bearing", "name": "625", "at": [-20, 5, 0]})
    assert said.endswith("All 4 steps are done, sir.")
    parts = c.project.parts()
    assert parts["625 bearing"]["standard"] is True
    assert sum(1 for p in app.made if p.calls and p.calls[0][0] == "sketch") == 3  # plate, wheel, ONE bearing
    ring = [k for k in app.made[2].calls if k[0] == "sketch"][0][2]
    assert ("circle", (0.0, 0.0), 8.0) in ring and ("circle", (0.0, 0.0), 2.5) in ring  # 16 outside, 5 bore
    assert [k[1] for k in app.asm.calls if k[0] == "insert"] == ["Gearbox - Plate", "Gearbox - 625 bearing",
                                                                 "Gearbox - 625 bearing"]


def test_standard_motor_stand_in(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "standard", "kind": "motor", "name": "nema17", "at": [0, -5, 0]})
    assert said.endswith("All 3 steps are done, sir.") and "NEMA 17 motor" in c.project.parts()


def test_check_reports_clashes_in_mm3(tmp_path):
    c, app = project(tmp_path, clashes=[("Gearbox - Plate-1", "Gearbox - Wheel-1", 7.465e-7)])
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"}, {"action": "check"})
    assert "Plate and Wheel overlap by 746.5 mm³" in said
    c2, app2 = project(tmp_path / "b")
    assert "No clashes, sir." in assemble(c2, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                                          {"action": "check"})


def test_save_and_export_stl_skips_stand_ins(tmp_path):
    c, app = project(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "standard", "kind": "bearing", "name": "625", "at": [20, 5, 0]},
                    {"action": "save"}, {"action": "export_stl"})
    folder = tmp_path / "Jarvis CAD" / "Gearbox"
    assert ("save_as", str(folder / "Gearbox.SLDASM")) in app.asm.calls
    assert "Exported 2 STL files to Gearbox, sir." in said
    exported = [k[1] for p in app.made for k in p.calls if k[0] == "export"]
    assert exported == [str(folder / "Plate.stl"), str(folder / "Wheel.stl")]
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    assert [s["action"] for s in data["assembly"]] == ["new_assembly", "place", "standard"]


def test_a_failed_step_stops_the_assembly(tmp_path):
    c, app = project(tmp_path)
    app.asm.fail = {"turn_on_axis": "SolidWorks couldn't line up Gearbox - Wheel-1 that way, sir."}
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Wheel", "turns": True}, {"action": "check"})
    assert said.endswith("Step 3 (place) didn't work: SolidWorks couldn't line up Gearbox - Wheel-1 that way, sir. "
                         "I took Wheel out again. I stopped there; 2 of 4 steps are done.")
    # final review: the half-mated component used to stay in the assembly; it is taken out with its mates
    assert ("remove", "Gearbox - Wheel-1") in app.asm.calls


def gear_part(name, teeth, module=None):
    shape = {"type": "gear", "teeth": teeth, "center": [0, 0], "bore": 5}
    if module is not None:
        shape["module"] = module
    return [{"action": "new_part", "name": name}, {"action": "sketch", "plane": "top", "shapes": [shape]},
            {"action": "extrude", "depth": 6}]


def gearbox(tmp_path):
    c, app = project(tmp_path)
    c.run("cad_build", {"steps": gear_part("Gear 15", 15)})
    c.run("cad_build", {"steps": gear_part("Gear 45", 45)})
    c.run("cad_build", {"steps": gear_part("Big gear", 30, module=2)})
    return c, app


def test_mesh_uses_the_recorded_teeth(tmp_path):
    c, app = gearbox(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                    {"action": "place", "part": "Gear 45", "at": [45, 5, 0], "turns": True},
                    {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Gear 45"})
    assert "Gear 15 and Gear 45 mesh, 3 to 1, sir." in said and said.endswith("All 5 steps are done, sir.")
    assert ("gear_mate", "Gearbox - Gear 15-1", "Gearbox - Gear 45-1", 15, 45) in app.asm.calls


def test_mesh_says_a_ratio_that_is_not_whole():
    from jarvis.tools.cad_assembly import _ratio
    assert _ratio(15, 40) == "8 to 3" and _ratio(45, 15) == "1 to 3"


def test_mesh_checks_the_centre_distance(tmp_path):
    c, app = gearbox(tmp_path)
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                    {"action": "place", "part": "Gear 45", "at": [40, 5, 0], "turns": True},
                    {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Gear 45"})
    assert ("Gear 15 and Gear 45 are 40 mm apart, sir; they mesh at 45 mm (cad_calc gear_pair). Place them that "
            "far apart.") in said
    assert not any(k[0] == "gear_mate" for k in app.asm.calls)


def test_mesh_refuses_non_gears_and_different_modules(tmp_path):
    c, app = gearbox(tmp_path)
    base = [{"action": "new_assembly"}, {"action": "place", "part": "Plate"},
            {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
            {"action": "place", "part": "Wheel", "at": [45, 5, 0], "turns": True},
            {"action": "place", "part": "Big gear", "at": [0, 5, 41.25], "turns": True}]
    said = assemble(c, *base, {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Wheel"})
    assert "Wheel isn't a gear I built, sir; only parts made with the gear shape mesh." in said
    said = assemble(c, *base, {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Big gear"})
    assert ("Gear 15 and Big gear have different modules, 1.5 and 2 mm, sir; gears only mesh with the same "
            "module.") in said
    assert not any(k[0] == "gear_mate" for k in app.asm.calls)


def test_new_assembly_closes_the_saved_parts_and_a_stand_in_closes_once_built(tmp_path):
    c, app = project(tmp_path)
    assert app.closed() == ["Part1"]  # Plate, when Wheel started
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "standard", "kind": "bearing", "name": "625", "at": [20, 5, 0]})
    assert said.endswith("All 3 steps are done, sir.")
    assert app.closed() == ["Part1", "Part2", "Part3"]  # Wheel at new_assembly, the bearing once saved
    assert app.part is app.asm


def test_export_stl_opens_and_closes_each_part(tmp_path):
    c, app = project(tmp_path)
    assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"}, {"action": "save"})
    before = len(app.closed())
    said = assemble(c, {"action": "export_stl"})
    assert "Exported 2 STL files" in said
    assert app.closed()[before:] == ["Part1", "Part2"] and app.part is app.asm
    kinds = [k[0] if isinstance(k, tuple) else k for k in app.calls]
    assert kinds[-5:] == ["open_part", "close", "open_part", "close", "assembly"]


def test_mesh_refuses_a_part_with_two_gears(tmp_path):
    # final review: a compound gear meshed with its first gear's teeth, whichever was meant
    c, app = project(tmp_path)
    c.run("cad_build", {"steps": gear_part("Cluster", 40) + [
        {"action": "sketch", "plane": "top face", "shapes": [{"type": "gear", "teeth": 15, "center": [0, 0]}]},
        {"action": "extrude", "depth": 6}]})
    c.run("cad_build", {"steps": gear_part("Gear 15", 15)})
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                    {"action": "place", "part": "Cluster", "at": [41.25, 5, 0], "turns": True},
                    {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Cluster"})
    assert ("Cluster has 2 gears, sir (40 and 15 teeth); I only mesh a part with one gear. Build each gear as its "
            "own part and join them with on_shaft.") in said
    assert not any(k[0] == "gear_mate" for k in app.asm.calls)


def test_an_undone_gear_is_forgotten(tmp_path):
    c, app = project(tmp_path)
    c.run("cad_build", {"steps": [
        {"action": "new_part", "name": "Odd"},
        {"action": "sketch", "plane": "top", "shapes": [{"type": "gear", "teeth": 40, "center": [0, 0]}]},
        {"action": "undo"},
        {"action": "sketch", "plane": "top", "shapes": [{"type": "gear", "teeth": 15, "center": [0, 0]}]},
        {"action": "extrude", "depth": 6}]})
    c.run("cad_build", {"steps": gear_part("Gear 15", 15)})
    said = assemble(c, {"action": "new_assembly"}, {"action": "place", "part": "Plate"},
                    {"action": "place", "part": "Gear 15", "at": [0, 5, 0], "turns": True},
                    {"action": "place", "part": "Odd", "at": [22.5, 5, 0], "turns": True},
                    {"action": "mesh", "gear_a": "Gear 15", "gear_b": "Odd"})
    assert "Gear 15 and Odd mesh, 1 to 1, sir." in said
