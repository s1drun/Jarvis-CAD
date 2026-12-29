"""The five textbook cases in the real FreeCADCmd, through the real convergence loop (`real_freecad`)."""

from pathlib import Path

import pytest
from jarvis.sim.textbook import CASES, run_case

FC = Path(r"E:\FreeCAD\FreeCAD_26.3-Windows-x86_64\bin\freecadcmd.exe")

pytestmark = [pytest.mark.real_freecad, pytest.mark.skipif(not FC.exists(), reason="FreeCAD isn't installed")]


@pytest.mark.parametrize("name", list(CASES))
def test_textbook_case_within_tolerance(name, tmp_path):
    got, case = run_case(name, FC, tmp_path), CASES[name]
    for key, want in case.expected.items():
        assert got[key] == pytest.approx(want, rel=case.tolerance), (name, key, got)


def test_the_bars_growth_the_product_says_and_the_corner_cross_check_agree(tmp_path):
    got = run_case("bar_heat", FC, tmp_path)
    assert got["corner_growth_mm"] == pytest.approx(0.0944, rel=0.02)
    assert got["growth_mm"] == pytest.approx(got["corner_growth_mm"], rel=0.01)
