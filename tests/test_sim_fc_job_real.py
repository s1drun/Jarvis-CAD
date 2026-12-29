"""fc_job.py in the real FreeCADCmd: faces, the FEM analysis, results and the picture (all `real_freecad`)."""

import json
import shutil
from pathlib import Path

import pytest
from jarvis.sim import freecad
from jarvis.sim import fc_pure
from jarvis.sim.fc_pure import JobSpec, write_job

FC = Path(r"E:\FreeCAD\FreeCAD_26.3-Windows-x86_64\bin\freecadcmd.exe")
DATA = Path(__file__).resolve().parent / "data" / "sim"
TIE_STEP = "channel_U_40x30x20.step"  # two arm tops at the same height: the top face ties
MAT = {"name": "steel", "e_mpa": 210000.0, "nu": 0.3, "density_kg_m3": 7850.0, "alpha_per_k": 12e-6,
       "k_w_mk": 50.0, "cp_j_kgk": 470.0}

pytestmark = [pytest.mark.real_freecad, pytest.mark.skipif(not FC.exists(), reason="FreeCAD isn't installed")]


def _where(d: dict) -> dict:
    return {"face": d.get("face"), "near": d.get("near"), "hole_d": d.get("hole_d")}


def _load(d: dict) -> dict:
    return {**_where(d), "force_n": d.get("force_n"), "direction": d.get("direction", "into"),
            "pressure_mpa": d.get("pressure_mpa"), "temp_c": d.get("temp_c"), "heat_w": d.get("heat_w")}


def run_case(job_dir: Path, step: str, *, analysis: str, supports=(), loads=(), frame: str = "sw",
             film=None, free_hold: bool = False, mesh_mm=None, picture=None, gap_face=None, probes=(),
             body=None) -> dict:
    job_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DATA / step, job_dir / "part.step")
    write_job(job_dir, JobSpec(analysis=analysis, step="part.step", frame=frame, material=MAT,
                               supports=[_where(s) for s in supports], loads=[_load(ld) for ld in loads],
                               film=film, free_hold=free_hold, mesh_mm=mesh_mm, picture=picture,
                               gap_face=gap_face, part_name=Path(step).stem, probes=[list(p) for p in probes],
                               body=body))
    return freecad.run_job(job_dir, cmd=FC, timeout_s=600)


def test_static_beam_gives_stress_displacement_and_a_picture(tmp_path):
    out = run_case(tmp_path, "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=4.0, picture="p.png")
    assert out["ok"] and out["nodes"] > 1000 and out["max_disp_mm"] > 0.5 and out["max_stress_mpa"] > 30
    assert (tmp_path / "p.png").stat().st_size > 10_000 and out["freecad_version"].startswith("26.")
    import struct
    width, height = struct.unpack(">II", (tmp_path / "p.png").read_bytes()[16:24])
    assert width == 1080 and 600 <= height <= 2400  # 1080 wide for a phone, as tall as the part's shape needs
    # beam theory FL^3/3EI = 0.762 mm (Ledger L10); a coarse 4 mm mesh is close already
    assert out["max_disp_mm"] == pytest.approx(0.762, rel=0.05)
    assert out["schema"] == 1 and out["mesh_mm"] == 4.0 and out["picture"] == "p.png"
    roles = {f["role"]: f for f in out["faces"]}
    assert roles["support"]["text"].startswith("the left face (20 × 10 mm")
    assert roles["load"]["centre_mm"] == pytest.approx([200, 5, 10]) and roles["load"]["area_mm2"] == pytest.approx(200)


TIP = (200.0, 5.0, 10.0)  # the beam's free end face, centre (SolidWorks frame = its own)


def tip_move(out: dict) -> list[float]:
    return out["probes"][0]["disp_xyz_mm"]


def test_a_force_with_no_direction_said_pushes_into_the_face(tmp_path):
    # Ledger L8: FreeCAD's own default pulls; `into` must push. 100 N on the free end: FL/EA = 0.000476 mm along -x.
    out = run_case(tmp_path, "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0}], mesh_mm=4.0, probes=[TIP])
    x, y, z = tip_move(out)
    assert x == pytest.approx(-0.000476, rel=0.05) and abs(y) < 1e-5 and abs(z) < 1e-5


def test_a_pressure_pushes_into_the_face_and_a_word_out_of_it_pulls(tmp_path):
    # 1 MPa on the 200 mm² end: 200 N, 0.000952 mm (Ledger L8), into the face (-x) unless the word points out
    push = run_case(tmp_path / "in", "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                    loads=[{"face": "right", "pressure_mpa": 1.0}], mesh_mm=4.0, probes=[TIP])
    pull = run_case(tmp_path / "out", "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                    loads=[{"face": "right", "pressure_mpa": 1.0, "direction": "right"}], mesh_mm=4.0, probes=[TIP])
    assert tip_move(push)[0] == pytest.approx(-0.000952, rel=0.05)
    assert tip_move(pull)[0] == pytest.approx(0.000952, rel=0.05)


def test_into_on_a_round_face_is_a_question_not_a_guess(tmp_path):
    out = run_case(tmp_path, "bracket_L.step", analysis="static", frame="cq", supports=[{"face": "bottom"}],
                   loads=[{"hole_d": 5.0, "force_n": 10.0}], mesh_mm=3.0)
    assert out["ok"] is False and out["error"] == "faces"
    assert "Into and out mean nothing on a curved face" in out["message"]


def test_an_ambiguous_face_comes_back_as_the_question(tmp_path):
    out = run_case(tmp_path, TIE_STEP, analysis="static", supports=[{"face": "top"}],
                   loads=[{"face": "bottom", "force_n": 10.0}], mesh_mm=3.0)
    assert out["ok"] is False and out["error"] == "faces"
    assert "more than one top face, sir; give me a point near the one you mean" in out["message"]


def test_the_peak_at_the_brackets_inside_corner_is_flagged(tmp_path):
    # bracket_L is built Z up (the CadQuery frame): its wall stands at the front (y 0..5) and the foot reaches back
    # (+y). Held at the bottom, the wall's top pushed back bends it over the sharp inside corner. (Held by its holes
    # instead, the clamped hole edges peak higher: also a sharp edge, but not this corner.)
    out = run_case(tmp_path, "bracket_L.step", analysis="static", frame="cq", supports=[{"face": "bottom"}],
                   loads=[{"face": "top", "force_n": 50.0, "direction": "back"}], mesh_mm=2.0)
    assert out["ok"] and out["peak_near_edge"] and out["stress_where"] == "at the inside corner"
    assert out["zone_max_stress_mpa"] < out["max_stress_mpa"] and out["peak_edge"] == "corner"


def test_the_cantilevers_peak_is_at_the_fixed_faces_edge_not_a_corner(tmp_path):
    out = run_case(tmp_path, "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=4.0)
    assert out["ok"] and out["peak_near_edge"] and out["peak_edge"] == "support"


def test_heat_free_to_grow_frequency_and_buckling_run(tmp_path):
    heat = run_case(tmp_path / "h", "bar_100x10x10.step", analysis="thermomech", free_hold=True,
                    loads=[{"face": "left", "heat_w": 5.0}], film={"h_w_m2k": 6.0, "air_c": 20.0}, mesh_mm=3.0,
                    picture="p.png")
    assert heat["ok"] and heat["max_temp_c"] > 20 and heat["max_stress_mpa"] < 1.0   # free to grow: no thermal stress
    assert heat["temp_where"] == "on the left face" and heat["growth_mm"][0] > 0 and heat["picture"] == "p.png"
    freq = run_case(tmp_path / "f", "beam_200x20x10.step", analysis="frequency", supports=[{"face": "left"}],
                    mesh_mm=4.0, picture="p.png")
    assert len(freq["frequencies_hz"]) == 5 and freq["frequencies_hz"] == sorted(freq["frequencies_hz"])
    assert freq["frequencies_hz"][0] == pytest.approx(208.2, rel=0.05)  # Euler-Bernoulli (Ledger L10)
    assert freq["picture"] == "p.png" and "max_stress_mpa" not in freq
    buck = run_case(tmp_path / "b", "column_10x10x300.step", analysis="buckling", supports=[{"face": "bottom"}],
                    loads=[{"face": "top", "force_n": 1000.0, "direction": "down"}], mesh_mm=3.0,
                    picture="p.png")
    assert buck["buckling_factors"][0] == pytest.approx(4.8, rel=0.05)  # Euler (Ledger L10)
    assert buck["picture"] == "p.png"


def test_a_held_hot_bar_has_thermal_stress_and_a_gap_move(tmp_path):
    out = run_case(tmp_path, "bar_100x10x10.step", analysis="thermomech", supports=[{"face": "left"}],
                   loads=[{"face": "left", "temp_c": 100.0}, {"face": "right", "temp_c": 20.0}],
                   gap_face={"face": "right", "near": None, "hole_d": None}, mesh_mm=3.0)
    assert out["ok"] and out["max_temp_c"] == pytest.approx(100.0, abs=0.5)
    # held at one end only, it still grows freely along x: alpha * L * mean dT = 12e-6 * 100 * 40 = 0.048 mm
    assert out["gap_move_mm"] == pytest.approx(0.048, rel=0.05)
    assert out["max_stress_mpa"] > 1.0  # the held end stops the hot face spreading sideways


def test_an_unreadable_step_is_a_step_error(tmp_path):
    (tmp_path / "part.step").write_text("not a step", encoding="utf-8")
    write_job(tmp_path, JobSpec(analysis="static", step="part.step", frame="sw", material=MAT,
                                supports=[{"face": "left", "near": None, "hole_d": None}],
                                loads=[{"face": "right", "near": None, "hole_d": None, "force_n": 100.0,
                                        "direction": "down"}],
                                film=None, free_hold=False, mesh_mm=4.0))
    out = freecad.run_job(tmp_path, cmd=FC, timeout_s=120)
    assert out["ok"] is False and out["error"] == "step" and out.get("message")
    assert "max_stress_mpa" not in out                         # no number after a failure


def test_a_held_heat_study_answers_its_temperature_when_the_held_edge_stress_keeps_rising(tmp_path):
    # final review I2, measured: 100 x 10 x 10 bar, left face held, right face at 100 °C, still air. The thermal
    # stress at the held face's edge rises with every refinement; the temperature settles at once and is the answer.
    import time

    from jarvis.sim import converge as conv

    def run(mesh_mm):
        return run_case(tmp_path, "bar_100x10x10.step", analysis="thermomech", supports=[{"face": "left"}],
                        loads=[{"face": "right", "temp_c": 100.0}], film={"h_w_m2k": 6.0, "air_c": 20.0},
                        mesh_mm=mesh_mm)

    out = conv.converge(run, "thermomech", deadline=time.monotonic() + 1800, clock=time.monotonic,
                        also_stress=True, max_nodes=400_000)
    assert out.ok and out.value == pytest.approx(100.0, abs=0.5) and len(out.runs) >= 2
    assert out.stress_open and out.stress is None  # a perfectly rigid hold: no stress number, no safety factor
    assert out.last["growth_mm"][0] > 0 and out.last["peak_edge"] == "support"


def test_an_earlier_runs_solver_files_and_picture_never_stay(tmp_path):
    (tmp_path / "ccx").mkdir(parents=True)
    (tmp_path / "ccx" / "stale.txt").write_text("from an earlier run", encoding="utf-8")
    (tmp_path / "p.png").write_bytes(b"old")
    out = run_case(tmp_path, "beam_200x20x10.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=6.0, picture="p.png")
    assert out["ok"] and not (tmp_path / "ccx" / "stale.txt").exists()
    assert (tmp_path / "p.png").read_bytes().startswith(b"\x89PNG")


def test_bodies_apart_are_listed_not_called_unreadable_and_the_largest_can_be_tested_alone(tmp_path):
    # the 2026-12-18 live check: a STEP of the hull and two blocks apart from it was "couldn't read"
    kw = dict(analysis="static", supports=[{"face": "left"}],
              loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=6.0)
    out = run_case(tmp_path / "ask", "two_boxes_apart.step", **kw)
    assert out["ok"] is False and out["error"] == "bodies" and out["touching"] is False
    big, small = out["bodies"]
    assert big["box_mm"] == pytest.approx([100, 10, 20]) and big["volume_mm3"] == pytest.approx(20000)
    assert small["box_mm"] == pytest.approx([30, 10, 20]) and not big["touches"] and not small["touches"]
    assert "max_stress_mpa" not in out
    alone = run_case(tmp_path / "largest", "two_boxes_apart.step", body="largest", probes=[(100.0, 5.0, 10.0)], **kw)
    assert alone["ok"] and alone["body"] == "largest" and alone["bodies_total"] == 2
    assert alone["faces"][1]["centre_mm"] == pytest.approx([100, 5, 10])  # the big box's own right face


def test_bodies_that_touch_are_joined_and_tested_as_one(tmp_path):
    out = run_case(tmp_path, "two_boxes_touching.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=4.0)
    assert out["ok"] and out["fused"] == 2
    roles = {f["role"]: f for f in out["faces"]}
    assert roles["load"]["centre_mm"] == pytest.approx([120, 5, 10])  # the joined beam's end, 120 mm out
    # one 120 mm cantilever: FL^3/3EI = 100 * 120^3 / (3 * 210000 * 10 * 20^3 / 12) = 0.165 mm
    assert out["max_disp_mm"] == pytest.approx(0.165, rel=0.07)


def test_a_tiny_load_gives_a_tiny_stress_never_zero(tmp_path):
    # the 2026-12-18 hull_v3 run: 50 N over the hull's floor peaked near 4e-5 MPa and round(x, 4) wrote 0
    kw = dict(analysis="static", supports=[{"face": "left"}], mesh_mm=6.0)
    big = run_case(tmp_path / "big", "beam_200x20x10.step", loads=[{"face": "right", "force_n": 100.0,
                                                                     "direction": "down"}], **kw)
    tiny = run_case(tmp_path / "tiny", "beam_200x20x10.step", loads=[{"face": "right", "force_n": 1e-4,
                                                                       "direction": "down"}], **kw)
    assert big["ok"] and tiny["ok"]
    assert tiny["max_stress_mpa"] > 0 and tiny["max_disp_mm"] > 0
    assert tiny["max_stress_mpa"] == pytest.approx(big["max_stress_mpa"] * 1e-6, rel=1e-4)  # linear, 6 figures kept
    assert tiny["max_disp_mm"] == pytest.approx(big["max_disp_mm"] * 1e-6, rel=1e-4)


BEAM_KW = dict(analysis="static", supports=[{"face": "left"}],
               loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=6.0)


def test_largest_tests_the_largest_touching_group_joined_not_the_largest_single_body(tmp_path):
    out = run_case(tmp_path, "three_boxes_mixed.step", body="largest", **BEAM_KW)
    assert out["ok"] and (out["body"], out["bodies_total"], out["fused"]) == ("largest", 3, 2)
    roles = {f["role"]: f for f in out["faces"]}
    assert roles["load"]["centre_mm"] == pytest.approx([160, 5, 10])  # the joined 160 mm beam's end
    asked = run_case(tmp_path / "ask", "three_boxes_mixed.step", **BEAM_KW)
    assert asked["error"] == "bodies" and asked["touching"] is False
    assert [b["touches"] for b in asked["bodies"]] == [False, True, True]  # by volume: 28000 apart, 20000, 12000


def test_bodies_touching_only_along_an_edge_are_the_question(tmp_path):
    kw = dict(BEAM_KW, mesh_mm=2.0)
    out = run_case(tmp_path, "two_boxes_edge.step", **kw)
    assert out["ok"] is False and out["error"] == "bodies" and out["touching"] is True
    assert all(b["touches"] for b in out["bodies"])


def test_a_gap_under_the_touching_tolerance_is_joined_like_touching(tmp_path):
    out = run_case(tmp_path, "two_boxes_tiny_gap.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 100.0, "direction": "down"}], mesh_mm=4.0)
    assert out["ok"] and out["fused"] == 2
    assert out["max_disp_mm"] == pytest.approx(0.165, rel=0.07)  # one 120 mm cantilever, as two_boxes_touching


def test_the_body_gaps_are_measured_once_per_study_and_reused(tmp_path):
    first = run_case(tmp_path, "two_boxes_touching.step", **BEAM_KW)
    assert first["ok"] and first["fused"] == 2
    cached = tmp_path / "bodies.json"
    data = json.loads(cached.read_text(encoding="utf-8"))
    assert data["n"] == 2 and data["gaps"][0][1] <= 1e-3
    data["gaps"] = [[0.0, 50.0], [50.0, 0.0]]  # the next run of the study trusts what the first measured
    cached.write_text(json.dumps(data), encoding="utf-8")
    again = run_case(tmp_path, "two_boxes_touching.step", **BEAM_KW)
    assert again["ok"] is False and again["error"] == "bodies"


def test_a_mesh_only_job_counts_nodes_and_solves_nothing(tmp_path):
    full = run_case(tmp_path / "full", "beam_200x20x10.step", **BEAM_KW)
    job = tmp_path / "count"
    job.mkdir()
    shutil.copyfile(DATA / "beam_200x20x10.step", job / "part.step")
    write_job(job, JobSpec(analysis="static", step="part.step", frame="sw", material=MAT, mesh_mm=6.0,
                           mesh_only=True, picture="p.png"))
    out = freecad.run_job(job, cmd=FC, timeout_s=600)
    assert out["ok"] and out["mesh_only"] is True and out["nodes"] == full["nodes"] and out["mesh_mm"] == 6.0
    assert "max_stress_mpa" not in out and not (job / "ccx").exists() and not (job / "p.png").exists()


def test_a_face_word_the_part_lacks_is_the_question_before_any_mesh(tmp_path):
    # the 2026-12-18 upright pipe: "fixed at one end, 50 N down on the other" guessed left and right, but the tube's
    # only flat faces are its two ends. The faces are looked up before anything is meshed: no node count, no solve.
    out = run_case(tmp_path, "tube_20x100x20.step", analysis="static", supports=[{"face": "left"}],
                   loads=[{"face": "right", "force_n": 50.0, "direction": "down"}], mesh_mm=3.0)
    assert out["ok"] is False and out["error"] == "faces" and "nodes" not in out
    assert out["message"] == ("The tube 20x100x20 has no left or right face, sir; its flat ends are the top and "
                              "the bottom. Which is held, and which gets the load?")
    assert not (tmp_path / fc_pure.SOLVER_DIR).exists()


def test_the_tubes_ends_are_found_by_their_words(tmp_path):
    out = run_case(tmp_path, "tube_20x100x20.step", analysis="static", supports=[{"face": "bottom"}],
                   loads=[{"face": "top", "force_n": 50.0, "direction": "down"}], mesh_mm=4.0)
    assert out["ok"] and out["max_stress_mpa"] > 0


ROOT_BENDING_MPA = 50.0 * 200.0 * 15.0 / (30 ** 4 / 12 - 3.141592653589793 * 10 ** 4 / 64)  # M c / I = 2.239 MPa


@pytest.mark.parametrize("mesh_mm", [5.0, 3.5])
def test_a_square_cantilever_reports_its_root_bending_stress_not_the_stress_further_up(tmp_path, mesh_mm):
    # 30 x 30 mm bar with a 10 mm hole, 200 mm tall, held at the bottom, 50 N sideways on the top: the real maximum
    # is at the held root, M c / I = 2.239 MPa. The raw peak sits at the fixed face's edge (an artefact of the rigid
    # hold), and the value kept for it was the one beyond twice the mesh from every edge, which is the stress well
    # up the bar (the 2026-12-18 hull-sized run: 1.03 MPa for 1.12, a safety factor of 34 for about 31). Now it is
    # the stress a first-mesh size (5 mm here) in from the held face.
    out = run_case(tmp_path, "square_bar_30x200x30_h10.step", analysis="static", supports=[{"face": "bottom"}],
                   loads=[{"face": "top", "force_n": 50.0, "direction": "right"}], mesh_mm=mesh_mm)
    assert out["ok"] and out["peak_edge"] == "support" and out["zone_empty"] is False
    assert out["zone_band_mm"] == pytest.approx(5.0)  # said as "the stress 5 mm in from the fixed face"
    assert 0.95 * ROOT_BENDING_MPA <= out["zone_max_stress_mpa"] <= 1.05 * ROOT_BENDING_MPA


NEAR_SCRIPT = r'''
import json, random, sys, time
sys.path.insert(0, SRC)
import numpy as np
import FreeCAD, Part
from jarvis.sim import fc_job

def case(shape, pick, within, n=5000):
    plains = [fc_job.plain_face(f, Part) for f in shape.Faces]
    faces_mm = [fc_job.face_in_mm(d, i) for i, d in enumerate(plains, start=1)]
    handles = [i for i, f in enumerate(shape.Faces, start=1) if pick(f)]
    bb = shape.BoundBox
    rnd = random.Random(7)
    xyz = np.array([(rnd.uniform(bb.XMin - 2, bb.XMax + 2), rnd.uniform(bb.YMin - 2, bb.YMax + 2),
                     rnd.uniform(bb.ZMin - 2, bb.ZMax + 2)) for _ in range(n)])
    t = time.time()
    got = fc_job.near_faces(xyz, handles, faces_mm, shape, within)
    took = time.time() - t
    truth = [min(shape.Faces[h - 1].distToShape(Part.Vertex(*map(float, p)))[0] for h in handles) <= within
             for p in xyz]
    wrong = sum(1 for g, w in zip(got, truth) if g != w)
    return {"wrong": wrong, "near": sum(truth), "seconds": took}

cyl = lambda f: isinstance(f.Surface, Part.Cylinder)
rod = Part.makeCylinder(10, 100, FreeCAD.Vector(1, 2, 3), FreeCAD.Vector(0, 1, 0))
plate = Part.makeBox(40, 40, 20).cut(Part.makeCylinder(5, 20, FreeCAD.Vector(20, 20, 0)))
half = Part.makeCylinder(10, 50, FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 120)
# trimmed round faces: their UV box is bigger than the face (an end cut at 45 degrees, a cross-hole through a rod)
cutter = Part.makeBox(60, 60, 60, FreeCAD.Vector(-30, -30, 0))
cutter.rotate(FreeCAD.Vector(0, 0, 40), FreeCAD.Vector(1, 0, 0), 45)
slant = Part.makeCylinder(10, 60).cut(cutter)
crossed = Part.makeCylinder(10, 60).cut(Part.makeCylinder(6, 40, FreeCAD.Vector(-20, 0, 30), FreeCAD.Vector(1, 0, 0)))
outer = lambda f: isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - 10) < 1e-6
out = {"rod": case(rod, cyl, 3.0), "hole": case(plate, cyl, 3.0), "arc": case(half, cyl, 3.0),
       "slant": case(slant, outer, 3.0), "crossed": case(crossed, outer, 3.0)}
open(OUT, "w").write(json.dumps(out))
'''


def test_the_band_of_a_round_held_face_is_measured_right_and_fast(tmp_path):
    """near_faces on curved held faces (a rod's round side, a hole, a 120-degree arc, a side cut off at 45 degrees,
    a side with a cross-hole through it) agrees with FreeCAD's own distance for every node, and is quick enough
    for a big mesh (a node a fraction of a millisecond)."""
    import subprocess
    out = tmp_path / "near.json"
    script = tmp_path / "near.py"
    script.write_text(f"SRC = {str(freecad.SRC_ROOT)!r}\nOUT = {str(out)!r}\n" + NEAR_SCRIPT, encoding="utf-8")
    proc = subprocess.run([str(FC), "-c", f"exec(open({str(script)!r}, encoding='utf-8').read())"], timeout=300,
                          capture_output=True, text=True)
    assert out.is_file(), proc.stdout[-2000:] + proc.stderr[-2000:]
    cases = json.loads(out.read_text(encoding="utf-8"))
    for name, c in cases.items():
        assert c["wrong"] == 0 and c["near"] > 50, (name, c)
        # under 0.05 ms a node, the face's own set-up included (distToShape takes ~0.2 ms a node)
        assert c["seconds"] < 5000 * 0.05e-3, (name, c)
