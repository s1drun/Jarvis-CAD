import math

import pytest

from fake_cad import block
from jarvis.cad import geometry as g
from jarvis.cad.geometry import CadError

LO, HI = (-0.05, 0.0, -0.03), (0.05, 0.02, 0.03)  # a 100 x 20 x 60 mm block, Y up


@pytest.mark.parametrize("text, which", [
    ("all vertical edges", "vertical"), ("vertical edges", "vertical"), ("the vertical edges", "vertical"),
    ("top edges", "top"), ("Top", "top"), ("bottom edges", "bottom"), ("all edges", "all"), ("all", "all"),
    ("", "all"), ("everything", "all"),
])
def test_edge_words(text, which):
    assert g.edge_selector(text) == which


def test_edge_words_it_cannot_do_say_what_it_can():
    with pytest.raises(CadError, match="vertical edges, top edges and bottom edges"):
        g.edge_selector("the edges near the hole")


def test_a_block_has_4_vertical_4_top_4_bottom_and_12_edges():
    edges, _ = block(LO, HI)
    assert [len(g.select_edges(edges, (LO, HI), w)) for w in ("vertical", "top", "bottom", "all")] == [4, 4, 4, 12]


def test_seams_of_holes_are_never_selected():
    edges, _ = block(LO, HI, holes=[(0.0084, 0.035, 0.015)])
    assert len(g.select_edges(edges, (LO, HI), "vertical")) == 4
    assert len(g.select_edges(edges, (LO, HI), "all")) == 12


def test_nothing_matching_is_an_honest_answer():
    with pytest.raises(CadError, match="can't find any top edges"):
        g.select_edges([], (LO, HI), "top")


def test_pick_face_top_and_bottom():
    _, faces = block(LO, HI)
    assert g.pick_face(faces, (LO, HI), "top").normal == (0, 1, 0)
    assert g.pick_face(faces, (LO, HI), "bottom face").normal == (0, -1, 0)


def test_pick_face_any_of_the_six_directions():
    _, faces = block(LO, HI)
    got = {w: g.pick_face(faces, (LO, HI), w).normal for w in ("left", "right face", "front", "back face")}
    assert got == {"left": (-1, 0, 0), "right face": (1, 0, 0), "front": (0, 0, 1), "back face": (0, 0, -1)}


def test_pick_face_refuses_other_descriptions_and_ambiguity():
    _, faces = block(LO, HI)
    with pytest.raises(CadError, match="top, bottom, front, back, left or right"):
        g.pick_face(faces, (LO, HI), "diagonal")
    with pytest.raises(CadError, match="more than one top face.*near"):
        g.pick_face(faces + [faces[2]], (LO, HI), "top")


def test_pick_face_takes_the_face_that_surrounds_the_islands_left_by_engraved_letters():
    # live 2026-12-09: engraving "JARVIS" left the middles of the A and the R level with the front face
    from dataclasses import replace
    _, faces = block(LO, HI)
    front = g.pick_face(faces, (LO, HI), "front")
    z = front.box_max[2]
    island = replace(front, handle="A's middle", box_min=(0.001, 0.002, z), box_max=(0.002, 0.004, z))
    assert g.pick_face(faces + [island], (LO, HI), "front") is front
    # two bosses side by side, neither around the other: still ask
    other = replace(front, handle="boss", box_min=(HI[0] + 0.01, LO[1], z), box_max=(HI[0] + 0.03, HI[1], z))
    with pytest.raises(CadError, match="more than one front face"):
        g.pick_face(faces + [other], (LO, HI), "front")


def _step():
    """A block with a raised step: two top faces at different heights."""
    low = g.FaceInfo(handle="low", planar=True, normal=(0, 1, 0), box_min=(-0.05, 0.02, -0.03),
                     box_max=(0.0, 0.02, 0.03))
    high = g.FaceInfo(handle="high", planar=True, normal=(0, 1, 0), box_min=(0.0, 0.04, -0.03),
                      box_max=(0.05, 0.04, 0.03))
    return [low, high]


def test_the_outermost_face_is_the_default_and_near_picks_another():
    faces = _step()
    box = ((-0.05, 0.0, -0.03), (0.05, 0.04, 0.03))
    assert g.pick_face(faces, box, "top").handle == "high"
    assert g.pick_face(faces, box, "top", near=(-0.03, 0.02, 0.0)).handle == "low"


# --- the plane's two model axes, mapped into a sketch ------------------------------------------------
TOP = (1, 0, 0, 0, 0, 1, 0, -1, 0, 0, 0, 0)  # live 2026-12-08: ModelToSketchTransform of the Top plane
RIGHT = (0, 0, 1, 0, 1, 0, -1, 0, 0, 0, 0, 0)
FRONT = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
PLANE1 = (1, 0, 0, 0, 0, 1, 0, -1, 0, 0, 0, -0.03)  # 30 mm above the Top plane


def test_plane_axes_name_the_normal_and_the_two_axes_in_the_plane():
    assert g.plane_axes(TOP) == (1, 0, 2)  # normal Y; points are [x, z]
    assert g.plane_axes(FRONT) == (2, 0, 1)  # normal Z; [x, y]
    assert g.plane_axes(RIGHT) == (0, 2, 1)  # normal X; [z, y]


def test_model_points_land_where_they_should_in_each_sketch():
    assert g.to_sketch(TOP, (0.01, 0.02)) == pytest.approx((0.01, -0.02))  # x 10, z 20: sketch y is -z
    assert g.to_sketch(FRONT, (0.01, 0.02)) == pytest.approx((0.01, 0.02))
    assert g.to_sketch(RIGHT, (0.01, 0.005)) == pytest.approx((-0.01, 0.005))  # z 10, y 5
    assert g.to_sketch(PLANE1, (0.01, 0.02)) == pytest.approx((0.01, -0.02))  # the offset changes nothing in-plane


def test_a_sketch_not_square_to_the_axes_is_refused():
    c = math.cos(math.radians(30))
    s = math.sin(math.radians(30))
    with pytest.raises(CadError, match="square to"):
        g.plane_axes((1, 0, 0, 0, c, s, 0, -s, c, 0, 0, 0))  # tilted 30 degrees about x


def test_standard_hole_sizes():
    assert g.standard_note(8.4) == "" and g.standard_note(6.8) == "" and g.standard_note(9.0) == ""
    assert "M8 clearance is 8.4 mm" in g.standard_note(8.7)
    assert g.standard_note(20) == "not a standard hole size"


def test_holes_are_found_once_with_size_and_edge_distance():
    _, faces = block(LO, HI, holes=[(0.0084, 0.035, 0.015), (0.0087, -0.049, 0.0)])
    found = g.holes(faces, (LO, HI))
    assert [h.diameter_mm for h in found] == [8.4, 8.7]
    assert found[0].centre_mm[0] == 35.0 and found[0].edge_distance_mm == 15.0 and found[0].note == ""
    assert "M8 clearance is 8.4 mm" in found[1].note and "from an edge" in found[1].note


def test_fillets_and_bosses_are_not_holes():
    _, faces = block(LO, HI, holes=[(0.0084, 0.0, 0.0)])
    from dataclasses import replace
    flipped = [replace(f, cyl_inward=False) if f.cyl_origin else f for f in faces]
    short = [replace(f, cyl_span_deg=90.0) if f.cyl_origin else f for f in faces]
    assert g.holes(flipped, (LO, HI)) == [] and g.holes(short, (LO, HI)) == []


def test_a_shelled_inside_is_an_opening_not_a_fastener_hole():
    # Live 2026-12-08: a 200 mm disc shelled with the bottom open showed its inside wall as a 196 mm "hole", with
    # advice to keep it 294 mm from an edge.
    lo, hi = (-0.1, 0.0, -0.1), (0.1, 0.01, 0.1)
    _, faces = block(lo, hi, holes=[(0.196, 0.0, 0.0), (0.0043, 0.05, 0.0)])
    big, small = g.holes(faces, (lo, hi))
    assert big.diameter_mm == 196.0 and big.note == "a large round opening (a bore or a shelled inside), " \
                                                    "not a fastener hole"
    assert small.diameter_mm == 4.3 and small.note == ""


def _hull_faces():
    # a lofted hull, solid: the deck rises to the bow (curved, looks up), two curved sides that reach the
    # gunwale too, and a flat transom
    H_LO, H_HI = (-1.4, 0.0, -0.64), (1.4, 0.54, 0.64)
    deck = g.FaceInfo(handle="deck", planar=False, normal=None, box_min=(-1.4, 0.43, -0.64), box_max=H_HI, area=2.9)
    port = g.FaceInfo(handle="port", planar=False, normal=None, box_min=(-1.4, 0.0, 0.0), box_max=H_HI, area=3.4)
    stbd = g.FaceInfo(handle="stbd", planar=False, normal=None, box_min=H_LO, box_max=(1.4, 0.54, 0.0), area=3.4)
    transom = g.FaceInfo(handle="transom", planar=True, normal=(-1, 0, 0), box_min=(-1.4, 0.08, -0.52),
                         box_max=(-1.4, 0.43, 0.52), area=0.3)
    normals = {"deck": (0.05, 0.99, 0.0), "port": (0.0, -0.45, 0.89), "stbd": (0.0, -0.45, -0.89)}
    return [deck, port, stbd, transom], (H_LO, H_HI), lambda f: normals.get(f.handle)


def test_with_no_flat_top_a_curved_face_looking_up_is_the_top():
    # live 2026-12-10: a hull whose deck rises to the bow could not be shelled ("There is no flat top face")
    faces, box, normal_of = _hull_faces()
    assert g.pick_face(faces, box, "top", normal_of=normal_of).handle == "deck"


def test_a_flat_face_still_wins_over_a_curved_one():
    faces, box, normal_of = _hull_faces()
    assert g.pick_face(faces, box, "left", normal_of=normal_of).handle == "transom"


def test_curved_faces_that_dont_look_that_way_are_not_taken():
    faces, box, normal_of = _hull_faces()
    with pytest.raises(CadError, match="There is no bottom face, sir."):
        g.pick_face(faces, box, "bottom", normal_of=normal_of)
    with pytest.raises(CadError, match="There is no flat top face, sir."):
        g.pick_face(faces, box, "top")


def test_a_curved_face_looking_down_is_judged_by_its_lowest_point():
    # final review: the outermost curved face looking down is the one reaching lowest, not the one whose top is lowest
    lo, hi = (-1.0, 0.0, -1.0), (1.0, 1.0, 1.0)
    keel = g.FaceInfo(handle="keel", planar=False, normal=None, box_min=(-1, 0.0, -1), box_max=(1, 0.9, 1), area=1.0)
    shelf = g.FaceInfo(handle="shelf", planar=False, normal=None, box_min=(-1, 0.4, -1), box_max=(1, 0.5, 1), area=2.0)
    down = lambda f: (0.0, -1.0, 0.0)
    assert g.pick_face([keel, shelf], (lo, hi), "bottom", normal_of=down).handle == "keel"
