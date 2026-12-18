"""Prove a request set is fair: every reference script passes its own request's expectations.

  python bench/validate_requests.py                                   (requests.json + reference/)
  python bench/validate_requests.py --requests bench/requests-hard100.json --reference bench/reference-hard100

Each reference script runs through the same code the bench uses (run_bench.run_script -> child.py in its own
process with a time limit, then checker.check). A refuse request passes when its reference ID.txt is an honest
no (llm.is_refusal), or when it has no reference at all (nothing to prove). Prints PASS/FAIL per id and a total;
the exit code is 1 if anything fails.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checker  # noqa: E402
import llm  # noqa: E402
import run_bench  # noqa: E402


def validate_one(req: dict, refdir: Path, workdir: Path, timeout: float) -> tuple[bool, str, float]:
    rid, expect = req["id"], req["expect"]
    py, txt = refdir / f"{rid}.py", refdir / f"{rid}.txt"
    if expect.get("refuse"):
        if py.exists():
            return False, "a refuse request has a reference script", 0.0
        if not txt.exists():
            return True, "refuse (no reference text)", 0.0
        text = txt.read_text(encoding="utf-8")
        ok = llm.is_refusal(text, llm.extract_code(text))
        return ok, "honest no" if ok else "reference text is not a refusal", 0.0
    if not py.exists():
        return False, f"no reference script {py.name}", 0.0
    res = run_bench.run_script(py.read_text(encoding="utf-8"), workdir / rid, timeout)
    secs = res.get("seconds", 0.0)
    if res["ok"]:
        result = {"refused": False, "metrics": res["metrics"], "error": None}
    else:
        result = {"refused": False, "metrics": None, "error": res["error"]}
    checks = checker.check(expect, result)
    ok = checker.passed(checks)
    detail = "; ".join(f"{c.name}: {c.detail}" for c in checks if (not ok and not c.passed) or (ok and c.detail))
    return ok, detail.replace("\n", " ")[:400], secs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", default=str(HERE / "requests.json"))
    ap.add_argument("--reference", default=str(HERE / "reference"))
    ap.add_argument("--only", nargs="*", help="request ids or kinds")
    ap.add_argument("--jobs", type=int, default=4, help="scripts run at the same time")
    ap.add_argument("--exec-timeout", type=float, default=60.0)
    args = ap.parse_args(argv)

    reqs = run_bench.load_requests(Path(args.requests), args.only)
    ids = [r["id"] for r in reqs]
    if len(ids) != len(set(ids)):
        print("duplicate request ids", file=sys.stderr)
        return 1
    refdir = Path(args.reference)
    with tempfile.TemporaryDirectory(prefix="validate-") as tmp:
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            outs = list(pool.map(lambda r: validate_one(r, refdir, Path(tmp), args.exec_timeout), reqs))
    failed, kinds = [], {}
    for req, (ok, detail, secs) in zip(reqs, outs):
        k = kinds.setdefault(req["kind"], [0, 0])
        k[0] += ok
        k[1] += 1
        if not ok:
            failed.append(req["id"])
        print(f"{req['id']:6} {req['kind']:7} {'PASS' if ok else 'FAIL'} {secs:5.1f}s  {detail}", flush=True)
    per_kind = ", ".join(f"{k} {p}/{n}" for k, (p, n) in kinds.items())
    print(f"total: {len(reqs) - len(failed)}/{len(reqs)} passed ({per_kind})"
          + (f"; failed: {' '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
