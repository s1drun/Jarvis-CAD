"""The node cap follows the memory free when a study starts (the 2026-12-18 live check measured 146,852 nodes at
~3.9 GB and 262,857 at ~8.9 GB, plus ~2.6 GB each FreeCADCmd or ccx commits); sim_max_nodes is the upper bound."""

import ctypes
import dataclasses

import pytest

from fake_sim import result
from jarvis.config import Config
from jarvis.sim import memory
from test_sim_tool import make_sim, strength_args, wait_done


def test_the_estimate_meets_the_live_measurements():
    assert memory.need_gb(146_852) == pytest.approx(memory.FIXED_GB + 3.9, rel=0.01)
    assert memory.need_gb(262_857) == pytest.approx(memory.FIXED_GB + 8.9, rel=0.01)


def test_the_cap_leaves_four_gb_free():
    for free in (10.0, 16.0, 22.5, 30.0):
        cap = memory.node_cap(free)
        assert memory.need_gb(cap) + memory.KEEP_FREE_GB <= free + 1e-6
        assert memory.need_gb(cap * 1.02) + memory.KEEP_FREE_GB > free
    assert 350_000 < memory.node_cap(22.5) < 420_000  # the live check: ~400k fits with the local model off
    assert memory.node_cap(6.0) == 0 and memory.node_cap(0.0) == 0


class FakeKernel32:
    def __init__(self, avail: int, ok: bool = True):
        self.avail, self.ok = avail, ok

    def GlobalMemoryStatusEx(self, ref):  # noqa: N802 - the Windows name
        status = ref._obj
        assert status.dwLength == ctypes.sizeof(status)
        status.ullAvailPhys = self.avail
        return 1 if self.ok else 0


def test_free_ram_comes_from_global_memory_status_ex():
    assert memory.free_ram_gb(kernel32=FakeKernel32(12 * 2 ** 30)) == pytest.approx(12.0)
    assert memory.free_ram_gb(kernel32=FakeKernel32(12 * 2 ** 30, ok=False)) is None


def test_the_default_cap_is_400000_again():
    assert Config().sim_max_nodes == 400_000


ROWS = [result(m, n, max_stress_mpa=st, max_disp_mm=d)
        for m, n, st, d in ((4.0, 50_000, 17.2, 0.29), (2.8, 145_000, 30.0, 0.40), (1.96, 420_000, 31.0, 0.41))]


def run_capped(tmp_path, free_gb, local_up=None, max_nodes=400_000):
    sim, said = make_sim(tmp_path, results=ROWS), []
    sim._config = dataclasses.replace(sim._config, sim_max_nodes=max_nodes)
    sim._free_ram_gb = lambda: free_gb
    if local_up is not None:
        sim.local_model_up = lambda: local_up
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    return said[0]


def test_memory_in_use_lowers_the_cap_and_the_sentence_says_so(tmp_path):
    # 9 GB free: room for ~100k nodes, so the second run (146k estimated) is never started
    text = run_capped(tmp_path, 9.0)
    assert text.startswith("Testing the Bracket any further would need a finer mesh than the memory free right now "
                           "allows, sir, so I have no number.")
    assert "local model" not in text


def test_the_local_model_is_named_only_when_it_is_running(tmp_path):
    text = run_capped(tmp_path, 9.0, local_up=True)
    assert "With the local model closed I could go finer." in text
    assert "local model" not in run_capped(tmp_path / "off", 9.0, local_up=False)


def test_plenty_of_memory_leaves_the_configured_cap_and_its_sentence(tmp_path):
    text = run_capped(tmp_path, 30.0)
    assert text.startswith("Testing the Bracket any further would need a finer mesh than this PC can run")
    assert "memory" not in text


def test_unknown_free_memory_keeps_the_configured_cap(tmp_path):
    text = run_capped(tmp_path, None)
    assert text.startswith("Testing the Bracket any further would need a finer mesh than this PC can run")


def test_the_memory_cap_is_read_once_when_the_study_starts(tmp_path):
    reads = []
    sim, said = make_sim(tmp_path, results=ROWS[:2] + [result(1.96, 300_000, max_stress_mpa=30.5,
                                                              max_disp_mm=0.405)]), []

    def free():
        reads.append(1)
        return 30.0

    sim._free_ram_gb = free
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert len(reads) == 1


def test_memory_is_named_only_when_the_configured_cap_alone_would_have_let_the_next_run_go(tmp_path):
    # the scratch hull_v3 run: memory capped it at ~306k, but its next run (~615k estimated) passes 400k as well
    text = run_capped(tmp_path, 9.0, local_up=True, max_nodes=120_000)  # memory ~104k, config 120k, next ~146k
    assert text.startswith("Testing the Bracket any further would need a finer mesh than this PC can run")
    assert "memory" not in text and "local model" not in text


def test_a_guess_over_the_cap_is_counted_by_a_mesh_only_job_and_the_study_goes_on(tmp_path):
    # 210,656 nodes, guessed x2.92 (615k) for the next run, counted 300,000: grown and under the ~324k cap
    from test_sim_tool import make_sim_capturing_jobs
    rows = [result(138.4, 210_656, max_stress_mpa=2.46e-5, max_disp_mm=5.79e-7),
            {"ok": True, "schema": 1, "mesh_only": True, "mesh_mm": 96.9, "nodes": 300_000},
            result(96.9, 300_000, max_stress_mpa=2.46e-5, max_disp_mm=5.79e-7)]
    sim, jobs = make_sim_capturing_jobs(tmp_path, rows)
    sim._free_ram_gb = lambda: 18.6  # ~324k nodes
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert [j.mesh_only for j in jobs] == [False, True, False]
    assert jobs[1].mesh_mm == pytest.approx(138.4 * 0.7) == jobs[2].mesh_mm
    assert "peaks at 25 Pa" in said[0]


def test_a_counted_mesh_over_the_cap_is_the_too_fine_answer_and_memory_is_named_on_the_count(tmp_path):
    from test_sim_tool import make_sim_capturing_jobs
    rows = [result(4.0, 50_000, max_stress_mpa=17.2, max_disp_mm=0.29),
            {"ok": True, "schema": 1, "mesh_only": True, "mesh_mm": 2.8, "nodes": 110_000}]
    sim, jobs = make_sim_capturing_jobs(tmp_path, rows)
    sim._free_ram_gb = lambda: 9.0  # ~104k nodes; the configured 400k would let 110k go: memory stopped it
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert [j.mesh_only for j in jobs] == [False, True]
    assert said[0].startswith("Testing the Bracket any further would need a finer mesh than the memory free right "
                              "now allows")


def test_a_mesh_that_wont_grow_before_the_cap_ends_with_no_number_and_says_why(tmp_path):
    # a wall-bound shell: two finer sizes mesh the same; the third passes the cap
    from test_sim_tool import bracket, make_sim_capturing_jobs
    only = {"ok": True, "schema": 1, "mesh_only": True}
    rows = [result(138.4, 210_656, max_stress_mpa=2.46e-5, max_disp_mm=5.79e-7),
            dict(only, mesh_mm=96.9, nodes=210_796), dict(only, mesh_mm=67.8, nodes=211_000),
            dict(only, mesh_mm=47.5, nodes=700_000)]
    sim, jobs = make_sim_capturing_jobs(tmp_path, rows)
    sim._free_ram_gb = lambda: 18.6
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert [j.mesh_only for j in jobs] == [False, True, True, True]
    assert said[0].startswith("I couldn't refine the Bracket's mesh any further within this PC's limits, sir, so I "
                              "have no number: finer sizes kept giving the same mesh.")
    report_txt = (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")
    assert "Mesh runs (these values did not settle and are not a result)" in report_txt
    assert "138.4 | 210656 | 2.46e-05" in report_txt and "Safety factor" not in report_txt
    assert "a run counts only when its nodes grew at least 1.3 times" in report_txt


def test_the_not_refined_sentence_for_the_time_limit_too():
    from jarvis.sim import report
    assert report.failure("not_refined", "hull_v3", {}) == (
        "I couldn't refine the hull_v3's mesh any further within this PC's limits, sir, so I have no number: finer "
        "sizes kept giving the same mesh.")


# --- third follow-up (review M1, M2, M3, M5 and I1's report line) --------------------------------------------------

def test_with_too_little_memory_for_even_the_first_run_nothing_runs(tmp_path):
    from test_sim_tool import make_sim_capturing_jobs
    sim, jobs = make_sim_capturing_jobs(tmp_path, [])
    sim._free_ram_gb = lambda: 6.0  # cap 0: less than 4 GB spare after a run's fixed 2.6 GB
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert jobs == []
    assert said[0].startswith("Testing the Bracket any further would need a finer mesh than the memory free right "
                              "now allows, sir, so I have no number.")


def test_a_count_that_fails_says_the_mesh_couldnt_be_made_and_never_blames_memory(tmp_path):
    from test_sim_tool import make_sim_capturing_jobs
    rows = [result(4.0, 50_000, max_stress_mpa=17.2, max_disp_mm=0.29),
            {"ok": False, "schema": 1, "error": "mesh", "message": "Netgen failed"}]
    sim, jobs = make_sim_capturing_jobs(tmp_path, rows)
    sim._free_ram_gb = lambda: 9.0  # memory sets the cap; the count fails
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said[0].startswith("I couldn't mesh the Bracket any finer to check the result, sir, so I have no number.")
    assert "memory" not in said[0]


def test_no_job_is_given_more_time_than_the_study_has_left(tmp_path):
    rows = [result(4.0, 50_000, max_stress_mpa=17.2, max_disp_mm=0.29),
            result(2.8, 145_000, max_stress_mpa=17.3, max_disp_mm=0.29)]
    sim = make_sim(tmp_path, results=rows)
    sim._config = dataclasses.replace(sim._config, sim_max_minutes=2.0, sim_run_minutes=15.0)
    limits = []
    inner = sim._run_job

    def run_job(job_dir, **kw):
        limits.append(kw["timeout_s"])
        return inner(job_dir, **kw)

    sim._run_job = run_job
    sim.announce = lambda text, chat: None
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert limits and all(t <= 120.0 for t in limits)


def test_the_report_states_how_settling_is_judged():
    from jarvis.sim import report
    from jarvis.sim.study import Study
    from jarvis.sim.converge import Outcome
    text = report.report_text(None, Study("strength", part="bracket"), Outcome(False, None, False, [], "time", None),
                              [], "26.3.0", None, failure_text="x")
    assert ("settled means the error left, estimated as the change between two runs over (r² - 1) with r the cube "
            "root of their node ratio, is under 5 %; a run counts only when its nodes grew at least 1.3 times") in text
