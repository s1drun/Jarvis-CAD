"""The five textbook cases a FreeCAD version must pass before the setup counts as validated.

`python -m jarvis.sim.textbook` runs each case in FreeCADCmd through the real convergence loop, prints the
measured numbers against the formulas, and only when all five are inside their tolerance writes
`sim_validated.json` (the FreeCAD version) into the data folder. It is run by hand; pytest never calls `main`.

Units: mm, N, MPa, degrees C. The material numbers are given here, not taken from the material table."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from jarvis.sim import converge
from jarvis.sim.fc_pure import JobSpec, write_job
from jarvis.sim.freecad import find_freecad, freecad_version, run_job

STEP_DIR = Path(__file__).resolve().parents[3] / "tests" / "data" / "sim"
VALIDATED_FILE = "sim_validated.json"
RUN_TIMEOUT_S = 15 * 60.0
CASE_TIMEOUT_S = 30 * 60.0


@dataclass(frozen=True)
class Case:
    step: str
    spec_kwargs: dict
    expected: dict[str, float]
    tolerance: float


def _material(e_mpa: float, nu: float, density: float = 7850.0, alpha: float = 12e-6, k: float = 50.0,
              cp: float = 470.0) -> dict:
    return {"name": "textbook", "e_mpa": e_mpa, "nu": nu, "density_kg_m3": density, "alpha_per_k": alpha,
            "k_w_mk": k, "cp_j_kgk": cp}


def _face(word: str) -> dict:
    return {"face": word, "near": None, "hole_d": None}


_STEEL = _material(200000.0, 0.3)
_BEAM_FIXED = [_face("left")]
_BEAM_TIP = (200.0, 5.0, 10.0)  # the free end's centre
_BEAM_ROOT_STRESS = (20.0, 10.0, 10.0)  # top fibre, two beam depths (20 mm) from the root
_HOLE_TOP, _HOLE_BOTTOM = (150.0, 60.0, 2.5), (150.0, 40.0, 2.5)  # the hole edge at +Y and -Y, mid thickness
_BAR_MID = (50.0, 5.0, 5.0)
# The bar's four corners at each end: a cross-check of the product's growth, the mean move of the far corners minus
# that of the near corners (a tilt, linear in y and z, and the bulge, the same at both ends, cancel in it).
_BAR_NEAR = [(0.0, y, z) for y in (0.0, 10.0) for z in (0.0, 10.0)]
_BAR_FAR = [(100.0, y, z) for y in (0.0, 10.0) for z in (0.0, 10.0)]

CASES: dict[str, Case] = {
    # FL^3/3EI with I = 20*10^3/12 = 1666.7 mm^4; F(L-20)*5/I at the top fibre
    "cantilever": Case(
        "beam_200x20x10.step",
        {"analysis": "static", "material": _STEEL, "supports": _BEAM_FIXED,
         "loads": [{**_face("right"), "force_n": 100.0, "direction": "down"}],
         "probes": [_BEAM_TIP, _BEAM_ROOT_STRESS]},
        {"tip_mm": 0.800, "stress_mpa": 54.0}, 0.03),
    # Kt = 2 + (1 - d/W)^3 = 2.512 on the net section (Heywood; Peterson), sigma_net = 10000/(80*5) = 25 MPa
    "plate_hole": Case(
        "plate_hole_300x100x5_d20.step",
        {"analysis": "static", "material": _material(70000.0, 0.33, density=2700.0, alpha=23.6e-6),
         "supports": [_face("left")], "loads": [{**_face("right"), "force_n": 10000.0, "direction": "right"}],
         "probes": [_HOLE_TOP, _HOLE_BOTTOM]},
        {"peak_mpa": 62.8}, 0.05),
    # f1 = 1.875^2 * sqrt(EI / (rho A L^4)) / 2 pi
    "cantilever_frequency": Case(
        "beam_200x20x10.step",
        {"analysis": "frequency", "material": _STEEL, "supports": _BEAM_FIXED},
        {"f1_hz": 203.8}, 0.03),
    # P_cr / P = pi^2 E I / (4 L^2) / 1000, I = 833.3 mm^4, fixed-free
    "column": Case(
        "column_10x10x300.step",
        {"analysis": "buckling", "material": _STEEL, "supports": [_face("bottom")],
         "loads": [{**_face("top"), "force_n": 1000.0, "direction": "down"}]},
        {"factor": 4.569}, 0.05),
    # linear temperature: mid = 60 C; free growth alpha * L * mean dT = 23.6e-6 * 100 * 40
    "bar_heat": Case(
        "bar_100x10x10.step",
        {"analysis": "thermomech", "material": _material(70000.0, 0.33, density=2700.0, alpha=23.6e-6, k=167.0,
                                                          cp=900.0),
         "loads": [{**_face("left"), "temp_c": 100.0}, {**_face("right"), "temp_c": 20.0}],
         "free_hold": True, "ref_temp_c": 20.0, "probes": [_BAR_MID, *_BAR_NEAR, *_BAR_FAR]},
        {"mid_c": 60.0, "growth_mm": 0.0944}, 0.02),
}


def _measure(name: str, r: dict) -> dict[str, float]:
    """The numbers a case is judged on, from the last (converged) run's result. `growth_mm` is the product's own
    number (the one the user hears); `corner_growth_mm` is the cross-check."""
    if name == "cantilever":
        tip, root = r["probes"]
        return {"tip_mm": abs(tip["disp_xyz_mm"][1]), "stress_mpa": root["stress_mpa"]}
    if name == "plate_hole":
        return {"peak_mpa": max(p["stress_mpa"] for p in r["probes"])}
    if name == "cantilever_frequency":
        return {"f1_hz": r["frequencies_hz"][0]}
    if name == "column":
        return {"factor": r["buckling_factors"][0]}
    if name == "bar_heat":
        mid, near, far = r["probes"][0], r["probes"][1:5], r["probes"][5:]
        corners = (sum(p["disp_xyz_mm"][0] for p in far) - sum(p["disp_xyz_mm"][0] for p in near)) / 4
        return {"mid_c": mid["temp_c"], "growth_mm": r["growth_mm"][0], "corner_growth_mm": corners}
    raise KeyError(name)


def run_case(name: str, cmd: Path, workdir: Path) -> dict[str, float]:
    """Run one case in FreeCADCmd until its checked number settles; the measured values of the last run.
    RuntimeError when the loop gives no settled result (the reason is in the message)."""
    case = CASES[name]
    work = Path(workdir) / name
    work.mkdir(parents=True, exist_ok=True)
    count = 0

    def one(size: float | None) -> dict:
        nonlocal count
        count += 1
        job_dir = work / f"run{count}"
        job_dir.mkdir(parents=True, exist_ok=True)
        write_job(job_dir, JobSpec(step=str(STEP_DIR / case.step), frame="sw", mesh_mm=size, part_name=name,
                                   **case.spec_kwargs))
        return run_job(job_dir, cmd=cmd, timeout_s=RUN_TIMEOUT_S)

    outcome = converge.converge(one, case.spec_kwargs["analysis"], deadline=time.monotonic() + CASE_TIMEOUT_S,
                                clock=time.monotonic)
    if not outcome.ok or outcome.last is None:
        detail = (outcome.last or {}).get("message", "")
        raise RuntimeError(f"{name}: no settled result ({outcome.reason}) {detail}".strip())
    return _measure(name, outcome.last)


def record(data_dir: Path, version: str) -> None:
    """Write sim_validated.json: the FreeCAD version the five cases passed on."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / VALIDATED_FILE).write_text(
        json.dumps({"version": version, "date": date.today().isoformat(), "cases": sorted(CASES)}, indent=2),
        encoding="utf-8")


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m jarvis.sim.textbook", description=__doc__.split("\n")[0])
    parser.add_argument("--config", type=Path, help="config.toml (default: the project's)")
    parser.add_argument("--freecad-cmd", type=Path, help="freecadcmd.exe instead of config.toml's freecad_cmd")
    parser.add_argument("--data-dir", type=Path, help="where sim_validated.json goes instead of config.toml's data_dir")
    parser.add_argument("--workdir", type=Path, help="where the job folders go (default: a temporary folder)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run every case, print each value against its expectation, record the version when all pass. 0 = all pass."""
    args = _arguments(argv)
    config = None
    if args.freecad_cmd is None or args.data_dir is None:  # config.toml is read only for what the flags leave out
        from jarvis.config import load_config
        config = load_config(args.config or Path(__file__).resolve().parents[3] / "config.toml")
    cmd = args.freecad_cmd or find_freecad(config)
    if not cmd or not Path(cmd).is_file():
        print("FreeCAD isn't set up: give --freecad-cmd or set freecad_cmd in config.toml.")
        return 1
    cmd = Path(cmd)
    version = freecad_version(cmd)
    if not version:
        print(f"FreeCADCmd didn't report its version ({cmd}).")
        return 1
    data_dir = args.data_dir or Path(config.data_dir)
    all_pass = True
    with tempfile.TemporaryDirectory(prefix="textbook_") if args.workdir is None else _Keep(args.workdir) as tmp:
        for name, case in CASES.items():
            try:
                got = run_case(name, cmd, Path(tmp))
            except Exception as e:  # noqa: BLE001 - a case that can't run fails; the others still show
                print(f"{name}: FAILED - {e}")
                all_pass = False
                continue
            for key, want in case.expected.items():
                off = (got[key] - want) / want
                ok = abs(off) <= case.tolerance
                all_pass = all_pass and ok
                print(f"{name}.{key}: {got[key]:.5g} vs {want:.5g} ({off:+.2%}, limit {case.tolerance:.0%}) "
                      f"{'ok' if ok else 'MISSED'}")
    if not all_pass:
        print("Not validated: nothing recorded.")
        return 1
    record(data_dir, version)
    print(f"Validated on FreeCAD {version}: recorded in {Path(data_dir) / VALIDATED_FILE}.")
    return 0


class _Keep:
    """A work folder the caller named: made if missing, never removed."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def __enter__(self) -> str:
        self.path.mkdir(parents=True, exist_ok=True)
        return str(self.path)

    def __exit__(self, *exc) -> None:
        return None


if __name__ == "__main__":
    raise SystemExit(main())
