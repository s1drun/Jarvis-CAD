"""The textbook cases' expected numbers are the formulas, and the validated version is recorded (no FreeCAD)."""

import json
import math

import pytest
from jarvis.sim import textbook
from jarvis.sim.textbook import CASES, record


def test_the_expected_values_are_the_textbook_formulas():
    assert CASES["cantilever"].expected == pytest.approx({"tip_mm": 0.800, "stress_mpa": 54.0}, rel=1e-3)
    assert CASES["plate_hole"].expected["peak_mpa"] == pytest.approx(62.8, rel=1e-3)
    assert CASES["cantilever_frequency"].expected["f1_hz"] == pytest.approx(203.8, rel=2e-3)
    assert CASES["column"].expected["factor"] == pytest.approx(4.569, rel=1e-3)
    assert CASES["bar_heat"].expected == pytest.approx({"mid_c": 60.0, "growth_mm": 0.0944}, rel=1e-3)
    assert [c.tolerance for c in CASES.values()] == [0.03, 0.05, 0.03, 0.05, 0.02]


def test_the_expected_values_follow_from_the_inputs_not_from_each_other():
    e, i = 200000.0, 20 * 10 ** 3 / 12
    assert CASES["cantilever"].expected["tip_mm"] == pytest.approx(100 * 200 ** 3 / (3 * e * i), rel=1e-3)
    mass = 7850.0 * 200e-6  # kg per metre of length: density times the 200 mm2 section
    f1 = 1.875104 ** 2 * math.sqrt(e * 1e6 * i * 1e-12 / (mass * 0.2 ** 4)) / (2 * math.pi)
    assert CASES["cantilever_frequency"].expected["f1_hz"] == pytest.approx(f1, rel=1e-3)


def test_record_writes_the_version(tmp_path):
    record(tmp_path, "26.3.0")
    assert json.loads((tmp_path / "sim_validated.json").read_text(encoding="utf-8"))["version"] == "26.3.0"


def test_record_makes_the_folder_and_replaces_an_older_version(tmp_path):
    record(tmp_path / "data", "26.2.0")
    record(tmp_path / "data", "26.3.0")
    assert json.loads((tmp_path / "data" / "sim_validated.json").read_text(encoding="utf-8"))["version"] == "26.3.0"


def test_every_case_names_a_step_that_exists():
    for case in CASES.values():
        assert (textbook.STEP_DIR / case.step).is_file(), case.step


def test_main_records_only_when_all_pass_and_never_in_the_real_data_folder(tmp_path, monkeypatch, capsys):
    fc = tmp_path / "freecadcmd.exe"
    fc.write_text("", encoding="utf-8")
    monkeypatch.setattr(textbook, "freecad_version", lambda cmd: "26.3.0")
    exact = {n: dict(c.expected) for n, c in CASES.items()}
    monkeypatch.setattr(textbook, "run_case", lambda name, cmd, workdir: exact[name])
    out = tmp_path / "data"
    assert textbook.main(["--freecad-cmd", str(fc), "--data-dir", str(out)]) == 0
    assert json.loads((out / "sim_validated.json").read_text(encoding="utf-8"))["version"] == "26.3.0"
    assert "cantilever" in capsys.readouterr().out
    off = {**exact, "column": {"factor": 5.5}}
    monkeypatch.setattr(textbook, "run_case", lambda name, cmd, workdir: off[name])
    (out / "sim_validated.json").unlink()
    assert textbook.main(["--freecad-cmd", str(fc), "--data-dir", str(out)]) == 1
    assert not (out / "sim_validated.json").exists()


def test_main_without_freecad_says_so(tmp_path, capsys):
    assert textbook.main(["--freecad-cmd", str(tmp_path / "nope.exe"), "--data-dir", str(tmp_path)]) == 1
    assert "FreeCAD" in capsys.readouterr().out
