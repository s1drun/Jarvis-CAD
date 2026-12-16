import llm


def test_extract_fenced_code():
    text = "Sure.\n```python\nimport cadquery as cq\nresult = cq.Workplane().box(1, 2, 3)\n```\nDone."
    assert llm.extract_code(text).startswith("import cadquery")


def test_extract_takes_last_cadquery_block():
    text = ("First a fragment:\n```python\nx = 1\n```\nNow:\n```python\nimport cadquery as cq\nresult = 1\n```\n"
            "Run it with:\n```bash\npython part.py\n```")
    assert llm.extract_code(text) == "import cadquery as cq\nresult = 1"


def test_extract_unclosed_fence_and_bare_code():
    assert "box" in llm.extract_code("```python\nimport cadquery as cq\nresult = cq.Workplane().box(1,1,1)")
    assert llm.extract_code("import cadquery as cq\nresult = cq.Workplane().box(1,1,1)") is not None
    assert llm.extract_code("I will make a box for you.") is None


def test_refusal():
    assert llm.is_refusal("CANNOT: this is a mechanism.", None)
    assert llm.is_refusal("**CANNOT:** too organic", None)
    assert llm.is_refusal("Sorry, I can't make a whole bicycle.", None)
    assert not llm.is_refusal("CANNOT: no", "import cadquery as cq")  # code wins: it is run and judged
    assert not llm.is_refusal("Here is a box.", None)


def test_think_tags_are_split_off(monkeypatch):
    import io, json

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass

    body = {"choices": [{"finish_reason": "stop", "message": {"content": "<think>hmm ```python\nx=1\n```</think>\nCANNOT: no"}}]}
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: Resp(json.dumps(body).encode()))
    r = llm.chat("http://x", [{"role": "user", "content": "q"}])
    assert r.content == "CANNOT: no" and "hmm" in r.reasoning
