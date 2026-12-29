"""The local chat budget follows the -c / --ctx-size in llama_args."""
import pytest

from jarvis import brain as brain_mod
from jarvis.brain import (BUDGET_LLAMA, BUDGET_LLAMA_MIN, LLAMA_SAFETY_TOKENS, MAX_TOKENS_CAD_LOCAL, Brain,
                          llama_budget, llama_ctx_size)
from jarvis.config import Config


@pytest.mark.parametrize("args,ctx", [
    ("-m model.gguf -c 32768 -ngl 99", 32768),
    ("-m model.gguf --ctx-size 32768", 32768),
    ("--ctx-size=32768 -m model.gguf", 32768),
    ("-c=16384", 16384),
    ("-c 8192 -c 65536", 65536),
    ("-m C:\\models\\x-c.gguf --no-mmap", None),
    ("-m model.gguf", None),
    ("", None),
    ("-c 0", None),
    ("-c abc", None),
])
def test_ctx_size_parsed(args, ctx):
    assert llama_ctx_size(args) == ctx


def test_budget_values():
    reserve = MAX_TOKENS_CAD_LOCAL + LLAMA_SAFETY_TOKENS
    assert llama_budget("-c 131072") == BUDGET_LLAMA == 100_000
    assert llama_budget("-c 32768") == 32768 - reserve == 18_432
    assert llama_budget("--ctx-size=32768") == 18_432
    assert llama_budget("-m x.gguf") == BUDGET_LLAMA
    assert llama_budget("-c 0") == BUDGET_LLAMA


def test_budget_guards_small_values():
    assert llama_budget("-c 1000") == BUDGET_LLAMA_MIN
    assert llama_budget("-c 14336") == BUDGET_LLAMA_MIN


@pytest.mark.parametrize("args,expected", [("-c 131072", 100_000), ("-c 32768", 18_432), ("--ctx-size=32768", 18_432),
                                           ("", 100_000)])
def test_brain_budget(args, expected):
    b = Brain.__new__(Brain)
    b.config = Config(home_city="Tallinn", local_engine="llama", llama_server="x.exe", llama_args=args)
    assert b._budget("local") == expected
    assert b._budget("api") == brain_mod.BUDGET_API


def test_ollama_has_no_budget():
    b = Brain.__new__(Brain)
    b.config = Config(home_city="Tallinn", local_engine="ollama", llama_args="-c 32768")
    assert b._budget("local") is None
