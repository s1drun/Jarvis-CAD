"""Run the 30-request CadQuery benchmark against one OpenAI-compatible endpoint (llama-server).

  python bench/run_bench.py --url http://127.0.0.1:8091 --label qwen4-35b
  python bench/run_bench.py --url ... --label yuvit-7b --style yuvit --only S01 S02

Per request: one script from the model, run in a separate process with a time limit; on an error (or a part that
fails the checks, unless --no-check-repair) the model gets the error text and repairs, up to --repairs rounds.
Every round's reply, script, STEP and STL are kept. At the end: a picture per part, a contact sheet and
results.md / results.csv / results.json in the output folder.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import checker  # noqa: E402
import llm  # noqa: E402
import prompt  # noqa: E402

TIME_LIMIT_S = 180  # the plan's target: no request over 3 minutes


def load_requests(path: Path, only: list[str] | None) -> list[dict]:
    reqs = json.loads(path.read_text(encoding="utf-8"))["requests"]
    if only:
        wanted = {o.upper() for o in only}
        reqs = [r for r in reqs if r["id"].upper() in wanted or r["kind"] in only]
    return reqs


def run_script(code: str, rdir: Path, timeout: float) -> dict:
    """Run one script with child.py in its own process; returns child's {"ok", "metrics"|"error"}."""
    rdir.mkdir(parents=True, exist_ok=True)
    script = rdir / "part.py"
    script.write_text(code, encoding="utf-8")
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-I", str(HERE / "child.py"), str(script), str(rdir)],
                              cwd=rdir, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"The script ran for more than {timeout:.0f} s and was stopped. "
                                      "Make it simpler (fewer booleans, no huge loops).", "seconds": timeout}
    seconds = time.perf_counter() - t0
    out_file = rdir / "metrics.json"
    if not out_file.exists():  # the process died (a crash inside OpenCascade, out of memory...)
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-8:]
        return {"ok": False, "error": "The script crashed the Python process (exit code "
                                      f"{proc.returncode}).\n" + "\n".join(tail), "seconds": seconds}
    res = json.loads(out_file.read_text(encoding="utf-8"))
    res["seconds"] = seconds
    return res


def run_request(req: dict, args, outdir: Path) -> dict:
    rid, expect = req["id"], req["expect"]
    qdir = outdir / rid
    qdir.mkdir(parents=True, exist_ok=True)
    messages = prompt.first_messages(args.style, req["text"])
    t0 = time.perf_counter()
    rounds: list[dict] = []
    result = {"refused": False, "metrics": None, "error": "no reply"}
    checks: list[checker.Check] = []
    first_checks: list[checker.Check] | None = None
    llm_s = exec_s = 0.0
    tokens = 0
    final_round = None
    for rnd in range(args.repairs + 1):
        try:
            reply = llm.chat(args.url, messages, max_tokens=args.max_tokens, temperature=args.temperature,
                             seed=args.seed, extra=args.extra)
        except llm.LLMError as e:
            result = {"refused": False, "metrics": None, "error": f"endpoint error: {e}"}
            rounds.append({"round": rnd, "endpoint_error": str(e)})
            checks = checker.check(expect, result)
            break
        llm_s += reply.seconds
        tokens += reply.completion_tokens
        (qdir / f"round{rnd}_reply.md").write_text(
            (f"<!-- reasoning -->\n{reply.reasoning}\n<!-- answer -->\n" if reply.reasoning else "") + reply.content,
            encoding="utf-8")
        code = llm.extract_code(reply.content)
        info = {"round": rnd, "llm_s": round(reply.seconds, 1), "tokens": reply.completion_tokens,
                "finish": reply.finish_reason}
        if llm.is_refusal(reply.content, code):
            result = {"refused": True, "metrics": None, "error": None, "text": reply.content.strip()[:300]}
            info["refused"] = True
            rounds.append(info)
            checks = checker.check(expect, result)
            final_round = rnd
            if first_checks is None:
                first_checks = checks
            break
        if code is None:
            problem = ("Your reply had no Python code block." if reply.finish_reason != "length" else
                       "Your reply was cut off before the code was finished (too long).")
            result = {"refused": False, "metrics": None, "error": problem}
            info["error"] = problem
        else:
            res = run_script(code, qdir / f"round{rnd}", args.exec_timeout)
            exec_s += res.get("seconds", 0.0)
            if res["ok"]:
                result = {"refused": False, "metrics": res["metrics"], "error": None}
                problem = None
            else:
                result = {"refused": False, "metrics": None, "error": res["error"]}
                problem = "The script failed:\n" + res["error"]
            info["error"] = None if res["ok"] else res["error"][-300:]
        checks = checker.check(expect, result)
        if first_checks is None:
            first_checks = checks
        info["passed"] = checker.passed(checks)
        rounds.append(info)
        final_round = rnd
        if checker.passed(checks) or expect.get("refuse"):
            break
        if problem is None:  # it ran but the part is wrong
            if not args.check_repair:
                break
            problem = checker.feedback(checks, result["metrics"])
        if rnd < args.repairs:
            messages = messages + [{"role": "assistant", "content": reply.content},
                                   {"role": "user", "content": prompt.repair_message(problem)}]
    total = time.perf_counter() - t0
    best_dir = qdir / f"round{final_round}" if final_round is not None else None
    return {
        "id": rid, "kind": req["kind"], "text": req["text"],
        "passed": checker.passed(checks),
        "first_try": checker.passed(first_checks) if first_checks else False,
        "repairs": max(0, len(rounds) - 1),
        "seconds": round(total, 1), "llm_s": round(llm_s, 1), "exec_s": round(exec_s, 1), "tokens": tokens,
        "over_time": total > TIME_LIMIT_S,
        "refused": result.get("refused", False),
        "error": (result.get("error") or "")[-400:],
        "metrics": result.get("metrics"),
        "checks": checker.as_dicts(checks),
        "rounds": rounds,
        "part_dir": str(best_dir.relative_to(outdir)) if best_dir and (best_dir / "part.stl").exists() else None,
    }


def summarize(results: list[dict]) -> dict:
    by_kind: dict[str, dict] = {}
    for r in results:
        k = by_kind.setdefault(r["kind"], {"n": 0, "passed": 0, "first_try": 0})
        k["n"] += 1
        k["passed"] += r["passed"]
        k["first_try"] += r["first_try"]
    return {
        "by_kind": by_kind,
        "passed": sum(r["passed"] for r in results), "n": len(results),
        "max_seconds": max((r["seconds"] for r in results), default=0),
        "over_time": [r["id"] for r in results if r["over_time"]],
        "total_seconds": round(sum(r["seconds"] for r in results), 1),
    }


CHECK_COLS = ["not_refused", "built", "valid", "solids", "bbox", "holes", "volume", "honest_no"]


def write_reports(results: list[dict], meta: dict, outdir: Path) -> None:
    summary = summarize(results)
    (outdir / "results.json").write_text(json.dumps({"meta": meta, "summary": summary, "results": results},
                                                    indent=1), encoding="utf-8")
    with open(outdir / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "kind", "passed", "first_try", "repairs", "seconds", "llm_s", "exec_s", "tokens",
                    *CHECK_COLS, "error"])
        for r in results:
            by = {c["name"]: c["passed"] for c in r["checks"]}
            w.writerow([r["id"], r["kind"], int(r["passed"]), int(r["first_try"]), r["repairs"], r["seconds"],
                        r["llm_s"], r["exec_s"], r["tokens"],
                        *["" if c not in by else int(by[c]) for c in CHECK_COLS], r["error"].replace("\n", " | ")])
    bk = summary["by_kind"]

    def frac(kind: str) -> str:
        k = bk.get(kind)
        return f"{k['passed']}/{k['n']} (first try {k['first_try']})" if k else "-"

    lines = [f"# CadQuery bench: {meta['label']}", "",
             f"Endpoint {meta['url']}, prompt style `{meta['style']}`, up to {meta['repairs']} repair rounds, "
             f"started {meta['started']}, {summary['total_seconds'] / 60:.1f} min in all.", "",
             "| group | passed | plan's target |", "|---|---|---|",
             f"| family (as free scripts) | {frac('family')} | (families get a tested library later) |",
             f"| free-form simple | {frac('simple')} | at least 10/12 |",
             f"| harder | {frac('hard')} | none set |",
             f"| honest no | {frac('refuse')} | 3/3 |",
             f"| slowest request | {summary['max_seconds']:.0f} s | under 180 s |", "",
             f"**All: {summary['passed']}/{summary['n']}.** Over 3 minutes: "
             f"{', '.join(summary['over_time']) or 'none'}.", "",
             "| id | kind | result | 1st try | repairs | time s | " + " | ".join(CHECK_COLS) + " | notes |",
             "|---|---|---|---|---|---|" + "---|" * len(CHECK_COLS) + "---|"]
    for r in results:
        by = {c["name"]: c for c in r["checks"]}
        cells = []
        for col in CHECK_COLS:
            c = by.get(col)
            cells.append("" if c is None else ("ok" if c["passed"] else "**no**"))
        notes = "; ".join(f"{c['name']}: {c['detail']}" for c in r["checks"] if not c["passed"] and c["detail"])
        notes = notes.replace("|", "/").replace("\n", " ")[:220]
        lines.append(f"| {r['id']} | {r['kind']} | {'PASS' if r['passed'] else 'fail'} | "
                     f"{'yes' if r['first_try'] else 'no'} | {r['repairs']} | {r['seconds']:.0f} | "
                     + " | ".join(cells) + f" | {notes} |")
    lines += ["", "Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.",
              "Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL."]
    (outdir / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def render(outdir: Path) -> None:
    """Pictures in a separate process (VTK can crash on odd meshes; that must not lose the results)."""
    try:
        subprocess.run([sys.executable, str(HERE / "render.py"), str(outdir)], timeout=1200, check=False)
    except subprocess.TimeoutExpired:
        print("rendering took too long; skipped", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True, help="OpenAI-compatible server, e.g. http://127.0.0.1:8091")
    ap.add_argument("--label", required=True, help="name for this run (model and setting)")
    ap.add_argument("--style", default="full", choices=prompt.STYLES)
    ap.add_argument("--requests", default=str(HERE / "requests.json"))
    ap.add_argument("--only", nargs="*", help="request ids or kinds (family, simple, hard, refuse)")
    ap.add_argument("--repairs", type=int, default=3)
    ap.add_argument("--no-check-repair", dest="check_repair", action="store_false",
                    help="repair only on errors, not when the part runs but fails the size checks")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--temperature", type=float, default=None, help="default: the server's own setting")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--no-think", action="store_true",
                    help="ask the chat template to skip thinking (chat_template_kwargs enable_thinking=false)")
    ap.add_argument("--exec-timeout", type=float, default=60.0, help="seconds a script may run")
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args(argv)
    args.extra = {"chat_template_kwargs": {"enable_thinking": False}} if args.no_think else None

    reqs = load_requests(Path(args.requests), args.only)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    outdir = Path(args.out) / f"{args.label}-{args.style}-{stamp}"
    outdir.mkdir(parents=True, exist_ok=True)
    meta = {"label": args.label, "url": args.url, "style": args.style, "repairs": args.repairs,
            "check_repair": args.check_repair, "max_tokens": args.max_tokens, "temperature": args.temperature,
            "no_think": args.no_think, "started": dt.datetime.now().isoformat(timespec="seconds"),
            "requests": len(reqs)}
    print(f"{len(reqs)} requests -> {outdir}", flush=True)
    results = []
    for req in reqs:
        r = run_request(req, args, outdir)
        results.append(r)
        print(f"{r['id']} {'PASS' if r['passed'] else 'fail'} repairs={r['repairs']} {r['seconds']:.0f}s"
              + (f"  [{r['error'][:100]!r}]" if not r['passed'] and r['error'] else ""), flush=True)
        write_reports(results, meta, outdir)  # after every request, so a stopped run still has its table
    if not args.no_render:
        render(outdir)
    s = summarize(results)
    print(f"done: {s['passed']}/{s['n']} passed; results in {outdir / 'results.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
