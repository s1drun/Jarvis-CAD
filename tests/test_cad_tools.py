import json
import math

import pytest

from fake_cad import FakeApp, FakePart
from jarvis.cad import solidworks
from jarvis.cad.geometry import CadError
from jarvis.tools.cad import MAX_HOLES, Cad
from jarvis.tools.outcome import Changed

BOX = ((-0.05, 0.0, -0.03), (0.05, 0.02, 0.03))  # 100 x 20 x 60 mm, Y up


def cad(part=None, **kw):
    app = FakeApp(part)
    return Cad(connect=lambda: app, **kw), app


def build(c, **args):
    return c.run("cad_build", args)


def test_without_pywin32_every_tool_says_the_one_line(monkeypatch):
    monkeypatch.setattr(solidworks, "connect", lambda: (_ for _ in ()).throw(CadError(solidworks.PYWIN32_MISSING)))
    c = Cad(connect=solidworks.connect)
    for name in ("cad_status", "cad_build", "cad_export"):
        assert c.run(name, {"action": "extrude", "format": "step"}) == (
            "SolidWorks control needs the pywin32 package, sir: run setup again after installing it.")


def test_default_connector_without_pywin32_is_the_same_line():
    # pywin32 is not installed in the test environment
    try:
        import win32com  # noqa: F401
        pytest.skip("pywin32 is installed here")
    except ImportError:
        pass
    assert "pywin32" in Cad().run("cad_status", {})


def test_solidworks_not_running_and_no_part_open():
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    assert "isn't running" in Cad(connect=not_running).run("cad_status", {})
    c, _ = cad(None)
    assert c.run("cad_status", {}) == "SolidWorks is open with no document, sir. A build starts a new part itself."


def test_not_running_is_told_apart_from_open_with_no_document():
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    c = Cad(connect=not_running)
    assert c.run("cad_status", {}) == "SolidWorks isn't running, sir. Open it and I'll carry on."
    assert build(c, action="extrude", depth=5) == "SolidWorks isn't running, sir. Open it and I'll carry on."


def test_a_build_step_with_nothing_open_starts_a_new_part_itself():
    c, app = cad(None)
    out = build(c, action="sketch_rectangle", plane="top", width=40, height=20)
    assert app.calls == ["new_part"]
    assert out == "Started a new part, sir. Sketched a 40 by 20 mm rectangle on the top plane (Sketch1), sir."
    assert isinstance(out, Changed)


def test_a_batch_with_nothing_open_and_no_new_part_starts_one():
    c, app = cad(None)
    out = build(c, steps=[{"action": "sketch_rectangle", "plane": "top", "width": 40, "height": 20},
                          {"action": "extrude", "depth": 8}])
    assert app.calls == ["new_part"]
    assert out == ("Started a new part, sir. Sketched a 40 by 20 mm rectangle on the top plane (Sketch1), sir. "
                   "Extruded 8 mm, sir. All 2 steps are built, sir.")


def test_undo_or_save_with_nothing_open_starts_nothing():
    c, app = cad(None)
    assert build(c, action="undo") == "SolidWorks is open with no document, sir."
    assert build(c, action="material", name="ABS") == "SolidWorks is open with no document, sir."
    assert app.calls == []


def test_in_a_project_nothing_open_asks_for_the_named_part(tmp_path):
    c, app = cad(None, save_dir=lambda: tmp_path)
    build(c, action="new_project", name="Gearbox")
    assert build(c, action="extrude", depth=5) == (
        "SolidWorks is open with no document, sir. In a project, start the part with new_part and its name.")
    assert "new_part" not in app.calls


def test_an_unexpected_com_error_is_a_sentence():
    class Boom(FakePart):
        def extrude(self, depth, both=False):
            raise RuntimeError("com_error -2147352567")
    c, _ = cad(Boom())
    assert build(c, action="extrude", depth=5) == "SolidWorks didn't accept that, sir."


def test_only_parts_are_built_in():
    c, _ = cad(FakePart(title="Asm1", kind="assembly"))
    assert build(c, action="extrude", depth=5) == "The open document is an assembly, sir; I only build in parts."
    c, _ = cad(FakePart(title="D1", kind="drawing"))
    assert "a drawing, sir" in build(c, action="extrude", depth=5)


def test_new_part_needs_no_open_document():
    c, app = cad(None)
    assert build(c, action="new_part") == "Started a new part, sir."
    assert app.calls == ["new_part"]


def test_sketch_rectangle_converts_mm_to_metres():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="sketch_rectangle", plane="top", width=100, height=60) == (
        "Sketched a 100 by 60 mm rectangle on the top plane (Sketch1), sir.")
    ((kind, on, pieces, _),) = p.calls
    assert (kind, on) == ("sketch", "top") and len(pieces) == 4
    assert {pc[1] for pc in pieces} == {(-50.0, -30.0), (50.0, -30.0), (50.0, 30.0), (-50.0, 30.0)}


def test_sketch_rectangle_on_a_face_with_a_centre():
    p = FakePart()
    c, _ = cad(p)
    out = build(c, action="sketch_rectangle", plane="the top face", width="20 mm", height=10, x=5, y=-5)
    assert out == "Sketched a 20 by 10 mm rectangle on the top face (Sketch1), sir."
    assert p.calls[0][1] == "top face"
    assert {pc[1] for pc in p.calls[0][2]} == {(-5.0, -10.0), (15.0, -10.0), (15.0, 0.0), (-5.0, 0.0)}


def test_a_face_given_as_face_is_where_the_sketch_goes():
    # live 2026-12-10: Claude wrote "face": "top face" for a rib's line; it was ignored and the line went on the
    # top plane, the box's floor
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="sketch", face="top face", shapes=[{"type": "circle", "diameter": 8}]).startswith(
        "Sketched 1 shape on the top face")
    assert p.calls[0][1] == "top face"
    assert "on the front plane" in build(c, action="sketch", face="top face", plane="front",
                                         shapes=[{"type": "circle", "diameter": 8}])  # plane wins when both


def test_sketch_circle_and_plane_default():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="sketch_circle", diameter=8.4, x=35, y=15, plane=None) == (
        "Sketched a 8.4 mm circle on the top plane (Sketch1), sir.")
    assert p.calls == [("sketch", "top", [("circle", (35.0, 15.0), 4.2)], None)]


def test_extrude_one_way_and_both_ways():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="extrude", depth=20) == "Extruded 20 mm, sir."
    assert build(c, action="extrude", depth=20, direction="both") == "Extruded 20 mm both ways, sir."
    assert p.calls == [("extrude", 0.02, False), ("extrude", 0.02, True)]


def test_extrude_through_is_explained_not_guessed():
    p = FakePart()
    c, _ = cad(p)
    assert "for cuts" in build(c, action="extrude", direction="through")
    assert p.calls == []


def test_cut_blind_and_through():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="cut", depth=5) == "Cut 5 mm deep, sir."
    assert build(c, action="cut", through=True) == "Cut through everything, sir."
    assert build(c, action="cut", direction="through") == "Cut through everything, sir."
    assert p.calls == [("cut", 0.005), ("cut", None), ("cut", None)]


def test_hole_is_circles_plus_a_cut_and_is_one_undo_unit():
    p = FakePart()
    c, _ = cad(p)
    spots = [[35, 15], {"x": -35, "y": 15}, [35, -15], [-35, -15]]
    assert build(c, action="hole", diameter=8.4, positions=spots, through=True) == (
        "Cut 4 holes of 8.4 mm, through, sir.")
    assert p.calls[0] == ("sketch", "top face", [("circle", (35.0, 15.0), 4.2), ("circle", (-35.0, 15.0), 4.2),
                                                 ("circle", (35.0, -15.0), 4.2), ("circle", (-35.0, -15.0), 4.2)], None)
    assert p.calls[1] == ("cut", None)
    assert build(c, action="undo") == "Undid the holes, sir."
    assert p.calls[-1] == ("delete", ["Sketch1", "Cut-Extrude1"])  # the sketch and the cut together


def test_hole_with_a_depth_and_a_non_standard_size_warns():
    p = FakePart()
    c, _ = cad(p)
    out = build(c, action="hole", diameter=8.7, positions=[[0, 0]], depth=10)
    assert out.startswith("Cut 1 hole of 8.7 mm, 10 mm deep, sir.") and "M8 clearance is 8.4 mm" in out
    assert p.calls[1] == ("cut", 0.01)


def test_a_hole_that_fails_to_cut_takes_its_sketch_back():
    p = FakePart(fail={"cut": "SolidWorks wouldn't cut that, sir."})
    c, _ = cad(p)
    assert build(c, action="hole", diameter=8, positions=[[0, 0]], through=True) == "SolidWorks wouldn't cut that, sir."
    assert p.calls[-1] == ("delete", ["Sketch1"]) and p.feature_names() == []


def test_hole_needs_positions():
    c, _ = cad(FakePart())
    assert "Where should the holes go" in build(c, action="hole", diameter=8, through=True)
    assert "Where should the holes go" in build(c, action="hole", diameter=8, positions=[], through=True)
    assert "read those hole positions" in build(c, action="hole", diameter=8, positions=[[1]], through=True)


def test_fillet_vertical_edges_counts_them_and_skips_seams():
    p = FakePart(box=BOX, holes=[(0.0084, 0.035, 0.015)])
    c, _ = cad(p)
    assert build(c, action="fillet", radius=3, edges="all vertical edges") == (
        "Rounded 4 edges with a 3 mm radius, sir.")
    assert p.calls == [("fillet", 0.003, 4)]


def test_fillet_defaults_to_all_edges_and_chamfer_takes_top_edges():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    assert "12 edges" in build(c, action="fillet", radius=1)
    assert build(c, action="chamfer", distance=2, edges="top edges") == "Chamfered 4 edges by 2 mm, sir."
    assert p.calls == [("fillet", 0.001, 12), ("chamfer", 0.002, 4)]


def test_an_edge_description_it_cannot_do_says_what_it_can():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    out = build(c, action="fillet", radius=1, edges="the edges near the hole")
    assert "vertical edges, top edges and bottom edges" in out and p.calls == []


def test_fillet_before_any_solid_says_so():
    c, _ = cad(FakePart(box=None))
    assert "no solid" in build(c, action="fillet", radius=1, edges="all")


def test_shell_with_any_side_open():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    assert build(c, action="shell", thickness=2, open_face="top") == "Shelled to a 2 mm wall with the top open, sir."
    assert build(c, action="shell", thickness=2, open_face="bottom face").endswith("the bottom open, sir.")
    assert build(c, action="shell", thickness=2, open_face="left").endswith("the left open, sir.")
    assert "top, bottom, front, back, left or right" in build(c, action="shell", thickness=2, open_face="inside")
    assert p.calls == [("shell", 0.002, "top"), ("shell", 0.002, "bottom"), ("shell", 0.002, "left")]


def test_undo_deletes_what_each_step_made_newest_first():
    # Live 2026-12-08: one sketch took 3 of SolidWorks' undo steps, so undo deletes features rather than counting.
    p = FakePart(features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="sketch_rectangle", width=10, height=10)
    build(c, action="extrude", depth=5)
    assert build(c, action="undo") == "Undid the extrusion, sir."
    assert build(c, action="undo") == "Undid the rectangle, sir."
    assert [x for x in p.calls if x[0] == "delete"] == [("delete", ["Boss-Extrude2"]), ("delete", ["Sketch1"])]
    assert build(c, action="undo") == "Undid the last step, sir."  # nothing of Jarvis's left: the newest feature
    assert p.calls[-1] == ("delete", ["Boss-Extrude1"]) and p.feature_names() == []
    assert build(c, action="undo") == "There's nothing to undo, sir."


@pytest.mark.parametrize("args, fragment", [
    ({"action": "extrude", "depth": 0}, "more than zero"),
    ({"action": "extrude", "depth": -5}, "more than zero"),
    ({"action": "extrude", "depth": "lots"}, "couldn't read"),
    ({"action": "extrude", "depth": 99999}, "more than I'll build"),
    ({"action": "extrude", "depth": True}, "needs to be a number"),
    ({"action": "extrude"}, "How big is the depth"),
    ({"action": "extrude", "depth": float("nan")}, "real number"),
    ({"action": "sketch_rectangle", "width": 10}, "How big is the height"),
    ({"action": "fillet", "radius": 0}, "more than zero"),
    ({"action": "weld"}, "I can do these steps"),
    ({"action": None}, "I can do these steps"),
])
def test_bad_numbers_never_reach_solidworks(args, fragment):
    p = FakePart(box=BOX)
    c, _ = cad(p)
    assert fragment in build(c, **args)
    assert p.calls == []


def test_a_plane_it_does_not_know():
    c, _ = cad(FakePart())
    assert "front, top or right plane" in build(c, action="sketch_circle", diameter=5, plane="diagonal")


def test_status_describes_the_part_for_critique():
    p = FakePart(box=BOX, holes=[(0.0084, 0.035, 0.015), (0.0087, -0.049, 0.0)],
                 features=[("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")], material="1060 Alloy",
                 mass={"mass": 0.54, "volume": 2e-4, "surface_area": 0.02, "centre_of_mass": (0.0, 0.01, 0.0)})
    c, _ = cad(p)
    info = json.loads(c.run("cad_status", {}))
    assert info["name"] == "Bracket" and info["type"] == "part" and info["units"] == "mm"
    assert info["features"][1] == {"name": "Boss-Extrude1", "type": "Extrusion"}
    assert info["size_mm"] == {"x": 100.0, "y": 20.0, "z": 60.0}
    assert info["bounding_box_mm"]["min"] == [-50.0, 0.0, -30.0]
    assert info["mass_kg"] == 0.54 and info["volume_mm3"] == 200000.0 and info["material"] == "1060 Alloy"
    assert [h["diameter_mm"] for h in info["holes"]] == [8.4, 8.7]
    assert info["holes"][0]["remark"] == "" and "not a standard" in info["holes"][1]["remark"]
    assert "No simulation" in info["not_measured"]


def test_status_of_an_empty_part_and_an_assembly():
    c, _ = cad(FakePart(title="Part1"))
    assert "no solid yet" in json.loads(c.run("cad_status", {}))["note"]
    c, _ = cad(FakePart(title="Asm1", kind="assembly"))
    info = json.loads(c.run("cad_status", {}))
    assert info["type"] == "assembly" and "size_mm" not in info


def test_export_file_returns_the_path_written_and_never_overwrites(tmp_path):
    p = FakePart(path=str(tmp_path / "Bracket.SLDPRT"), box=BOX)
    c, _ = cad(p)
    assert c.export_file(p, ".step") == str(tmp_path / "Bracket.step")
    (tmp_path / "Bracket.step").write_text("x")
    assert c.export_file(p, ".step") == str(tmp_path / "Bracket (2).step")
    with pytest.raises(CadError, match="Save the file first"):
        c.export_file(FakePart(path=""), ".step")


def test_export_step_exports_the_open_document_next_to_its_file(tmp_path):
    p = FakePart(title="Rover - Plate.SLDPRT", path=str(tmp_path / "Rover - Plate.SLDPRT"), box=BOX)

    class App(FakeApp):
        def document(self, title):
            return p if title == "Rover - Plate.SLDPRT" else None

    app = App(None)
    c = Cad(connect=lambda: app, desktop_live=lambda: True)
    assert c.export_step(tmp_path / "Rover - Plate.SLDPRT") == tmp_path / "Rover - Plate.step"
    assert p.calls[-1] == ("export", str(tmp_path / "Rover - Plate.step"))
    with pytest.raises(CadError, match="hasn't got Other.SLDPRT open"):
        c.export_step(tmp_path / "Other.SLDPRT")


def test_export_goes_next_to_the_file_and_never_overwrites(tmp_path):
    p = FakePart(path=str(tmp_path / "Bracket.SLDPRT"), box=BOX)
    c, _ = cad(p)
    assert c.run("cad_export", {"format": "step"}) == "Exported Bracket.step next to the file, sir."
    (tmp_path / "Bracket.step").write_text("x")
    (tmp_path / "Bracket (2).step").write_text("x")
    assert c.run("cad_export", {"format": "STEP"}) == "Exported Bracket (3).step next to the file, sir."
    assert p.calls[0] == ("export", str(tmp_path / "Bracket.step"))
    assert p.calls[1] == ("export", str(tmp_path / "Bracket (3).step"))


def test_export_rules():
    c, _ = cad(FakePart(path="C:/p/a.SLDPRT"))
    assert "STEP, STL" in c.run("cad_export", {"format": "dwg"})
    assert "for a drawing" in c.run("cad_export", {"format": "pdf"})
    c, _ = cad(FakePart(path=""))
    assert "Save the file first" in c.run("cad_export", {"format": "stl"})
    c, _ = cad(FakePart(title="D1", kind="drawing", path="C:/p/d.SLDDRW"))
    assert c.run("cad_export", {"format": "pdf"}) == "Exported d.pdf next to the file, sir."
    assert "export that to PDF" in c.run("cad_export", {"format": "step"})
    c, _ = cad(FakePart(title="A", kind="assembly", path="C:/p/a.SLDASM"))
    assert "not as STL" in c.run("cad_export", {"format": "stl"})


# --- the new building blocks ------------------------------------------------------------------------


def test_a_batch_of_steps_builds_in_order_and_says_so_once():
    c, app = cad(None)
    said = build(c, steps=[{"action": "new_part"},
                           {"action": "sketch", "plane": "top", "shapes": [{"type": "circle", "diameter": 100}]},
                           {"action": "extrude", "depth": 8}])
    assert said == "Started a new part, sir. Sketched 1 shape on the top plane (Sketch1), sir. Extruded 8 mm, sir. " \
                   "All 3 steps are built, sir."
    assert [x[0] for x in app.part.calls] == ["sketch", "extrude"]


def test_a_batch_stops_at_the_first_step_that_fails():
    p = FakePart(fail={"extrude": "SolidWorks wouldn't extrude that, sir."})
    c, _ = cad(p)
    said = build(c, steps=[{"action": "sketch_circle", "diameter": 10},
                           {"action": "extrude", "depth": 5},
                           {"action": "fillet", "radius": 1}])
    assert said.endswith("Step 2 (extrude) didn't work: SolidWorks wouldn't extrude that, sir. "
                         "I stopped there; 1 of 3 steps are built.")
    assert [x[0] for x in p.calls] == ["sketch", "extrude"]  # the fillet never ran


def test_a_bad_number_in_a_batch_stops_before_solidworks_sees_it():
    p = FakePart()
    c, _ = cad(p)
    said = build(c, steps=[{"action": "extrude", "depth": -1}])
    assert said.startswith("Step 1 (extrude) didn't work:") and "nothing of it is built" in said
    assert p.calls == []


def test_batch_shape_limits():
    c, _ = cad(FakePart())
    assert "couldn't read those steps" in build(c, steps=["extrude"])
    assert "more than 80 steps" in build(c, steps=[{"action": "undo"}] * 81)


def test_undo_after_a_batch_takes_back_the_last_step_only():
    p = FakePart()
    c, _ = cad(p)
    build(c, steps=[{"action": "sketch_circle", "diameter": 10}, {"action": "extrude", "depth": 5}])
    assert build(c, action="undo") == "Undid the extrusion, sir."
    assert p.feature_names() == ["Sketch1"]


def test_sketch_shapes_with_copies_around_a_centre():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    said = build(c, action="sketch", plane="top face", near=[0, 20, 0], shapes=[
        {"type": "circle", "diameter": 4, "center": [40, 0], "copies": {"count": 4, "around": [0, 0]}}])
    assert said == "Sketched 1 shape on the top face (Sketch1), sir."
    ((kind, on, pieces, near),) = p.calls
    assert (kind, on, near) == ("sketch", "top face", (0.0, 0.02, 0.0))
    assert sorted(pc[1] for pc in pieces) == [(-40.0, 0.0), (0.0, -40.0), (0.0, 40.0), (40.0, 0.0)]
    assert {pc[2] for pc in pieces} == {2.0}


def test_sketch_outline_with_an_arc_and_a_centerline():
    p = FakePart()
    c, _ = cad(p)
    build(c, action="sketch", plane="front", shapes=[
        {"type": "outline", "points": [[0, 0], [20, 0], {"to": [20, 40], "through": [30, 20]}, [0, 40]]},
        {"type": "centerline", "from": [0, -10], "to": [0, 50]}])
    pieces = p.calls[0][2]
    assert ("arc", (20.0, 0.0), (20.0, 40.0), (30.0, 20.0)) in pieces
    assert pieces[-1] == ("axis", (0.0, -10.0), (0.0, 50.0))
    assert sum(1 for pc in pieces if pc[0] == "line") == 3  # closed back to the start


def test_a_sketch_without_shapes_asks_for_them():
    p = FakePart()
    c, _ = cad(p)
    assert "shape" in build(c, action="sketch", plane="top")
    assert p.calls == []


def test_revolve_all_the_way_or_part_way_or_as_a_cut():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="revolve") == "Revolved the sketch all the way round, sir."
    assert build(c, action="revolve", angle=90) == "Revolved the sketch 90 degrees, sir."
    assert build(c, action="revolve", angle=360, cut=True) == "Cut the sketch all the way round, sir."
    assert p.calls == [("revolve", round(2 * math.pi, 6), False), ("revolve", round(math.pi / 2, 6), False),
                       ("revolve", round(2 * math.pi, 6), True)]
    assert "at most 360" in build(c, action="revolve", angle=400)


def test_extrude_and_cut_reverse():
    p = FakePart()
    c, _ = cad(p)
    build(c, action="extrude", depth=5, reverse=True)
    build(c, action="cut", depth=2, reverse="true")
    assert p.calls == [("extrude", 0.005, False, "reverse"), ("cut", 0.002, "reverse")]


def test_an_offset_plane_and_sketching_on_it():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="plane", plane="top", offset=30) == "Made Plane1, 30 mm from the top plane, sir."
    assert build(c, action="plane", plane="top", offset=-20) == "Made Plane2, 20 mm from the top plane, on the other side, sir."
    assert build(c, action="plane", plane="top", offset=0) == (
        "The top plane itself is at 0 mm, sir; the next sketch goes on it.")
    assert build(c, action="sketch_circle", plane="Plane1", diameter=10) == "Sketched a 10 mm circle on Plane1 (Sketch1), sir."
    assert build(c, action="plane", plane="Plane1", offset=5) == "Made Plane3, 5 mm from Plane1, sir."
    assert p.calls[:2] == [("plane", "top", 0.03), ("plane", "top", -0.02)]
    assert p.calls[2][1] == "Plane1"
    assert json.loads(c.run("cad_status", {}))["planes_made"] == ["Plane1", "Plane2", "Plane3"]


def test_set_dimension_in_mm_or_degrees_by_the_names_status_lists():
    p = FakePart(dims=[("D1@Boss-Extrude1", 0.02, False), ("D1@Revolve1", math.pi, True)])
    c, _ = cad(p)
    assert json.loads(c.run("cad_status", {}))["dimensions"] == {"D1@Boss-Extrude1": "20 mm", "D1@Revolve1": "180 deg"}
    assert build(c, action="set_dimension", name="D1@Boss-Extrude1", value=35) == "Set D1@Boss-Extrude1 to 35 mm, sir."
    assert build(c, action="set_dimension", name="D1@Revolve1", value=90) == "Set D1@Revolve1 to 90 degrees, sir."
    assert p.calls == [("set_dimension", "D1@Boss-Extrude1", 0.035),
                       ("set_dimension", "D1@Revolve1", round(math.pi / 2, 9))]
    assert "no dimension called D7@Sketch9" in build(c, action="set_dimension", name="D7@Sketch9", value=3)


def test_material_is_set_by_its_library_name():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="material", name="ABS") == "The part is ABS now, sir."
    assert p.calls == [("set_material", "ABS")]
    assert build(c, action="material") == "Which material, sir?"


def test_save_goes_to_documents_jarvis_cad_and_never_overwrites(tmp_path):
    p = FakePart()
    c, _ = cad(p, save_dir=lambda: tmp_path / "Jarvis CAD")
    assert build(c, action="save", name="Wall clock") == "Saved it as Wall clock.SLDPRT in Documents, Jarvis CAD, sir."
    (tmp_path / "Jarvis CAD" / "Wall clock.SLDPRT").write_text("x")
    assert build(c, action="save", name="Wall clock").startswith("Saved it as Wall clock (2).SLDPRT")
    assert p.calls[-1] == ("save_as", str(tmp_path / "Jarvis CAD" / "Wall clock (2).SLDPRT"))
    assert build(c, action="save", name="../../") == "What should I call the file, sir?"


# --- projects -------------------------------------------------------------------------------------------------


def project_cad(tmp_path, part=None):
    return cad(part, save_dir=lambda: tmp_path / "Jarvis CAD")


PLATE = [{"action": "new_part", "name": "Plate"},
         {"action": "sketch_rectangle", "plane": "top", "width": 80, "height": 40},
         {"action": "extrude", "depth": 5}]


def test_new_project_then_named_parts_are_saved_in_it(tmp_path):
    c, app = project_cad(tmp_path)
    assert build(c, action="new_project", name="Gearbox") == (
        "Started the project Gearbox in Documents, Jarvis CAD, sir.")
    said = build(c, steps=PLATE)
    folder = tmp_path / "Jarvis CAD" / "Gearbox"
    assert said.endswith("All 3 steps are built, sir. Saved as Gearbox - Plate.SLDPRT in the project.")
    assert ("save_as", str(folder / "Gearbox - Plate.SLDPRT")) in app.made[0].calls
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    assert [s["action"] for s in data["parts"]["Plate"]["steps"]] == ["new_part", "sketch_rectangle", "extrude"]


def test_two_parts_in_one_batch_are_both_saved(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    said = build(c, steps=PLATE + [{"action": "new_part", "name": "Pin"}, {"action": "sketch_circle", "diameter": 5},
                                   {"action": "extrude", "depth": 20}])
    assert "Gearbox - Plate.SLDPRT" in said and "Gearbox - Pin.SLDPRT" in said
    assert c.project.parts().keys() == {"Plate", "Pin"}
    assert c.project.parts()["Pin"]["steps"][0] == {"action": "new_part", "name": "Pin"}


def test_a_failed_batch_saves_no_part(tmp_path):
    c, app = project_cad(tmp_path, FakePart(fail={"extrude": "SolidWorks wouldn't extrude that, sir."}))
    app.new = FakePart(title="Part1", fail={"extrude": "SolidWorks wouldn't extrude that, sir."})
    build(c, action="new_project", name="Gearbox")
    said = build(c, steps=PLATE)
    assert "Step 3 (extrude) didn't work" in said and "Plate isn't saved in the project yet" in said
    assert not any(k[0] == "save_as" for k in app.made[0].calls) and c.project.parts() == {}


def test_a_later_change_saves_the_project_part_again(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    said = build(c, action="sketch_circle", diameter=5)
    assert ("save",) in app.made[0].calls and said == ("Sketched a 5 mm circle on the top plane (Sketch2), sir. "
                                                     "Saved Gearbox - Plate.SLDPRT.")
    assert c.project.parts()["Plate"]["steps"][-1]["action"] == "sketch_circle"


def test_named_part_needs_a_project_or_is_saved_as_before(tmp_path):
    c, app = project_cad(tmp_path)
    assert build(c, action="new_part", name="Plate") == "Started a new part, sir."
    assert not any(k[0] == "save_as" for k in app.made[0].calls)
    build(c, action="new_project", name="Gearbox")
    assert build(c, action="new_part") == "What should I call this part, sir? Every part in a project needs a name."


def test_status_shows_the_project(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    info = json.loads(c.run("cad_status", {}))
    assert info["project"] == {"name": "Gearbox", "folder": str(tmp_path / "Jarvis CAD" / "Gearbox"),
                               "parts": ["Plate"], "assembly": False}


def test_undo_on_a_project_part_is_kept_and_saved(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    assert build(c, action="undo").endswith("Saved Gearbox - Plate.SLDPRT.")
    assert c.project.parts()["Plate"]["steps"][-1] == {"action": "undo"}


class Wrapper:
    """SolidWorks gives a new COM wrapper for the same document on every ActiveDoc."""
    def __init__(self, part):
        object.__setattr__(self, "_p", part)

    def __getattr__(self, name):
        return getattr(self._p, name)

    def __setattr__(self, name, value):
        setattr(self._p, name, value)


def test_a_part_is_saved_once_per_call_even_with_new_com_wrappers(tmp_path):
    c, app = project_cad(tmp_path)
    real_active = app.active_doc
    app.active_doc = lambda: Wrapper(real_active())
    build(c, action="new_project", name="Gearbox")
    said = build(c, steps=PLATE)
    assert said.count("Saved") == 1
    assert sum(1 for k in app.made[0].calls if k[0] in ("save", "save_as")) == 1


# --- cad_calc -----------------------------------------------------------------------------------------------


def test_cad_calc_needs_no_solidworks():
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    c = Cad(connect=not_running)
    info = json.loads(c.run("cad_calc", {"action": "gear_pair", "teeth_a": 15, "teeth_b": "45"}))
    assert info["centre_distance_mm"] == 45.0 and info["module"] == 1.5
    assert info["gaps"] == {"moving_mm": 0.3, "backlash_mm": 0.3, "press_mm": 0.1}


def test_cad_calc_uses_the_default_module():
    from jarvis.cad.mech import PrintSettings
    c = Cad(connect=lambda: None, settings=PrintSettings(module=2.0))
    assert json.loads(c.run("cad_calc", {"action": "gear_pair", "teeth_a": 15, "teeth_b": 45}))[
        "centre_distance_mm"] == 60.0
    train = json.loads(c.run("cad_calc", {"action": "gear_train", "ratio": 9, "module": 1.5}))
    assert train["stages"] == [[15, 45], [15, 45]]


def test_cad_calc_parts_and_fits():
    c = Cad(connect=lambda: None)
    assert json.loads(c.run("cad_calc", {"action": "bearing", "name": "608"}))["seat_mm"] == 22.1
    assert json.loads(c.run("cad_calc", {"action": "screw", "size": "M3"}))["clearance_mm"] == 3.4
    assert json.loads(c.run("cad_calc", {"action": "fit", "kind": "loose", "nominal": 5}))["hole_mm"] == 5.6
    assert json.loads(c.run("cad_calc", {"action": "motor", "name": "NEMA 17"}))["shaft_mm"] == 5
    assert json.loads(c.run("cad_calc", {"action": "printable", "module": 0.8}))["ok"] is False


def test_cad_calc_bad_input_is_a_sentence():
    c = Cad(connect=lambda: None)
    assert c.run("cad_calc", {"action": "gear_pair", "teeth_a": 5, "teeth_b": 45}) == (
        "A gear needs a whole number of teeth from 8 to 200, sir.")
    assert c.run("cad_calc", {"action": "gear_pair", "teeth_a": "lots", "teeth_b": 45}) == (
        "A gear needs a whole number of teeth from 8 to 200, sir.")
    assert c.run("cad_calc", {"action": "volume"}).startswith("I can work out")


def test_a_gear_part_records_its_teeth_and_module(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=[{"action": "new_part", "name": "Big gear"},
                    {"action": "sketch", "plane": "top", "shapes": [
                        {"type": "gear", "teeth": 45, "center": [0, 0], "bore": 5}]},
                    {"action": "extrude", "depth": 6}])
    assert c.project.parts()["Big gear"]["info"] == {"kind": "gear", "teeth": 45, "module": 1.5}


# --- patterns and mirror ---------------------------------------------------------------------------------------


def test_pattern_last_around_axis_y():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    build(c, steps=[{"action": "sketch_circle", "diameter": 4, "x": 20, "y": 0}, {"action": "cut", "through": True}])
    said = build(c, action="pattern", features="last", count=6, around="y")
    assert said == "Patterned Cut-Extrude1 into 6 around the Y axis, sir."
    assert p.calls[-1] == ("pattern_circular", ["Cut-Extrude1"], 6, round(2 * math.pi, 6))
    assert build(c, action="undo") == "Undid the pattern, sir." and p.feature_names()[-1] == "Cut-Extrude1"


def test_pattern_part_way_round_takes_its_angle():
    p = FakePart(box=BOX, features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    build(c, action="pattern", features=["Boss-Extrude1"], count=3, around="Y axis", angle=90)
    assert p.calls[-1] == ("pattern_circular", ["Boss-Extrude1"], 3, round(math.pi / 2, 6))


def test_pattern_linear_by_step():
    p = FakePart(box=BOX, features=[("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    said = build(c, action="pattern", features=["Boss-Extrude1"], count=3, step=[8, 0, "-6"])
    assert said == "Patterned Boss-Extrude1 into 3, 10 mm apart, sir."
    assert p.calls[-1] == ("pattern_linear", ["Boss-Extrude1"], 3, (0.008, 0.0, -0.006))


def test_pattern_needs_a_way_and_a_count():
    p = FakePart(box=BOX, features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    assert "around the part's Y axis" in build(c, action="pattern", features=["Boss-Extrude1"], count=3)
    assert "whole number of copies" in build(c, action="pattern", features=["Boss-Extrude1"], count=1, around="y")
    assert "no length" in build(c, action="pattern", features=["Boss-Extrude1"], count=2, step=[0, 0, 0])
    assert p.calls == []


def test_pattern_unknown_feature_is_a_sentence():
    p = FakePart(box=BOX, features=[("Boss-Extrude1", "Extrusion")])
    c, _ = cad(p)
    assert build(c, action="pattern", features=["Cut-Extrude9"], count=4, around="y") == (
        "There is no feature called Cut-Extrude9, sir. cad_status lists them.")
    assert build(c, action="pattern", features="last", count=4, around="y").startswith(
        "There's no last step of mine to copy, sir")
    assert p.calls == []


def test_last_skips_the_sketch_of_the_step():
    p = FakePart(box=BOX)
    c, _ = cad(p)
    build(c, steps=[{"action": "sketch_rectangle", "width": 4, "height": 4}, {"action": "extrude", "depth": 5}])
    build(c, action="mirror", features="last", plane="front")
    assert p.calls[-1] == ("mirror", ["Boss-Extrude1"], "front")


def test_mirror_about_the_right_plane():
    p = FakePart(box=BOX, features=[("Boss-Extrude1", "Extrusion"), ("Plane1", "RefPlane")])
    c, _ = cad(p)
    assert build(c, action="mirror", features=["Boss-Extrude1"], plane="right plane") == (
        "Mirrored Boss-Extrude1 about the right plane, sir.")
    assert p.calls[-1] == ("mirror", ["Boss-Extrude1"], "right")
    build(c, action="mirror", features=["Boss-Extrude1"], plane="Plane1")
    assert p.calls[-1] == ("mirror", ["Boss-Extrude1"], "Plane1")
    assert build(c, action="mirror", features=["Boss-Extrude1"], plane="top face") == (
        "I can mirror about a plane, sir: front, top, right or one I made.")


# --- closing what Jarvis built ------------------------------------------------------------------------------
# The user (2026-12-08): SolidWorks kept warning about too many open documents. A project part is closed once it is
# saved and the next part or the assembly starts; never an unsaved part, never one outside a project.


def test_a_saved_project_part_closes_when_the_next_part_starts(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    assert app.closed() == []  # a later change still goes to it
    build(c, steps=[{"action": "new_part", "name": "Pin"}, {"action": "sketch_circle", "diameter": 5},
                    {"action": "extrude", "depth": 20}])
    assert app.closed() == ["Part1"]


def test_a_change_in_the_same_batch_is_saved_before_its_part_closes(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    said = build(c, steps=[{"action": "sketch_circle", "diameter": 5}, {"action": "cut", "through": True},
                           {"action": "new_part", "name": "Pin"}])
    assert "Saved Gearbox - Plate.SLDPRT" in said and ("save",) in app.made[0].calls
    assert app.closed() == []  # touched in this call: saved at its end, closed at the next new part
    build(c, steps=[{"action": "new_part", "name": "Wheel"}])
    assert app.closed() == ["Part1", "Part2"]


def test_unsaved_and_outside_parts_are_never_closed(tmp_path):
    c, app = project_cad(tmp_path)
    build(c, steps=[{"action": "new_part"}, {"action": "sketch_circle", "diameter": 5}])  # no project
    build(c, action="new_project", name="Gearbox")
    said = build(c, steps=[{"action": "new_part", "name": "Plate"}, {"action": "fillet", "radius": 3}])
    assert "Plate isn't saved in the project yet" in said
    build(c, steps=[{"action": "new_part", "name": "Pin"}])
    assert app.closed() == []


def test_a_part_whose_first_try_failed_can_be_started_again_by_name(tmp_path):
    # final review: a failed batch left Plate unsaved with its name taken, and new_assembly refused for good
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    said = build(c, steps=[{"action": "new_part", "name": "Plate"}, {"action": "fillet", "radius": 3}])
    assert "Plate isn't saved in the project yet" in said
    assert c.run("cad_assembly", {"action": "new_assembly"}) == (
        "Plate isn't saved in the project yet, sir: finish it, or start it again with new_part Plate.")
    said = build(c, steps=PLATE)
    assert said.startswith("Started a new part, sir. The first try at Plate stays open in SolidWorks, unsaved and "
                           "outside the project.")
    assert "Saved as" in said and "Plate" in c.project.parts()
    build(c, steps=[{"action": "new_part", "name": "Pin"}])
    assert app.closed() == ["Part2"]  # the saved Plate; never the unsaved first try (Part1)


def test_save_of_a_project_part_is_refused(tmp_path):
    # final review: save moved the part out of the project and later steps were never recorded
    c, app = project_cad(tmp_path)
    build(c, action="new_project", name="Gearbox")
    build(c, steps=PLATE)
    assert build(c, action="save", name="Plate copy") == (
        "Plate is a part of the project, sir; the project saves it itself, in Gearbox.")
    assert not any(k[0] == "save_as" and "Plate copy" in str(k) for k in app.part.calls)


# --- named sketches, axes and angled planes (2026-12-09) ------------------------------------------------------------
def test_sketch_results_name_the_sketch():
    c, _ = cad(FakePart())
    assert build(c, action="sketch", plane="front", shapes=[{"type": "circle", "diameter": 10},
                                                            {"type": "point", "at": [5, 5]}]) == (
        "Sketched 2 shapes on the front plane (Sketch1), sir.")
    assert build(c, action="sketch_circle", diameter=4) == "Sketched a 4 mm circle on the top plane (Sketch2), sir."


def test_axis_results():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="axis", points=[[0, 0, 0], [0, 50, 0]]) == "Made Axis1, sir."
    assert p.calls[-1] == ("axis", (0.0, 0.0, 0.0), (0.0, 0.05, 0.0))
    assert build(c, action="axis", near=[10, 5, 0]) == "Made Axis2, sir."
    assert p.calls[-1] == ("axis_of", (0.01, 0.005, 0.0))
    assert "two points" in build(c, action="axis", points=[[0, 0, 0]])
    assert "two points" in build(c, action="axis")


def test_angled_and_three_point_plane_results():
    p = FakePart()
    c, _ = cad(p)
    assert build(c, action="plane", plane="top", angle=30, around="Axis1") == (
        "Made Plane1, 30 degrees to the top plane about Axis1, sir.")
    assert p.calls[-1] == ("plane_at_angle", "top", "Axis1", pytest.approx(math.radians(30)))
    assert build(c, action="plane", points=[[0, 0, 0], [10, 0, 0], [0, 10, 10]]) == (
        "Made Plane2 through the three points, sir.")
    assert p.calls[-1] == ("plane_through", [(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.01)])
    assert "three points" in build(c, action="plane", points=[[0, 0, 0], [1, 0, 0]])
    assert "axis" in build(c, action="plane", plane="top", angle=30)


# --- helix, sweep and loft (2026-12-09) -----------------------------------------------------------------------------
def test_helix_from_the_last_sketch_by_turns_or_height():
    p = FakePart()
    c, _ = cad(p)
    build(c, action="sketch_circle", diameter=20)
    assert build(c, action="helix", pitch=1.25, turns=8) == "Made Helix/Spiral1, 8 turns at 1.25 mm pitch, sir."
    assert p.calls[-1] == ("helix", "Sketch1", 0.00125, 8.0, 0.0, False)
    assert build(c, action="helix", sketch="Sketch1", pitch=2, height=10, start=90, clockwise=True) == (
        "Made Helix/Spiral2, 5 turns at 2 mm pitch, sir.")
    assert p.calls[-1] == ("helix", "Sketch1", 0.002, 5.0, pytest.approx(math.pi / 2), True)


def test_sweep_and_loft_results():
    p = FakePart(features=[("Sketch1", "ProfileFeature"), ("Helix/Spiral1", "Helix"), ("Sketch2", "ProfileFeature"),
                           ("Sketch3", "ProfileFeature")])
    c, _ = cad(p)
    assert build(c, action="sweep", profile="Sketch2", path="Helix/Spiral1") == (
        "Swept Sketch2 along Helix/Spiral1, sir.")
    assert p.calls[-1] == ("sweep", "Sketch2", "Helix/Spiral1")
    assert build(c, action="sweep", profile="last", path="Sketch1", cut=True) == (
        "Swept a cut of Sketch3 along Sketch1, sir.")
    assert p.calls[-1] == ("sweep_cut", "Sketch3", "Sketch1")
    assert build(c, action="loft", profiles=["Sketch1", "Sketch2"]) == "Lofted between Sketch1 and Sketch2, sir."
    assert build(c, action="loft", profiles=["Sketch1", "Sketch2", "Sketch3"], cut=True) == (
        "Lofted a cut between Sketch1, Sketch2 and Sketch3, sir.")
    assert p.calls[-1] == ("loft_cut", ["Sketch1", "Sketch2", "Sketch3"])


def test_helix_sweep_and_loft_refusals():
    p = FakePart(features=[("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature")])
    c, _ = cad(p)
    assert build(c, action="sweep", profile="Sketch9", path="Sketch1") == (
        "There is no sketch or curve called Sketch9, sir. There are Sketch1 and Sketch2.")
    assert "two profiles" in build(c, action="loft", profiles=["Sketch1"])
    assert "pitch" in build(c, action="helix", turns=3)
    assert "turns or a height" in build(c, action="helix", pitch=1)
    assert "sweep needs a profile and a path" in build(c, action="sweep", profile="Sketch1")
    p.fail["helix"] = "A helix needs a sketch of one circle, sir."
    assert "one circle" in build(c, action="helix", pitch=1, turns=2)
    empty = FakePart()
    c2, _ = cad(empty)
    assert "Sketch a circle first" in build(c2, action="helix", pitch=1, turns=2)


# --- threads (2026-12-09) ---------------------------------------------------------------------------------------------
BOLT = dict(box=((-0.0065, 0.0, -0.0065), (0.0065, 0.035, 0.0065)), shanks=((0.008, 0.0, 0.0, 0.005, 0.035),))


def test_thread_on_a_shank():
    p = FakePart(**BOLT)
    c, _ = cad(p)
    assert build(c, action="thread", size="M8", length=20) == "Threaded the 8 mm shank M8 for 20 mm, sir."
    name, face, near, t, length, inside = p.calls[-1]
    assert (name, t.name, t.pitch, length, inside, near) == ("thread", "M8", 1.25, pytest.approx(0.02), False, None)
    assert face.cyl_radius == pytest.approx(0.004)
    assert p.feature_names()[-1] == "Thread1"


def test_thread_in_a_tapped_hole():
    p = FakePart(box=((0, 0, 0), (0.04, 0.02, 0.04)), holes=((0.0085, 0.02, 0.02),))
    c, _ = cad(p)
    assert build(c, action="thread", size="M10", full=True) == "Threaded the hole M10 all the way, sir."
    assert p.calls[-1][-2:] == (None, True)
    assert build(c, action="thread", diameter=10, near=[20, 0, 20]) == "Threaded the hole M10 all the way, sir."
    assert p.calls[-1][2] == pytest.approx((0.02, 0.0, 0.02))


def test_thread_needs_a_round_edge_and_a_known_size():
    c, _ = cad(FakePart(box=((0, 0, 0), (0.04, 0.02, 0.04))))
    assert build(c, action="thread", size="M8") == (
        "There's no round face an M8 thread fits, sir: a shank needs to be 8 mm across, a hole 6.8 mm (the tap "
        "drill).")
    c, _ = cad(FakePart(**BOLT))
    assert "M2 to M24" in build(c, action="thread", size="M7")
    assert "Give me a thread size" in build(c, action="thread")
    assert "length" in build(c, action="thread", size="M8", length=-3)
    c, _ = cad(FakePart())
    assert "no solid" in build(c, action="thread", size="M8")


def test_small_thread_advice_unless_anyway():
    p = FakePart(box=((-0.004, 0.0, -0.004), (0.004, 0.02, 0.004)), shanks=((0.005, 0.0, 0.0, 0.0, 0.02),))
    c, _ = cad(p)
    said = build(c, action="thread", size="M5", length=10)
    assert "rough" in said and "anyway" in said
    assert not [k for k in p.calls if k[0] == "thread"]
    assert build(c, action="thread", size="M5", length=10, anyway=True) == "Threaded the 5 mm shank M5 for 10 mm, sir."


def test_thread_says_so_when_solidworks_refuses():
    p = FakePart(**BOLT, fail={"thread": "SolidWorks wouldn't thread that shank M8, sir."})
    c, _ = cad(p)
    assert build(c, action="thread", size="M8") == "SolidWorks wouldn't thread that shank M8, sir."


def test_cosmetic_thread():
    p = FakePart(**BOLT)
    c, _ = cad(p)
    assert build(c, action="cosmetic_thread", size="M8", length=20) == "Marked an M8 cosmetic thread, 20 mm, sir."
    assert p.calls[-1][0] == "cosmetic_thread" and p.calls[-1][4:] == (pytest.approx(0.02), False)
    small = FakePart(box=((-0.004, 0.0, -0.004), (0.004, 0.02, 0.004)), shanks=((0.006, 0.0, 0.0, 0.0, 0.02),))
    c, _ = cad(small)
    assert build(c, action="cosmetic_thread", size="M6") == "Marked an M6 cosmetic thread, all the way, sir."


# --- Hole Wizard (2026-12-09) -----------------------------------------------------------------------------------------
WIZARD_PLATE = dict(box=((-0.04, 0.0, -0.02), (0.04, 0.01, 0.02)))


def test_hole_wizard_counterbore_through():
    p = FakePart(**WIZARD_PLATE)
    c, _ = cad(p)
    assert build(c, action="hole_wizard", kind="counterbore", size="m4", through=True,
                 positions=[[-30, -10], [-30, 10], [30, -10], [30, 10]]) == "Made 4 M4 counterbore holes through, sir."
    assert p.calls[-1] == ("hole_wizard", "top face", None, [(-0.03, -0.01), (-0.03, 0.01), (0.03, -0.01),
                                                            (0.03, 0.01)], "counterbore", "M4", None)
    assert p.feature_names()[-1] == "CBORE for M4 Hex Socket Head Cap Screw1"


def test_hole_wizard_tapped_blind():
    p = FakePart(**WIZARD_PLATE)
    c, _ = cad(p)
    assert build(c, action="hole_wizard", kind="tapped", size="M5", depth=8, positions=[[0, 0]],
                 plane="front face", near=[0, 5, 20]) == "Made 1 M5 tapped hole 8 mm deep, sir."
    assert p.calls[-1] == ("hole_wizard", "front face", pytest.approx((0.0, 0.005, 0.02)), [(0.0, 0.0)], "tapped",
                           "M5", pytest.approx(0.008))
    assert build(c, action="hole_wizard", kind="Countersunk", size="M3", positions=[[5, 5]]) == (
        "Made 1 M3 countersink hole through, sir.")


def test_hole_wizard_refuses_unknown_kinds_and_sizes():
    c, _ = cad(FakePart(**WIZARD_PLATE))
    assert build(c, action="hole_wizard", kind="slot", size="M4", positions=[[0, 0]]) == (
        "I can make tapped, counterbore, countersink or clearance holes, sir.")
    assert "M2 to M24" in build(c, action="hole_wizard", kind="tapped", size="M30", positions=[[0, 0]])
    assert "Which size" in build(c, action="hole_wizard", kind="tapped", positions=[[0, 0]])
    assert "Where should the holes go" in build(c, action="hole_wizard", kind="tapped", size="M4")
    many = [[i, 0] for i in range(MAX_HOLES + 1)]
    assert "smaller batches" in build(c, action="hole_wizard", kind="clearance", size="M4", positions=many)


# --- rib, draft, dome, text (2026-12-09) --------------------------------------------------------------------------
DETAIL_BOX = dict(box=((-0.03, 0.0, -0.02), (0.03, 0.03, 0.02)))


def test_rib_from_the_last_sketch():
    p = FakePart(**DETAIL_BOX, features=[("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion"),
                                  ("Shell1", "Shell"), ("Sketch2", "ProfileFeature")])
    c, _ = cad(p)
    assert build(c, action="rib", thickness=3) == "Added a 3 mm rib from Sketch2, sir."
    assert p.calls[-1] == ("rib", "Sketch2", pytest.approx(0.003), True, False)
    assert build(c, action="rib", sketch="Sketch1", thickness=2, both=False) == "Added a 2 mm rib from Sketch1, sir."
    assert p.calls[-1][3] is False
    assert "thickness" in build(c, action="rib")


def test_draft_the_sides_from_the_bottom():
    p = FakePart(**DETAIL_BOX)
    c, _ = cad(p)
    assert build(c, action="draft", faces="sides", angle=2) == "Drafted 4 faces 2 degrees from the bottom face, sir."
    name, faces, neutral, angle, near = p.calls[-1]
    assert (name, neutral, near) == ("draft", "bottom face", None)
    assert faces == ["sides"]  # the adapter finds them: on a revolve they're round (live 2026-12-10)
    p.sides = 1
    assert build(c, action="draft", faces="all the sides", angle=2) == (
        "Drafted 1 face 2 degrees from the bottom face, sir.")
    assert build(c, action="draft", faces=["sides"], angle=2).startswith("Drafted 1 face")  # live: Claude's list
    assert p.calls[-1][1] == ["sides"]
    assert angle == pytest.approx(math.radians(2))
    assert build(c, action="draft", faces=["the front", "back face"], neutral="top", angle=3) == (
        "Drafted 2 faces 3 degrees from the top face, sir.")
    assert p.calls[-1][1] == ["front face", "back face"]
    assert "faces to draft" in build(c, action="draft", angle=2)
    assert "the middle of nowhere" not in build(c, action="draft", faces=["middle"], angle=2)
    assert "degrees" in build(c, action="draft", faces="sides")


def test_dome_a_face():
    p = FakePart(**DETAIL_BOX)
    c, _ = cad(p)
    assert build(c, action="dome", face="top", height=5) == "Domed the top face 5 mm, sir."
    assert p.calls[-1] == ("dome", "top face", pytest.approx(0.005), None)
    assert "height" in build(c, action="dome", face="top")


def test_text_engraved_on_the_middle_of_a_face_or_raised():
    p = FakePart(**DETAIL_BOX)
    c, _ = cad(p)
    assert build(c, action="text", text="JARVIS", plane="front face", height=8, depth=1) == (
        'Engraved "JARVIS" 1 mm deep, sir.')
    name, on, text, height, center, angle, depth, emboss, near = p.calls[-1]
    assert (name, on, text, emboss, near) == ("text", "front face", "JARVIS", False, None)
    assert (height, depth, angle) == (pytest.approx(0.008), pytest.approx(0.001), 0.0)
    assert center == pytest.approx((0.0, 0.015))  # the front face's middle, in [x, y]
    assert build(c, action="text", text="V2", plane="top face", center=[10, 5], angle=90, emboss=True,
                 depth=0.5) == 'Raised "V2" 0.5 mm, sir.'
    assert p.calls[-1][4] == pytest.approx((0.01, 0.005)) and p.calls[-1][5] == pytest.approx(math.pi / 2)


def test_text_longer_than_60_is_refused():
    c, _ = cad(FakePart(**DETAIL_BOX))
    assert build(c, action="text", text="x" * 61) == (
        "That text is longer than 60 characters, sir; I keep engravings short.")
    assert "What should it say" in build(c, action="text", text="  ")



def test_cad_view_shows_claude_the_part():
    # 2026-12-10: Jarvis built a boat from a picture and never looked at what he made
    p = FakePart()
    c, _ = cad(p)
    got = c.run("cad_view", {})
    assert got[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}}
    assert got[1] == {"type": "text", "text": "The part open in SolidWorks, seen from the isometric view (Y up)."}
    assert ("view",) in p.calls


def test_cad_view_with_nothing_open_says_so():
    c, _ = cad(None)
    assert c.run("cad_view", {}) == "SolidWorks is open with no document, sir."


def test_a_sketch_with_no_plane_right_after_a_new_plane_goes_on_it():
    # live 2026-12-10: a hull's sections, each "plane" then "sketch" with no plane, all fell on the top plane
    p = FakePart()
    c, _ = cad(p)
    said = c.run("cad_build", {"steps": [{"action": "plane", "plane": "right", "offset": 500},
                                         {"action": "sketch_circle", "diameter": 10},
                                         {"action": "sketch_circle", "diameter": 10}]})
    assert "Sketched a 10 mm circle on Plane1 (Sketch1)" in said
    assert "Sketched a 10 mm circle on the top plane (Sketch2)" in said  # only the step straight after


def test_a_plane_at_zero_is_the_plane_itself_and_the_next_sketch_goes_there():
    # live 2026-12-10: a hull's middle section at offset 0 was refused, and the recovery took three rounds
    p = FakePart()
    c, _ = cad(p)
    said = c.run("cad_build", {"steps": [{"action": "plane", "plane": "right", "offset": 0},
                                         {"action": "sketch_circle", "diameter": 10}]})
    assert said.startswith("The right plane itself is at 0 mm, sir; the next sketch goes on it. "
                           "Sketched a 10 mm circle on the right plane (Sketch1), sir.")
    assert not any(call[0] == "plane" for call in p.calls)
    assert c.run("cad_build", {"action": "undo"}) == "Undid the circle, sir."


def test_a_new_plane_only_steers_a_sketch_in_the_same_build():
    # final review: a plane a build ended on must not send a later build's first sketch there
    p = FakePart()
    c, _ = cad(p)
    c.run("cad_build", {"steps": [{"action": "plane", "plane": "right", "offset": 500}]})
    assert "on the top plane" in c.run("cad_build", {"steps": [{"action": "sketch_circle", "diameter": 10}]})


def test_opening_a_project_adopts_its_cad_folder(tmp_path):
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
    (tmp_path / "cad" / "boat").mkdir(parents=True)
    c, _ = cad(save_dir=lambda: tmp_path / "cad")
    store = Projects(tmp_path / "data")
    t = ProjectTools(store, c)
    assert t.open("boat") == ("Made a new project called boat, sir. "
                              "It uses the CAD project boat in Documents, Jarvis CAD.")
    assert c.project.folder == tmp_path / "cad" / "boat" and store.cad_folder("boat") == tmp_path / "cad" / "boat"
    t.close()
    assert c.project is None
    assert t.open("boat") == "Opened the project boat, sir."
    assert c.project.folder == tmp_path / "cad" / "boat"


def test_a_cad_project_started_in_a_project_takes_its_name_and_is_tied(tmp_path):
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
    c, _ = cad(save_dir=lambda: tmp_path / "cad")
    store = Projects(tmp_path / "data")
    ProjectTools(store, c).open("boat")
    build(c, action="new_project", name="gearbox")
    assert c.project.folder == tmp_path / "cad" / "boat" and store.cad_folder("boat") == tmp_path / "cad" / "boat"
    build(c, action="new_project", name="boat")
    assert store.cad_folder("boat") == tmp_path / "cad" / "boat v2"


def test_outside_a_project_cad_names_are_as_today(tmp_path):
    c, _ = cad(save_dir=lambda: tmp_path / "cad")
    build(c, action="new_project", name="gearbox")
    assert c.project.folder == tmp_path / "cad" / "gearbox"


def test_a_loaded_cad_project_refuses_a_part_name_it_has(tmp_path):
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
    folder = tmp_path / "cad" / "boat"
    folder.mkdir(parents=True)
    (folder / "project.json").write_text(json.dumps({
        "name": "boat", "folder": str(folder), "assembly": [],
        "parts": {"hull": {"file": str(folder / "boat - hull.SLDPRT"), "steps": [{"action": "new_part"}],
                           "info": {}, "standard": False}}}), encoding="utf-8")
    c, _ = cad(save_dir=lambda: tmp_path / "cad")
    ProjectTools(Projects(tmp_path / "data"), c).open("boat")
    assert "The project already has a part called hull, sir; give this one another name." in build(
        c, action="new_part", name="hull")


def test_restore_ties_cad_after_a_restart_and_never_raises(tmp_path):
    from jarvis.projects import Projects
    from jarvis.tools.projects import ProjectTools
    folder = tmp_path / "cad" / "boat"
    folder.mkdir(parents=True)
    store = Projects(tmp_path / "data")
    store.open("boat")
    store.set_cad_folder("boat", folder)
    c, _ = cad(save_dir=lambda: tmp_path / "cad")
    ProjectTools(store, c).restore()
    assert c.project.folder == folder
    (folder / "project.json").write_text("{", encoding="utf-8")
    c2, _ = cad(save_dir=lambda: tmp_path / "cad")
    ProjectTools(store, c2).restore()
    assert c2.project is None
