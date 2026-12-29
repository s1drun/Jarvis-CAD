import threading

import pytest

from jarvis.sim.converge import TOLERANCE, checked_value, converge, error_estimate, settled_pair


def grown(mesh):
    """Nodes that grow as the mesh shrinks (x2.9 per 0.7 step): every run is a real refinement."""
    return round(1000 * (4.0 / mesh) ** 3)


def r(mesh, stress, disp, near=False, zone=None):
    # nodes grow as the mesh shrinks (x2.9 per 0.7 step), so each run is a real refinement
    out = {"ok": True, "mesh_mm": mesh, "nodes": grown(mesh), "max_stress_mpa": stress,
           "max_disp_mm": disp,
           "peak_near_edge": near}
    if zone is not None:
        out["zone_max_stress_mpa"] = zone
        out["zone_basis"] = "edges"  # fc_job always says what its zone value means
    return out


def scripted(results):
    queue = list(results)

    def run(size):
        run.sizes.append(size)
        return queue.pop(0)

    run.sizes = []
    return run


def test_settles_when_stress_and_displacement_change_under_five_percent():
    run = scripted([r(4.0, 100, 0.30), r(2.8, 104, 0.31)])
    out = converge(run, "static", deadline=1e9, clock=lambda: 0)
    assert out.ok and out.value == 104 and run.sizes == [None, pytest.approx(2.8)] and not out.artefact


def test_displacement_must_settle_too():
    out = converge(scripted([r(4, 100, 0.30), r(2.8, 102, 0.40), r(1.96, 103, 0.41)]), "static",
                   deadline=1e9, clock=lambda: 0)
    assert out.ok and len(out.runs) == 3


def test_never_settling_gives_no_number_after_five_runs():
    out = converge(scripted([r(4 * 0.7 ** i, 100 * 1.2 ** i, 0.3) for i in range(5)]), "static",
                   deadline=1e9, clock=lambda: 0)
    assert not out.ok and out.value is None and out.reason == "not_settled" and len(out.runs) == 5


def test_a_rising_peak_at_a_sharp_edge_uses_the_settled_zone():
    out = converge(scripted([r(4, 100, 0.30, near=True, zone=40), r(2.8, 130, 0.30, near=True, zone=41)]),
                   "static", deadline=1e9, clock=lambda: 0)
    assert out.ok and out.artefact and out.value == 41


def test_an_artefact_whose_zone_does_not_settle_gives_no_number():
    pts = [r(4 * 0.7 ** i, 100 + 30 * i, 0.3, near=True, zone=40 * 1.2 ** i) for i in range(5)]
    out = converge(scripted(pts), "static", deadline=1e9, clock=lambda: 0)
    assert not out.ok and out.reason == "artefact_not_settled" and out.artefact


def test_a_failed_run_stops_at_once_and_keeps_its_result():
    bad = {"ok": False, "error": "mesh", "message": "Netgen made no mesh"}
    out = converge(scripted([r(4, 100, 0.3), bad]), "static", deadline=1e9, clock=lambda: 0)
    assert not out.ok and out.reason == "failed" and out.last == bad


def test_the_time_cap_and_stop_end_the_loop():
    t = iter([0, 0, 100])
    assert converge(scripted([r(4, 1, 1), r(2.8, 2, 1)]), "static", deadline=50, clock=lambda: next(t)).reason == "time"
    ev = threading.Event()
    ev.set()
    assert converge(scripted([]), "static", deadline=1e9, clock=lambda: 0, stop=ev).reason == "stopped"


@pytest.mark.parametrize("analysis, key, values", [("thermomech", "max_temp_c", [80, 82]),
                                                   ("frequency", "frequencies_hz", [[85, 240], [86, 241]]),
                                                   ("buckling", "buckling_factors", [[6.3], [6.4]])])
def test_each_kind_checks_its_own_number(analysis, key, values):
    out = converge(scripted([{"ok": True, "mesh_mm": 4 * 0.7 ** i, "nodes": grown(4 * 0.7 ** i), key: v}
                             for i, v in enumerate(values)]), analysis,
                   deadline=1e9, clock=lambda: 0)
    assert out.ok


def test_checked_value_basics():
    assert checked_value("frequency", {"frequencies_hz": [85, 240]}) == 85


def test_settled_means_an_error_left_under_five_percent_not_at_it(monkeypatch):
    assert settled_pair(100, 101, 1000, 2900) and not settled_pair(100, 110, 1000, 2900)
    import jarvis.sim.converge as conv
    monkeypatch.setattr(conv, "error_estimate", lambda *a: TOLERANCE)  # exactly 5 %
    assert not conv.settled_pair(100, 105, 1000, 2900)
    monkeypatch.setattr(conv, "error_estimate", lambda *a: TOLERANCE * 0.999)
    assert conv.settled_pair(100, 105, 1000, 2900)
    assert error_estimate(0, 0, 1000, 2900) == 0.0


def test_a_static_run_without_a_displacement_never_settles():
    no_disp = [{"ok": True, "mesh_mm": 4 * 0.7 ** i, "nodes": grown(4 * 0.7 ** i), "max_stress_mpa": 100.0} for i in range(5)]
    out = converge(scripted(no_disp), "static", deadline=1e9, clock=lambda: 0)
    assert not out.ok and out.value is None and out.reason == "not_settled"
    half = [r(4, 100, 0.30), {"ok": True, "mesh_mm": 2.8, "nodes": grown(2.8), "max_stress_mpa": 101.0}]
    half += [r(4 * 0.7 ** i, 101, None) for i in range(2, 5)]
    assert not converge(scripted(half), "static", deadline=1e9, clock=lambda: 0).ok


def test_held_heat_needs_the_stress_to_settle_too():
    def h(mesh, temp, stress):
        out = {"ok": True, "mesh_mm": mesh, "nodes": grown(mesh), "max_temp_c": temp}
        if stress is not None:
            out["max_stress_mpa"] = stress
        return out

    out = converge(scripted([h(4, 80, 10), h(2.8, 81, 14), h(1.96, 81.5, 14.3)]), "thermomech",
                   deadline=1e9, clock=lambda: 0, also_stress=True)
    assert out.ok and len(out.runs) == 3 and out.value == 81.5
    missing = [h(4 * 0.7 ** i, 80, None) for i in range(5)]  # the stress never settles (missing): no stress number
    no_stress = converge(scripted(missing), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True)
    assert no_stress.ok and no_stress.value == 80 and no_stress.stress is None and no_stress.stress_open
    free = converge(scripted([h(4, 80, 10), h(2.8, 81, 14)]), "thermomech", deadline=1e9, clock=lambda: 0)
    assert free.ok and len(free.runs) == 2


def held(mesh, temp, stress, near=False, zone=None, nodes=None):
    out = {"ok": True, "mesh_mm": mesh, "nodes": grown(mesh) if nodes is None else nodes, "max_temp_c": temp, "max_stress_mpa": stress,
           "peak_near_edge": near}
    if zone is not None:
        out["zone_max_stress_mpa"] = zone
        out["zone_basis"] = "edges"  # fc_job always says what its zone value means
    return out


def test_held_heat_whose_stress_keeps_rising_still_gives_the_temperature():
    # measured in real FreeCAD (final review I2): the temperature settles at once, the stress at the held edge rises
    rows = [held(5 * 0.7 ** i, t, s, near=True, zone=z)
            for i, (t, s, z) in enumerate([(99.0, 283, 10.6), (100.0, 325, 20), (100.0, 358, 41.7),
                                           (100.0, 423, 215), (100.0, 481, 232)])]
    out = converge(scripted(rows), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True)
    assert out.ok and out.value == 100.0 and out.stress is None and out.stress_open and out.reason == ""
    assert len(out.runs) == 5 and out.last is rows[-1]


def test_held_heat_uses_the_artefact_rule_on_its_thermal_stress():
    rows = [held(4, 80, 100, near=True, zone=40), held(2.8, 81, 130, near=True, zone=41)]
    out = converge(scripted(rows), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True)
    assert out.ok and out.value == 81 and out.artefact and out.stress == 41 and not out.stress_open


def test_held_heat_with_a_settled_stress_gives_both():
    out = converge(scripted([held(4, 80, 10), held(2.8, 81, 10.2)]), "thermomech", deadline=1e9, clock=lambda: 0,
                   also_stress=True)
    assert out.ok and out.value == 81 and out.stress == 10.2 and not out.artefact and not out.stress_open


def test_held_heat_whose_temperature_never_settles_gives_nothing():
    rows = [held(4 * 0.7 ** i, 80 * 1.2 ** i, 10) for i in range(5)]
    out = converge(scripted(rows), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True)
    assert not out.ok and out.reason == "not_settled"


def test_the_next_run_is_never_started_past_the_node_cap():
    # nodes x 2.9 per run so far: 50k -> 145k; the next would be about 420k, over a 400k cap
    run = scripted([r(4, 100, 0.30) | {"nodes": 50_000}, r(2.8, 120, 0.30) | {"nodes": 145_000}])
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=400_000)
    assert not out.ok and out.value is None and out.reason == "too_fine" and len(out.runs) == 2
    # under the cap it goes on
    run = scripted([r(4, 100, 0.30) | {"nodes": 50_000}, r(2.8, 120, 0.30) | {"nodes": 100_000},
                    r(1.96, 121, 0.30) | {"nodes": 200_000}])
    assert converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=400_000).ok


def test_after_one_run_the_next_runs_nodes_are_estimated_from_the_refinement():
    run = scripted([r(4, 100, 0.30) | {"nodes": 150_000}])  # 150k / 0.7^3 = 437k > 400k
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=400_000)
    assert out.reason == "too_fine" and len(out.runs) == 1


def test_held_heat_at_the_node_cap_still_gives_a_settled_temperature():
    rows = [held(4, 100.0, 283, nodes=50_000), held(2.8, 100.0, 325, nodes=145_000)]
    out = converge(scripted(rows), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True, max_nodes=400_000)
    assert out.ok and out.value == 100.0 and out.stress_open


# --- counting the next mesh's nodes before refusing it (the hull_v3 live run: a thin shell's nodes follow its wall,
# 138.4 -> 96.9 mm gave 210,656 -> 210,796 nodes, while the guess said x2.92) --------------------------------------

def rn(mesh, nodes, stress, disp):
    return dict(r(mesh, stress, disp), nodes=nodes)


def counter(*counts):
    queue = list(counts)

    def count(size):
        count.sizes.append(size)
        return queue.pop(0)

    count.sizes = []
    return count


def test_a_guess_over_the_cap_is_counted_and_a_real_count_under_it_runs():
    # guessed x2.92 (615k, over the cap); counted 300k: grown enough and under the cap, so it is solved
    run = scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7), rn(96.9, 300_000, 2.462e-5, 5.80e-7)])
    count = counter(300_000)
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=324_071, count=count)
    assert out.ok and out.value == pytest.approx(2.462e-5) and len(out.runs) == 2
    assert count.sizes == [pytest.approx(138.4 * 0.7)] and run.sizes == [None, pytest.approx(138.4 * 0.7)]


def test_a_real_count_over_the_cap_ends_too_fine_without_running_it():
    run = scripted([rn(4.0, 50_000, 17.2, 0.29)])
    count = counter(160_000)
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=140_000, count=count)  # guess ~146k
    assert out.reason == "too_fine" and len(out.runs) == 1 and out.next_nodes == 160_000
    assert run.sizes == [None]


def test_a_count_that_fails_ends_without_a_number_and_without_a_node_count():
    out = converge(scripted([rn(4.0, 50_000, 17.2, 0.29)]), "static", deadline=1e9, clock=lambda: 0,
                   max_nodes=100_000, count=counter(None))
    assert out.reason == "count_failed" and out.next_nodes is None


def test_without_a_counter_the_guess_decides_as_before():
    out = converge(scripted([rn(4.0, 50_000, 17.2, 0.29)]), "static", deadline=1e9, clock=lambda: 0,
                   max_nodes=100_000)
    assert out.reason == "too_fine" and out.next_nodes == pytest.approx(50_000 / 0.7 ** 3)


def test_a_guess_under_the_cap_is_never_counted():
    count = counter()
    out = converge(scripted([rn(4.0, 1_000, 100, 0.30), rn(2.8, 2_900, 104, 0.31)]), "static", deadline=1e9,
                   clock=lambda: 0, max_nodes=400_000, count=count)
    assert out.ok and count.sizes == []


def test_after_two_runs_the_guess_is_their_measured_growth():
    # two runs grew x1.4: the third is guessed at 196k, under the cap, so nothing is counted (x2.92 would say 409k)
    rows = [rn(4.0, 100_000, 100, 0.30), rn(2.8, 140_000, 120, 0.30), rn(1.96, 196_000, 121, 0.30)]
    count = counter(140_000)  # only the second run is counted (the one-run guess, 292k, passes the cap)
    out = converge(scripted(rows), "static", deadline=1e9, clock=lambda: 0, max_nodes=250_000, count=count)
    assert out.ok and len(out.runs) == 3 and count.sizes == [pytest.approx(2.8)]


def test_counting_takes_the_studys_time_and_can_be_stopped():
    now = [0.0]

    def slow_count(size):
        now[0] = 100.0  # the count used up the time left
        return 70_000

    out = converge(scripted([rn(4.0, 50_000, 17.2, 0.29)]), "static", deadline=50.0, clock=lambda: now[0],
                   max_nodes=100_000, count=slow_count)
    assert out.reason == "time" and len(out.runs) == 1
    stop = threading.Event()

    def stopped_count(size):
        stop.set()
        return 10_000

    out = converge(scripted([rn(4.0, 50_000, 17.2, 0.29)]), "static", deadline=1e9, clock=lambda: 0,
                   max_nodes=100_000, count=stopped_count, stop=stop)
    assert out.reason == "stopped" and len(out.runs) == 1


# --- a run counts as a refinement only when its nodes grew >= 1.3x (the hull_v3 run: 210,656 -> 210,796 nodes at
# 138.4 -> 96.9 mm "settled" on what was the same mesh) -----------------------------------------------------------

def test_two_runs_on_the_same_mesh_never_settle():
    # no counter: the flat second run is not compared; the third, grown, settles against the second
    rows = [rn(138.4, 210_656, 2.46e-5, 5.79e-7), rn(96.9, 210_796, 2.46e-5, 5.79e-7),
            rn(67.8, 300_000, 2.462e-5, 5.80e-7)]
    out = converge(scripted(rows), "static", deadline=1e9, clock=lambda: 0)
    assert out.ok and len(out.runs) == 3 and out.value == pytest.approx(2.462e-5)


def test_flat_counts_shrink_the_size_until_the_mesh_grows_then_that_size_is_solved():
    run = scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7), rn(47.4, 290_000, 2.462e-5, 5.80e-7)])
    count = counter(210_796, 215_000, 290_000)  # 96.9 and 67.8 mm stay wall-bound; 47.5 mm grows 1.38x
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=311_386, count=count)
    assert out.ok and len(out.runs) == 2
    assert count.sizes == [pytest.approx(138.4 * 0.7), pytest.approx(138.4 * 0.7 ** 2), pytest.approx(138.4 * 0.7 ** 3)]
    assert run.sizes == [None, pytest.approx(138.4 * 0.7 ** 3)]


def test_flat_counts_until_the_cap_end_with_no_number_and_say_so():
    run = scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7)])
    count = counter(210_796, 215_000, 900_000)
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=311_386, count=count)
    assert not out.ok and out.value is None and out.reason == "not_refined" and len(out.runs) == 1
    assert out.next_nodes == 900_000 and run.sizes == [None]


def test_flat_counts_until_the_time_limit_end_with_no_number():
    now = [0.0]

    def slow(size):
        now[0] += 40.0
        return 210_800

    out = converge(scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7)]), "static", deadline=100.0,
                   clock=lambda: now[0], max_nodes=311_386, count=slow)
    assert out.reason == "not_refined" and len(out.runs) == 1


def test_a_flat_run_is_followed_by_counted_sizes_even_under_the_cap():
    # the guess was under the cap, so run 2 ran uncounted and came out flat; from then on sizes are counted first
    run = scripted([rn(4.0, 50_000, 17.2, 0.29), rn(2.8, 51_000, 17.3, 0.29), rn(1.372, 80_000, 17.4, 0.29)])
    count = counter(52_000, 80_000)
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=400_000, count=count)
    assert out.ok and len(out.runs) == 3 and out.value == 17.4
    assert count.sizes == [pytest.approx(1.96), pytest.approx(1.372)]


def test_a_held_heat_temperature_needs_a_refined_pair_too():
    flat = [dict(rn(4.0, 50_000, 30.0, 0.1), max_temp_c=80.0), dict(rn(2.8, 50_100, 40.0, 0.1), max_temp_c=80.0)]
    out = converge(scripted(flat), "thermomech", deadline=1e9, clock=lambda: 0, also_stress=True,
                   max_nodes=400_000, count=counter(50_200, 50_300, 50_400, 50_500, 50_600, 50_700, 50_800, 50_900))
    assert not out.ok and out.reason == "not_refined"


# --- third follow-up: the settle test scales with the refinement achieved (review I1), and the review's M2-M6 ---------

def test_the_remaining_error_estimate_is_the_change_over_r_squared_minus_one():
    from jarvis.sim.converge import error_estimate, settled_pair
    nominal = 1 / 0.7 ** 3  # the 0.7 size step: r = 1/0.7, r^2 - 1 = 1.04
    assert error_estimate(100, 104, 1000, 1000 * nominal) == pytest.approx(4 / 104 / ((1 / 0.7) ** 2 - 1))
    assert settled_pair(100, 104, 1000, 1000 * nominal) and not settled_pair(100, 106, 1000, 1000 * nominal)
    assert not settled_pair(100, 103.4, 1000, 1300)  # 1.3x nodes: r^2 - 1 = 0.19, so 3.4 % is ~18 % left
    assert settled_pair(100, 100.5, 1000, 1300)  # 0.5 % at 1.3x: ~2.6 % left
    assert settled_pair(0, 0, 1000, 1300)


def test_a_nominal_step_settles_as_before():
    out = converge(scripted([r(4.0, 100, 0.30), r(2.8, 104, 0.31)]), "static", deadline=1e9, clock=lambda: 0)
    assert out.ok and out.value == 104


def test_a_small_refinement_with_a_3_4_percent_change_does_not_settle_but_a_half_percent_one_does():
    # the hull: 1.35x nodes, the move changed 3.4 % (not settled); then a pair that agrees to 0.5 %
    rows = [rn(138.4, 210_656, 2.46e-5, 5.786e-7), rn(16.3, 284_283, 2.4645e-5, 5.984e-7),
            rn(11.4, 380_000, 2.465e-5, 6.01e-7)]
    out = converge(scripted(rows), "static", deadline=1e9, clock=lambda: 0)
    assert out.ok and len(out.runs) == 3 and out.value == pytest.approx(2.465e-5)


def test_the_zone_value_settles_by_the_same_estimate():
    # a rising edge peak; the zone moved 3 % on a 1.3x step: not settled
    rows = [rn(4.0, 10_000, 100, 0.30) | {"peak_near_edge": True, "zone_max_stress_mpa": 40.0, "zone_basis": "edges"},
            rn(3.6, 13_000, 130, 0.3001) | {"peak_near_edge": True, "zone_max_stress_mpa": 41.2,
                                            "zone_basis": "edges"}]
    out = converge(scripted(rows), "static", deadline=1e9, clock=lambda: 0, max_runs=2)
    assert not out.ok and out.reason == "artefact_not_settled"


def test_a_run_without_a_node_count_is_never_a_refinement():
    rows = [dict(r(4.0, 100, 0.30), nodes=0), dict(r(2.8, 100, 0.30), nodes=0)]
    out = converge(scripted(rows), "static", deadline=1e9, clock=lambda: 0, max_runs=2)
    assert not out.ok


def test_a_zero_node_cap_stops_before_the_first_run():
    run = scripted([])
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=0, count=counter())
    assert out.reason == "too_fine" and out.runs == [] and run.sizes == [] and out.next_nodes == 0


def test_a_failed_count_is_its_own_reason_never_too_fine():
    over = converge(scripted([rn(4.0, 50_000, 17.2, 0.29)]), "static", deadline=1e9, clock=lambda: 0,
                    max_nodes=100_000, count=counter(None))
    assert over.reason == "count_failed" and over.next_nodes is None
    flat = converge(scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7)]), "static", deadline=1e9, clock=lambda: 0,
                    max_nodes=400_000, count=counter(210_796, None))
    assert flat.reason == "count_failed"


def test_a_run_that_meshes_coarser_than_its_count_is_flat_and_shrinking_goes_on():
    # counted 300k, but the full run gave 212k: not a refinement; the next sizes are counted again
    run = scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7), rn(96.9, 212_000, 2.46e-5, 5.79e-7),
                    rn(47.5, 290_000, 2.462e-5, 5.80e-7)])
    count = counter(300_000, 215_000, 290_000)
    out = converge(run, "static", deadline=1e9, clock=lambda: 0, max_nodes=324_071, count=count)
    assert out.ok and len(out.runs) == 3 and out.value == pytest.approx(2.462e-5)
    assert count.sizes == [pytest.approx(96.9, rel=1e-3), pytest.approx(67.83, rel=1e-3), pytest.approx(47.48, rel=1e-3)]


def test_a_stop_during_a_flat_shrink_count_ends_stopped():
    stop = threading.Event()
    counts = iter([210_796, 211_000])

    def count(size):
        n = next(counts)
        if n == 211_000:
            stop.set()
        return n

    out = converge(scripted([rn(138.4, 210_656, 2.46e-5, 5.79e-7)]), "static", deadline=1e9, clock=lambda: 0,
                   max_nodes=400_000, count=count, stop=stop)
    assert out.reason == "stopped" and len(out.runs) == 1


def test_zone_values_of_different_kinds_never_settle_against_each_other():
    """A peak that hops between the held edge (band value) and a corner (rest of the part) gives two numbers that mean
    different things: equal by chance, they are still not a settled answer."""
    def rows(first, second):
        return [rn(4.0, 10_000, 100, 0.30) | {"peak_near_edge": True, "zone_max_stress_mpa": 40.0, "zone_basis": first},
                rn(2.8, 29_000, 130, 0.3001) | {"peak_near_edge": True, "zone_max_stress_mpa": 40.5,
                                                "zone_basis": second}]
    mixed = converge(scripted(rows("band", "edges")), "static", deadline=1e9, clock=lambda: 0, max_runs=2)
    assert not mixed.ok and mixed.reason == "artefact_not_settled"
    same = converge(scripted(rows("band", "band")), "static", deadline=1e9, clock=lambda: 0, max_runs=2)
    assert same.ok and same.artefact and same.value == 40.5
    unsaid = converge(scripted(rows(None, None)), "static", deadline=1e9, clock=lambda: 0, max_runs=2)
    assert not unsaid.ok and unsaid.reason == "artefact_not_settled"  # a zone that doesn't say its kind never settles
