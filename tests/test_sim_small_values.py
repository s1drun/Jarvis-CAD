"""A tiny real result is a number like any other (the 2026-12-18 hull_v3 run: 50 N spread over the 2.4 m hull's
floor peaks near 4e-5 MPa, and fc_job's round(x, 4) wrote 0): results keep six significant figures, the mesh table
names its value, and the spoken words stay sensible for very small stresses and very large safety factors."""

import ast
from pathlib import Path

import pytest

from jarvis.sim import fc_pure
from jarvis.sim.converge import Outcome, RunPoint
from jarvis.sim.materials import MATERIALS
from jarvis.sim.report import Finding, report_text, spoken
from jarvis.sim.study import FaceRef, Load, Study

FC_JOB = Path(fc_pure.__file__).with_name("fc_job.py")


@pytest.mark.parametrize("x, kept", [(4.123456789e-5, 4.12346e-5), (123456.789, 123457.0), (0.0, 0.0),
                                     (-2.000004e-9, -2.0e-9), (17.25, 17.25), (1.0e-12, 1.0e-12),
                                     (987654321.0, 987654000.0)])
def test_results_keep_six_significant_figures(x, kept):
    assert fc_pure.sig(x) == pytest.approx(kept, rel=1e-12, abs=0)


def test_sig_never_turns_a_real_value_into_zero():
    for x in (4e-5, 3.3e-9, 1e-30):
        assert fc_pure.sig(x) != 0


def test_fc_job_never_rounds_a_result_to_fixed_decimals():
    """Every round() left in fc_job is a geometric size (box, volume, face centre and area, the wall): results go
    through fc_pure.sig."""
    tree = ast.parse(FC_JOB.read_text(encoding="utf-8"))
    allowed = {"box_mm", "volume_mm3", "centre_mm", "area_mm2", "wall_mm"}
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                name = key.value if isinstance(key, ast.Constant) else None
                if name not in allowed and any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "round"
                                               for n in ast.walk(value)):
                    bad.append(name)
        if isinstance(node, ast.keyword) and node.arg not in allowed:
            if any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "round" for n in ast.walk(node.value)):
                bad.append(node.arg)
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
                    if any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "round"
                           for n in ast.walk(node.value)):
                        bad.append(t.slice.value)
    assert bad == []


def hull_finding(stress=4.2e-5, disp=3.1e-6, **kw):
    base = dict(part="hull_v3", kind="strength", held="Fixed at the bottom", loaded="50 N down on the top face",
                material=MATERIALS["pla"], value=stress, stress_mpa=stress, stress_where="on the top face",
                disp_mm=disp, disp_where="on the top face", mesh_mm=96.9, wall_mm=6.0)
    base.update(kw)
    return Finding(**base)


def test_a_tiny_stress_is_said_in_pascals_and_a_huge_factor_is_not_a_silly_figure():
    text = spoken(hull_finding())
    assert "peaks at 42 Pa on the top face" in text
    assert "far stronger than this load needs (a safety factor over 1,000 for printed PLA)" in text
    assert "833,333" not in text and "safety factor of about" not in text


def test_a_tiny_move_is_said_as_under_a_ten_thousandth_of_a_millimetre():
    assert "moves under 0.0001 mm on the top face" in spoken(hull_finding())
    assert "moves 0.0043 mm" in spoken(hull_finding(disp=0.0043))


def test_ordinary_numbers_are_said_as_before():
    text = spoken(hull_finding(stress=0.23, disp=0.0043, value=0.23))
    assert "peaks at 0.23 MPa on the top face: a safety factor of about 152 for printed PLA." in text


def test_the_report_gives_a_huge_factor_honestly():
    f = hull_finding()
    study = Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    runs = [RunPoint(138.4, 210656, 4.0e-5, 3.0e-6, False, None, {}), RunPoint(96.9, 230000, 4.2e-5, 3.1e-6,
                                                                               False, None, {})]
    text = report_text(f, study, Outcome(True, 4.2e-5, False, runs, "", {}), [], "26.3.0", "26.3.0")
    assert "Safety factor: over 1,000" in text
    assert "mesh mm | nodes | peak stress MPa" in text and "138.4 | 210656 | 4e-05" in text


@pytest.mark.parametrize("kind, header", [("strength", "peak stress MPa"), ("heat", "peak temperature °C"),
                                          ("vibration", "first frequency Hz"), ("buckling", "buckling factor")])
def test_the_mesh_table_names_its_value(kind, header):
    study = Study(kind, part="bracket")
    runs = [RunPoint(4.0, 1000, 12.5, None, False, None, {})]
    text = report_text(None, study, Outcome(False, None, False, runs, "not_settled", {}), [], "26.3.0", None,
                       failure_text="no number")
    assert f"mesh mm | nodes | {header}" in text and "| value" not in text


def test_no_measurable_stress_is_said_honestly_and_never_crashes():
    text = spoken(hull_finding(stress=0.0, value=0.0, disp=0.0))
    assert "shows no measurable stress" in text and "safety factor" not in text and "peaks at" not in text
    study = Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    runs = [RunPoint(4.0, 1000, 0.0, 0.0, False, None, {}), RunPoint(2.8, 2900, 0.0, 0.0, False, None, {})]
    report = report_text(hull_finding(stress=0.0, value=0.0, disp=0.0), study,
                         Outcome(True, 0.0, False, runs, "", {}), [], "26.3.0", None)
    assert "Safety factor" not in report


def hull_runs():
    return [RunPoint(138.4, 210656, 2.45982e-05, 5.786e-07, False, None, {}),
            RunPoint(16.3, 284283, 2.46453e-05, 5.984e-07, False, None, {})]


def test_the_table_shows_every_value_the_study_settles_and_names_the_one_that_held_it_back():
    """The 2026-12-18 hull_v3 run: the stress agreed, the max move did not, and the table showed only the stress."""
    study = Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    out = Outcome(False, None, False, hull_runs(), "not_settled", {})
    text = report_text(None, study, out, [], "26.3.0", None, failure_text="no number")
    assert "mesh mm | nodes | peak stress MPa | max move mm" in text
    assert "138.4 | 210656 | 2.46e-05 | 5.786e-07" in text and "16.3 | 284283 | 2.465e-05 | 5.984e-07" in text
    assert ("Not settled: the max move still changed 3.3 % between the last two runs "
            "(about 15 % error left by the rule above).") in text
    assert "the peak stress still changed" not in text


def test_no_held_back_line_when_the_run_settled():
    study = Study("strength", part="hull_v3")
    runs = [RunPoint(138.4, 210656, 2.45982e-05, 5.786e-07, False, None, {}),
            RunPoint(16.3, 284283, 2.46453e-05, 5.80e-07, False, None, {})]
    text = report_text(hull_finding(), study, Outcome(True, 2.4e-5, False, runs, "", {}), [], "26.3.0", None)
    assert "Not settled:" not in text and "max move mm" in text


def test_an_artefact_with_no_node_to_measure_its_zone_on_says_so_in_the_table():
    study = Study("strength", part="stub", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    runs = [RunPoint(4.0, 10000, 10.0, 0.3, True, None, {}), RunPoint(3.0, 24000, 13.0, 0.3, True, None, {})]
    out = Outcome(False, None, True, runs, "artefact_not_settled", {"zone_empty": True, "zone_basis": "band"})
    text = report_text(None, study, out, [], "26.3.0", None, failure_text="no number")
    assert "the last run had no node where it is measured" in text and "and it did not." not in text


def test_an_artefact_that_did_not_settle_shows_the_zone_and_blames_the_zone_not_the_raw_peak():
    study = Study("strength", part="hull_v3", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=50.0, direction="down", direction_said=True),))
    runs = [RunPoint(4.0, 10000, 10.0, 0.3, True, 2.0, {}), RunPoint(3.0, 24000, 13.0, 0.3, True, 2.6, {})]
    out = Outcome(False, None, True, runs, "artefact_not_settled", {})
    text = report_text(None, study, out, [], "26.3.0", None, failure_text="no number")
    assert "mesh mm | nodes | raw peak MPa | zone away from the edge MPa | max move mm" in text
    assert "4.0 | 10000 | 10 | 2 | 0.3" in text and "3.0 | 24000 | 13 | 2.6 | 0.3" in text
    assert "Not settled: the zone value still changed" in text and "the peak stress still changed" not in text
