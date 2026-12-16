"""child.py on real CadQuery geometry: measurements and hole finding."""
import json
import subprocess
import sys

from conftest import BENCH


def run(code, tmp_path):
    (tmp_path / "part.py").write_text(code, encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(BENCH / "child.py"), str(tmp_path / "part.py"), str(tmp_path)],
                   timeout=120, check=True)
    return json.loads((tmp_path / "metrics.json").read_text())


def test_plate_with_holes(tmp_path):
    out = run("import cadquery as cq\nresult = cq.Workplane('XY').box(80, 50, 5).faces('>Z').workplane()"
              ".rect(64, 34, forConstruction=True).vertices().hole(5)", tmp_path)
    m = out["metrics"]
    assert m["solids"] == 1 and m["valid"] and m["bbox"] == [80, 50, 5]
    holes = [h for h in m["holes"] if h["angle"] > 300]
    assert len(holes) == 4 and all(abs(h["d"] - 5) < 1e-6 for h in holes)
    assert (tmp_path / "part.step").exists() and (tmp_path / "part.stl").exists()


def test_boss_is_not_a_hole_and_fillet_is_partial(tmp_path):
    code = ("import cadquery as cq\n"
            "box = cq.Workplane('XY').box(40, 40, 20, centered=(True, True, False)).faces('>Z').shell(-2)\n"
            "box = box.edges('|Z').fillet(1)\n"
            "result = box.union(cq.Workplane('XY').circle(4).extrude(10))\n")
    m = run(code, tmp_path)["metrics"]
    assert all(h["angle"] < 300 for h in m["holes"])  # inner fillets only; the boss is convex


def test_error_reports_script_line(tmp_path):
    out = run("import cadquery as cq\n\nresult = cq.Workplane('XY').box(10, 10)\n", tmp_path)
    assert not out["ok"]
    assert 'File "part.py", line 3' in out["error"] and "TypeError" in out["error"]


def test_syntax_error(tmp_path):
    out = run("import cadquery as cq\nresult = (\n", tmp_path)
    assert not out["ok"] and "SyntaxError" in out["error"]


def test_part_found_without_result_variable(tmp_path):
    out = run("import cadquery as cq\npart = cq.Workplane('XY').box(1, 2, 3)\n", tmp_path)
    assert out["ok"] and out["metrics"]["part_from"] == "part"


def test_sketch_only_is_an_error(tmp_path):
    out = run("import cadquery as cq\nresult = cq.Workplane('XY').rect(10, 10)\n", tmp_path)
    assert not out["ok"] and "no solid" in out["error"]
