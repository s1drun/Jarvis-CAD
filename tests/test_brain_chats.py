from unittest.mock import MagicMock

from fakes import FakeClient, Turn
from jarvis.brain import Brain, estimate_tokens
from jarvis.chats import Chats
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.tools.registry import ToolContext


def make(tmp_path, *turns, mode="api", chats=None, clock=None, memory=None, local=None, **cfg):
    chats = chats if chats is not None else Chats(tmp_path)
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode=mode, **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config, chats=chats, memory=memory)
    b = Brain(client, config, ctx, clock=clock or (lambda: 0.0), local_client=local, spawn=lambda job: job())
    return b, client, chats


def user_turns(request):
    return sum(1 for m in request["messages"] if m["role"] == "user" and
               (isinstance(m["content"], str) or any(b.get("type") == "text" for b in m["content"])))


def say(b, chats, text):
    chats.before_user(text)
    return list(b.respond(text))


def test_a_turn_is_kept_in_the_open_chat_and_a_restart_picks_it_up(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Noted, sir."]))
    say(b, chats, "my bike is blue")
    b2, client2, _ = make(tmp_path, Turn(["Blue, sir."]), chats=chats)
    say(b2, chats, "what colour is my bike?")
    contents = [m["content"] for m in client2.requests[0]["messages"][:2]]
    assert contents == ["my bike is blue", "Noted, sir."]


def test_no_idle_reset_and_no_ten_turn_cut(tmp_path):
    now = [0.0]
    b, client, chats = make(tmp_path, *[Turn(["Yes, sir."])] * 25, clock=lambda: now[0])
    for n in range(25):
        now[0] += 3600
        say(b, chats, f"q{n}")
    assert user_turns(client.requests[-1]) == 25


def test_over_the_budget_the_oldest_turns_leave_the_request_but_stay_in_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 1000)  # tokens: about 4,000 characters
    b, client, chats = make(tmp_path, *[Turn(["- ok"])] * 40)  # the extra ones are the summaries (Task 6)
    for n in range(12):
        say(b, chats, f"q{n} " + "x" * 600)
    assert estimate_tokens(client.requests[-1]["messages"]) <= 1000
    assert len(chats.exchanges(chats.current().id)) == 12


def test_budgets_by_mode(tmp_path):
    api, _, _ = make(tmp_path)
    assert api._budget("api") == 80_000
    llama, _, _ = make(tmp_path, mode="local", local_engine="llama", llama_server="x.exe")
    assert llama._budget("local") == 100_000
    ollama, _, _ = make(tmp_path, mode="local", local_engine="ollama")
    assert ollama._budget("local") is None


def test_ollama_keeps_its_six_turn_window(tmp_path):
    local = FakeClient(*[Turn(["- A."])] * 40)  # the extra ones are the summaries (Task 6)
    b, _, chats = make(tmp_path, mode="local", local_engine="ollama", local=local)
    for i in range(8):
        say(b, chats, f"question {i}")
    users = [m["content"] for m in local.requests[-1]["messages"] if m["role"] == "user"]
    assert len(users) <= 6 and users[-1] == "question 7"  # never more than six turns go to Ollama


def test_the_conversation_is_cached_without_changing_the_kept_messages(tmp_path):
    b, client, chats = make(tmp_path, Turn(["One."]), Turn(["Two."]))
    say(b, chats, "a")
    say(b, chats, "b")
    last = client.sent[-1]["messages"][-1]
    assert last["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert not any(isinstance(blk, dict) and "cache_control" in blk
                   for m in b.messages if not isinstance(m["content"], str) for blk in m["content"])


def test_the_local_conversation_carries_no_cache_marks(tmp_path):
    local = FakeClient(Turn(["One."]))
    b, _, chats = make(tmp_path, mode="local", local_engine="ollama", local=local)
    say(b, chats, "a")
    assert local.sent[0]["messages"][-1]["content"] == "a"


def test_a_forget_or_an_automatic_save_does_not_reset_or_re_prompt_the_open_chat(tmp_path):
    memory = Memory(tmp_path / "m.json")
    b, client, chats = make(tmp_path, Turn(["One."]), Turn(["Two."]), memory=memory)
    say(b, chats, "a")
    memory.add("likes tea")
    say(b, chats, "b")
    assert client.requests[1]["system"] == client.requests[0]["system"] and user_turns(client.requests[1]) == 2


def test_a_new_chat_starts_a_fresh_conversation_with_the_new_memory(tmp_path):
    memory = Memory(tmp_path / "m.json")
    b, client, chats = make(tmp_path, Turn(["One."]), Turn(["Two."]), memory=memory)
    say(b, chats, "a")
    memory.add("likes tea")
    chats.start_new(None)
    say(b, chats, "b")
    assert user_turns(client.requests[1]) == 1 and "likes tea" in client.requests[1]["system"][0]["text"]


def test_a_turn_that_switched_chats_is_kept_where_it_landed(tmp_path):
    b, client, chats = make(tmp_path)
    first = chats.current().id
    chats.before_user("open a fresh one")

    def ask(text, stop, kept=None):  # what a tool that opens a chat does mid-turn
        chats.start_new(None, by_turn=True)
        chats.before_user("a fresh one")  # the page log's carry-over saves the new chat
        b.messages += [{"role": "user", "content": text}, {"role": "assistant", "content": "Opened, sir."}]
        b._turn.kept = True
        yield "Opened, sir."
    b._ask_ai = ask
    list(b.respond("open a fresh one"))
    landed = chats.current().id
    assert landed != first
    assert [e["user"] for e in chats.exchanges(landed)] == ["open a fresh one"]
    assert chats.exchanges(first) == []


# --- the summary fold ---------------------------------------------------------------------------------------------
def test_a_chat_over_three_quarters_of_its_budget_is_summarised_and_marked(tmp_path, monkeypatch):
    from jarvis.fold import SUMMARY_CHARS, SUMMARY_PROMPT
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 1000)  # fold at 750 tokens (~3,000 characters)
    # one call carries at most 40 % of the budget, so the rest follows in a second call (request 3)
    b, client, chats = make(tmp_path, Turn(["ok"]), Turn(["- they spoke of x"]), Turn(["- they spoke of x and y"]),
                            Turn(["ok"]))
    i = chats.current().id
    chats.before_user("q0")
    for n in range(8):
        chats.add_exchange(i, f"q{n} " + "x" * 400, "ok")
    list(b.respond("carry on then"))  # its kept exchange starts the summary (spawn runs inline): requests 2 and 3
    assert client.requests[1]["system"] == SUMMARY_PROMPT.format(limit=SUMMARY_CHARS)  # not FOLD_PROMPT
    assert chats.summary(i) == "- they spoke of x and y" and 0 < chats.meta(i)["summary_done_upto"] < 9
    assert len(chats.exchanges(i)) == 9  # nothing deleted
    list(b.respond("again"))
    assert "- they spoke of x and y" in client.requests[3]["system"][0]["text"]
    assert "Earlier in this chat" in client.requests[3]["system"][0]["text"]
    assert user_turns(client.requests[3]) < 10  # what the summary covers is not sent twice


def test_a_failed_summary_writes_nothing_and_backs_off(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 1000)
    now = [0.0]
    b, client, chats = make(tmp_path, Turn(["ok"]), Turn(["- cut off"], stop_reason="max_tokens"), Turn(["ok"]),
                            Turn(["ok"]), Turn(["- fine now"]), clock=lambda: now[0])
    i = chats.current().id
    chats.before_user("q0")
    for n in range(8):
        chats.add_exchange(i, f"q{n} " + "x" * 400, "ok")
    list(b.respond("carry on then"))
    assert chats.summary(i) == "" and chats.meta(i)["summary_done_upto"] == 0
    list(b.respond("again"))  # backing off: no second summary request yet
    assert len(client.requests) == 3
    now[0] += 10_000  # past the back-off
    list(b.respond("later"))
    assert chats.summary(i) == "- fine now" and chats.meta(i)["summary_done_upto"] > 0


# --- a simulation result noted from outside a turn (final review I4) ----------------------------------------------

RESULT = "Fixed at the bottom, the Bracket peaks at 18 MPa: a safety factor of about 2.8 for printed PLA."


def sim_result_arrives(b, chats, chat_id):
    """What sim_announcer does: the exchange into the asking chat's file, then the brain told."""
    chats.add_exchange(chat_id, "(the test finished)", RESULT)
    b.note_exchange(chat_id, "(the test finished)", RESULT)


def times_sent(request) -> int:
    return sum(str(m["content"]).count(RESULT) for m in request["messages"])


def test_a_result_reaches_the_asking_chats_model_ten_minutes_later(tmp_path):
    now = [0.0]
    b, client, chats = make(tmp_path, Turn(["Testing it now, sir."]), Turn(["A thicker wall, sir."]),
                            clock=lambda: now[0])
    say(b, chats, "test the bracket")
    sim_result_arrives(b, chats, chats.current().id)
    b.note_said(RESULT)  # this chat is current: the announcer notes it as said, too
    now[0] += 600  # well past SAID_FRESH_S
    say(b, chats, "make it stronger")
    assert times_sent(client.requests[-1]) == 1
    contents = [m["content"] for m in client.requests[-1]["messages"]]
    assert contents[2:4] == ["(the test finished)", RESULT]


def test_a_result_noted_soon_is_sent_once_not_twice(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Testing it now, sir."]), Turn(["A thicker wall, sir."]))
    say(b, chats, "test the bracket")
    sim_result_arrives(b, chats, chats.current().id)
    b.note_said(RESULT)
    say(b, chats, "make it stronger")
    assert times_sent(client.requests[-1]) == 1


def test_a_result_that_came_while_another_chat_was_open_is_there_on_coming_back(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Testing it now, sir."]), Turn(["A thicker wall, sir."]))
    say(b, chats, "test the bracket")
    asking = chats.current().id
    chats.start_new(None)  # he opens another chat but says nothing there: the brain still holds the first one
    sim_result_arrives(b, chats, asking)
    chats.open(asking)
    say(b, chats, "make it stronger")
    assert times_sent(client.requests[-1]) == 1


def test_another_chat_never_gets_the_result(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Testing it now, sir."]), Turn(["Hello, sir."]))
    say(b, chats, "test the bracket")
    asking = chats.current().id
    chats.start_new(None)
    sim_result_arrives(b, chats, asking)
    say(b, chats, "hello")
    assert times_sent(client.requests[-1]) == 0
