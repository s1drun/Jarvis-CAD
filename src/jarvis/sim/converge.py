"""Mesh convergence and the sharp-corner artefact rule: a number is only given once two meshes agree."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

TOLERANCE = 0.05
REFINE = 0.7
MAX_RUNS = 5
REFINED_GROWTH = 1.3  # a run is finer than the last only when its nodes grew at least this much
MAX_SHRINK = 8  # mesh-only counts per step while looking for a size whose mesh grows


@dataclass
class RunPoint:
    mesh_mm: float
    nodes: int
    value: float
    disp: float | None
    near_edge: bool
    zone: float | None
    result: dict
    stress: float | None = None  # the peak stress (static, and held heat's thermal stress); None when not given
    zone_basis: str | None = None  # what `zone` means: "band" (in from the held face) or "edges" (away from all edges)


@dataclass
class Outcome:
    ok: bool
    value: float | None
    artefact: bool
    runs: list[RunPoint]
    # "", "failed", "not_settled", "artefact_not_settled", "time", "too_fine", "not_refined", "count_failed", "stopped"
    reason: str
    last: dict | None
    stress: float | None = None  # held heat: its settled thermal stress (the zone's when `artefact`)
    stress_open: bool = False  # held heat: the temperature settled, its thermal stress didn't (no safety factor)
    next_nodes: float | None = None  # "too_fine": the next run's node count that passed the cap (counted or guessed)


def checked_value(analysis: str, result: dict) -> float:
    """The one number that has to settle for this kind of study."""
    if analysis == "static":
        return float(result["max_stress_mpa"])
    if analysis == "thermomech":
        return float(result["max_temp_c"])
    if analysis == "frequency":
        return float(result["frequencies_hz"][0])
    if analysis == "buckling":
        return float(result["buckling_factors"][0])
    raise ValueError(f"unknown analysis {analysis!r}")


ORDER = 2  # second-order elements: the error falls as the element size squared


def error_estimate(a: float, b: float, nodes_a: float, nodes_b: float) -> float:
    """The error left in b, estimated Richardson-style from how far the mesh was refined: with the linear size ratio
    r = (nodes_b / nodes_a)^(1/3), it is the relative change over (r^ORDER - 1). At the nominal 0.7 step (r^2 - 1 =
    1.04) that is the change itself; a small step (1.3x nodes, r^2 - 1 = 0.19) needs a five times smaller change."""
    size = max(abs(a), abs(b))
    if size == 0:
        return 0.0
    r = (float(nodes_b) / float(nodes_a)) ** (1 / 3)
    return abs(b - a) / size / (r ** ORDER - 1)


def settled_pair(a: float, b: float, nodes_a: float, nodes_b: float) -> bool:
    """Two runs' values agree: the estimated error left is under TOLERANCE, not at it (the nodes must have grown)."""
    return nodes_a > 0 and nodes_b > nodes_a and error_estimate(a, b, nodes_a, nodes_b) < TOLERANCE


def _point(analysis: str, r: dict, mech: bool) -> RunPoint:
    """One run's numbers. `mech`: its stress counts (static, or a held heat test's thermal stress)."""
    static = analysis == "static"
    stress = r.get("max_stress_mpa") if mech else None
    return RunPoint(
        mesh_mm=float(r.get("mesh_mm") or 0.0), nodes=int(r.get("nodes") or 0), value=checked_value(analysis, r),
        disp=r.get("max_disp_mm") if static else None, near_edge=bool(r.get("peak_near_edge")) if mech else False,
        zone=r.get("zone_max_stress_mpa") if mech else None, result=r,
        stress=None if stress is None else float(stress), zone_basis=r.get("zone_basis") if mech else None)


def _artefact(runs: list[RunPoint]) -> bool:
    """The peak stress sits at a sharp edge in the last two runs and kept rising."""
    a, b = runs[-2], runs[-1]
    return (a.near_edge and b.near_edge and a.stress is not None and b.stress is not None
            and b.stress > a.stress)


def _pair(a: RunPoint, b: RunPoint, x: float, y: float) -> bool:
    return settled_pair(x, y, a.nodes, b.nodes)


def _zone_settled(a: RunPoint, b: RunPoint) -> bool:
    """Both runs gave a zone value of the same, named kind (a band value and a rest-of-the-part value are different
    numbers, even when they come out close; one that doesn't say its kind is compared with nothing) and it
    settled."""
    return (a.zone is not None and b.zone is not None and a.zone_basis is not None
            and a.zone_basis == b.zone_basis and _pair(a, b, a.zone, b.zone))


def next_nodes(runs: list[RunPoint]) -> float:
    """The next (finer) run's node count, estimated from how the count grew so far: the last growth per run, or
    1 / REFINE³ (the size ratio) after one run or when the counts didn't grow."""
    step = 1 / REFINE ** 3
    if len(runs) >= 2 and runs[-2].nodes > 0 and runs[-1].nodes > runs[-2].nodes:
        step = runs[-1].nodes / runs[-2].nodes
    return runs[-1].nodes * step


def _disp_settled(a: RunPoint, b: RunPoint) -> bool:
    """Both runs gave a displacement and it changed under 5 % (missing data never settles)."""
    return a.disp is not None and b.disp is not None and _pair(a, b, a.disp, b.disp)


def _stress_settled(a: RunPoint, b: RunPoint) -> bool:
    """Both runs gave a peak stress and it changed under 5 % (missing data never settles)."""
    sa, sb = a.result.get("max_stress_mpa"), b.result.get("max_stress_mpa")
    return sa is not None and sb is not None and _pair(a, b, float(sa), float(sb))


def refined(a: RunPoint, b: RunPoint) -> bool:
    """Run b is a refinement of run a: its nodes grew at least REFINED_GROWTH times. A run without a node count is
    never one. Two runs on what is effectively the same mesh never settle."""
    return a.nodes > 0 and b.nodes >= REFINED_GROWTH * a.nodes


def _temperature_only(runs: list[RunPoint]) -> Outcome | None:
    """A held heat test that ends with its temperature settled but not its thermal stress: the temperature (and the
    last run's growth and gap) stand, with no stress number (the I2 ruling); None when the temperature didn't
    settle either, or the last two runs were the same mesh."""
    if len(runs) >= 2 and refined(runs[-2], runs[-1]) and _pair(runs[-2], runs[-1], runs[-2].value, runs[-1].value):
        return Outcome(True, runs[-1].value, False, runs, "", runs[-1].result, stress=None, stress_open=True)
    return None


def converge(run: Callable[[float | None], dict], analysis: str, *, deadline: float,
             clock: Callable[[], float], stop: threading.Event | None = None, max_runs: int = MAX_RUNS,
             also_stress: bool = False, max_nodes: int | None = None,
             count: Callable[[float], int | None] | None = None) -> Outcome:
    """Refine until the checked number settles between two runs whose second really is finer (nodes grew
    >= REFINED_GROWTH times). `also_stress`: a held heat test, whose peak stress (thermal) must settle too, by the
    same artefact rule as a strength test; when only the temperature settles, it is the answer with no stress
    number. `max_nodes`: a finer run whose node count passes it is never started. `count`: meshes a size without
    solving and gives its node count (None on failure). A guess over the cap is counted first and the real count
    decides ("too_fine" when it passes). Once a mesh didn't grow (a thin shell's nodes follow its wall, not the mesh
    size), each next size is counted first and shrunk by REFINE until its count grows enough; reaching the cap, the
    time limit or MAX_SHRINK first ends the study "not_refined", with no number. Counts take the study's time."""
    runs: list[RunPoint] = []
    size: float | None = None  # None: fc_job picks the first size (first_mesh_mm)
    flat = False  # the mesh didn't grow at the last step: count before every run until it does

    def ended(reason: str, last: dict | None, art: bool = False, nodes: float | None = None) -> Outcome:
        if also_stress and reason in ("time", "too_fine", "not_settled", "not_refined", "count_failed"):
            heat = _temperature_only(runs)
            if heat is not None:
                return heat
        return Outcome(False, None, art, runs, reason, last, next_nodes=nodes)

    def stopped(last: dict | None) -> Outcome:
        return Outcome(False, None, False, runs, "stopped", last)

    if max_nodes is not None and max_nodes <= 0:  # not even the coarsest run fits (the memory free is too low)
        return Outcome(False, None, False, runs, "too_fine", None, next_nodes=0)
    while len(runs) < max_runs:
        last = runs[-1].result if runs else None
        if stop is not None and stop.is_set():
            return stopped(last)
        if clock() >= deadline:
            return ended("not_refined" if flat else "time", last)
        if runs and size is not None:
            guess = next_nodes(runs)
            over = max_nodes is not None and guess > max_nodes
            if (over or flat) and count is not None:
                need = REFINED_GROWTH * runs[-1].nodes
                for _ in range(MAX_SHRINK):
                    counted = count(size)
                    if stop is not None and stop.is_set():
                        return stopped(last)
                    if counted is None:  # the mesh failed or ran out of time: never blamed on memory
                        return ended("count_failed", last)
                    if max_nodes is not None and counted > max_nodes:
                        return ended("not_refined" if flat else "too_fine", last, nodes=counted)
                    if counted >= need or runs[-1].nodes <= 0:
                        break
                    flat = True  # this size meshes like the last run: go finer still
                    if clock() >= deadline:
                        return ended("not_refined", last)
                    size *= REFINE
                else:
                    return ended("not_refined", last)
                if clock() >= deadline:
                    return ended("not_refined" if flat else "time", last)
            elif over:
                return ended("not_refined" if flat else "too_fine", last, nodes=guess)
        r = run(size)
        if not r.get("ok"):
            return Outcome(False, None, False, runs, "failed", r)
        runs.append(_point(analysis, r, analysis == "static" or also_stress))
        if len(runs) >= 2:
            a, b = runs[-2], runs[-1]
            flat = not refined(a, b)
            if flat:
                pass  # the same mesh again: nothing is compared
            elif also_stress:
                if _pair(a, b, a.value, b.value):
                    if _stress_settled(a, b):
                        return Outcome(True, b.value, False, runs, "", r, stress=b.stress)
                    if _artefact(runs) and _zone_settled(a, b):
                        return Outcome(True, b.value, True, runs, "", r, stress=b.zone)
            else:
                disp_ok = analysis != "static" or _disp_settled(a, b)
                if _pair(a, b, a.value, b.value) and disp_ok:
                    return Outcome(True, b.value, False, runs, "", r)
                if analysis == "static" and disp_ok and _artefact(runs) and _zone_settled(a, b):
                    return Outcome(True, b.zone, True, runs, "", r)
        size = runs[-1].mesh_mm * REFINE
    art = analysis == "static" and len(runs) >= 2 and _artefact(runs)
    reason = "artefact_not_settled" if art else ("not_refined" if flat else "not_settled")
    return ended(reason, runs[-1].result if runs else None, art)
