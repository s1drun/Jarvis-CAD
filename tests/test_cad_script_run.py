"""Running one CadQuery script in the CadQuery venv's process: the runner with a fake process, and one real smoke
test (marked real_cadquery, skipped when the venv isn't there)."""

import json
import subprocess
from pathlib import Path

import pytest

from jarvis.cad import script_run
from jarvis.cad.script_run import CHILD_PY, run_script


class FakeProc:
    def __init__(self, write=None, code=0, stderr="", hang=False):
        self.write, self.returncode, self._stderr, self.hang = write, code, stderr, hang
        self.pid = 4242
        self.calls = 0

    def communicate(self, timeout=None):
        self.calls += 1
        if self.hang and self.calls == 1:
            raise subprocess.TimeoutExpired("python", timeout)
        return "", self._stderr


def fake_popen(proc, seen):
    def popen(argv, **kwargs):
        seen.append((argv, kwargs))
        if proc.write is not None:
            out = Path(argv[-1])
            (out / "result.json").write_text(json.dumps(proc.write), encoding="utf-8")
        return proc
    return popen


def test_the_script_runs_isolated_in_the_given_python_and_its_result_is_read(tmp_path):
    seen = []
    result = {"ok": True, "metrics": {"solids": 1, "bbox": [1, 2, 3]}}
    out = run_script("import cadquery as cq\nresult = 1", tmp_path / "work", python=Path("C:/cq/python.exe"),
                     timeout=60, popen=fake_popen(FakeProc(write=result), seen), kill_tree=lambda pid: None)
    assert out == result
    argv, kwargs = seen[0]
    assert argv[:3] == [str(Path("C:/cq/python.exe")), "-I", str(CHILD_PY)]
    script = Path(argv[3])
    assert script.read_text(encoding="utf-8").startswith("import cadquery")
    assert Path(kwargs["cwd"]) == tmp_path / "work"
    assert "PYTHONPATH" not in kwargs["env"]


def test_a_script_that_runs_too_long_is_stopped_with_its_whole_process_tree(tmp_path):
    killed = []
    proc = FakeProc(hang=True)
    out = run_script("x", tmp_path / "w", python=Path("p.exe"), timeout=60,
                     popen=fake_popen(proc, []), kill_tree=killed.append)
    assert killed == [4242]
    assert out["ok"] is False and "more than 60 s" in out["error"]


def test_a_crashed_process_reports_its_last_lines(tmp_path):
    proc = FakeProc(code=3, stderr="line1\nSegmentation fault in TKBool\n")
    out = run_script("x", tmp_path / "w", python=Path("p.exe"), timeout=60,
                     popen=fake_popen(proc, []), kill_tree=lambda pid: None)
    assert out["ok"] is False and "exit code 3" in out["error"] and "TKBool" in out["error"]


def test_a_missing_cadquery_python_is_a_sentence(tmp_path):
    def popen(argv, **kwargs):
        raise FileNotFoundError(argv[0])
    out = run_script("x", tmp_path / "w", python=Path("C:/nowhere/python.exe"), timeout=60, popen=popen,
                     kill_tree=lambda pid: None)
    assert out["ok"] is False and out.get("setup") is True and "CadQuery" in out["error"]


CQ_PYTHON = Path(r"C:\Jarvis-CAD\.venv\Scripts\python.exe")


@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_real_child_builds_measures_exports_and_draws_a_plate(tmp_path):
    src = ('import cadquery as cq\n'
           'result = (cq.Workplane("XY").box(80, 50, 5).faces(">Z").workplane()\n'
           '          .rect(64, 34, forConstruction=True).vertices().hole(5))\n')
    out = run_script(src, tmp_path / "work", python=CQ_PYTHON, timeout=120)
    assert out["ok"] is True, out
    m = out["metrics"]
    assert m["solids"] == 1 and m["valid"] is True
    assert sorted(round(v) for v in m["bbox"]) == [5, 50, 80]
    assert sum(1 for h in m["holes"] if abs(h["d"] - 5) < 0.3 and h["angle"] >= 300) == 4
    work = tmp_path / "work"
    assert (work / "part.step").stat().st_size > 1000 and (work / "part.stl").stat().st_size > 1000
    assert (work / "part.png").stat().st_size > 1000


@pytest.mark.real_cadquery
@pytest.mark.skipif(not CQ_PYTHON.exists(), reason="the CadQuery venv isn't on this PC")
def test_real_child_reports_the_scripts_own_error_line(tmp_path):
    out = run_script("import cadquery as cq\nx = 1\nresult = cq.Workplane().box(1, 1)\n", tmp_path / "w",
                     python=CQ_PYTHON, timeout=120)
    assert out["ok"] is False
    assert 'File "part.py", line 3' in out["error"] and "TypeError" in out["error"]


def test_the_tests_never_start_a_real_cadquery_process_unless_marked(tmp_path):
    with pytest.raises(AssertionError, match="no real processes"):
        script_run.POPEN(["python.exe"])
