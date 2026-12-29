"""The cad_script guard and checks: pure functions over the child's measurements (no CadQuery needed)."""

import pytest

from jarvis.cad.geometry import CadError
from jarvis.cad.script_check import Expect, check, guard, mismatch, parse_expect

GOOD = """import cadquery as cq
import math

result = cq.Workplane("XY").box(80, 50, 5).faces(">Z").workplane().rect(64, 34, forConstruction=True).vertices().hole(5)
"""


def metrics(bbox=(80, 50, 5), solids=1, valid=True, holes=(), volume=19000.0):
    return {"solids": solids, "valid": valid, "bbox": list(bbox), "volume": volume,
            "holes": [{"d": d, "angle": a, "at": [0, 0, 0], "axis": [0, 0, 1]} for d, a in holes]}


# --- the guard --------------------------------------------------------------------------------------------------

def test_a_plain_cadquery_script_passes_the_guard():
    assert guard(GOOD) is None
    assert guard("from cadquery import *\nimport numpy as np\nresult = Workplane().box(1, 1, 1)") is None


@pytest.mark.parametrize("src, word", [
    ("import os\nresult = 1", "os"),
    ("import cadquery as cq, subprocess\nresult = 1", "subprocess"),
    ("from pathlib import Path\nresult = 1", "pathlib"),
    ("import OCP\nresult = 1", "OCP"),
    ("result = open('x.txt', 'w')", "open"),
    ("result = eval('1')", "eval"),
    ("exec('x = 1')", "exec"),
    ("m = __import__('os')", "__import__"),
    ("result = getattr(1, 'real')", "getattr"),
    ("x = (1).__class__", "__class__"),
    ("import cadquery as cq\nr = cq.Workplane().box(1, 1, 1)\ncq.exporters.export(r, 'a.step')", "export"),
])
def test_the_guard_refuses_what_a_part_script_never_needs(src, word):
    problem = guard(src)
    assert problem is not None and word in problem


def test_the_guard_reports_a_syntax_error_with_its_line():
    problem = guard("import cadquery as cq\nresult = cq.Workplane(\n")
    assert problem is not None and "SyntaxError" in problem and "line" in problem


def test_an_empty_script_is_refused():
    assert "empty" in guard("   \n")


# --- the expectations ---------------------------------------------------------------------------------------------

def test_expectations_are_read_from_the_tool_arguments():
    e = parse_expect({"size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5, "count": 4}]})
    assert e == Expect(size=(80.0, 50.0, 5.0), tol=1.0, holes=((5.0, 4),))
    loose = parse_expect({"size_mm": [80, None, "90"], "size_tolerance_mm": 5, "holes": None})
    assert loose.size == (80.0, None, 90.0) and loose.tol == 5.0 and loose.holes == ()


@pytest.mark.parametrize("args", [
    {}, {"size_mm": [80, 50]}, {"size_mm": [80, 50, -5]}, {"size_mm": "big"}, {"size_mm": [None, None, None]},
    {"size_mm": [80, 50, 5], "size_tolerance_mm": 0}, {"size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5}]},
    {"size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5, "count": 0}]},
])
def test_unreadable_expectations_are_a_sentence_for_the_model(args):
    with pytest.raises(CadError, match="size_mm|size_tolerance_mm|holes"):
        parse_expect(args)


# --- the checks ----------------------------------------------------------------------------------------------------

def test_a_part_that_matches_passes_in_any_orientation():
    e = parse_expect({"size_mm": [5, 80, 50], "holes": [{"diameter_mm": 5, "count": 4}]})
    m = metrics(holes=[(5.0, 360.0)] * 4)
    assert mismatch(check(e, m)) is None


def test_a_wrong_size_is_reported_with_both_numbers():
    e = parse_expect({"size_mm": [100, 60, 40]})
    reason = mismatch(check(e, metrics(bbox=(100, 60, 38))))
    assert reason == "The part measured 100 x 60 x 38 mm, not 100 x 60 x 40."


def test_an_open_size_matches_anything_and_the_tolerance_is_used():
    e = parse_expect({"size_mm": [80, None, 90], "size_tolerance_mm": 3})
    assert mismatch(check(e, metrics(bbox=(80.5, 63, 92)))) is None
    assert mismatch(check(e, metrics(bbox=(80.5, 63, 94)))) is not None


def test_two_solids_fail_even_with_the_right_size():
    e = parse_expect({"size_mm": [80, 50, 5]})
    assert mismatch(check(e, metrics(solids=2))) == "The part is 2 separate solids, not one."


def test_an_invalid_shape_fails():
    e = parse_expect({"size_mm": [80, 50, 5]})
    assert "not a valid solid" in mismatch(check(e, metrics(valid=False)))


def test_holes_count_only_round_ones_of_the_asked_diameter():
    e = parse_expect({"size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5, "count": 4}]})
    m = metrics(holes=[(5.0, 360.0), (5.1, 359.0), (5.2, 360.0), (5.0, 90.0), (8.0, 360.0)])
    assert mismatch(check(e, m)) == "It has 3 round holes of 5 mm, not 4."
    m = metrics(holes=[(5.0, 360.0)] * 4)
    assert mismatch(check(e, m)) is None


def test_a_big_part_may_be_off_by_one_percent_of_its_size():
    # live 2026-12-17: a 3 m rowing boat "about 1.2 metres wide" measured 1205.02 mm and failed all four runs on the
    # flat 1 mm tolerance
    e = parse_expect({"size_mm": [3000, 1200, 450]})
    assert mismatch(check(e, metrics(bbox=(3000, 1205.02, 450.07)))) is None
    assert mismatch(check(e, metrics(bbox=(3000, 1220.64, 451.07)))) is not None  # 1.7 % off: still wrong
    small = parse_expect({"size_mm": [80, 50, 5]})
    assert mismatch(check(small, metrics(bbox=(80, 50, 6.2)))) is not None  # small parts keep the 1 mm
