"""One table over several bench runs (the night's models side by side).

  python bench/compare.py                     every run under bench/out
  python bench/compare.py OUTDIR1 OUTDIR2 ...
Writes bench/out/COMPARE.md (or next to the first run given) and prints it.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def row(data: dict) -> str:
    meta, s, results = data["meta"], data["summary"], data["results"]
    bk = s["by_kind"]

    def cell(kind: str) -> str:
        k = bk.get(kind)
        return f"{k['passed']}/{k['n']}" if k else "-"

    first = sum(r["first_try"] for r in results)
    times = [r["seconds"] for r in results] or [0]
    style = meta["style"] + (" no-think" if meta.get("no_think") else "")
    return (f"| {meta['label']} | {style} | {cell('family')} | {cell('simple')} | {cell('hard')} | "
            f"{cell('refuse')} | **{s['passed']}/{s['n']}** | {first} | {statistics.median(times):.0f} | "
            f"{max(times):.0f} | {len(s['over_time'])} | {s['total_seconds'] / 60:.0f} |")


def main(argv: list[str]) -> int:
    dirs = [Path(a) for a in argv[1:]] or sorted(p.parent for p in (HERE / "out").glob("*/results.json"))
    runs = [json.loads((d / "results.json").read_text(encoding="utf-8")) for d in dirs
            if (d / "results.json").exists()]
    if not runs:
        print("no runs found")
        return 1
    lines = ["# CadQuery bench: all runs", "",
             "Targets from docs/cad-local/PLAN.md: free-form simple at least 10/12, honest no 3/3, "
             "no request over 180 s.", "",
             "| model | prompt | family /10 | simple /12 | harder /5 | honest no /3 | all /30 | first try | "
             "median s | max s | over 3 min | minutes |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    lines += [row(d) for d in runs]
    lines += ["", "Runs: " + ", ".join(f"`{d.name}`" for d in dirs if (d / "results.json").exists()),
              "", "The model-card prompts (yuvit, cadcoder, bare) never ask for an honest no, so their 'honest no' "
              "column is expected to be low."]
    text = "\n".join(lines) + "\n"
    target = (dirs[0].parent if argv[1:] else HERE / "out") / "COMPARE.md"
    target.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
