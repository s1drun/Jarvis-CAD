import pytest

from jarvis.cad.geometry import FaceInfo
from jarvis.sim.fc_pure import (JobSpec, bbox_growth, clear_old_outputs, face_info, face_move, first_mesh_mm, force_vector, growth_in_sw,
                                near_edges, outward_normal, peak_edge, pressure_pulls, project_tris, read_job,
                                read_result, three_two_one, where_words, write_job, zone_max, band_max)

PLA = {"name": "printed PLA", "e_mpa": 2300.0, "nu": 0.36, "density_kg_m3": 1240.0,
       "alpha_per_k": 68e-6, "k_w_mk": 0.13, "cp_j_kgk": 1800.0}


def test_job_round_trips_and_a_wrong_schema_is_refused(tmp_path):
    spec = JobSpec(analysis="static", step="part.step", frame="sw", material=PLA,
                   supports=[{"face": "bottom", "near": None, "hole_d": None}],
                   loads=[{"face": "top", "near": None, "hole_d": None, "force_n": 100.0, "direction": "down"}],
                   film=None, free_hold=False, mesh_mm=None)
    write_job(tmp_path, spec)
    assert read_job(tmp_path) == spec
    (tmp_path / "job.json").write_text('{"schema": 99}', encoding="utf-8")
    with pytest.raises(ValueError):
        read_job(tmp_path)


def test_a_missing_or_broken_result_is_a_crash(tmp_path):
    from jarvis.sim.fc_pure import write_result
    assert read_result(tmp_path) == {"ok": False, "error": "crashed"}
    (tmp_path / "result.json").write_text("{", encoding="utf-8")
    assert read_result(tmp_path)["error"] == "crashed"
    write_result(tmp_path, {"ok": True, "nodes": 5})
    assert read_result(tmp_path) == {"ok": True, "nodes": 5}


def test_plain_face_data_becomes_a_faceinfo_in_metres():
    f = face_info({"planar": True, "normal": [0, 1, 0], "box_min": [0, 10, 0], "box_max": [80, 10, 50],
                   "area_mm2": 4000.0}, handle=3)
    assert f.handle == 3 and f.box_max == (0.08, 0.01, 0.05) and f.area == pytest.approx(0.004)


def test_first_mesh_size_follows_the_thinnest_wall_and_the_diagonal():
    assert first_mesh_mm(((0, 0, 0), (200, 10, 20)), []) == pytest.approx(5.0)
    assert first_mesh_mm(((0, 0, 0), (300, 100, 5)), [20.0]) == pytest.approx(2.5)
    assert first_mesh_mm(((0, 0, 0), (2, 2, 2)), []) == pytest.approx(0.2)


def test_a_point_within_one_element_of_an_edge_is_near_it():
    edge = [[(0, 0, 0), (10, 0, 0)]]
    assert near_edges((5, 0.9, 0), edge, within=1.0) and not near_edges((5, 1.1, 0), edge, within=1.0)


def test_zone_max_ignores_nodes_close_to_the_edges():
    coords = [(0, 0, 0), (0, 3, 0), (0, 10, 0)]
    assert zone_max(coords, [100.0, 40.0, 30.0], [[(-1, 0, 0), (1, 0, 0)]], zone=2.0) == 40.0
    assert zone_max(coords[:1], [100.0], [[(-1, 0, 0), (1, 0, 0)]], zone=2.0) is None


def test_band_max_is_the_largest_value_just_beyond_the_held_face_not_the_far_part():
    coords = [(0, 0, 0), (0, 2, 0), (0, 5, 0), (0, 20, 0), (0, 95, 0)]
    values = [9.0, 8.0, 5.0, 4.0, 7.0]
    held = [True, True, False, False, False]  # within the band of the held face: left out
    assert band_max(coords, values, held, [], zone=2.0) == 7.0
    # the load's edge at the far end still keeps its own nodes out
    assert band_max(coords, values, held, [[(-1, 100, 0), (1, 100, 0)]], zone=10.0) == 5.0
    assert band_max(coords, values, [True] * 5, [], zone=2.0) is None


def test_three_two_one_holds_six_directions_on_three_corners():
    box = [(x, y, z) for x in (0, 100) for y in (0, 10) for z in (0, 20)]
    held = three_two_one(box)
    assert len(held) == 3 and sum(sum(axes) for _, axes in held) == 6
    assert held[0] == (box.index((0, 0, 0)), (True, True, True))


def test_face_move_held_and_free():
    coords = [(0, 0, 0), (10, 0, 0)]
    disp = [(-0.01, 0, 0), (0.03, 0, 0)]
    assert face_move(coords, disp, [1], (1, 0, 0), held=True) == pytest.approx(0.03)
    assert face_move(coords, disp, [1], (1, 0, 0), held=False) == pytest.approx(0.04)


BOX = [(x, y, z) for x in (0.0, 100.0) for y in (0.0, 10.0) for z in (0.0, 10.0)]


def _rotated(points, axis, angle, about=(50.0, 5.0, 5.0)):
    """Displacements that turn the points about a unit axis through `about` (Rodrigues), exactly."""
    import math
    c, s = math.cos(angle), math.sin(angle)
    out = []
    for p in points:
        r = [p[i] - about[i] for i in range(3)]
        k = axis
        cross = (k[1] * r[2] - k[2] * r[1], k[2] * r[0] - k[0] * r[2], k[0] * r[1] - k[1] * r[0])
        dot = sum(k[i] * r[i] for i in range(3))
        q = [r[i] * c + cross[i] * s + k[i] * dot * (1 - c) for i in range(3)]
        out.append(tuple(q[i] - r[i] for i in range(3)))
    return out


def test_growth_is_the_change_of_the_bounding_box():
    stretched = [(0.1 * x / 100, 0.0, 0.0) for x, _, _ in BOX]
    assert bbox_growth(BOX, stretched) == pytest.approx((0.1, 0.0, 0.0), abs=1e-9)


def test_a_move_of_the_whole_part_is_not_growth():
    assert bbox_growth(BOX, [(3.0, -2.0, 1.0)] * len(BOX)) == pytest.approx((0, 0, 0), abs=1e-9)


def test_a_pure_turn_is_not_growth():
    for angle in (0.002, 0.05):
        for axis in ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.6, 0.0, 0.8)):
            g = bbox_growth(BOX, _rotated(BOX, axis, angle))
            assert g == pytest.approx((0, 0, 0), abs=1e-4), (axis, angle)


def test_growth_with_a_small_tilt_is_the_expansion_alone():
    # 0.0944 mm of stretch along x (the textbook bar) plus a 0.003 rad tilt about z: the box alone would read ~4 % more
    turn = _rotated(BOX, (0.0, 0.0, 1.0), 0.003)
    grown = [(0.0944 * p[0] / 100 + t[0], t[1], t[2]) for p, t in zip(BOX, turn)]
    assert bbox_growth(BOX, grown)[0] == pytest.approx(0.0944, rel=0.005)


def l_bracket_faces():
    """Foot (y 0..5, z 5..50) with an upright at the back (y 0..40, z 0..5), 60 mm wide; FaceInfo in mm."""
    def flat(h, n, lo, hi):
        return FaceInfo(handle=h, planar=True, normal=n, box_min=lo, box_max=hi)
    faces = [flat(1, (0, 1, 0), (0, 40, 0), (60, 40, 5)),    # top of the upright
             flat(2, (0, 1, 0), (0, 5, 5), (60, 5, 50)),     # top of the foot
             flat(3, (0, -1, 0), (0, 0, 0), (60, 0, 50)),    # bottom
             FaceInfo(handle=4, planar=False, normal=None, box_min=(10, 0, 20), box_max=(15, 5, 25),
                      cyl_origin=(12.5, 0, 22.5), cyl_axis=(0, 1, 0), cyl_radius=2.5, cyl_inward=True,
                      cyl_span_deg=360.0)]
    return faces, ((0, 0, 0), (60, 40, 50))


def test_where_words():
    faces, box = l_bracket_faces()
    corner = [[(0, 5, 5), (60, 5, 5)]]
    assert where_words((30, 5.2, 5.2), faces, box, corner, within=1.0, frame="sw") == "at the inside corner"
    assert where_words((30, 40, 0), faces, box, corner, within=1.0, frame="sw") == "on the top face"
    assert where_words((30, 5, 30), faces, box, corner, within=1.0, frame="sw") == "near the top face"
    assert where_words((14.8, 2, 22.5), faces, box, corner, within=1.0, frame="sw") == "at the 5 mm hole"


def test_where_words_maps_a_cadquery_part_into_the_solidworks_frame():
    # the same upright's top face in cq (Z up): normal +Z, at z = 40
    top = FaceInfo(handle=1, planar=True, normal=(0, 0, 1), box_min=(0, 0, 40), box_max=(60, 5, 40))
    assert where_words((30, 2, 40), [top], ((0, 0, 0), (60, 5, 40)), [], within=1.0, frame="cq") == "on the top face"


def test_projection_draws_far_triangles_first():
    pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (5, 5, 5), (6, 5, 5), (5, 6, 5)]
    out = project_tris(pts, [(3, 4, 5), (0, 1, 2)], [1, 2, 3, 4, 5, 6], "sw")
    assert [v for _, v in out] == [2.0, 5.0]


def test_a_point_on_another_face_at_hole_radius_is_not_called_the_hole():
    faces, box = l_bracket_faces()
    # on the upright's top face, 2.5 mm (the hole radius) from the hole's axis but 35 mm above the hole
    faces[0] = FaceInfo(handle=1, planar=True, normal=(0, 1, 0), box_min=(0, 40, 0), box_max=(60, 40, 50))
    faces.reverse()  # the hole first, so a tie would go to it
    assert where_words((15, 40, 22.5), faces, box, [], within=1.0, frame="sw") == "on the top face"


def flat(normal, area=100.0):
    return FaceInfo(handle=0, planar=True, normal=normal, box_min=(0, 0, 0), box_max=(1, 1, 1), area=area)


def hole_face():
    return FaceInfo(handle=0, planar=False, normal=None, box_min=(0, 0, 0), box_max=(5, 5, 5), cyl_origin=(2.5, 0, 2.5),
                    cyl_axis=(0, 1, 0), cyl_radius=2.5, cyl_inward=True, cyl_span_deg=360.0)


def round_outside():
    return FaceInfo(handle=0, planar=False, normal=None, box_min=(0, 0, 0), box_max=(10, 20, 10),
                    cyl_origin=(5, 0, 5), cyl_axis=(0, 1, 0), cyl_radius=5.0, cyl_inward=False, cyl_span_deg=360.0)


def test_the_outward_normal_of_flat_faces_and_none_for_curved_or_cancelling_ones():
    assert outward_normal([flat((1, 0, 0))]) == pytest.approx((1, 0, 0))
    assert outward_normal([flat((1, 0, 0), 300.0), flat((0, 1, 0), 100.0)]) == pytest.approx(
        (3 / 10 ** 0.5, 1 / 10 ** 0.5, 0))
    assert outward_normal([hole_face()]) is None
    assert outward_normal([round_outside()]) is None          # a round outside: no single normal either
    assert outward_normal([flat((1, 0, 0)), round_outside()]) is None
    assert outward_normal([flat((1, 0, 0)), flat((-1, 0, 0))]) is None
    assert outward_normal([]) is None


def test_into_pushes_against_the_outward_normal_and_out_pulls_in_either_frame():
    for frame in ("sw", "cq"):  # the normal is the part's own: into/out don't depend on the frame
        assert force_vector("into", (1, 0, 0), frame) == pytest.approx((-1, 0, 0))
        assert force_vector("out", (0, 0, 1), frame) == pytest.approx((0, 0, 1))
        assert force_vector("into", None, frame) is None and force_vector("out", None, frame) is None


def test_a_direction_word_is_the_solidworks_vector_in_the_parts_frame():
    assert force_vector("down", (1, 0, 0), "sw") == pytest.approx((0, -1, 0))
    assert force_vector("down", None, "cq") == pytest.approx((0, 0, -1))      # Z up in the CadQuery frame
    assert force_vector("forward", None, "cq") == pytest.approx((0, -1, 0))   # SolidWorks +Z is CadQuery -Y
    assert force_vector("right", None, "cq") == pytest.approx((1, 0, 0))


def test_a_pressure_pushes_unless_out_or_a_word_pointing_out_of_the_face():
    assert pressure_pulls("into", None, "sw") is False and pressure_pulls("out", None, "cq") is True
    assert pressure_pulls("right", (1, 0, 0), "sw") is True        # out of a +x face: pulls
    assert pressure_pulls("left", (1, 0, 0), "sw") is False        # into it: pushes
    assert pressure_pulls("up", (0, 0, 1), "cq") is True           # the top face of a CadQuery part, "up": pulls
    assert pressure_pulls("down", (0, 0, 1), "cq") is False
    assert pressure_pulls("down", None, "sw") is None              # a word on a round face: ask


def test_growth_goes_onto_the_solidworks_axes_keeping_its_sign():
    assert growth_in_sw((0.1, 0.02, 0.03), "sw") == pytest.approx((0.1, 0.02, 0.03))
    assert growth_in_sw((0.1, 0.02, 0.03), "cq") == pytest.approx((0.1, 0.03, 0.02))   # cq z (up) is sw y
    assert growth_in_sw((0.1, -0.02, 0.0), "cq") == pytest.approx((0.1, 0.0, -0.02))   # shrinking stays negative


def test_peak_edge_names_the_kind_of_edge_the_peak_is_at():
    support, load, corner = [[(0, 0, 0), (0, 10, 0)]], [[(100, 0, 0), (100, 10, 0)]], [[(50, 0, 0), (50, 10, 0)]]
    kinds = [("support", support), ("load", load), ("corner", corner)]
    assert peak_edge((0.5, 5, 0), kinds, 1.0) == "support"
    assert peak_edge((99.6, 5, 0), kinds, 1.0) == "load"
    assert peak_edge((50.2, 5, 0), kinds, 1.0) == "corner"
    assert peak_edge((25, 5, 0), kinds, 1.0) is None
    # the nearer edge wins; an edge that is two kinds at once is named by the first (the hold decides it)
    assert peak_edge((50.9, 5, 0), [("support", [[(52, 0, 0), (52, 10, 0)]]), ("corner", corner)], 2.0) == "corner"
    assert peak_edge((0.2, 5, 0), [("support", support), ("load", []), ("corner", support)], 1.0) == "support"


def test_an_earlier_runs_solver_folder_and_picture_are_gone_before_the_next_run(tmp_path):
    (tmp_path / "ccx").mkdir()
    (tmp_path / "ccx" / "Mesh.frd").write_text("an old mesh's results", encoding="utf-8")
    (tmp_path / "picture.png").write_bytes(b"old")
    (tmp_path / "part.step").write_text("step", encoding="utf-8")
    spec = JobSpec(analysis="static", step="part.step", frame="sw", material=PLA, picture="picture.png")
    write_job(tmp_path, spec)
    clear_old_outputs(tmp_path, spec)
    assert not (tmp_path / "ccx").exists() and not (tmp_path / "picture.png").exists()
    assert (tmp_path / "part.step").is_file() and (tmp_path / "job.json").is_file()
    clear_old_outputs(tmp_path, spec)  # nothing there: no error
    clear_old_outputs(tmp_path, JobSpec(analysis="static", step="part.step", frame="sw", material=PLA))


def test_solve3_with_coinciding_points_is_singular_not_a_division_by_zero():
    from jarvis.sim.fc_pure import _solve3
    assert _solve3([[0.0, 0.0, 0.0]] * 3, [0.0, 0.0, 0.0]) is None
    assert _solve3([[2.0, 0, 0], [0, 2.0, 0], [0, 0, 2.0]], [2.0, 4.0, 6.0]) == pytest.approx([1.0, 2.0, 3.0])


def test_a_job_is_a_full_run_unless_it_says_mesh_only(tmp_path):
    from jarvis.sim.fc_pure import read_job, write_job
    spec = JobSpec("static", "part.step", "sw", {})
    assert spec.mesh_only is False
    write_job(tmp_path, JobSpec("static", "part.step", "sw", {}, mesh_mm=96.9, mesh_only=True))
    assert read_job(tmp_path).mesh_only is True


# --- the picture shows only the faces turned towards the viewer (the hull_v3 picture: back triangles showed through
# the floor) ---------------------------------------------------------------------------------------------------

CUBE = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1), (0.5, 0.5, 0.5)]
# its 12 surface triangles, wound any which way, each with the inside point (8) as the tet corner opposite it
CUBE_TRIS = [(0, 1, 2), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 4, 5), (3, 2, 6), (3, 7, 6),
             (0, 3, 7), (0, 4, 7), (1, 2, 6), (1, 5, 6)]


def test_surface_triangles_are_wound_to_face_out_of_the_part():
    from jarvis.sim.fc_pure import outward_tris
    out = outward_tris(CUBE_TRIS, [8] * 12, CUBE)
    for a, b, c in out:
        u = [CUBE[b][k] - CUBE[a][k] for k in range(3)]
        v = [CUBE[c][k] - CUBE[a][k] for k in range(3)]
        n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        centre = [sum(CUBE[i][k] for i in (a, b, c)) / 3 - 0.5 for k in range(3)]
        assert sum(n[k] * centre[k] for k in range(3)) > 0
    assert sorted(map(sorted, out)) == sorted(map(sorted, CUBE_TRIS))


def test_only_the_faces_towards_the_viewer_are_drawn():
    from jarvis.sim.fc_pure import outward_tris
    tris = outward_tris(CUBE_TRIS, [8] * 12, CUBE)
    drawn = project_tris(CUBE, tris, [0.0] * 9, "sw")
    assert len(drawn) == 6  # the top, right and front faces (+y, +x, +z), two triangles each
    back = project_tris(CUBE, [(0, 2, 1)], [0.0] * 9, "sw")  # the bottom, wound outward (-z): turned away
    assert back == []


@pytest.mark.parametrize("text", ['{"schema": 1, "analysis": "static", "nonsense": 1}', '{"schema": 1}'])
def test_a_job_file_with_unknown_or_missing_keys_is_a_value_error(tmp_path, text):
    (tmp_path / "job.json").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        read_job(tmp_path)
