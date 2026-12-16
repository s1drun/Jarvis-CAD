"""The checker on hand-made metrics: no CadQuery needed."""
import json

import checker
from conftest import BENCH


def metrics(bbox=(80, 50, 5), solids=1, valid=True, volume=19607.0, holes=()):
    return {"bbox": list(bbox), "solids": solids, "valid": valid, "volume": volume, "holes": list(holes)}


def hole(d, at=(0, 0, 0), angle=360.0):
    return {"d": d, "angle": angle, "at": list(at), "axis": [0, 0, 1]}


PLATE = {"bbox": [80, 50, 5], "bbox_tol": 0.5, "holes": [{"d": 5, "count": 4, "spread": [34, 64]}],
         "volume": [19300, 20000]}
FOUR = [hole(5, (x, y, 0)) for x in (-32, 32) for y in (-17, 17)]


def by_name(checks):
    return {c.name: c for c in checks}


def test_good_plate_passes():
    cs = checker.check(PLATE, {"metrics": metrics(holes=FOUR)})
    assert checker.passed(cs), [c for c in cs if not c.passed]
    assert [c.name for c in cs] == ["not_refused", "built", "valid", "solids", "bbox", "holes", "volume"]


def test_bbox_any_orientation():
    assert checker.passed(checker.check(PLATE, {"metrics": metrics(bbox=(5, 80, 50), holes=FOUR)}))


def test_bbox_off_by_more_than_tolerance_fails():
    c = by_name(checker.check(PLATE, {"metrics": metrics(bbox=(80, 50, 6), holes=FOUR)}))["bbox"]
    assert not c.passed and "80 x 50 x 6" not in c.detail  # detail lists sorted sizes
    assert "5 x 50 x 80" in checker.check(PLATE, {"metrics": metrics(holes=FOUR)})[4].detail


def test_bbox_range_tries_every_axis_order():
    exp = {"bbox_range": [[79, 81], [55, 100], [80, 100]]}
    assert checker.passed(checker.check(exp, {"metrics": metrics(bbox=(80, 85, 90))}))  # 85 is depth
    assert checker.passed(checker.check(exp, {"metrics": metrics(bbox=(90, 80, 72))}))
    assert not checker.passed(checker.check(exp, {"metrics": metrics(bbox=(80, 50, 90))}))


def test_wrong_hole_count_and_size():
    three = FOUR[:3]
    assert not by_name(checker.check(PLATE, {"metrics": metrics(holes=three)}))["holes"].passed
    big = [hole(6, h["at"]) for h in FOUR]
    assert not by_name(checker.check(PLATE, {"metrics": metrics(holes=big)}))["holes"].passed
    near = [hole(5.2, h["at"]) for h in FOUR]  # within the 0.3 mm default
    assert by_name(checker.check(PLATE, {"metrics": metrics(holes=near)}))["holes"].passed


def test_hole_pattern_spread():
    wrong = [hole(5, (x, y, 0)) for x in (-30, 30) for y in (-17, 17)]  # 60 apart, not 64
    c = by_name(checker.check(PLATE, {"metrics": metrics(holes=wrong)}))["holes"]
    assert not c.passed and "pattern" in c.detail


def test_bolt_circle():
    import math
    six = [hole(8, (35 * math.cos(a), 35 * math.sin(a), 0)) for a in [i * math.pi / 3 + 0.2 for i in range(6)]]
    exp = {"holes": [{"d": 8, "count": 6, "pcd": 70}]}
    assert checker.passed(checker.check(exp, {"metrics": metrics(holes=six)}))
    small = [hole(8, (30 * math.cos(i), 30 * math.sin(i), 0)) for i in range(6)]
    assert not checker.passed(checker.check(exp, {"metrics": metrics(holes=small)}))


def test_partial_cylinders_are_not_round_holes():
    fillets = [hole(5, (i, 0, 0), angle=90) for i in range(4)]  # inside-corner fillets of r 2.5
    assert not by_name(checker.check(PLATE, {"metrics": metrics(holes=fillets)}))["holes"].passed
    clip = {"holes": [{"d": 6, "count": 1, "min_angle": 180, "at_least": True}]}
    assert checker.passed(checker.check(clip, {"metrics": metrics(holes=[hole(6, angle=270)])}))


def test_two_solids_fail():
    c = by_name(checker.check(PLATE, {"metrics": metrics(solids=2, holes=FOUR)}))["solids"]
    assert not c.passed and c.detail == "2 (want 1)"


def test_invalid_shape_fails():
    assert not checker.passed(checker.check(PLATE, {"metrics": metrics(valid=False, holes=FOUR)}))


def test_volume_out_of_range():
    assert not by_name(checker.check(PLATE, {"metrics": metrics(volume=20500, holes=FOUR)}))["volume"].passed


def test_no_part_stops_after_built():
    cs = checker.check(PLATE, {"metrics": None, "error": "NameError: cq"})
    assert [c.name for c in cs] == ["not_refused", "built"]
    assert not cs[1].passed and "NameError" in cs[1].detail


def test_refusal_rules():
    no = {"refuse": True}
    assert checker.passed(checker.check(no, {"refused": True}))
    assert not checker.passed(checker.check(no, {"refused": False, "metrics": metrics()}))
    # saying no to a buildable part is a failure
    assert not by_name(checker.check(PLATE, {"refused": True}))["not_refused"].passed


def test_feedback_gives_measured_facts_not_expected_values():
    cs = checker.check(PLATE, {"metrics": metrics(bbox=(80, 50, 6), holes=FOUR[:2])})
    text = checker.feedback(cs, metrics(bbox=(80, 50, 6), holes=FOUR[:2]))
    assert "X 80 x Y 50 x Z 6" in text and "2 x 5 mm" in text
    assert "19300" not in text and "64" not in text


def test_every_request_is_well_formed():
    reqs = json.loads((BENCH / "requests.json").read_text(encoding="utf-8"))["requests"]
    assert len(reqs) == 30
    kinds = [r["kind"] for r in reqs]
    assert (kinds.count("family"), kinds.count("simple"), kinds.count("hard"), kinds.count("refuse")) == (10, 12, 5, 3)
    assert len({r["id"] for r in reqs}) == 30
    for r in reqs:
        e = r["expect"]
        if r["kind"] == "refuse":
            assert e == {"refuse": True}
        else:
            assert ("bbox" in e) != ("bbox_range" in e), r["id"]
            assert (BENCH / "reference" / f"{r['id']}.py").exists(), r["id"]
