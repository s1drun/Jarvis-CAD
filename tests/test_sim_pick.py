import pytest

from fake_cad import block
from jarvis.cad.geometry import CadError, FaceInfo, hole_faces
from jarvis.sim import pick

MM = 0.001


def block_faces(x, y, z):
    """The six flat faces of a box x * y * z mm at the origin (the frame is whatever the caller says)."""
    _, faces = block((0, 0, 0), (x * MM, y * MM, z * MM))
    return faces, ((0, 0, 0), (x * MM, y * MM, z * MM))


def hole(d, x=0.0, z=0.0, handle="hole"):
    """A full round hole of d mm along Y, as one face."""
    r = d * MM / 2
    return FaceInfo(handle=handle, planar=False, normal=None, box_min=(x * MM - r, 0, z * MM - r),
                    box_max=(x * MM + r, 5 * MM, z * MM + r), cyl_origin=(x * MM, 0, z * MM), cyl_axis=(0, 1, 0),
                    cyl_radius=r, cyl_inward=True, cyl_span_deg=360.0)


def plate_with_holes(diameters):
    faces, box = block_faces(80, 5, 50)
    return faces + [hole(d, x=10 + 15 * i, z=10, handle=("hole", i)) for i, d in enumerate(diameters)], box


def top_face(x0, x1, y, handle):
    return FaceInfo(handle=handle, planar=True, normal=(0, 1, 0), box_min=(x0 * MM, y * MM, -20 * MM),
                    box_max=(x1 * MM, y * MM, 20 * MM), area=(x1 - x0) * 40 * MM * MM)


def two_top_faces():
    return [top_face(0, 40, 10, "low"), top_face(40, 80, 20, "high")], ((0, 0, -0.02), (0.08, 0.02, 0.02))


def two_equal_top_islands():
    return [top_face(0, 30, 10, "a"), top_face(50, 80, 10, "b")], ((0, 0, -0.02), (0.08, 0.01, 0.02))


def spec(face=None, near=None, hole_d=None):
    return {"face": face, "near": near, "hole_d": hole_d}


def test_hole_d_picks_every_hole_of_that_size():
    faces, box = plate_with_holes([5.0, 5.0, 8.0])
    got = pick.pick_faces(faces, box, spec(hole_d=5.0), "sw")
    assert len(got) == 2 and all(abs(f.cyl_radius * 2000 - 5.0) < 0.01 for f in got)


def test_a_hole_size_that_is_not_there_lists_the_sizes():
    faces, box = plate_with_holes([5.2, 8.0])
    with pytest.raises(CadError, match=r"no round hole of 5 mm, sir; the holes are 5\.2 and 8 mm"):
        pick.pick_faces(faces, box, spec(hole_d=5.0), "sw")


def test_a_part_with_no_holes_says_so():
    faces, box = block_faces(80, 5, 50)
    with pytest.raises(CadError, match="no round hole of 5 mm, sir; the part has no round holes"):
        pick.pick_faces(faces, box, spec(hole_d=5.0), "sw")


def test_three_hole_sizes_are_listed_with_commas_and_a_last_and():
    faces, box = plate_with_holes([8.0, 5.2, 6.0, 5.2])
    with pytest.raises(CadError, match=r"the holes are 5\.2, 6 and 8 mm"):
        pick.pick_faces(faces, box, spec(hole_d=4.0), "sw")


def test_hole_faces_takes_both_halves_of_a_split_hole_and_skips_bosses_and_arcs():
    faces, box = block_faces(80, 5, 50)
    half = [FaceInfo(handle="h", planar=False, normal=None, box_min=(0, 0, 0), box_max=(0.005, 0.005, 0.005),
                     cyl_origin=(0, 0, 0), cyl_axis=(0, 1, 0), cyl_radius=0.0025, cyl_inward=True,
                     cyl_span_deg=180.0)] * 2
    boss = FaceInfo(handle="b", planar=False, normal=None, box_min=(0, 0, 0), box_max=(0.005, 0.005, 0.005),
                    cyl_origin=(0, 0, 0), cyl_axis=(0, 1, 0), cyl_radius=0.0025, cyl_inward=False,
                    cyl_span_deg=360.0)
    fillet = FaceInfo(handle="f", planar=False, normal=None, box_min=(0, 0, 0), box_max=(0.005, 0.005, 0.005),
                      cyl_origin=(0, 0, 0), cyl_axis=(0, 1, 0), cyl_radius=0.0025, cyl_inward=True,
                      cyl_span_deg=90.0)
    assert hole_faces(faces + half + [boss, fillet], box, 5.0) == half
    assert hole_faces(faces + half, box, 5.09) == half and hole_faces(faces + half, box, 5.2) == []


def test_a_face_word_with_hole_d_keeps_the_holes_along_that_face():
    faces, box = plate_with_holes([5.0])
    side = FaceInfo(handle="side", planar=False, normal=None, box_min=(0, 0, 0), box_max=(0.005, 0.005, 0.005),
                    cyl_origin=(0, 0, 0), cyl_axis=(1, 0, 0), cyl_radius=0.0025, cyl_inward=True,
                    cyl_span_deg=360.0)
    both = faces + [side]
    assert [f.handle for f in pick.pick_faces(both, box, spec("top", hole_d=5.0), "sw")] == [("hole", 0)]
    assert [f.handle for f in pick.pick_faces(both, box, spec("right", hole_d=5.0), "sw")] == ["side"]
    with pytest.raises(CadError, match="no round hole of 5 mm in the front face, sir"):
        pick.pick_faces(both, box, spec("front", hole_d=5.0), "sw")


def test_top_means_the_solidworks_top_in_both_frames():
    sw_faces, sw_box = block_faces(80, 5, 50)                 # Y is the 5 mm side: lying flat in SolidWorks
    top = pick.pick_faces(sw_faces, sw_box, spec("top"), "sw")[0]
    assert top.normal == (0, 1, 0)
    cq_faces, cq_box = block_faces(80, 50, 5)                 # CadQuery: Z is the 5 mm side
    top_cq = pick.pick_faces(cq_faces, cq_box, spec("top"), "cq")[0]
    assert pick.in_sw(top_cq, "cq").normal == (0, 1, 0) and top_cq.normal == (0, 0, 1)


def test_from_sw_undoes_to_sw_and_down_is_minus_y():
    for frame in pick.FRAMES:
        assert pick.from_sw(pick.to_sw((1, 2, 3), frame), frame) == (1, 2, 3)
    assert pick.from_sw(pick.DIRECTION_VECTORS["down"], "cq") == (0, 0, -1)
    assert pick.to_sw((1, 2, 3), "cq") == (1, 3, -2) and pick.to_sw((1, 2, 3), "sw") == (1, 2, 3)


def test_the_source_decides_the_frame():
    assert pick.FRAME_OF_SOURCE == {"solidworks": "sw", "cad_script": "cq"}


def test_in_sw_maps_normal_box_and_cylinder_and_keeps_the_handle():
    r = 0.0025
    cyl = FaceInfo(handle="h", planar=False, normal=None, box_min=(0.01 - r, -r, 0.0), box_max=(0.01 + r, r, 0.005),
                   cyl_origin=(0.01, 0.0, 0.0), cyl_axis=(0, 0, 1), cyl_radius=r, cyl_inward=True,
                   cyl_span_deg=360.0)                        # a hole along CadQuery's Z
    got = pick.in_sw(cyl, "cq")
    assert got.handle == "h" and got.cyl_axis == (0, 1, 0) and got.cyl_origin == (0.01, 0.0, 0.0)
    assert got.box_min == pytest.approx((0.01 - r, 0.0, -r)) and got.box_max == pytest.approx((0.01 + r, 0.005, r))
    assert pick.in_sw(cyl, "sw") is cyl or pick.in_sw(cyl, "sw") == cyl


def test_near_is_read_in_millimetres_in_the_solidworks_frame():
    faces, box = two_top_faces()                              # a step: tops at y=10 (x<40) and y=20 (x>40)
    got = pick.pick_faces(faces, box, spec("top", near=[10, 10, 0]), "sw")[0]
    assert got.box_max[1] == pytest.approx(0.010)


def test_near_in_the_cq_frame_is_still_given_in_solidworks_terms():
    # CadQuery: the step runs along x, tops at z=10 (x<40) and z=20 (x>40); in SolidWorks that is y.
    low = FaceInfo(handle="low", planar=True, normal=(0, 0, 1), box_min=(0, -0.02, 0.01), box_max=(0.04, 0.02, 0.01))
    high = FaceInfo(handle="high", planar=True, normal=(0, 0, 1), box_min=(0.04, -0.02, 0.02),
                    box_max=(0.08, 0.02, 0.02))
    box = ((0, -0.02, 0), (0.08, 0.02, 0.02))
    assert pick.pick_faces([low, high], box, spec("top", near=[10, 10, 0]), "cq")[0].handle == "low"
    assert pick.pick_faces([low, high], box, spec("top", near=[70, 20, 0]), "cq")[0].handle == "high"


def test_an_ambiguous_face_is_cad_builds_own_question():
    faces, box = two_equal_top_islands()
    with pytest.raises(CadError, match="more than one top face, sir; give me a point near the one you mean"):
        pick.pick_faces(faces, box, spec("top"), "sw")


def test_a_spec_with_neither_face_nor_hole_is_a_question():
    with pytest.raises(CadError, match="Which face, sir"):
        pick.pick_faces([], ((0, 0, 0), (1, 1, 1)), spec(), "sw")


def test_an_unknown_face_word_is_cad_builds_own_sentence():
    faces, box = block_faces(80, 5, 50)
    with pytest.raises(CadError, match="I can pick the top, bottom, front, back, left or right face"):
        pick.pick_faces(faces, box, spec("diagonal"), "sw")


def test_describe_names_a_flat_face_with_its_size_and_the_holes_by_diameter():
    faces, box = block_faces(60, 5, 40)
    top = pick.pick_faces(faces, box, spec("top"), "sw")
    assert pick.describe(top, "sw") == "the top face (60 × 40 mm, 2400 mm²)"
    assert pick.describe([hole(5.0, 10), hole(5.0, 25, handle="b"), hole(8.0, 40)], "sw") == \
        "2 holes of 5 mm and 1 hole of 8 mm"


def test_describe_counts_a_split_hole_once():
    _, faces = block((0, 0, 0), (0.08, 0.005, 0.05), holes=[(0.005, 0.02, 0.02)])
    assert pick.describe([f for f in faces if f.handle == "hole"], "sw") == "1 hole of 5 mm"


def test_describe_reads_a_cq_face_in_solidworks_words():
    faces, box = block_faces(80, 50, 5)
    top = pick.pick_faces(faces, box, spec("top"), "cq")
    assert pick.describe(top, "cq") == "the top face (80 × 50 mm, 4000 mm²)"


# --- a face word that names no face on the part (the 2026-12-18 upright pipe: "left" on a tube with two ends) ----

def tube_faces():
    """An upright tube 20 x 100 x 20 mm (Y up), OD 20 / ID 10: its only flat faces are the two annular ends."""
    top = FaceInfo(handle="top", planar=True, normal=(0, 1, 0), box_min=(-10 * MM, 100 * MM, -10 * MM),
                   box_max=(10 * MM, 100 * MM, 10 * MM), area=235.6 * MM * MM)
    bottom = FaceInfo(handle="bottom", planar=True, normal=(0, -1, 0), box_min=(-10 * MM, 0, -10 * MM),
                      box_max=(10 * MM, 0, 10 * MM), area=235.6 * MM * MM)
    wall = FaceInfo(handle="wall", planar=False, normal=None, box_min=(-10 * MM, 0, -10 * MM),
                    box_max=(10 * MM, 100 * MM, 10 * MM), cyl_origin=(0, 0, 0), cyl_axis=(0, 1, 0),
                    cyl_radius=10 * MM, cyl_inward=False, cyl_span_deg=360.0)
    return [top, bottom, wall], ((-10 * MM, 0, -10 * MM), (10 * MM, 100 * MM, 10 * MM))


def test_a_face_word_that_names_no_face_says_which_flat_faces_the_part_has():
    faces, box = tube_faces()
    with pytest.raises(pick.NoFace) as e:
        pick.pick_faces(faces, box, spec("left"), "sw")
    assert e.value.word == "left" and e.value.have == ["top", "bottom"]
    assert [f.handle for f in pick.pick_faces(faces, box, spec("bottom"), "sw")] == ["bottom"]


def test_the_question_for_a_missing_face_lists_the_faces_the_part_has():
    both = pick.no_face_text("Pipe", ["left", "right"], ["top", "bottom"], ["held", "loaded"])
    assert both == ("The Pipe has no left or right face, sir; its flat ends are the top and the bottom. "
                    "Which is held, and which gets the load?")
    assert pick.no_face_text("Pipe", ["left"], ["top", "bottom"], ["held"]) == (
        "The Pipe has no left face, sir; its flat ends are the top and the bottom. Which is held?")
    assert pick.no_face_text("Box", ["left"], ["top", "front", "back"], ["loaded"]) == (
        "The Box has no left face, sir; its flat faces are the top, the front and the back. Which gets the load?")
    assert pick.no_face_text("Ball", ["top"], [], ["held"]).startswith(
        "The Ball has no top face, sir; it has no flat faces I can name.")
