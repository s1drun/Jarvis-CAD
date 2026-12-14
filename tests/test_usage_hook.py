"""Every request Jarvis makes to the Claude API is counted once, however its stream ends; nothing from the local
model ever is. The scan at the top pins the set of model calls in src/, so a new one can't slip in uncounted."""
import ast
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import anthropic
import httpx
import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.projects import Projects
from jarvis.reminders import Reminders
from jarvis.tools.registry import ToolContext
from jarvis.usage import Usage

SRC = Path(__file__).resolve().parents[1] / "src" / "jarvis"
DAY = date(2026, 12, 13)
HAIKU, SONNET, SONNET_5 = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-sonnet-5"
OFFLINE = anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
DROP = httpx.ReadError("connection reset")

# (file, enclosing function) of every request to a model in src/jarvis, once per call in the source. Claude's are
# counted (see the next test); the local client's (warm_up, _stream_local and the local branch of _fold_call) are
# proven uncounted below.
KNOWN_MODEL_CALLS = sorted([
    ("brain.py", "Brain._fold_call"),  # the project fold: Claude counted in its body, local not
    ("brain.py", "Brain.warm_up"),  # local only
    ("brain.py", "Brain._stream"),  # the turn on the beta endpoint (escalation): counted in Brain._run
    ("brain.py", "Brain._stream"),  # the turn on the plain endpoint: counted in Brain._run
    ("brain.py", "Brain._stream_local"),  # local only
    ("__main__.py", "run_setup"),  # the key check
])


def model_calls(root: Path = SRC) -> list[tuple[str, str]]:
    """(file name, qualname) of every `<anything>.messages.stream(...)` / `<anything>.messages.create(...)`, one
    entry per call, sorted."""
    found = []

    class Scan(ast.NodeVisitor):
        def __init__(self, name):
            self.name, self.where = name, []

        def _scope(self, node):
            self.where.append(node.name)
            self.generic_visit(node)
            self.where.pop()

        visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = _scope

        def visit_Call(self, node):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr in ("stream", "create") \
                    and isinstance(f.value, ast.Attribute) and f.value.attr == "messages":
                found.append((self.name, ".".join(self.where) or "<module>"))
            self.generic_visit(node)

    for path in sorted(root.rglob("*.py")):
        Scan(path.name).visit(ast.parse(path.read_text(encoding="utf-8"), str(path)))
    return sorted(found)


def _function(path: Path, qualname: str) -> ast.AST:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    *outer, name = qualname.split(".")
    scope = tree.body
    for part in outer:
        scope = next(n for n in scope if isinstance(n, ast.ClassDef) and n.name == part).body
    return next(n for n in scope if isinstance(n, ast.FunctionDef) and n.name == name)


def test_every_model_call_site_is_known():
    assert model_calls() == KNOWN_MODEL_CALLS, (
        "a new request to a model must be counted (or, for the local client, proven uncounted) with a test in "
        "tests/test_usage_hook.py, then added to KNOWN_MODEL_CALLS")


def test_claude_call_sites_call_the_hook():
    for qualname in ("Brain._run", "Brain._fold_call"):
        body = _function(SRC / "brain.py", qualname)
        assert any(isinstance(n, ast.Attribute) and n.attr == "_count" and isinstance(n.value, ast.Name)
                   and n.value.id == "self" for n in ast.walk(body)), qualname
    setup = _function(SRC / "__main__.py", "run_setup")
    assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "record_message"
               for n in ast.walk(setup))


# --- Claude mode ---------------------------------------------------------------------------------------------------

def _usage(input_tokens=1, output_tokens=1, cache_read=0, cache_write=0, searches=0, iterations=None):
    return NS(input_tokens=input_tokens, output_tokens=output_tokens, cache_read_input_tokens=cache_read,
              cache_creation_input_tokens=cache_write, server_tool_use=NS(web_search_requests=searches),
              iterations=iterations)


def claude(tmp_path, *turns, store=None):
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn")
    ctx = ToolContext(spotify=MagicMock(), config=config)
    store = store or Usage(tmp_path / "usage.json", today=lambda: DAY)
    b = Brain(client, config, ctx, clock=lambda: 0.0, usage=store)
    return b, client, ctx, store


def by_model(store):
    rows = store.rows()
    assert len({r.model for r in rows}) == len(rows)
    return {r.model: r for r in rows}


def test_a_claude_turn_is_counted(tmp_path):
    u = _usage(100, 20, cache_read=5000, cache_write=300, searches=1)
    b, _, _, store = claude(tmp_path, Turn(["Hello, sir."], usage=u))
    assert list(b.respond("hello")) == ["Hello, sir."]
    [row] = store.rows()
    assert (row.day, row.model, row.long) == ("2026-12-13", HAIKU, False)
    assert (row.requests, row.input, row.output, row.cache_read, row.cache_write_5m, row.cache_write_1h,
            row.web_searches) == (1, 100, 20, 5000, 300, 0, 1)


def test_a_tool_round_counts_each_request(tmp_path):
    b, client, _, store = claude(
        tmp_path, Turn(content=[tool_use("get_weather", {"location": None, "when": "now"})], stop_reason="tool_use"),
        Turn(["It's 3 degrees, sir."]))
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert list(b.respond("weather")) == ["It's 3 degrees, sir."]
    assert len(client.requests) == 2
    assert by_model(store)[HAIKU].requests == 2


def test_escalation_counts_both_models(tmp_path):
    b, client, _, store = claude(tmp_path, Turn(content=[tool_use("escalate", {"reason": "hard"})],
                                                stop_reason="tool_use"),
                                 Turn(["Deep answer."], usage=_usage(500, 80)))
    assert list(b.respond("prove it")) == ["Deep answer."]
    assert client.requests[1]["beta"] is True
    rows = by_model(store)
    assert set(rows) == {HAIKU, SONNET}
    assert rows[SONNET].requests == 1 and rows[SONNET].input == 500 and rows[SONNET].output == 80


def test_escalation_answered_by_a_fallback_model_counts_each_attempt(tmp_path):
    attempts = [NS(type="message", model=SONNET, input_tokens=535, output_tokens=0),
                NS(type="fallback_message", model=SONNET_5, input_tokens=412, output_tokens=264)]
    b, _, _, store = claude(tmp_path, Turn(content=[tool_use("escalate", {"reason": "hard"})],
                                           stop_reason="tool_use"),
                            Turn(["Deep answer."], usage=_usage(412, 264, searches=1, iterations=attempts)))
    assert list(b.respond("prove it")) == ["Deep answer."]
    rows = by_model(store)
    assert set(rows) == {HAIKU, SONNET, SONNET_5}
    assert (rows[SONNET].requests, rows[SONNET].input, rows[SONNET].web_searches) == (1, 535, 0)
    assert (rows[SONNET_5].requests, rows[SONNET_5].input, rows[SONNET_5].output, rows[SONNET_5].web_searches) == \
        (1, 412, 264, 1)


def test_an_interrupted_turn_counts_what_was_reported(tmp_path):
    b, _, _, store = claude(tmp_path, Turn(["One. Two. Three. "]))
    gen = b.respond("count")
    assert next(gen) == "One."
    gen.close()
    assert by_model(store)[HAIKU].requests == 1


def test_a_dropped_connection_still_counts(tmp_path):
    b, _, _, store = claude(tmp_path, Turn(["Partly. "], raise_mid=DROP))
    assert list(b.respond("tell me a story")) == ["Partly.", "I can't reach the internet right now, sir."]
    assert by_model(store)[HAIKU].requests == 1


def test_a_failed_open_counts_nothing(tmp_path):
    b, _, _, store = claude(tmp_path, Turn(raise_exc=OFFLINE))
    assert list(b.respond("tell me a story")) == ["I can't reach the internet right now, sir."]
    assert store.rows() == [] and not store.path.exists()


def test_a_failure_after_a_change_counts_each_request_once(tmp_path):
    """_run_kept ends the turn with DONE_MSG instead of asking again: the dropped request counts once."""
    b, client, ctx, store = claude(
        tmp_path, Turn(content=[tool_use("set_timer", {"minutes": 10, "label": "pasta"})], stop_reason="tool_use"),
        Turn(["Your pasta timer "], raise_mid=DROP))
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert list(b.respond("set a pasta timer for 10 minutes")) == [
        "That's done, sir, but I lost the connection before I could confirm it."]
    assert len(client.requests) == 2 and by_model(store)[HAIKU].requests == 2


def test_a_refusal_is_counted(tmp_path):
    b, _, _, store = claude(tmp_path, Turn([], stop_reason="refusal", usage=_usage(40, 0)))
    assert list(b.respond("something bad")) == ["I'm afraid I can't help with that, sir."]
    assert by_model(store)[HAIKU].requests == 1


def test_a_write_failure_never_breaks_a_turn(tmp_path):
    (tmp_path / "usage.json").mkdir()
    b, _, _, _ = claude(tmp_path, Turn(["First. ", "Second."]))
    assert list(b.respond("two things")) == ["First.", "Second."]


def test_a_store_that_raises_never_breaks_a_turn(tmp_path):
    store = MagicMock(spec=Usage)
    store._add.side_effect = RuntimeError("disk on fire")
    b, _, _, _ = claude(tmp_path, Turn(["First. ", "Second."]), store=store)
    assert list(b.respond("two things")) == ["First.", "Second."]
    assert store._add.called


def _project_brain(tmp_path, *turns, mode="api", local=None, ollama=None):
    projects = Projects(tmp_path / "projects")
    projects.open("boat")
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode=mode)
    ctx = ToolContext(spotify=MagicMock(), config=config, projects=projects)
    store = Usage(tmp_path / "usage.json", today=lambda: DAY)
    b = Brain(client, config, ctx, clock=lambda: 0.0, local_client=local, ollama=ollama, spawn=lambda job: job(),
              usage=store)
    return b, client, projects, store


def test_a_claude_fold_is_counted(tmp_path):
    b, client, projects, store = _project_brain(
        tmp_path, Turn(["Eleven, sir."]), Turn(["What it is:\n- a boat"], usage=_usage(3000, 200)))
    for i in range(10):
        projects.add_exchange("boat", f"u{i}", f"j{i}")
    list(b.respond("u10"))
    assert b.fold_record("boat", projects.exchanges("boat")) == "What it is:\n- a boat"  # the fold ran
    row = by_model(store)[b.config.model_default]
    assert row.requests == 2 and row.input == 3001  # the turn (1 token) and the fold


# --- local mode: never counted -------------------------------------------------------------------------------------

class _Ollama:
    """The local engine as far as the brain asks: the model is loaded, nothing is ever started."""
    def warming(self, model):
        return False

    def is_loaded(self, model):
        return True

    def can_start(self):
        return False


class _Llama(_Ollama):
    def touch(self):  # llama-server's idle timer
        pass


@pytest.mark.parametrize("engine", ["ollama", "llama"])
def test_local_mode_counts_nothing(tmp_path, engine):
    llama = engine == "llama"
    cfg = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe") if llama else {}
    local = FakeClient(
        Turn(["Hello, sir."], usage=_usage(900, 90)),  # a turn
        Turn(content=[tool_use("get_weather", {"location": None, "when": "now"})], stop_reason="tool_use"),
        Turn(["It's 3 degrees, sir."]),  # a tool round
        Turn(["."]),  # warm_up
        Turn(content=[tool_use("look_at_screen", {"question": "what is this"})], stop_reason="tool_use"),  # screen
        Turn(["Next, sir."]), Turn(["What it is:\n- a boat"]))  # a project turn and the local fold after it
    claude_client = FakeClient()
    projects = Projects(tmp_path / "projects")
    config = Config(home_city="Tallinn", brain_mode="local", **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config, projects=projects)
    store = Usage(tmp_path / "usage.json", today=lambda: DAY)
    b = Brain(claude_client, config, ctx, clock=lambda: 0.0, local_client=local,
              ollama=_Llama() if llama else _Ollama(), spawn=lambda job: job(), usage=store)
    assert list(b.respond("hello")) == ["Hello, sir."]
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert list(b.respond("weather")) == ["It's 3 degrees, sir."]
    b.warm_up()
    with patch("jarvis.brain.look.ask_local", return_value="A boat, sir."):
        assert list(b.respond("what's on my screen")) == ["One moment, sir.", "A boat, sir."]
    projects.open("boat")
    for i in range(20 if llama else 6):  # one more than the window once this turn is kept: it folds
        projects.add_exchange("boat", f"u{i}", f"j{i}")
    assert list(b.respond("one more")) == ["Next, sir."]
    assert b.fold_record("boat", projects.exchanges("boat")) == "What it is:\n- a boat"  # the local fold ran
    assert local.turns == [] and claude_client.requests == []
    assert not store.path.exists() and store.rows() == []


# --- wiring: the brain and setup count into the data folder --------------------------------------------------------

def test_build_brain_counts_into_the_data_folder(tmp_path):
    from jarvis.__main__ import build_brain
    b = build_brain(Config(data_dir=tmp_path), spotify=MagicMock(), ollama=MagicMock())
    assert isinstance(b.usage, Usage) and b.usage.path == tmp_path / "usage.json"


def test_a_brain_without_a_store_counts_nothing(tmp_path):
    client = FakeClient(Turn(["Hello, sir."]))
    config = Config(home_city="Tallinn", data_dir=tmp_path)
    b = Brain(client, config, ToolContext(spotify=MagicMock(), config=config), clock=lambda: 0.0)
    assert b.usage is None
    assert list(b.respond("hello")) == ["Hello, sir."]
    assert list(tmp_path.iterdir()) == []


def test_setup_key_check_is_counted(tmp_path, monkeypatch):
    from jarvis.__main__ import run_setup
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f"data_dir = '{(tmp_path / 'data').as_posix()}'\n")
    client = MagicMock()
    client.messages.create.return_value = NS(model=HAIKU, usage=NS(input_tokens=9, output_tokens=2))
    out = []
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=client), \
            patch("jarvis.__main__.setup_tailscale"):
        run_setup(cfg_path, input_fn=lambda prompt="": "Tartu", print_fn=out.append)
    assert "Claude connected." in out
    [row] = Usage(tmp_path / "data" / "usage.json").rows()
    assert (row.model, row.requests, row.input, row.output) == (HAIKU, 1, 9, 2)


def test_setup_waits_for_the_count_to_be_written_before_it_returns(tmp_path, monkeypatch):
    from jarvis.__main__ import run_setup
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f"data_dir = '{(tmp_path / 'data').as_posix()}'\n")
    client = MagicMock()
    client.messages.create.return_value = NS(model=HAIKU, usage=NS(input_tokens=9, output_tokens=2))
    store = MagicMock(spec=Usage)
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=client), \
            patch("jarvis.__main__.setup_tailscale"), patch("jarvis.__main__.Usage", return_value=store):
        run_setup(cfg_path, input_fn=lambda prompt="": "Tartu", print_fn=lambda *a: None)
    assert store._add.called and store.flush.called  # the process ends right after setup


def test_a_failed_setup_key_check_counts_nothing(tmp_path, monkeypatch):
    from jarvis.__main__ import run_setup
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f"data_dir = '{(tmp_path / 'data').as_posix()}'\n")
    client = MagicMock()
    client.messages.create.side_effect = OFFLINE
    with patch("jarvis.__main__.anthropic.Anthropic", return_value=client), \
            patch("jarvis.__main__.setup_tailscale"):
        run_setup(cfg_path, input_fn=lambda prompt="": "Tartu", print_fn=lambda *a: None)
    assert not (tmp_path / "data" / "usage.json").exists()


def test_tests_never_see_the_real_data_folder(local_app_data):
    assert Config().data_dir == local_app_data / "Jarvis"
