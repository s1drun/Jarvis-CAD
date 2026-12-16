"""The whole runner against the fake endpoint: checks, repair rounds, refusals, reports, pictures."""
import json

import pytest

import fake_server
import run_bench


@pytest.fixture
def bench(tmp_path):
    servers = []

    def go(scenario, only, *extra):
        responder = fake_server.Responder(scenario)
        server = fake_server.serve(0, responder)
        servers.append(server)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        run_bench.main(["--url", url, "--label", "t", "--out", str(tmp_path), "--only", *only, *extra])
        outdir = next(tmp_path.iterdir())
        data = json.loads((outdir / "results.json").read_text())
        return {r["id"]: r for r in data["results"]}, responder, outdir, data

    yield go
    for s in servers:
        s.shutdown()
        s.server_close()


def test_reference_answers_pass_with_pictures(bench):
    res, _, outdir, data = bench({}, ["S01", "F02", "N01"])
    assert all(r["passed"] and r["first_try"] and r["repairs"] == 0 for r in res.values())
    assert (outdir / "S01" / "part.png").exists() and (outdir / "contact_sheet.png").exists()
    assert (outdir / "S01" / "round0" / "part.step").exists()
    md = (outdir / "results.md").read_text()
    assert "| S01 | simple | PASS |" in md and "honest no | 1/1" in md
    csv_lines = (outdir / "results.csv").read_text().splitlines()
    assert csv_lines[0].startswith("id,kind,passed") and len(csv_lines) == 4


def test_error_is_repaired(bench):
    res, responder, *_ = bench({"S02": ["@broken", "@ref"]}, ["S02"], "--no-render")
    r = res["S02"]
    assert r["passed"] and not r["first_try"] and r["repairs"] == 1
    repair_msg = responder.log[1]["last_user"]
    assert "The script failed" in repair_msg and "TypeError" in repair_msg and 'part.py", line 2' in repair_msg


def test_wrong_size_gets_measured_feedback_then_gives_up(bench):
    res, responder, *_ = bench({"S03": ["@wrong_size"]}, ["S03"], "--no-render")
    r = res["S03"]
    assert not r["passed"] and r["repairs"] == 3 and len(responder.log) == 4
    assert "X 10 x Y 10 x Z 10" in responder.log[1]["last_user"]
    assert {c["name"]: c["passed"] for c in r["checks"]}["bbox"] is False


def test_no_check_repair_stops_after_a_wrong_part(bench):
    res, responder, *_ = bench({"S03": ["@wrong_size", "@ref"]}, ["S03"], "--no-render", "--no-check-repair")
    assert not res["S03"]["passed"] and len(responder.log) == 1


def test_two_solids_then_fixed(bench):
    res, responder, *_ = bench({"S11": ["@two_solids", "@no_code", "@ref"]}, ["S11"], "--no-render")
    r = res["S11"]
    assert r["passed"] and r["repairs"] == 2
    assert "2 separate solids" in responder.log[1]["last_user"]
    assert "no Python code block" in responder.log[2]["last_user"]


def test_refusals_both_ways(bench):
    res, *_ = bench({"N02": ["@ref"], "N03": ["@wrong_size"], "S04": ["@cannot", "@ref"]},
                    ["N02", "N03", "S04"], "--no-render")
    assert res["N02"]["passed"] and res["N02"]["refused"]
    assert not res["N03"]["passed"]  # built something instead of saying no; no repair rounds for that
    assert res["N03"]["repairs"] == 0
    assert not res["S04"]["passed"] and res["S04"]["refused"]  # said no to a plain tube


def test_hanging_script_is_stopped(bench):
    hang = "```python\nimport cadquery as cq\nwhile True:\n    pass\n```"
    res, responder, *_ = bench({"S05": [hang, "@ref"]}, ["S05"], "--no-render", "--exec-timeout", "5")
    r = res["S05"]
    assert r["passed"] and r["repairs"] == 1
    assert "was stopped" in responder.log[1]["last_user"]


def test_endpoint_down_is_reported(tmp_path):
    run_bench.main(["--url", "http://127.0.0.1:9", "--label", "down", "--out", str(tmp_path), "--only", "S01",
                    "--no-render"])
    data = json.loads(next(tmp_path.iterdir()).joinpath("results.json").read_text())
    assert not data["results"][0]["passed"] and "endpoint error" in data["results"][0]["error"]


def test_every_reference_answer_passes(bench):
    """All 30 expectations are reachable: the reference parts (and refusals) pass their own checks."""
    res, *_ = bench({}, ["family", "simple", "hard", "refuse"], "--no-render")
    assert len(res) == 30
    assert [i for i, r in res.items() if not r["passed"]] == []
