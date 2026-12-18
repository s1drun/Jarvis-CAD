"""Put the pilot training data into colab/pilot_train.ipynb (and write the review copy pilot_train.py).

  .venv\\Scripts\\python.exe colab\\make_pilot_notebook.py
  .venv\\Scripts\\python.exe colab\\make_pilot_notebook.py --data bench\\pilot_data.jsonl --notebook colab\\pilot_train.ipynb

The notebook is the source: edit its cells in Colab or Jupyter. This script only replaces the line
`PILOT_DATA_B64 = "..."` in the DATA cell with gzip+base64 of one JSON object:
  {"built", "source", "rows": [{"id", "kind", "messages"}], "holdout": [...],
   "chat_template": <the chat template from the user's GGUF header>, "chat_template_sha256"}
and then checks: the notebook is valid JSON, every code cell compiles (lines starting with ! or % left out),
no holdout id is in the data, the payload decodes back to the same rows.

pilot_train.py is the code cells in order, for review; its DATA line is shortened (the data is only in the
notebook).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA_LINE = re.compile(r'^PILOT_DATA_B64 = .*$', re.M)
DATA_MARK = "# ===== CELL 2: DATA"


def load_rows(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        msgs = r["messages"]
        if [m["role"] for m in msgs] != ["system", "user", "assistant"] or "reasoning_content" not in msgs[-1]:
            raise ValueError(f"{path}:{n}: expected system, user, assistant with reasoning_content")
        rows.append({"id": r["id"], "kind": r["kind"], "messages": msgs})
    return rows


def payload(rows: list[dict], template: str, holdout: list[str], source: str) -> str:
    bad = sorted({r["id"] for r in rows} & set(holdout))
    if bad:
        raise ValueError(f"holdout ids in the training data: {bad}")
    obj = {"built": dt.datetime.now().isoformat(timespec="seconds"), "source": source, "rows": rows,
           "holdout": holdout, "chat_template": template,
           "chat_template_sha256": hashlib.sha256(template.encode("utf-8")).hexdigest()}
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode("ascii")


def decode(b64: str) -> dict:
    return json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))


def data_cell_index(nb: dict) -> int:
    idx = [i for i, c in enumerate(nb["cells"]) if c["cell_type"] == "code" and DATA_MARK in "".join(c["source"])]
    if len(idx) != 1:
        raise ValueError(f"expected one DATA cell (marked {DATA_MARK!r}), found {len(idx)}")
    return idx[0]


def set_source(cell: dict, text: str) -> None:
    lines = text.split("\n")
    cell["source"] = [l + "\n" for l in lines[:-1]] + ([lines[-1]] if lines[-1] else [])


def with_data(nb: dict, b64: str) -> dict:
    i = data_cell_index(nb)
    src = "".join(nb["cells"][i]["source"])
    if not DATA_LINE.search(src):
        raise ValueError("the DATA cell has no PILOT_DATA_B64 = ... line")
    src = DATA_LINE.sub(lambda m: f'PILOT_DATA_B64 = "{b64}"', src, count=1)
    set_source(nb["cells"][i], src)
    nb["cells"][i]["outputs"] = []
    nb["cells"][i]["execution_count"] = None
    return nb


def code_cells(nb: dict) -> list[str]:
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def compile_cells(nb: dict) -> None:
    for n, src in enumerate(code_cells(nb), 1):
        body = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith(("!", "%")))
        compile(body, f"<code cell {n}>", "exec")


def review_copy(nb: dict, name: str, b64_len: int) -> str:
    out = [f"# Generated from {name} (code cells in order). Review copy; run the notebook in Colab.\n"]
    for n, src in enumerate(code_cells(nb), 1):
        if DATA_MARK in src:
            src = DATA_LINE.sub(f'PILOT_DATA_B64 = ""  # {b64_len} characters in the notebook; left out here', src)
        out.append(f"# %% [code cell {n}]\n{src.rstrip()}\n")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "bench" / "pilot_data.jsonl"))
    ap.add_argument("--holdout", default=str(ROOT / "bench" / "pilot_holdout.json"))
    ap.add_argument("--template", default=str(HERE / "qwen4_chat_template.jinja"),
                    help="chat template read from the user's GGUF header (tokenizer.chat_template)")
    ap.add_argument("--notebook", default=str(HERE / "pilot_train.ipynb"))
    ap.add_argument("--review", default=str(HERE / "pilot_train.py"))
    args = ap.parse_args(argv)

    rows = load_rows(Path(args.data))
    if not rows:
        print("no rows in", args.data)
        return 1
    holdout = json.loads(Path(args.holdout).read_text(encoding="utf-8"))["ids"]
    template = Path(args.template).read_text(encoding="utf-8")
    b64 = payload(rows, template, holdout, Path(args.data).name)
    back = decode(b64)
    assert back["rows"] == rows and back["chat_template"] == template

    nb_path = Path(args.notebook)
    nb = with_data(json.loads(nb_path.read_text(encoding="utf-8")), b64)
    text = json.dumps(nb, indent=1, ensure_ascii=False) + "\n"
    nb_check = json.loads(text)                   # valid JSON
    compile_cells(nb_check)
    assert decode(DATA_LINE.search("".join(nb_check["cells"][data_cell_index(nb_check)]["source"]))
                  .group(0).split('"')[1])["rows"] == rows
    nb_path.write_text(text, encoding="utf-8")
    Path(args.review).write_text(review_copy(nb_check, nb_path.name, len(b64)), encoding="utf-8")
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"{nb_path}: {len(rows)} examples {kinds}, data {len(b64) / 1e3:.0f} kB base64, "
          f"{len(code_cells(nb_check))} code cells compile; review copy {args.review}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
