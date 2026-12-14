"""The context view: what a request holds, measured as it is built (fakes only)."""
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

from fakes import FakeClient, Turn
from jarvis.brain import Brain
from jarvis.chats import Chats
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.tools.registry import ToolContext


def make(tmp_path, *turns, mode="api", memory=None, local=None, **cfg):
    chats = Chats(tmp_path)
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode=mode, **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config, chats=chats, memory=memory)
    b = Brain(client, config, ctx, clock=lambda: 0.0, local_client=local, spawn=lambda job: job())
    seen = []
    b.on_context = seen.append
    return b, chats, seen


def say(b, chats, text):
    chats.before_user(text)
    return list(b.respond(text))


def by_key(snap):
    return {p.key: p for p in snap.parts}


def test_the_parts_are_named_and_cover_the_request(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine, sir."], usage=NS()))
    say(b, chats, "hello there")
    snap = seen[-1]
    assert snap.chat == chats.current().id and snap.mode == "api"
    parts = by_key(snap)
    assert [p.label for p in snap.parts if p.key in ("instructions", "tools", "chat")] == \
        ["Instructions", "Tools", "This chat"]
    assert parts["instructions"].tokens > 100 and parts["tools"].count > 5 and parts["chat"].count == 1
    assert "memories" not in parts and "summary" not in parts  # nothing to hold of either


def test_the_total_is_the_real_input_count_and_the_parts_add_up_to_it(tmp_path):
    usage = NS(input_tokens=1000, output_tokens=5, cache_read_input_tokens=20000, cache_creation_input_tokens=300)
    b, chats, seen = make(tmp_path, Turn(["Fine, sir."], usage=usage))
    say(b, chats, "hello")
    snap = seen[-1]
    assert snap.real == 21300 and snap.total == 21300 and not snap.is_estimate
    assert sum(p.tokens for p in snap.parts) == 21300


def test_without_a_real_count_the_estimate_is_the_total(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine, sir."], usage=NS()))
    say(b, chats, "hello")
    snap = seen[-1]
    assert snap.real is None and snap.is_estimate and snap.total == sum(p.tokens for p in snap.parts) > 0


def test_llama_total_is_the_prompt_tokens_and_the_limit_is_its_budget(tmp_path):
    local = FakeClient(Turn(["Fine."], usage=NS(input_tokens=4321, output_tokens=3)))
    b, chats, seen = make(tmp_path, mode="local", local_engine="llama", llama_server="x.exe", local=local)
    say(b, chats, "hello")
    snap = seen[-1]
    assert snap.mode == "local" and snap.limit == b._budget("local") == 100_000 and snap.total == 4321


def test_the_limit_is_the_apis_budget_and_ollama_has_none(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Yes."]))
    say(b, chats, "hi")
    assert seen[-1].limit == b._budget("api") == 80_000
    local = FakeClient(Turn(["Yes."]))
    b2, chats2, seen2 = make(tmp_path / "o", Turn(), mode="local", local_engine="ollama", local=local)
    say(b2, chats2, "hi")
    assert seen2[-1].limit is None


def test_memories_are_counted(tmp_path):
    memory = Memory(tmp_path / "m.json")
    memory.add("my bike is blue")
    memory.add("I study pumps")
    b, chats, seen = make(tmp_path, Turn(["Yes."], usage=NS()), memory=memory)
    say(b, chats, "hi")
    part = by_key(seen[-1])["memories"]
    assert part.count == 2 and part.label == "Memories" and part.tokens > 0


def test_a_chat_summary_is_a_part_only_when_there_is_one(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["One."]), Turn(["Two."]))
    say(b, chats, "a")
    chats.apply_summary(chats.current().id, "- they spoke of boats and gears", 0)
    b._chat_version_seen = -1  # as a landed summary does: the prompt is built again
    say(b, chats, "b")
    assert "summary" not in by_key(seen[0]) and by_key(seen[-1])["summary"].label == "Chat summary"


def test_each_request_of_a_turn_reports_and_the_chat_counts_exchanges(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["One."]), Turn(["Two."]), Turn(["Three."]))
    for t in ("a", "b", "c"):
        say(b, chats, t)
    assert [by_key(s)["chat"].count for s in seen] == [1, 2, 3]
    assert seen[0].chat == seen[-1].chat


def test_a_failing_listener_never_breaks_the_turn(tmp_path):
    b, chats, _ = make(tmp_path, Turn(["Fine, sir."]))
    b.on_context = MagicMock(side_effect=RuntimeError("page gone"))
    assert "".join(say(b, chats, "hi")).strip() == "Fine, sir."


def test_an_estimate_for_a_chat_without_a_request(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine, sir."]))
    say(b, chats, "hello")
    snap = b.context_estimate(chats.current().id)
    assert snap.is_estimate and snap.chat == chats.current().id and snap.limit == 80_000
    assert by_key(snap)["chat"].count == 1 and snap.total > 0


def test_the_event_shape(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine, sir."]))
    say(b, chats, "hello")
    event = seen[-1].event()
    assert event["type"] == "context" and event["limit"] == 80_000 and event["estimated"] is False
    assert event["total"] == seen[-1].total and event["parts"][0]["key"] == "instructions"
    assert set(event["parts"][0]) == {"key", "label", "tokens", "count"}


# --- calibration: the estimate is corrected by what the model really counted --------------------------------------

def raw_estimate(b, chats):
    """The estimate of the chat's request with no correction (what the estimator alone says)."""
    b._factors.clear()
    return b.context_estimate(chats.current().id).total


def real_usage(n):
    return NS(input_tokens=n, output_tokens=5)


def test_no_real_count_yet_means_no_correction(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine."], usage=NS()))
    say(b, chats, "hello")
    assert b._factor("api") == 1.0 and b._factor("local") == 1.0


def test_the_next_budget_check_counts_by_the_real_over_estimated_ratio(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine."], usage=real_usage(1)))
    say(b, chats, "hello")
    raw = seen[-1].estimated
    b2, chats2, seen2 = make(tmp_path / "x", Turn(["Fine."], usage=real_usage(round(raw * 1.6))))
    say(b2, chats2, "hello")
    assert abs(b2._factor("api") - 1.6) < 0.01
    messages = [{"role": "user", "content": "x" * 4000}]
    assert b2._tokens(messages, "api") == round(1000 * b2._factor("api"))
    assert b2._tokens(messages, "api") > 1500


def test_summarising_starts_earlier_once_the_estimate_is_known_to_be_low(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine."], usage=NS()))
    messages = [{"role": "user", "content": "x" * (4 * 70_000)}]  # 70K estimated, under the 80K budget
    assert b._tokens(messages, "api") <= b._budget("api")
    b._factors["api"] = 1.6
    assert b._tokens(messages, "api") > b._budget("api")


def test_the_estimate_before_an_answer_uses_the_factor(tmp_path):
    b, chats, seen = make(tmp_path, Turn(["Fine."], usage=NS()))
    say(b, chats, "hello")
    plain = raw_estimate(b, chats)
    b._factors["api"] = 2.0
    snap = b.context_estimate(chats.current().id)
    assert snap.is_estimate and abs(snap.total - 2 * plain) <= len(snap.parts)


def test_the_factor_is_clamped_and_smoothed(tmp_path):
    b, chats, seen = make(tmp_path)
    b._learn("api", 100, 1000)
    assert b._factor("api") == 3.0
    b._learn("api", 100, 1)
    assert 0.5 <= b._factor("api") < 3.0  # smoothed with the one before, not replaced
    c, _, _ = make(tmp_path / "c")
    c._learn("api", 1000, 1)
    assert c._factor("api") == 0.5
    c._learn("api", 0, 500)  # nothing was estimated: nothing to learn from
    assert c._factor("api") == 0.5


def test_claude_and_llama_keep_separate_factors_and_ollama_none(tmp_path):
    b, chats, seen = make(tmp_path, local_engine="llama", llama_server="x.exe")
    b._learn("api", 100, 160)
    assert b._factor("api") == 1.6 and b._factor("local") == 1.0
    b._learn("local", 100, 130)
    assert b._factor("local") == 1.3 and b._factor("api") == 1.6
    o, _, _ = make(tmp_path / "o", local_engine="ollama")
    o._learn("local", 100, 200)
    assert o._factor("local") == 1.0
