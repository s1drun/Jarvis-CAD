"""Builds bench/requests-more-b.json and bench/reference-more-b/ from the part lists in this folder.

python build.py [--only ID ...] [--measure-only]
"""
import json
import math
import sys
import tempfile
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BENCH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BENCH))
sys.path.insert(0, str(Path(__file__).parent))
import checker  # noqa
import run_bench  # noqa

import parts_f, parts_s, parts_h, parts_n  # noqa

KIND = {"F": "family", "S": "simple", "H": "hard", "N": "refuse"}
ITEMS = parts_f.ITEMS + parts_s.ITEMS + parts_h.ITEMS + parts_n.ITEMS
REF = BENCH / "reference-more-b"
CACHE = Path(__file__).parent / "measured.json"


def nice(v, up):
    if v <= 0:
        return 0
    mag = 10 ** max(0, math.floor(math.log10(v)) - 2)
    return (math.ceil(v / mag) if up else math.floor(v / mag)) * mag


def main():
    only = set(sys.argv[sys.argv.index("--only") + 1:]) if "--only" in sys.argv else None
    ids = [it["id"] for it in ITEMS]
    assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
    REF.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = []
    for it in ITEMS:
        rid = it["id"]
        if rid[0] == "N":
            (REF / f"{rid}.txt").write_text(it["reply"].strip() + "\n", encoding="utf-8")
            continue
        code = textwrap.dedent(it["code"]).strip() + "\n"
        (REF / f"{rid}.py").write_text(code, encoding="utf-8")
        if only is None or rid in only:
            todo.append((rid, code))
    with tempfile.TemporaryDirectory() as tmp:
        with ThreadPoolExecutor(14) as pool:
            res = list(pool.map(lambda t: run_bench.run_script(t[1], Path(tmp) / t[0], 90), todo))
    for (rid, _), r in zip(todo, res):
        cache[rid] = r
    CACHE.write_text(json.dumps(cache))
    out = []
    bad = []
    for it in ITEMS:
        rid = it["id"]
        exp = dict(it.get("exp", {}))
        if rid[0] == "N":
            exp = {"refuse": True}
        else:
            r = cache.get(rid)
            if r and r.get("ok") and it.get("vol"):
                v = r["metrics"]["volume"]
                p = it["vol"]
                exp["volume"] = [nice(v * (1 - p), False), nice(v * (1 + p), True)]
            if r and (only is None or rid in only):
                result = ({"refused": False, "metrics": r["metrics"], "error": None} if r.get("ok")
                          else {"refused": False, "metrics": None, "error": r.get("error")})
                checks = checker.check(exp, result)
                ok = checker.passed(checks)
                m = r.get("metrics") or {}
                bb = [round(x, 2) for x in m.get("bbox", [])]
                hs = sorted({(h["d"], h["angle"]) for h in m.get("holes", [])})
                line = f"{rid} {'ok ' if ok else 'BAD'} {r.get('seconds', 0):5.1f}s bbox={bb} vol={round(m.get('volume', 0))} holes={hs[:12]}"
                if not ok:
                    bad.append(rid)
                    line += "\n    " + "; ".join(f"{c.name}: {c.detail}" for c in checks if not c.passed)
                    if not r.get("ok"):
                        line += "\n    " + str(r.get("error"))[-300:]
                print(line)
        out.append({"id": rid, "kind": KIND[rid[0]], "text": it["text"], "expect": exp})
    lines = ['{', '  "about": "250 more unseen requests, set B (workshop and garage, RC models, garden, bicycle, '
             'electronics, maker parts, sports gear, organic but buildable shapes): 60 family, 100 simple, 65 hard, '
             '25 refuse. Same format and checks as requests.json; ids carry a 4 (F401, S401, H401, N401). '
             'reference-more-b/ holds one script per buildable request that passes its expectations '
             '(bench/validate_requests.py proves it) and an honest no for each refuse request.",',
             '  "requests": [']
    rows = []
    for o in out:
        rows.append(f'    {{"id": "{o["id"]}", "kind": "{o["kind"]}", "text": {json.dumps(o["text"])},\n'
                    f'     "expect": {json.dumps(o["expect"])}}}')
    lines.append(",\n".join(rows))
    lines += ['  ]', '}']
    (BENCH / "requests-more-b.json").write_text("\n".join(lines) + "\n", encoding="utf-8")
    json.loads((BENCH / "requests-more-b.json").read_text(encoding="utf-8"))
    from collections import Counter
    print(Counter(o["kind"] for o in out), "bad:", bad)


if __name__ == "__main__":
    main()
