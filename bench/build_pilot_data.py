"""Build the training set for the pilot LoRA: "think shorter, pass just as often".

  .venv\\Scripts\\python.exe bench\\build_pilot_data.py                 default runs (see DEFAULT_RUN_GLOBS)
  .venv\\Scripts\\python.exe bench\\build_pilot_data.py --runs DIR ...  other run folders

Source: the bench runs of Qwen4-35B-A3B with thinking ON and the `full` prompt on requests-hard100.json
(a run folder without results.json is skipped; a run that is still going is used for the requests it has
finished, since results.json only lists finished requests). Runs made with --no-think, other prompt styles,
other models and adapter runs (label qwen4-35b-a3b-lora) are ignored.

Per request: every FIRST-TRY pass (passed, 0 repairs, round 0 ended with finish "stop") is a candidate.
20 request ids are held out (bench/pilot_holdout.json, 5 family, 8 simple, 5 hard, 2 refuse, fixed seed) and
never trained on. For every other request: the candidate with the shortest reasoning, plus the second-shortest
when its reasoning is under 1.3x the shortest.

Each JSONL row holds `messages`: exactly what the bench sends (prompt.first_messages("full", text)) plus the
assistant turn {"role": "assistant", "content": <answer>, "reasoning_content": <reasoning>}.

Why reasoning_content: the chat template inside the user's GGUF (the one llama-server renders with) reads an
assistant turn's reasoning from `reasoning_content` and writes it as
    <|im_start|>assistant\\n<think>{reasoning|trim}</think>{content|trim}<|im_end|>\\n
and the generation prompt at inference ends in "<|im_start|>assistant\\n<think>". So the prompt rendered with
add_generation_prompt=True is an exact prefix of the rendered training example, and the loss goes on everything
after it: reasoning, </think>, answer, <|im_end|>. The template also puts its own first system block
("Reasoning effort is set to high.") before the bench's system prompt; the notebook renders with that same
template (colab/qwen4_chat_template.jinja, taken from the GGUF header), so training text = inference text.
"""
from __future__ import annotations

import argparse
import glob
import json
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import prompt  # noqa: E402

LABEL = "qwen4-35b-a3b"
DEFAULT_RUN_GLOBS = [
    str(HERE / "out" / "night-20261217-2120" / f"{LABEL}-full-*"),
    str(HERE / "out" / "night-20261218-1434" / f"{LABEL}-full-*"),
]
DEFAULT_REQUESTS = HERE / "requests-hard100.json"
DEFAULT_HOLDOUT = HERE / "pilot_holdout.json"
DEFAULT_OUT = HERE / "pilot_data.jsonl"
HOLDOUT_COUNTS = {"family": 5, "simple": 8, "hard": 5, "refuse": 2}
HOLDOUT_SEED = 20261218
SECOND_RATIO = 1.3
REASONING_MARK = "<!-- reasoning -->\n"
ANSWER_MARK = "\n<!-- answer -->\n"
# text that would tokenize as a control token in the training text (the server never lets the model's own words
# become one); such a reply is not used
SPECIAL_TEXT = ("<|", "<think>", "</think>")


def toks(chars: int) -> float:
    """Token-ish length: characters / 3.5."""
    return chars / 3.5


def load_requests(path: Path) -> dict[str, dict]:
    reqs = json.loads(Path(path).read_text(encoding="utf-8"))["requests"]
    return {r["id"]: r for r in reqs}


def make_holdout(requests: dict[str, dict], counts: dict[str, int] = HOLDOUT_COUNTS,
                 seed: int = HOLDOUT_SEED) -> list[str]:
    """Stratified by kind, deterministic: ids sorted per kind, then a seeded sample."""
    rng = random.Random(seed)
    chosen: list[str] = []
    for kind in sorted(counts):
        ids = sorted(rid for rid, r in requests.items() if r["kind"] == kind)
        if len(ids) < counts[kind]:
            raise ValueError(f"only {len(ids)} {kind} requests, need {counts[kind]} for the holdout")
        chosen += rng.sample(ids, counts[kind])
    return sorted(chosen)


def load_or_make_holdout(path: Path, requests: dict[str, dict], requests_path: Path) -> list[str]:
    """The holdout is written once and then only read, so it never moves between builds."""
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        ids = data["ids"]
        missing = [i for i in ids if i not in requests]
        if missing:
            raise ValueError(f"{path}: ids not in the request set: {missing}")
        return ids
    ids = make_holdout(requests)
    data = {"about": "Request ids held out of the pilot LoRA training; compare_pilot.py evaluates on these only. "
                     "Never train on them. Written once by build_pilot_data.py; do not edit.",
            "requests": Path(requests_path).name, "seed": HOLDOUT_SEED, "counts": HOLDOUT_COUNTS,
            "ids": ids, "by_kind": {k: [i for i in ids if requests[i]["kind"] == k] for k in sorted(HOLDOUT_COUNTS)}}
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return ids


def parse_reply(text: str) -> tuple[str, str] | None:
    """(reasoning, answer) from a roundN_reply.md; None when there is no reasoning or the marks are ambiguous."""
    if not text.startswith(REASONING_MARK):
        return None
    body = text[len(REASONING_MARK):]
    if body.count(ANSWER_MARK) != 1 or REASONING_MARK in body:
        return None
    reasoning, _, answer = body.partition(ANSWER_MARK)
    return reasoning, answer


def find_runs(dirs: list[str]) -> tuple[list[dict], list[str]]:
    """Usable thinking-on runs, and a note per skipped folder."""
    runs, skipped = [], []
    for d in dirs:
        p = Path(d)
        rj = p / "results.json"
        if not rj.exists():
            skipped.append(f"{p.name}: no results.json")
            continue
        try:
            data = json.loads(rj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:  # being rewritten this very moment
            skipped.append(f"{p.name}: results.json unreadable ({type(e).__name__})")
            continue
        meta = data.get("meta", {})
        if meta.get("no_think"):
            skipped.append(f"{p.name}: thinking off (--no-think)")
            continue
        if meta.get("style") != "full" or meta.get("label") != LABEL:
            skipped.append(f"{p.name}: label {meta.get('label')!r} style {meta.get('style')!r}")
            continue
        results = data.get("results", [])
        runs.append({"dir": p, "name": f"{p.parent.name}/{p.name}", "results": results,
                     "complete": len(results) >= int(meta.get("requests", len(results)))})
    return runs, skipped


def collect(runs: list[dict], requests: dict[str, dict]) -> tuple[dict[str, list[dict]], dict[str, list[int]]]:
    """Per request id: first-try pass candidates, and the reasoning length of every round-0 reply."""
    cands: dict[str, list[dict]] = {}
    attempts: dict[str, list[int]] = {}
    for run in runs:
        for r in run["results"]:
            rid = r["id"]
            if rid not in requests:
                continue
            f = run["dir"] / rid / "round0_reply.md"
            if not f.exists():
                continue
            parsed = parse_reply(f.read_text(encoding="utf-8"))
            if parsed is None:
                continue
            reasoning, answer = parsed
            attempts.setdefault(rid, []).append(len(reasoning.strip()))
            rounds = r.get("rounds") or [{}]
            ok = (r.get("passed") and r.get("first_try") and r.get("repairs", 1) == 0
                  and rounds[0].get("finish") == "stop" and reasoning.strip() and answer.strip())
            if not ok or any(s in reasoning + answer for s in SPECIAL_TEXT):
                continue
            if r.get("text", requests[rid]["text"]).strip() != requests[rid]["text"].strip():
                raise ValueError(f"{run['name']}/{rid}: request text differs from the request file")
            cands.setdefault(rid, []).append({"run": run["name"], "reasoning": reasoning.strip(),
                                              "answer": answer.strip(), "seconds": r.get("seconds")})
    return cands, attempts


def select(cands: list[dict], ratio: float = SECOND_RATIO) -> list[dict]:
    """The shortest-reasoning candidate, plus the second-shortest if under ratio x the shortest."""
    ordered = sorted(cands, key=lambda c: (len(c["reasoning"]), c["run"]))
    out = ordered[:1]
    if len(ordered) > 1 and len(ordered[1]["reasoning"]) < ratio * len(ordered[0]["reasoning"]):
        out.append(ordered[1])
    return out


def example(req: dict, cand: dict) -> dict:
    messages = prompt.first_messages("full", req["text"]) + [
        {"role": "assistant", "content": cand["answer"], "reasoning_content": cand["reasoning"]}]
    return {"id": req["id"], "kind": req["kind"], "run": cand["run"], "reasoning_chars": len(cand["reasoning"]),
            "messages": messages}


def build(run_dirs: list[str], requests_path: Path, holdout_path: Path, out_path: Path,
          ratio: float = SECOND_RATIO, quiet: bool = False) -> dict:
    requests = load_requests(requests_path)
    holdout = set(load_or_make_holdout(holdout_path, requests, requests_path))
    runs, skipped = find_runs(run_dirs)
    cands, attempts = collect(runs, requests)
    rows, per_request = [], []
    for rid in sorted(requests):
        if rid in holdout or rid not in cands:
            continue
        chosen = select(cands[rid], ratio)
        rows += [example(requests[rid], c) for c in chosen]
        med = statistics.median(attempts[rid])
        per_request.append({"id": rid, "kind": requests[rid]["kind"], "passes": len(cands[rid]),
                            "attempts": len(attempts[rid]), "shortest": len(chosen[0]["reasoning"]),
                            "median_attempts": med, "taken": len(chosen),
                            "reduction": 1 - len(chosen[0]["reasoning"]) / med if med else 0.0})
    assert not any(r["id"] in holdout for r in rows)
    out_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    lengths = [sum(len(m["content"]) + len(m.get("reasoning_content", "")) for m in r["messages"]) for r in rows]
    resp = [len(r["messages"][-1]["content"]) + r["reasoning_chars"] for r in rows]
    stats = {
        "runs": [{"name": r["name"], "requests": len(r["results"]), "complete": r["complete"]} for r in runs],
        "skipped": skipped, "holdout": sorted(holdout), "examples": len(rows),
        "requests_used": len(per_request),
        "requests_without_pass": sorted(set(requests) - holdout - set(cands)),
        "per_kind": {k: sum(r["kind"] == k for r in rows) for k in sorted(HOLDOUT_COUNTS)},
        "tokens_est_median": round(toks(statistics.median(lengths))) if rows else 0,
        "tokens_est_max": round(toks(max(lengths))) if rows else 0,
        "response_tokens_est_median": round(toks(statistics.median(resp))) if rows else 0,
        "response_tokens_est_max": round(toks(max(resp))) if rows else 0,
        "reduction_median": round(statistics.median([p["reduction"] for p in per_request]), 3) if per_request else 0,
        "per_request": per_request, "out": str(out_path),
    }
    if not quiet:
        print_stats(stats)
    return stats


def print_stats(s: dict) -> None:
    print("runs used:")
    for r in s["runs"]:
        print(f"  {r['name']}: {r['requests']} requests{'' if r['complete'] else ' (still running: partial)'}")
    for k in s["skipped"]:
        print(f"  skipped {k}")
    print(f"holdout ({len(s['holdout'])}): {' '.join(s['holdout'])}")
    print(f"\n{'id':6} {'kind':7} {'passes':>6} {'tries':>5} {'shortest':>8} {'median':>8} {'cut':>5} taken")
    for p in s["per_request"]:
        print(f"{p['id']:6} {p['kind']:7} {p['passes']:6d} {p['attempts']:5d} {p['shortest']:8d} "
              f"{p['median_attempts']:8.0f} {p['reduction']:5.0%} {p['taken']}")
    print(f"\nexamples: {s['examples']} from {s['requests_used']} requests; per kind: {s['per_kind']}")
    if s["requests_without_pass"]:
        print(f"no first-try pass (not in the data): {' '.join(s['requests_without_pass'])}")
    print(f"length (chars/3.5): whole example median {s['tokens_est_median']}, max {s['tokens_est_max']}; "
          f"assistant turn median {s['response_tokens_est_median']}, max {s['response_tokens_est_max']}")
    print(f"reasoning, shortest pass vs median of all round-0 attempts: median cut {s['reduction_median']:.0%}")
    print(f"written: {s['out']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="*", help="run folders (default: the thinking-on night runs)")
    ap.add_argument("--requests", default=str(DEFAULT_REQUESTS))
    ap.add_argument("--holdout", default=str(DEFAULT_HOLDOUT))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--second-ratio", type=float, default=SECOND_RATIO)
    ap.add_argument("--stats-json", help="also write the stats here")
    args = ap.parse_args(argv)
    dirs = args.runs if args.runs else sorted(p for g in DEFAULT_RUN_GLOBS for p in glob.glob(g))
    stats = build(dirs, Path(args.requests), Path(args.holdout), Path(args.out), args.second_ratio)
    if args.stats_json:
        Path(args.stats_json).write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return 0 if stats["examples"] else 1


if __name__ == "__main__":
    sys.exit(main())
