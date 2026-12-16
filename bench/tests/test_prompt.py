"""The worked examples in the prompt must run and give one valid solid (a broken example teaches errors)."""
import json
import subprocess
import sys

import pytest

import prompt
from conftest import BENCH


@pytest.mark.parametrize("i", range(len(prompt.EXAMPLES)))
def test_example_runs(i, tmp_path):
    code = prompt.EXAMPLES[i][1]
    (tmp_path / "part.py").write_text(code, encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(BENCH / "child.py"), str(tmp_path / "part.py"), str(tmp_path)],
                   timeout=120, check=True)
    out = json.loads((tmp_path / "metrics.json").read_text())
    assert out["ok"], out.get("error")
    assert out["metrics"]["solids"] == 1 and out["metrics"]["valid"]


def test_styles():
    full = prompt.first_messages("full", "a box")
    assert full[0]["role"] == "system" and "CANNOT:" in full[0]["content"] and full[1]["content"] == "a box"
    assert prompt.first_messages("yuvit", "a box")[0]["content"] == prompt.YUVIT_SYSTEM
    assert prompt.first_messages("bare", "a box") == [{"role": "user", "content": "a box"}]
    cc = prompt.first_messages("cadcoder", "a box")
    assert len(cc) == 1 and cc[0]["content"].endswith("description:\na box") and "\\boxed{" in cc[0]["content"]
    with pytest.raises(ValueError):
        prompt.first_messages("nope", "a box")


def test_examples_are_not_test_requests():
    reqs = json.loads((BENCH / "requests.json").read_text(encoding="utf-8"))["requests"]
    texts = {r["text"] for r in reqs}
    assert not any(req in texts for req, _ in prompt.EXAMPLES)
