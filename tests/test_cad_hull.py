"""The hull() helper for cad_script scripts (jarvis/cad/child_lib/jarvis_cad), run in the real CadQuery venv.

Every case must be one valid solid whose box is length x beam x depth within 1 %, and a hollow one must have walls
about as thick as asked. Marked real_cadquery and skipped when the venv isn't on this PC."""

import json
import math
import subprocess
from pathlib import Path

import pytest

from jarvis.cad import script_run
from jarvis.cad.script_check import guard

CQ_PYTHON = Path(r"C:\Jarvis-CAD\.venv\Scripts\python.exe")
LIB = Path(script_run.__file__).resolve().with_name("child_lib")

SIZES = [(200, 60, 30, 1.5), (600, 180, 90, 3), (3000, 1200, 450, 8), (6000, 1800, 700, 12)]
SHAPES = [("pointed", "transom"), ("round", "pointed"), ("pointed", "pointed")]
CASES = []
for i, (length, beam, depth, wall) in enumerate(SIZES):
    for j, (bow, stern) in enumerate(SHAPES):
        rocker = round(depth * 0.15, 1) if (i + j) % 2 else 0.0
        CASES.append(dict(length=length, beam=beam, depth=depth, bow=bow, stern=stern, rocker=rocker))
        CASES.append(dict(length=length, beam=beam, depth=depth, bow=bow, stern=stern, rocker=rocker, wall=wall,
                          seats=2 if j != 1 else 3, bilge=2 + j))

PROBE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import cadquery as cq
from jarvis_cad import hull
out = []
for c in json.loads(sys.argv[2]):
    points = c.pop("_points", [])
    c.pop("_error", None)
    try:
        wp = hull(**c)
        s = wp.val()
        bb = s.BoundingBox()
        r = {"valid": bool(s.isValid()), "solids": len(wp.solids().vals()), "workplane": isinstance(wp, cq.Workplane),
             "box": [bb.xlen, bb.ylen, bb.zlen], "xmin": bb.xmin, "zmin": bb.zmin, "volume": s.Volume(),
             "top": wp.faces(">Z").val().geomType(),
             "inside": [bool(s.isInside(cq.Vector(*q), 1e-6)) for q in points]}
        w = c.get("wall")
        if w:
            x, half = c["length"] * 0.45, c["beam"] / 2
            inside = lambda y, z: bool(s.isInside(cq.Vector(x, y, z), 1e-6))
            r["side"] = [inside(half - w * 0.5, c["depth"] * 0.97), inside(half - w * 1.6, c["depth"] * 0.97)]
            r["bottom"] = [inside(0, w * 0.5), inside(0, w * 1.6)]
        out.append(r)
    except Exception as e:
        out.append({"error": f"{type(e).__name__}: {e}"})
print(json.dumps(out))
'''


@pytest.fixture(scope="module")
def results():
    proc = subprocess.run([str(CQ_PYTHON), "-I", "-c", PROBE, str(LIB), json.dumps(CASES)], capture_output=True,
                          text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("n", range(len(CASES)), ids=[
    f"{c['length']}-{c['bow']}-{c['stern']}{'-wall' if c.get('wall') else ''}" for c in CASES])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_every_hull_is_one_valid_solid_of_the_asked_size(results, n):
    c, r = CASES[n], results[n]
    assert "error" not in r, r
    assert r["valid"] and r["solids"] == 1 and r["workplane"]
    for got, want in zip(r["box"], (c["length"], c["beam"], c["depth"])):
        assert abs(got - want) <= want * 0.01, (r["box"], c)
    assert abs(r["xmin"]) < 0.01 * c["length"] and abs(r["zmin"]) < 0.01 * c["depth"]  # stern at x 0, keel at z 0
    if c.get("wall"):
        assert r["side"] == [True, False], r  # material half a wall in from the side, the boat's inside beyond
        assert r["bottom"] == [True, False], r


def test_the_guard_lets_a_script_import_the_hull_helper():
    assert guard("from jarvis_cad import hull\nresult = hull(3000, 1200, 450, wall=8, seats=2)") is None
    assert guard("import jarvis_cad\nresult = jarvis_cad.hull(300, 80, 40)") is None


@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_a_cad_script_can_use_the_hull_helper(tmp_path):
    src = "from jarvis_cad import hull\nresult = hull(300, 80, 40, rocker=5, wall=2, seats=2)\n"
    out = script_run.run_script(src, tmp_path / "w", python=CQ_PYTHON, timeout=120)
    assert out["ok"] is True, out
    m = out["metrics"]
    assert m["solids"] == 1 and m["valid"] and [round(v) for v in m["bbox"]] == [300, 80, 40]


# --- race boats: a closed deck with a cockpit, the widest point anywhere (to the transom), rocker at one end, a chine

def _half(t, beam, widest):
    """The plan's half-beam for a pointed bow and a transom (as hull() draws it) at t of the length from the stern."""
    if t >= widest:
        u = (t - widest) / (1 - widest)
        return beam / 2 * (1 - u ** 2)
    drop = 0.22 * min(widest / 0.45, 1)  # a transom 78 % of the beam, wider as the widest point moves aft
    return beam / 2 * (1 - drop * ((widest - t) / widest) ** 2)


def _race(**c):
    """A case and the points that must be inside (True) or outside (False) the solid."""
    L, B, D = c["length"], c["beam"], c["depth"]
    w = c.get("widest_at", 0.45)
    pts = []
    if c.get("cockpit"):
        x0, x1, wf, cd = c["cockpit"]
        xm = (x0 + x1) / 2
        cw = wf * B / 2
        y_deck = (cw + _half(xm, B, w)) / 2
        pts += [((xm * L, 0, D - cd / 2), False),  # the cockpit is cut out
                ((xm * L, y_deck, D - min(cd, c.get("wall") or cd) / 2), True)]  # deck beside it
        if c.get("wall"):
            pts += [((xm * L, y_deck, D - c["wall"] * 2.5), False)]  # under a hollow hull's deck: the inside
    yw = _half(w, B, w) - (c["wall"] * 0.5 if c.get("wall") else _half(w, B, w) * 0.03)  # in a hollow one's wall
    pts += [((max(w * L, 1), yw, D * 0.97), True)]  # full width where it is widest
    if w < 0.2:
        pts += [((L * 0.004, B / 2 * 0.95, D * 0.97), True)]  # a transom the full beam
    else:
        pts += [((min(w + 0.35, 0.95) * L, yw, D * 0.97), False)]  # narrower further forward
    if c.get("rocker_stern") == 0 and not c.get("wall"):
        pts += [((L * 0.03, 0, D * 0.01), True)]  # the keel stays down at the stern
    if c.get("rocker_bow"):
        pts += [((L * 0.92, 0, c["rocker_bow"] * 0.4), False)]  # and rises toward the bow
    return dict(c, _points=[list(q) for q, _ in pts]), [v for _, v in pts]


RACE = [
    _race(length=500, beam=150, depth=70, widest_at=0, rocker_bow=30, rocker_stern=0, bilge=3.5, deck="closed",
          cockpit=(0.2, 0.65, 0.3, 30)),
    _race(length=600, beam=180, depth=90, wall=3, deck="closed", cockpit=(0.25, 0.6, 0.35, 10), chine=0.4,
          widest_at=0.3, rocker_bow=20),
    _race(length=300, beam=120, depth=35, widest_at=0.05, rocker_bow=12, rocker_stern=0, chine=0.5,
          cockpit=(0.15, 0.55, 0.25, 15)),
    _race(length=3000, beam=1200, depth=450, chine=0.35, rocker=60),
    _race(length=600, beam=180, depth=90, wall=3, chine=0.5, rocker_bow=25, rocker_stern=0, seats=2),
    _race(length=6000, beam=1800, depth=700, wall=12, deck="closed", cockpit=(0.3, 0.7, 0.4, 300), widest_at=0.1,
          rocker_bow=150, rocker_stern=0, chine=0.4),
    # the bottom rising nearly to the deck at the bow, as a race boat's sketch has it
    _race(length=400, beam=140, depth=50, wall=2, deck="closed", cockpit=(0.15, 0.5, 0.3, 8), widest_at=0,
          rocker_bow=42, rocker_stern=0, chine=0.4),
]
ERRORS = [
    (dict(length=500, beam=150, depth=70, wall=3, cockpit=(0.2, 0.6, 0.3, 10)), "closed"),  # open: no deck to cut
    (dict(length=500, beam=150, depth=70, cockpit=(0.2, 0.95, 0.3, 10)), "wider than the deck"),
    (dict(length=500, beam=150, depth=70, cockpit=(0.6, 0.2, 0.3, 10)), "cockpit"),
    (dict(length=500, beam=150, depth=70, stern="pointed", widest_at=0.05), "widest_at"),
    (dict(length=500, beam=150, depth=70, chine=0.99), "chine"),
    (dict(length=500, beam=150, depth=70, rocker_bow=63), "rocker_bow"),
    (dict(length=500, beam=150, depth=70, rocker=50), "rocker"),  # both ends: still at most 0.6 of the depth
    (dict(length=500, beam=150, depth=70, deck="lid"), "deck"),
    (dict(length=500, beam=150, depth=70, deck="closed", wall=3, seats=1), "seats"),
]


@pytest.fixture(scope="module")
def race_results():
    cases = [c for c, _ in RACE] + [c for c, _ in ERRORS] + [
        dict(length=600, beam=180, depth=90, rocker=20, wall=3), dict(length=600, beam=180, depth=90, rocker_bow=20,
                                                                    rocker_stern=10, wall=3)]
    proc = subprocess.run([str(CQ_PYTHON), "-I", "-c", PROBE, str(LIB), json.dumps(cases)], capture_output=True,
                          text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("n", range(len(RACE)), ids=[
    f"{c['length']}-w{c.get('widest_at', 0.45)}{'-deck' if c.get('deck') else ''}{'-cockpit' if c.get('cockpit') else ''}"
    f"{'-chine' if c.get('chine') else ''}{'-wall' if c.get('wall') else ''}" for c, _ in RACE])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_race_boat_hulls_are_one_valid_solid_with_the_asked_shape(race_results, n):
    (c, want), r = RACE[n], race_results[n]
    assert "error" not in r, r
    assert r["valid"] and r["solids"] == 1
    for got, size in zip(r["box"], (c["length"], c["beam"], c["depth"])):
        assert abs(got - size) <= size * 0.01, (r["box"], c)
    assert abs(r["zmin"]) < 0.01 * c["depth"]
    assert r["inside"] == want, list(zip(c["_points"], r["inside"], want))
    if c.get("deck") or not c.get("wall"):
        assert r["top"] == "PLANE"  # a clean flat deck, no creases from the loft


@pytest.mark.parametrize("n", range(len(ERRORS)), ids=[e for _, e in ERRORS])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_race_boat_options_that_cant_work_say_why(race_results, n):
    r = race_results[len(RACE) + n]
    assert "error" in r and r["error"].startswith("ValueError: hull():") and ERRORS[n][1] in r["error"], r


@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_rocker_alone_is_still_both_ends_as_before(race_results):
    a, b = race_results[-2], race_results[-1]
    assert "error" not in a and "error" not in b
    assert abs(a["volume"] - b["volume"]) < a["volume"] * 1e-6


@pytest.mark.parametrize("n", range(len(__import__("jarvis.tools.cad_script", fromlist=["EXAMPLES"]).EXAMPLES)))
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_every_example_in_the_tool_description_builds_one_valid_solid(tmp_path, n):
    from jarvis.tools.cad_script import EXAMPLES
    ask, src = EXAMPLES[n]
    src = src if src.startswith(("import", "from")) else "import cadquery as cq\n" + src
    assert guard(src) is None
    out = script_run.run_script(src, tmp_path / "w", python=CQ_PYTHON, timeout=120)
    assert out["ok"] is True, out
    assert out["metrics"]["solids"] == 1 and out["metrics"]["valid"]
    if "race boat" in ask:
        assert [round(v) for v in out["metrics"]["bbox"]] == [500, 160, 60]


# --- a V bottom (deadrise) with a keel line, and lifting strakes on the bottom ----------------------------------------

def _vee(**c):
    """A case and its points: on the keel line the bottom is at z 0; off it the V has risen."""
    L, B = c["length"], c["beam"]
    x = max(L * c.get("widest_at", 0.45), 1)  # where the keel is lowest and the beam full
    off = B / 2 * 0.3
    rise = math.tan(math.radians(c["deadrise"])) * off
    above = c["wall"] * 0.5 if c.get("wall") else rise * 0.5 + 0.5  # in a hollow one's bottom
    pts = [((x, 0, 0.3), True), ((x, off, rise * 0.5), False), ((x, off, rise + above), True)]
    return dict(c, _points=[list(q) for q, _ in pts]), [v for _, v in pts]


VEE = [
    _vee(length=500, beam=150, depth=40, deadrise=15, widest_at=0.1, rocker_bow=30, rocker_stern=0),
    _vee(length=500, beam=150, depth=40, deadrise=15, widest_at=0.1, rocker_bow=30, rocker_stern=0,
         strakes=(1, 0.5)),
    _vee(length=500, beam=150, depth=40, deadrise=15, widest_at=0.1, rocker_bow=30, rocker_stern=0,
         strakes=(1, 0.8)),
    _vee(length=500, beam=150, depth=40, deadrise=15, widest_at=0.1, rocker_bow=30, rocker_stern=0, chine=0.5,
         deck="closed", cockpit=(0.2, 0.5, 0.25, 15), strakes=(2, 0.5)),
    _vee(length=600, beam=180, depth=45, wall=2, deck="closed", deadrise=12, widest_at=0, rocker_bow=35,
         rocker_stern=0, strakes=(2, 0.5)),
    _vee(length=3000, beam=1200, depth=450, deadrise=20, rocker=60),
    _vee(length=6000, beam=1800, depth=600, wall=10, deadrise=18, chine=0.4, seats=2, strakes=(3, 0.6)),
]
VEE_ERRORS = [
    (dict(length=500, beam=150, depth=40, strakes=(1, 0.5)), "deadrise"),  # strakes need a V bottom
    (dict(length=500, beam=150, depth=40, deadrise=50), "deadrise"),
    (dict(length=500, beam=150, depth=40, deadrise=15, strakes=(5, 0.5)), "strakes"),
    (dict(length=500, beam=150, depth=40, deadrise=15, strakes=(1, 0)), "strakes"),
    (dict(length=500, beam=150, depth=40, deadrise=15, strakes="two"), "strakes"),
]


@pytest.fixture(scope="module")
def vee_results():
    cases = [c for c, _ in VEE] + [c for c, _ in VEE_ERRORS]
    proc = subprocess.run([str(CQ_PYTHON), "-I", "-c", PROBE, str(LIB), json.dumps(cases)], capture_output=True,
                          text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("n", range(len(VEE)), ids=[
    f"{c['length']}-d{c['deadrise']}{'-strakes' + str(c['strakes'][0]) if c.get('strakes') else ''}"
    f"{'-chine' if c.get('chine') else ''}{'-wall' if c.get('wall') else ''}" for c, _ in VEE])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_vee_bottoms_and_strakes_are_one_valid_solid_in_the_asked_box(vee_results, n):
    (c, want), r = VEE[n], vee_results[n]
    assert "error" not in r, r
    assert r["valid"] and r["solids"] == 1
    for got, size in zip(r["box"], (c["length"], c["beam"], c["depth"])):
        assert abs(got - size) <= size * 0.01, (r["box"], c)
    assert abs(r["zmin"]) < 0.01 * c["depth"]  # strakes never hang below the keel
    assert r["inside"] == want, list(zip(c["_points"], r["inside"], want))


@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_strakes_add_a_little_material_and_longer_ones_more(vee_results):
    plain, half, long_ = (vee_results[i]["volume"] for i in range(3))
    assert plain < half < long_ < plain * 1.03


@pytest.mark.parametrize("n", range(len(VEE_ERRORS)), ids=[f"{e}-{i}" for i, (_, e) in enumerate(VEE_ERRORS)])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_vee_and_strake_options_that_cant_work_say_why(vee_results, n):
    r = vee_results[len(VEE) + n]
    assert "error" in r and r["error"].startswith("ValueError: hull():") and VEE_ERRORS[n][1] in r["error"], r


# --- straight, parallel sides: the full beam from the transom to parallel_to, then the taper to the bow ------------

def _par(points, **c):
    return dict(c, _points=[list(q) for q, _ in points]), [v for _, v in points]


PARALLEL = [
    _par([((5, 87.3, 38.8), True), ((125, 87.3, 38.8), True), ((240, 87.3, 38.8), True), ((375, 87.3, 38.8), False)],
         length=500, beam=180, depth=40, parallel_to=0.5, rocker_bow=30, rocker_stern=0, deadrise=14,
         strakes=(1, 0.6), deck="closed"),
    _par([((6, 99, 48.5), True), ((180, 99, 48.5), True), ((480, 99, 48.5), False), ((132, 0, 45), False)],
         length=600, beam=200, depth=50, wall=2, parallel_to=0.4, deck="closed", cockpit=(0.1, 0.35, 0.3, 10),
         chine=0.4),
    _par([((30, 995, 450), True), ((2000, 995, 450), True), ((5500, 995, 450), False)],  # in the 10 mm side
         length=6000, beam=2000, depth=480, wall=10, parallel_to=0.6, rocker_bow=100, seats=2),
]
PARALLEL_ERRORS = [
    (dict(length=500, beam=150, depth=40, parallel_to=0.5, widest_at=0.3), "parallel_to"),
    (dict(length=500, beam=150, depth=40, parallel_to=0.95), "parallel_to"),
    (dict(length=500, beam=150, depth=40, parallel_to=0.5, stern="pointed"), "parallel_to"),
]


@pytest.fixture(scope="module")
def parallel_results():
    cases = [c for c, _ in PARALLEL] + [c for c, _ in PARALLEL_ERRORS]
    proc = subprocess.run([str(CQ_PYTHON), "-I", "-c", PROBE, str(LIB), json.dumps(cases)], capture_output=True,
                          text=True, timeout=900)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("n", range(len(PARALLEL)), ids=[f"{c['length']}-to{c['parallel_to']}" for c, _ in PARALLEL])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_parallel_sides_keep_the_full_beam_to_where_asked(parallel_results, n):
    (c, want), r = PARALLEL[n], parallel_results[n]
    assert "error" not in r, r
    assert r["valid"] and r["solids"] == 1
    for got, size in zip(r["box"], (c["length"], c["beam"], c["depth"])):
        assert abs(got - size) <= size * 0.01, (r["box"], c)
    assert r["inside"] == want, list(zip(c["_points"], r["inside"], want))


@pytest.mark.parametrize("n", range(len(PARALLEL_ERRORS)), ids=[str(i) for i in range(len(PARALLEL_ERRORS))])
@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_parallel_options_that_cant_work_say_why(parallel_results, n):
    r = parallel_results[len(PARALLEL) + n]
    assert "error" in r and r["error"].startswith("ValueError: hull():") and "parallel_to" in r["error"], r
