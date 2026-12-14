"""Fixes after the review: Ollama is unchanged, local summaries wait for the chat passes, summary calls are capped."""
from fakes import FakeClient, Turn
from jarvis.chat_passes import Passes
from jarvis.chats import Chats

from test_brain_chats import make, say


def fill(chats, n, size=400):
    i = chats.current().id
    chats.before_user("q0")
    for k in range(n):
        chats.add_exchange(i, f"q{k} " + "x" * size, "ok")
    return i


def system_of(request) -> str:
    system = request["system"]
    return system if isinstance(system, str) else "\n".join(b["text"] for b in system)


def test_ollama_neither_summarises_nor_shows_a_summary_and_keeps_every_turn_of_its_window(tmp_path):
    local = FakeClient(Turn(["Fine."]))
    b, _, chats = make(tmp_path, mode="local", local_engine="ollama", local=local)
    i = chats.current().id
    chats.before_user("q0")
    for n in range(5):
        chats.add_exchange(i, f"u{n}", f"j{n}")
    chats.apply_summary(i, "- an earlier summary " + "z" * 5000, 3)  # made while Claude or llama had the chat
    list(b.respond("u5"))
    assert "an earlier summary" not in system_of(local.requests[0])  # Ollama's small window: no summary, as before
    users = [m["content"] for m in local.requests[0]["messages"] if m["role"] == "user"]
    assert users == ["u0", "u1", "u2", "u3", "u4", "u5"]
    assert len(local.requests) == 1 and chats.meta(i)["summary_done_upto"] == 3  # and it makes none


def test_a_local_summary_is_not_started_after_the_turn_but_by_the_chat_passes_after_the_quiet_time(tmp_path,
                                                                                                  monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_LLAMA", 1000)
    jobs = []
    local = FakeClient(Turn(["ok"]), Turn(["- they spoke of x"]))
    b, _, chats = make(tmp_path, mode="local", local_engine="llama", llama_server="x.exe", local=local)
    b.spawn = jobs.append
    i = fill(chats, 8)
    list(b.respond("carry on then"))
    assert jobs == [] and len(local.requests) == 1  # nothing holds the model right after an answer
    later = [chats.meta(i)["updated"] + 10_000]
    passes = Passes(b, chats, clock=lambda: later[0])
    with b._lock:  # a turn is running: it gives way and is tried again
        passes.tick()
        assert passes.run_pending() == 0
    assert len(local.requests) == 1
    passes.tick()
    passes.run_pending()
    assert chats.summary(i) == "- they spoke of x" and chats.meta(i)["summary_done_upto"] > 0


def test_a_local_summary_call_stays_short(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_LLAMA", 2000)
    monkeypatch.setattr("jarvis.brain.LOCAL_FOLD_TOKENS", 300, raising=False)
    local = FakeClient(Turn(["ok"]), *[Turn(["- s"])] * 20)
    b, _, chats = make(tmp_path, mode="local", local_engine="llama", llama_server="x.exe", local=local)
    b.spawn = lambda job: None
    i = fill(chats, 30)
    list(b.respond("carry on then"))
    b._fold_lock.acquire(blocking=False)
    b._summarise(i, "local")
    sent = [r["messages"][0]["content"].count("User: q") for r in local.requests[1:]]
    assert sent and max(sent) <= 4 and chats.meta(i)["summary_done_upto"] > 4  # in pieces, each one short


def test_a_summary_call_is_capped_and_the_rest_follows_in_pieces(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 1000)  # a call may carry about 400 tokens (~4 exchanges)
    b, client, chats = make(tmp_path, Turn(["ok"]), *[Turn(["- s"])] * 20)
    i = fill(chats, 12)
    list(b.respond("carry on then"))
    sent = [r["messages"][0]["content"].count("User: q") for r in client.requests[1:]]
    assert len(sent) >= 2 and max(sent) <= 4
    assert chats.meta(i)["summary_done_upto"] >= 8 and len(chats.exchanges(i)) == 13


def test_a_local_memory_pass_reads_a_short_batch_at_a_time(tmp_path):
    from test_memory_pass import build
    local = FakeClient(*[Turn(["[]"])] * 5)
    passes, chats, service, memory, client, now, hub = build(tmp_path, mode="local", local=local)
    chat_id = chats.current().id
    chats.before_user("q0")
    for i in range(100):
        chats.add_exchange(chat_id, f"q{i}", f"a{i}")
    chats.start_new(None)
    assert passes.run_pending() == 1
    sent = [r["messages"][0]["content"].count("User: q") for r in local.requests]
    assert len(sent) == 3 and max(sent) <= 40  # 40 + 40 + 20, none of them the whole chat
    assert chats.meta(chat_id)["memory_done_upto"] == 100
