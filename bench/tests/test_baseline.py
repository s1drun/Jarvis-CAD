import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "baseline"))
import memlog  # noqa: E402
import run_baseline as rb  # noqa: E402


def test_ram_and_this_process_are_read():
    r = memlog.ram()
    assert 1 < r["ram_free_gb"] < r["ram_total_gb"] and 0 < r["commit_gb"] <= r["commit_limit_gb"]
    ws, private = memlog.process_memory(os.getpid())
    assert 0.005 < ws < 5 and 0.005 < private < 5
    assert os.getpid() in [pid for pid, _ in memlog.processes()]


def test_a_block_of_memory_shows_up():
    before = memlog.process_memory(os.getpid())[1]
    block = bytearray(300 * 2 ** 20)
    assert memlog.process_memory(os.getpid())[1] - before == pytest.approx(0.293, abs=0.05)
    del block


def test_a_gone_process_counts_as_nothing():
    assert memlog.process_memory(0xFFFFFFF0) == (0.0, 0.0)


def test_the_logger_writes_rows_with_the_phase(tmp_path):
    with memlog.Logger(tmp_path / "m.csv", every_s=0.05) as log:
        log.phase = "a"
        time.sleep(0.4)
        log.phase = "b"
        time.sleep(0.4)
    assert {"a", "b"} <= {r["phase"] for r in log.rows} and log.errors == 0
    text = (tmp_path / "m.csv").read_text(encoding="utf-8").splitlines()
    assert text[0].startswith("time_s,phase,ram_total_gb") and len(text) == len(log.rows) + 1


def test_the_summary_keeps_the_worst_moment_of_each_phase():
    rows = [{"time_s": t, "phase": p, "ram_free_gb": f, "vram_used_mb": v, "llama_ws_gb": 1.0}
            for t, p, f, v in [(0, "x", 9.0, 100), (1, "x", 3.0, 500), (2, "x", 8.0, 200), (3, "y", 20.0, 50)]]
    s = memlog.summarise(rows)
    assert list(s) == ["x", "y"] and s["x"]["min_ram_free_gb"] == 3.0 and s["x"]["median_ram_free_gb"] == 8.0
    assert s["x"]["max_vram_used_mb"] == 500 and s["x"]["seconds"] == 2 and s["y"]["samples"] == 1


def test_only_the_replies_speed_is_read(tmp_path):
    (tmp_path / "s.log").write_text(
        "slot print_timing: id 0 | task 0 | prompt eval time = 1124.29 ms / 2067 tokens ( 0.54 ms per token, 1838.50 tokens per second)\n"
        "slot print_timing: id 0 | task 0 |        eval time = 78014.88 ms / 3182 tokens ( 24.53 ms per token,    40.77 tokens per second)\n")
    assert rb.token_speeds(tmp_path / "s.log") == [40.77]


def test_a_simulation_without_room_is_not_started(tmp_path, monkeypatch):
    monkeypatch.setattr(rb.memory, "free_ram_gb", lambda: 7.0)
    monkeypatch.setattr(rb.freecad, "run_job", lambda *a, **k: pytest.fail("it was started"))
    r = rb.simulate(tmp_path / "j", Path("x"), "medium", 0)
    assert r["status"] == "no room" and not (tmp_path / "j").exists()


@pytest.mark.parametrize("bend, status", [(0.7588, "ok"), (0.5, "wrong answer")])
def test_a_finished_simulation_is_checked_against_beam_theory(tmp_path, monkeypatch, bend, status):
    monkeypatch.setattr(rb.memory, "free_ram_gb", lambda: 25.0)
    monkeypatch.setattr(rb.freecad, "run_job", lambda *a, **k: {"ok": True, "nodes": 10, "max_disp_mm": bend})
    assert rb.simulate(tmp_path / "j", Path("x"), "small", 0)["status"] == status


def test_the_report_marks_a_trial_and_counts_no_room():
    d = {"started": "x", "finished": True, "trial": True, "server_args": "-a", "cad": None, "tokens_per_s": {},
         "machine": {"processor": "p", "windows": "w", "graphics": "g", "model_file": "m", "llama_cpp_build": "1",
                     "ram": [{"gb": 16.0, "type": "DDR5", "mt_s": 6000}] * 2},
         "memory": {"before": {"min_ram_free_gb": 18.0, "median_ram_free_gb": 18.5}},
         "bench": [{"phase": "model alone", "seed": 1, "passed": 3, "of": 4, "median_s": 20, "slowest_s": 40, "failed": ["F1"]}],
         "simulations": [{"phase": "everything", "size": "large", "status": "no room"},
                         {"phase": "everything", "size": "small", "status": "ok", "seconds": 9.0}]}
    text = rb.report(d)
    assert "32 GB of RAM" in text and "not a result" in text and "3 of 4" in text and "| F1 |" in text
    assert "| everything | large | 0 of 1 | 1 | 0 | - |" in text and "| everything | small | 1 of 1 | 0 | 0 | 9.0 |" in text


def test_a_second_seed_gets_its_own_simulation_folders(tmp_path, monkeypatch):
    """2026-12-29: seed 2 started at 001 again, and 64 simulations failed on seed 1's folders."""
    folders = []

    def fake(job_dir, cmd, size, affinity, stop=None):
        job_dir.mkdir(parents=True)
        folders.append(job_dir)
        return {"size": size, "status": "ok"}

    monkeypatch.setattr(rb, "simulate", fake)
    results = []
    for _seed in (1, 2):
        before = len(folders)
        with rb.SimLoop(tmp_path, Path("x"), 0, results, "everything"):
            deadline = time.monotonic() + 5
            while len(results) == before and time.monotonic() < deadline:
                time.sleep(0.01)
    assert [r["status"] for r in results] == ["ok", "ok"]
    assert len(set(folders)) == 2


def test_the_cache_limit_is_passed_on_only_when_given():
    assert "--cache-ram" not in rb.server_args("none")
    assert rb.server_args("none", 1024).endswith("-c 131072 --cache-ram 1024")
