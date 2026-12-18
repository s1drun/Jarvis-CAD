"""Build bench/requests-more-a.json and bench/reference-more-a/ from spec modules.

Spec entry: R(id, kind, text, code=None, refuse_text=None, **exp)
exp keys: bbox="auto"|list, bbox_tol, bbox_range, holes, vol=fraction|[lo,hi], solids
"""
import json
import sys
import importlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile

BENCH = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BENCH))
sys.path.insert(0, str(Path(__file__).parent))
import run_bench  # noqa

REF = BENCH / "reference-more-a"
REF.mkdir(exist_ok=True)

ENTRIES = []


def R(rid, kind, text, code=None, no=None, **exp):
    ENTRIES.append(dict(id=rid, kind=kind, text=text, code=code, no=no, exp=exp))


import builtins
builtins.R = R
for mod in ("spec_f", "spec_s", "spec_h", "spec_n"):
    importlib.import_module(mod)

only = set(sys.argv[1:])
HEAD = "import cadquery as cq\nimport math\n\n"


def measure(e):
    if e["kind"] == "refuse":
        return None
    code = e["code"].strip("\n")
    if "import cadquery" not in code:
        code = HEAD + code
    code += "\n"
    (REF / f"{e['id']}.py").write_text(code, encoding="utf-8")
    if only and e["id"] not in only:
        return "skip"
    with tempfile.TemporaryDirectory() as tmp:
        return run_bench.run_script(code, Path(tmp) / e["id"], 90)


ENTRIES.sort(key=lambda e: ("FSHN".index(e["id"][0]), int(e["id"][1:])))
ids = [e["id"] for e in ENTRIES]
assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
with ThreadPoolExecutor(8) as pool:
    results = list(pool.map(measure, ENTRIES))

old = {}
outp = BENCH / "requests-more-a.json"
if only and outp.exists():
    old = {r["id"]: r for r in json.loads(outp.read_text(encoding="utf-8"))["requests"]}

reqs = []
for e, res in zip(ENTRIES, results):
    rid = e["id"]
    if e["kind"] == "refuse":
        (REF / f"{rid}.txt").write_text(e["no"].strip() + "\n", encoding="utf-8")
        reqs.append({"id": rid, "kind": "refuse", "text": e["text"], "expect": {"refuse": True}})
        continue
    if res == "skip":
        reqs.append(old.get(rid) or {"id": rid, "kind": e["kind"], "text": e["text"], "expect": {}})
        continue
    if not res["ok"]:
        print(f"{rid} ERROR {res['error'][-300:]}")
        reqs.append({"id": rid, "kind": e["kind"], "text": e["text"], "expect": {}})
        continue
    m = res["metrics"]
    x = dict(e["exp"])
    ex = {}
    if x.get("bbox") == "auto":
        ex["bbox"] = [round(v, 2) for v in m["bbox"]]
        ex["bbox_tol"] = x.get("bbox_tol", 0.5)
    elif "bbox" in x:
        ex["bbox"] = x["bbox"]
        if "bbox_tol" in x:
            ex["bbox_tol"] = x["bbox_tol"]
    if "bbox_range" in x:
        ex["bbox_range"] = x["bbox_range"]
    if "solids" in x:
        ex["solids"] = x["solids"]
    if "holes" in x:
        ex["holes"] = x["holes"]
    v = x.get("vol")
    if isinstance(v, (int, float)):
        vv = m["volume"]
        ex["volume"] = [int(vv * (1 - v)), int(vv * (1 + v) + 1)]
    elif v is not None:
        ex["volume"] = v
    if res.get("seconds", 0) > 30:
        print(f"{rid} SLOW {res['seconds']:.1f}s")
    reqs.append({"id": rid, "kind": e["kind"], "text": e["text"], "expect": ex})

about = ("250 more unseen requests, set A (household, kitchen, furniture fittings, bathroom, storage, office, door and "
         "window hardware, plumbing adapters, simple mechanical parts, tools and jigs): 60 family, 100 simple, 65 hard, "
         "25 refuse. Same format and checks as requests.json; ids carry a 3 (F301, S301, H301, N301). "
         "reference-more-a/ holds one script per buildable request that passes its expectations "
         "(bench/validate_requests.py proves it) and an honest no for each refuse request.")
lines = ["{", f'  "about": {json.dumps(about)},', '  "requests": [']
for i, r in enumerate(reqs):
    comma = "," if i < len(reqs) - 1 else ""
    lines.append(f'    {{"id": {json.dumps(r["id"])}, "kind": {json.dumps(r["kind"])}, "text": {json.dumps(r["text"])},')
    lines.append(f'     "expect": {json.dumps(r["expect"])}}}{comma}')
lines += ["  ]", "}", ""]
outp.write_text("\n".join(lines), encoding="utf-8")
from collections import Counter
print(Counter(r["kind"] for r in reqs), len(reqs))
