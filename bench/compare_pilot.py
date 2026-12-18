"""Compare the pilot LoRA with the plain model on the 20 held-out requests only.

  .venv\\Scripts\\python.exe bench\\compare_pilot.py --baseline bench\\out\\night-20261217-2120 bench\\out\\night-20261218-1434 ^
                                                  --adapter bench\\out\\night-<adapter run>

A folder may be one bench run (it has results.json) or a night folder (its run subfolders are used).
Thinking-off runs (--no-think) are left out. Only the ids in bench/pilot_holdout.json count; each run of a
request is one attempt.

The totals use only requests both sides have attempts on. Per side: pass rate, first-try rate, reasoning characters of the first reply (round 0: what the adapter was
trained to shorten), completion tokens and total seconds per request. Then one row per request and a verdict.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REASONING_MARK = "<!-- reasoning -->\n"
ANSWER_MARK = "\n<!-- answer -->\n"
MAX_PASS_DROP = 0.05       # the adapter may pass at most this much less often (fraction of attempts)
MAX_FIRST_TRY_DROP = 0.10
MIN_REASONING_CUT = 0.15   # median first-reply reasoning must be at least this much shorter


def run_dirs(paths: list[str]) -> list[Path]:
    out = []
    for p in map(Path, paths):
        if (p / "results.json").exists():
            out.append(p)
        elif p.is_dir():
            out += sorted(d for d in p.iterdir() if (d / "results.json").exists())
    return out


def reasoning_chars(run: Path, rid: str) -> int | None:
    f = run / rid / "round0_reply.md"
    if not f.exists():
        return None
    text = f.read_text(encoding="utf-8")
    if not text.startswith(REASONING_MARK):
        return 0
    return len(text[len(REASONING_MARK):].partition(ANSWER_MARK)[0].strip())


def attempts(paths: list[str], ids: set[str]) -> tuple[list[dict], list[str]]:
    rows, used = [], []
    for run in run_dirs(paths):
        data = json.loads((run / "results.json").read_text(encoding="utf-8"))
        if data.get("meta", {}).get("no_think"):
            continue
        used.append(f"{run.parent.name}/{run.name} ({data.get('meta', {}).get('label')})")
        for r in data.get("results", []):
            if r["id"] in ids:
                rows.append({"id": r["id"], "kind": r["kind"], "passed": bool(r["passed"]),
                             "first_try": bool(r["first_try"]), "seconds": float(r["seconds"]),
                             "tokens": int(r.get("tokens", 0)), "reasoning": reasoning_chars(run, r["id"])})
    return rows, used


def _med(xs):
    return statistics.median(xs) if xs else float("nan")


def _mean(xs):
    return statistics.fmean(xs) if xs else float("nan")


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    rs = [r["reasoning"] for r in rows if r["reasoning"] is not None]
    return {"attempts": n, "requests": len({r["id"] for r in rows}),
            "pass_rate": sum(r["passed"] for r in rows) / n if n else float("nan"),
            "first_try_rate": sum(r["first_try"] for r in rows) / n if n else float("nan"),
            "reasoning_median": _med(rs), "reasoning_mean": _mean(rs),
            "tokens_mean": _mean([r["tokens"] for r in rows]),
            "seconds_median": _med([r["seconds"] for r in rows]), "seconds_mean": _mean([r["seconds"] for r in rows])}


def verdict(base: dict, ad: dict) -> str:
    if not base["attempts"] or not ad["attempts"]:
        return "NO VERDICT: one side has no attempts on the holdout requests."
    cut = 1 - ad["reasoning_median"] / base["reasoning_median"] if base["reasoning_median"] else 0.0
    drop = base["pass_rate"] - ad["pass_rate"]
    ft_drop = base["first_try_rate"] - ad["first_try_rate"]
    one = 1 / ad["attempts"]
    change = f"{cut:.0%} shorter" if cut >= 0 else f"{-cut:.0%} longer"
    facts = (f"first-reply reasoning median {change}, pass rate {ad['pass_rate']:.0%} vs {base['pass_rate']:.0%}, "
             f"first try {ad['first_try_rate']:.0%} vs {base['first_try_rate']:.0%}, time per request median "
             f"{ad['seconds_median']:.0f} s vs {base['seconds_median']:.0f} s "
             f"(one adapter attempt = {one:.0%}, so small differences are noise)")
    if cut >= MIN_REASONING_CUT and drop <= MAX_PASS_DROP and ft_drop <= MAX_FIRST_TRY_DROP:
        return "GOOD: thinks shorter without passing fewer; " + facts
    if cut >= MIN_REASONING_CUT:
        return "MIXED: thinks shorter but passes fewer; " + facts
    if drop > MAX_PASS_DROP:
        return "WORSE: not clearly shorter and passes fewer; " + facts
    return "NO GAIN: passes as often but the reasoning is not clearly shorter; " + facts


def table(base_rows: list[dict], ad_rows: list[dict], ids: list[str]) -> list[str]:
    L = [f"{'id':6} {'kind':7} {'pass b':>7} {'pass a':>7} {'1st b':>6} {'1st a':>6} "
         f"{'think b':>8} {'think a':>8} {'sec b':>6} {'sec a':>6}"]
    for rid in ids:
        b = [r for r in base_rows if r["id"] == rid]
        a = [r for r in ad_rows if r["id"] == rid]
        kind = (b or a or [{"kind": "?"}])[0]["kind"]

        def frac(rs, key):
            return f"{sum(r[key] for r in rs)}/{len(rs)}" if rs else "-"

        def med(rs, key):
            xs = [r[key] for r in rs if r[key] is not None]
            return f"{_med(xs):.0f}" if xs else "-"

        L.append(f"{rid:6} {kind:7} {frac(b, 'passed'):>7} {frac(a, 'passed'):>7} {frac(b, 'first_try'):>6} "
                 f"{frac(a, 'first_try'):>6} {med(b, 'reasoning'):>8} {med(a, 'reasoning'):>8} "
                 f"{med(b, 'seconds'):>6} {med(a, 'seconds'):>6}")
    return L


def compare(baseline: list[str], adapter: list[str], holdout: Path) -> tuple[str, dict]:
    ids = json.loads(Path(holdout).read_text(encoding="utf-8"))["ids"]
    idset = set(ids)
    b_rows, b_used = attempts(baseline, idset)
    a_rows, a_used = attempts(adapter, idset)
    both = {r["id"] for r in b_rows} & {r["id"] for r in a_rows}
    b, a = summary([r for r in b_rows if r["id"] in both]), summary([r for r in a_rows if r["id"] in both])
    L = ["baseline runs: " + ("; ".join(b_used) or "none"), "adapter runs:  " + ("; ".join(a_used) or "none"),
         f"holdout: {len(ids)} requests ({holdout})", ""]
    missing_b = sorted(idset - {r["id"] for r in b_rows})
    missing_a = sorted(idset - {r["id"] for r in a_rows})
    if missing_b:
        L.append(f"no baseline attempt for: {' '.join(missing_b)}")
    if missing_a:
        L.append(f"no adapter attempt for: {' '.join(missing_a)}")
    if missing_a or missing_b:
        L.append(f"the totals below use only the {len(both)} requests both sides have")
    L += [f"{'':22} {'baseline':>10} {'adapter':>10}",
          f"{'attempts':22} {b['attempts']:>10} {a['attempts']:>10}",
          f"{'pass rate':22} {b['pass_rate']:>10.0%} {a['pass_rate']:>10.0%}",
          f"{'first-try rate':22} {b['first_try_rate']:>10.0%} {a['first_try_rate']:>10.0%}",
          f"{'reasoning chars median':22} {b['reasoning_median']:>10.0f} {a['reasoning_median']:>10.0f}",
          f"{'reasoning chars mean':22} {b['reasoning_mean']:>10.0f} {a['reasoning_mean']:>10.0f}",
          f"{'tokens mean':22} {b['tokens_mean']:>10.0f} {a['tokens_mean']:>10.0f}",
          f"{'seconds median':22} {b['seconds_median']:>10.1f} {a['seconds_median']:>10.1f}",
          f"{'seconds mean':22} {b['seconds_mean']:>10.1f} {a['seconds_mean']:>10.1f}", ""]
    L += table(b_rows, a_rows, ids)
    v = verdict(b, a)
    L += ["", "VERDICT: " + v]
    return "\n".join(L), {"baseline": b, "adapter": a, "verdict": v}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", nargs="+", required=True, help="run folders or night folders without the adapter")
    ap.add_argument("--adapter", nargs="+", required=True, help="run folders or night folders with the adapter")
    ap.add_argument("--holdout", default=str(HERE / "pilot_holdout.json"))
    ap.add_argument("--out", help="also write the report to this file")
    args = ap.parse_args(argv)
    text, _ = compare(args.baseline, args.adapter, Path(args.holdout))
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
