"""build_pilot_data.py and compare_pilot.py on small synthetic run folders."""
import json
from pathlib import Path

import build_pilot_data as bpd
import compare_pilot as cp
import prompt

KINDS = {"family": 6, "simple": 10, "hard": 6, "refuse": 3}


def make_requests(path: Path) -> dict:
    reqs = []
    for kind, n in KINDS.items():
        for i in range(n):
            reqs.append({"id": f"{kind[0].upper()}{i + 1:02d}", "kind": kind, "text": f"{kind} part number {i}",
                         "expect": {}})
    path.write_text(json.dumps({"requests": reqs}), encoding="utf-8")
    return {r["id"]: r for r in reqs}


def make_run(folder: Path, requests: dict, replies: dict, *, no_think=False, label="qwen4-35b-a3b",
             partial=False, results_json=True) -> Path:
    """replies: id -> (reasoning, answer, passed, repairs, finish)."""
    folder.mkdir(parents=True)
    results = []
    for rid, (reasoning, answer, passed, repairs, finish) in replies.items():
        (folder / rid).mkdir()
        head = f"<!-- reasoning -->\n{reasoning}\n<!-- answer -->\n" if reasoning else ""
        (folder / rid / "round0_reply.md").write_text(head + answer, encoding="utf-8")
        results.append({"id": rid, "kind": requests[rid]["kind"], "text": requests[rid]["text"], "passed": passed,
                        "first_try": passed and repairs == 0, "repairs": repairs, "seconds": 10.0 + len(reasoning) / 10,
                        "tokens": len(reasoning) // 3, "rounds": [{"round": 0, "finish": finish}]})
    meta = {"label": label, "style": "full", "no_think": no_think,
            "requests": len(results) + (5 if partial else 0)}
    if results_json:
        (folder / "results.json").write_text(json.dumps({"meta": meta, "results": results}), encoding="utf-8")
    return folder


def code(rid):
    return f"```python\nimport cadquery as cq\nresult = cq.Workplane('XY').box(1, 1, 1)  # {rid}\n```"


def test_holdout_stratified_and_deterministic(tmp_path):
    reqs = make_requests(tmp_path / "r.json")
    counts = {"family": 2, "simple": 3, "hard": 2, "refuse": 1}
    a = bpd.make_holdout(reqs, counts, seed=7)
    assert a == bpd.make_holdout(reqs, counts, seed=7) == sorted(a)
    assert {k: sum(reqs[i]["kind"] == k for i in a) for k in counts} == counts


def test_build_selects_shortest_first_try_and_skips(tmp_path, monkeypatch):
    reqs = make_requests(tmp_path / "r.json")
    holdout_path = tmp_path / "holdout.json"
    holdout = bpd.load_or_make_holdout(holdout_path, reqs, tmp_path / "r.json")
    assert len(holdout) == 20 and holdout_path.exists()
    assert bpd.load_or_make_holdout(holdout_path, reqs, tmp_path / "r.json") == holdout   # read back, not redrawn
    train_ids = [i for i in sorted(reqs) if i not in holdout]
    assert len(train_ids) == 5
    a, b, c, d, e = train_ids
    hid = holdout[0]
    run1 = {a: ("x" * 100, code(a), True, 0, "stop"),
            b: ("y" * 100, code(b), True, 0, "stop"),
            c: ("z" * 50, code(c), True, 1, "stop"),           # passed only after a repair: not first try
            d: ("w" * 80, code(d), True, 0, "length"),          # cut off: not used
            e: ("v" * 10, "<think>odd</think>" + code(e), True, 0, "stop"),   # control-token text: not used
            hid: ("h" * 5, code(hid), True, 0, "stop")}         # held out: never trained on
    run2 = {a: ("x" * 120, code(a), True, 0, "stop"),          # 1.2x the shortest: taken as the second example
            b: ("y" * 200, code(b), True, 0, "stop"),          # 2x: not taken
            c: ("z" * 40, code(c), False, 3, "stop")}
    r1 = make_run(tmp_path / "n1" / "qwen4-35b-a3b-full-1", reqs, run1)
    r2 = make_run(tmp_path / "n2" / "qwen4-35b-a3b-full-2", reqs, run2, partial=True)
    nothink = make_run(tmp_path / "n1" / "qwen4-35b-a3b-full-3", reqs,
                       {a: ("", code(a), True, 0, "stop")}, no_think=True)
    lora = make_run(tmp_path / "n3" / "qwen4-35b-a3b-lora-full-4", reqs,
                    {a: ("s", code(a), True, 0, "stop")}, label="qwen4-35b-a3b-lora")
    running = make_run(tmp_path / "n2" / "qwen4-35b-a3b-full-5", reqs, {a: ("s", code(a), True, 0, "stop")},
                       results_json=False)
    out = tmp_path / "data.jsonl"
    stats = bpd.build([str(p) for p in (r1, r2, nothink, lora, running)], tmp_path / "r.json", holdout_path, out,
                      quiet=True)
    rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
    assert [(r["id"], r["reasoning_chars"]) for r in rows] == [(a, 100), (a, 120), (b, 100)]
    assert not any(r["id"] in holdout for r in rows)
    assert len(stats["runs"]) == 2 and len(stats["skipped"]) == 3
    assert [r["complete"] for r in stats["runs"]] == [True, False]
    msgs = rows[0]["messages"]
    assert msgs[:2] == prompt.first_messages("full", reqs[a]["text"])     # exactly what the bench sends
    assert msgs[2] == {"role": "assistant", "content": code(a), "reasoning_content": "x" * 100}
    per = {p["id"]: p for p in stats["per_request"]}
    assert per[a]["median_attempts"] == 110 and per[b]["reduction"] == 1 - 100 / 150
    assert set(stats["requests_without_pass"]) == {c, d, e}


def test_parse_reply():
    assert bpd.parse_reply("<!-- reasoning -->\nthink\n<!-- answer -->\nans") == ("think", "ans")
    assert bpd.parse_reply("no reasoning here") is None
    assert bpd.parse_reply("<!-- reasoning -->\na\n<!-- answer -->\nb\n<!-- answer -->\nc") is None


def test_compare_pilot(tmp_path):
    reqs = make_requests(tmp_path / "r.json")
    ids = ["F01", "S01", "S02", "R01"]
    (tmp_path / "holdout.json").write_text(json.dumps({"ids": ids}), encoding="utf-8")
    base = {i: ("t" * 1000, code(i), True, 0, "stop") for i in ids}
    base["S03"] = ("t" * 10, code("S03"), True, 0, "stop")      # not in the holdout: ignored
    make_run(tmp_path / "base" / "qwen4-35b-a3b-full-1", reqs, base)
    make_run(tmp_path / "base" / "qwen4-35b-a3b-full-2", reqs, {i: ("", code(i), False, 3, "stop") for i in ids},
             no_think=True)                                     # thinking off: left out
    short = {i: ("t" * 500, code(i), True, 0, "stop") for i in ids}
    make_run(tmp_path / "ad" / "qwen4-35b-a3b-lora-full-1", reqs, short, label="qwen4-35b-a3b-lora")
    text, res = cp.compare([str(tmp_path / "base")], [str(tmp_path / "ad")], tmp_path / "holdout.json")
    assert res["baseline"]["attempts"] == 4 and res["adapter"]["attempts"] == 4
    assert res["baseline"]["reasoning_median"] == 1000 and res["adapter"]["reasoning_median"] == 500
    assert res["verdict"].startswith("GOOD")
    assert "S03" not in text and "F01" in text

    worse = dict(short, S01=("t" * 500, code("S01"), False, 3, "stop"))
    make_run(tmp_path / "ad2" / "run", reqs, worse, label="qwen4-35b-a3b-lora")
    _, res2 = cp.compare([str(tmp_path / "base")], [str(tmp_path / "ad2" / "run")], tmp_path / "holdout.json")
    assert res2["verdict"].startswith("MIXED")

    same = {i: ("t" * 990, code(i), True, 0, "stop") for i in ids[:2]}   # only 2 of the 4 ids
    make_run(tmp_path / "ad3" / "run", reqs, same, label="qwen4-35b-a3b-lora")
    text3, res3 = cp.compare([str(tmp_path / "base")], [str(tmp_path / "ad3")], tmp_path / "holdout.json")
    assert res3["verdict"].startswith("NO GAIN")
    assert res3["baseline"]["attempts"] == 2 and "no adapter attempt for: R01 S02" in text3


def test_make_pilot_notebook(tmp_path):
    import importlib.util
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("make_pilot_notebook", root / "colab" / "make_pilot_notebook.py")
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    row = {"id": "S01", "kind": "simple", "run": "x", "reasoning_chars": 5,
           "messages": prompt.first_messages("full", "a cube") + [
               {"role": "assistant", "content": code("S01"), "reasoning_content": "think"}]}
    (tmp_path / "d.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (tmp_path / "h.json").write_text(json.dumps({"ids": ["S02"]}), encoding="utf-8")
    nb, review = tmp_path / "nb.ipynb", tmp_path / "nb.py"
    nb.write_bytes((root / "colab" / "pilot_train.ipynb").read_bytes())
    assert mk.main(["--data", str(tmp_path / "d.jsonl"), "--holdout", str(tmp_path / "h.json"),
                    "--notebook", str(nb), "--review", str(review)]) == 0
    book = json.loads(nb.read_text(encoding="utf-8"))
    src = "".join(book["cells"][mk.data_cell_index(book)]["source"])
    data = mk.decode(mk.DATA_LINE.search(src).group(0).split('"')[1])
    assert data["rows"][0]["messages"] == row["messages"] and data["holdout"] == ["S02"]
    assert "PILOT_DATA_B64 = \"\"" in review.read_text(encoding="utf-8")
    (tmp_path / "h.json").write_text(json.dumps({"ids": ["S01"]}), encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="holdout"):
        mk.main(["--data", str(tmp_path / "d.jsonl"), "--holdout", str(tmp_path / "h.json"),
                 "--notebook", str(nb), "--review", str(review)])
