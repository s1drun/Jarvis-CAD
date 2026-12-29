import dataclasses
from unittest.mock import MagicMock, patch

import anthropic
import httpx
import pytest

from fakes import FakeClient, Turn, text_block, tool_use
from jarvis.brain import Brain, SentenceSplitter
from jarvis.config import Config
from jarvis.tools.outcome import Changed
from jarvis.tools.registry import ToolContext

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def make(*turns, clock=None):
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"))
    b = Brain(client, ctx.config, ctx, clock=clock or (lambda: 0.0))
    return b, client, ctx


def say(brain, text):
    return list(brain.respond(text))


def test_plain_answer_streams_sentences():
    b, client, _ = make(Turn(["The Moon is about 384,000 km away. ", "Quite far, s", "ir."]))
    assert say(b, "how far is the moon") == ["The Moon is about 384,000 km away.", "Quite far, sir."]
    req = client.requests[0]
    assert req["model"] == "claude-haiku-5-5"
    assert req["output_config"] == {"effort": "low"}
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "Tallinn" in req["system"][0]["text"]
    assert req["beta"] is False


def test_weather_tool_round_trip():
    b, client, ctx = make(
        Turn(content=[tool_use("get_weather", {"location": None, "when": "now"})], stop_reason="tool_use"),
        Turn(["It's 3 degrees and raining, sir."]),
    )
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}) as gw:
        out = say(b, "weather report")
    gw.assert_called_once_with("Tallinn", when="now", units="metric")
    assert out == ["It's 3 degrees and raining, sir."]
    second = client.requests[1]["messages"]
    assert second[-1]["role"] == "user"
    assert second[-1]["content"][0]["type"] == "tool_result"


def test_parallel_tool_results_single_message():
    b, client, ctx = make(
        Turn(content=[tool_use("spotify_pause", id="a"), tool_use("spotify_now_playing", id="b")],
             stop_reason="tool_use"),
        Turn(["Done."]),
    )
    say(b, "pause and tell me what was playing")
    last = client.requests[1]["messages"][-1]
    assert [r["tool_use_id"] for r in last["content"]] == ["a", "b"]


def test_escalate_switches_model():
    b, client, _ = make(
        Turn(content=[tool_use("escalate", {"reason": "hard"})], stop_reason="tool_use"),
        Turn(["Deep answer."]),
    )
    assert say(b, "prove the riemann hypothesis") == ["Deep answer."]
    sonnet = client.requests[1]
    assert sonnet["model"] == "claude-sonnet-5-5"
    assert sonnet["beta"] is True
    assert sonnet["betas"] == ["server-side-fallback-2026-07-01"]
    assert sonnet["fallbacks"] == "default"
    assert sonnet["output_config"] == {"effort": "medium"}
    assert any(t.get("name") == "web_search" for t in sonnet["tools"])
    assert any(t.get("name") == "web_search" for t in client.requests[0]["tools"])  # Haiku searches itself


def test_think_hard_prefix_uses_sonnet():
    b, client, _ = make(Turn(["Hmm."]))
    say(b, "Think hard: what is consciousness?")
    assert client.requests[0]["model"] == "claude-sonnet-5-5"


def test_search_yields_filler_once():
    b, client, _ = make(Turn(content=[tool_use("escalate", {"reason": "news"})], stop_reason="tool_use"),
                        Turn(["Verstappen won, sir."], search=True))
    assert say(b, "who won the race") == ["One moment, sir.", "Verstappen won, sir."]


def test_pause_turn_continues():
    b, client, _ = make(Turn(["Searching. "], stop_reason="pause_turn"), Turn(["Found it."]))
    assert say(b, "x") == ["Searching.", "Found it."]
    assert len(client.requests) == 2


def test_refusal_message():
    b, _, _ = make(Turn([], content=[], stop_reason="refusal"))
    assert say(b, "something bad") == ["I'm afraid I can't help with that, sir."]


def test_history_over_the_token_budget_drops_whole_old_turns_and_keeps_pairs(monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 1500)  # about 6,000 characters
    turns = []
    for i in range(12):
        turns.append(Turn(content=[tool_use("spotify_pause", id=f"t{i}")], stop_reason="tool_use"))
        turns.append(Turn([f"Answer {i}."]))
    b, client, _ = make(*turns)
    for i in range(12):
        say(b, f"question {i} " + "x" * 900)
    msgs = client.requests[-1]["messages"]
    user_texts = [m for m in msgs if m["role"] == "user" and isinstance(m["content"], str)]
    assert 1 < len(user_texts) < 12
    assert msgs[0]["role"] == "user" and isinstance(msgs[0]["content"], str)  # cut where a turn starts
    assert user_texts[-1]["content"].startswith("question 11")
    ids = {c["tool_use_id"] for m in msgs if m["role"] == "user" and not isinstance(m["content"], str)
           for c in m["content"] if c.get("type") == "tool_result"}
    used = {c.id for m in msgs if m["role"] == "assistant" for c in m["content"] if getattr(c, "type", "") == "tool_use"}
    assert ids <= used  # no tool result without its call


def test_history_does_not_reset_after_a_long_quiet_spell():
    now = [0.0]
    b, client, _ = make(Turn(["A."]), Turn(["B."]), Turn(["C."]), clock=lambda: now[0])
    say(b, "one")
    now[0] = 100.0
    say(b, "two")
    assert len(client.requests[1]["messages"]) == 3
    now[0] = 100.0 + 5 * 3600
    say(b, "three")
    assert len(client.requests[2]["messages"]) == 5


def conn_error():
    return anthropic.APIConnectionError(request=REQ)


def auth_error():
    return anthropic.AuthenticationError("bad key", response=httpx.Response(401, request=REQ), body=None)


def test_music_command_is_instant_without_claude():
    b, client, ctx = make()
    ctx.spotify.pause.return_value = "Paused"
    ctx.spotify.last_ok = True
    assert say(b, "Hey Jarvis, pause the music.") == []  # the music itself is the answer
    ctx.spotify.pause.assert_called_once()
    assert client.requests == []


@pytest.mark.parametrize("text, method, kwargs", [
    ("skip", "next", {}),
    ("next song", "next", {}),
    ("go back", "previous", {}),
    ("resume", "resume", {}),
    ("volume up", "volume", {"level": None, "step": "up"}),
    ("turn it down", "volume", {"level": None, "step": "down"}),
])
def test_instant_commands(text, method, kwargs):
    b, client, ctx = make()
    getattr(ctx.spotify, method).return_value = "Done"
    ctx.spotify.last_ok = True
    assert say(b, text) == []
    getattr(ctx.spotify, method).assert_called_once_with(**kwargs)
    assert client.requests == []


def test_instant_command_error_spoken_as_is():
    b, _, ctx = make()
    ctx.spotify.next.return_value = "Spotify isn't open on any device. Open Spotify and try again."
    ctx.spotify.last_ok = False
    assert say(b, "skip") == ["Spotify isn't open on any device. Open Spotify and try again."]


def test_instant_command_joins_history_for_claude():
    b, client, ctx = make(Turn(["You paused it, sir."]))
    ctx.spotify.pause.return_value = "Paused"
    ctx.spotify.last_ok = True
    say(b, "pause")
    say(b, "what did you just do")
    msgs = client.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"] == "pause" and msgs[1]["content"] == "Paused"


def test_ambiguous_music_request_goes_to_claude():
    b, client, ctx = make(Turn(["Playing something chill, sir."]))
    say(b, "play something chill")
    assert len(client.requests) == 1


def test_connection_error_no_match_says_offline():
    b, _, _ = make(Turn(raise_exc=conn_error()))
    assert say(b, "what is the meaning of life") == ["I can't reach the internet right now, sir."]


def test_auth_error_uses_fallback_then_message():
    b, _, _ = make(Turn(raise_exc=auth_error()), Turn(raise_exc=auth_error()))
    with patch("jarvis.tools.registry.get_weather", return_value={"error": "I couldn't reach the weather service"}):
        assert say(b, "weather") == ["I couldn't reach the weather service, sir."]
    assert say(b, "tell me a joke") == ["I can't reach Claude with the current credentials, sir."]


def test_error_rolls_back_history():
    b, client, _ = make(Turn(raise_exc=conn_error()), Turn(["Fine."]))
    say(b, "hello")
    say(b, "hello again")
    assert len(client.requests[1]["messages"]) == 1


@pytest.mark.parametrize("chunks,expected", [
    (["It is 3.5 degrees. Cold."], ["It is 3.5 degrees.", "Cold."]),
    (["Ask Dr. Smith. ", "He knows!"], ["Ask Dr. Smith.", "He knows!"]),
    (["Really? Yes"], ["Really?", "Yes"]),
    (["**Bold** and `code`."], ["Bold and code."]),
])
def test_sentence_splitter_keeps_decimals(chunks, expected):
    s = SentenceSplitter()
    out = []
    for c in chunks:
        out += s.feed(c)
    out += s.flush()
    assert out == expected


def test_missing_credentials_does_not_crash():
    exc = TypeError('"Could not resolve authentication method. Expected one of api_key, auth_token"')
    b, _, _ = make(Turn(raise_exc=exc))
    assert say(b, "what is 2+2") == ["I can't reach Claude with the current credentials, sir."]


def test_unrelated_type_error_still_raises():
    b, _, _ = make(Turn(raise_exc=TypeError("some bug")))
    with pytest.raises(TypeError):
        say(b, "hello")


def test_offline_weather_wording():
    from jarvis.brain import _speak_weather
    out = list(_speak_weather('{"location": "Tallinn, Estonia", "when": "now", "temperature": 4.6, '
                              '"condition": "partly cloudy", "rain_starts": null}'))
    assert out == ["It's 5 degrees and partly cloudy in Tallinn, Estonia, sir."]


def test_offline_weather_says_times_and_temperatures_the_way_jarvis_does():
    import json
    from jarvis.brain import _speak_weather
    now = {"location": "Tartu, Estonia", "when": "now", "temperature": -3.4, "condition": "overcast",
           "rain_starts": "14:00"}
    assert list(_speak_weather(json.dumps(now))) == ["It's minus 3 degrees and overcast in Tartu, Estonia, sir.",
                                                     "Rain is likely from 2 pm."]
    tomorrow = {"location": "Tartu, Estonia", "when": "tomorrow", "temperature": None, "condition": "overcast",
                "low": -6.2, "high": 1.8, "rain_starts": "00:30"}
    assert list(_speak_weather(json.dumps(tomorrow))) == [
        "Tomorrow in Tartu, Estonia: overcast, between minus 6 and 2 degrees, sir.", "Rain is likely from 12:30 am."]


from types import SimpleNamespace as _NS  # noqa: E402
import threading  # noqa: E402


def _thinking():
    return _NS(type="thinking", thinking="", signature="sig")


def test_thinking_blocks_not_replayed_after_turn():
    b, client, _ = make(
        Turn(content=[_thinking(), tool_use("spotify_pause")], stop_reason="tool_use"),
        Turn(content=[_thinking(), text_block("Paused, sir.")]),
        Turn(["Hi."]),
    )
    say(b, "pause it and say hi")
    # inside the turn the thinking block is replayed with its tool_use
    assert any(getattr(x, "type", None) == "thinking" for x in client.requests[1]["messages"][1]["content"])
    say(b, "hello")
    for m in client.requests[2]["messages"]:
        if m["role"] == "assistant":
            assert all(getattr(x, "type", None) not in ("thinking", "redacted_thinking") for x in m["content"])


def test_thinking_stripped_when_escalating():
    b, client, _ = make(
        Turn(content=[_thinking(), tool_use("escalate", {"reason": "news"})], stop_reason="tool_use"),
        Turn(["Answer."]),
    )
    say(b, "who won")
    sonnet_msgs = client.requests[1]["messages"]
    assert all(getattr(x, "type", None) != "thinking"
               for m in sonnet_msgs if m["role"] == "assistant" for x in m["content"])


def test_system_prompt_frozen_within_conversation(monkeypatch):
    import jarvis.brain as brain_mod
    b, client, _ = make(Turn(["A."]), Turn(["B."]))
    say(b, "one")
    monkeypatch.setattr(brain_mod, "_today", lambda: "Someday, 01 January 2099")
    say(b, "two")
    assert client.requests[0]["system"] == client.requests[1]["system"]


def test_stop_cancels_turn_before_tools_and_rolls_back():
    stop = threading.Event()
    b, client, ctx = make(
        Turn(["Starting. "], content=[text_block("Starting."), tool_use("spotify_play", {"query": "x", "kind": None})],
             stop_reason="tool_use"),
        Turn(["Next."]),
    )
    gen = b.respond("play nickelback", stop=stop)
    assert next(gen) == "Starting."
    stop.set()
    assert list(gen) == []
    ctx.spotify.play.assert_not_called()
    assert b.messages == []
    assert list(b.respond("and then?")) == ["Next."]


def test_closing_generator_releases_and_rolls_back():
    b, client, _ = make(Turn(["One. Two. "]), Turn(["Fine."]))
    gen = b.respond("count")
    next(gen)
    gen.close()
    assert b.messages == []
    assert list(b.respond("again")) == ["Fine."]


def test_max_tokens_with_no_text_says_something():
    b, _, _ = make(Turn([], content=[_thinking()], stop_reason="max_tokens"))
    assert say(b, "long question") == ["I'm afraid I lost my train of thought, sir."]


def test_max_tokens_is_generous():
    from jarvis.brain import MAX_TOKENS
    assert MAX_TOKENS >= 4096


def test_thinking_only_turn_leaves_no_empty_message():
    b, client, _ = make(Turn([], content=[_thinking()], stop_reason="max_tokens"), Turn(["Ok."]))
    say(b, "long question")
    say(b, "and then?")
    for m in client.requests[1]["messages"]:
        assert m["content"], m


def _part(block, name):
    return block.get(name) if isinstance(block, dict) else getattr(block, name, None)


def assert_sendable(messages):
    """What the API insists on in a request: a user message first, the roles taking turns, nothing empty, and
    every tool call answered in the very next message."""
    assert messages[0]["role"] == "user", messages
    for before, m in zip(messages, messages[1:]):
        assert before["role"] != m["role"], messages
    for i, m in enumerate(messages):
        assert m["content"] and (not isinstance(m["content"], str) or m["content"].strip()), messages
        blocks = m["content"] if isinstance(m["content"], list) else []
        assert all(_part(b, "text").strip() for b in blocks if _part(b, "type") == "text"), messages
        asked = {_part(b, "id") for b in blocks if _part(b, "type") == "tool_use"}
        if asked:
            assert i + 1 < len(messages), messages
            answers = messages[i + 1]["content"]
            assert isinstance(answers, list) and asked == {_part(r, "tool_use_id") for r in answers}, messages


@pytest.mark.parametrize("content", [[], [text_block("")], [text_block(" \n")], [_thinking(), text_block("")]])
def test_an_empty_reply_leaves_no_empty_message(content):
    b, client, _ = make(Turn([], content=content), Turn(["Ok."]))
    assert say(b, "hello") == ["I'm afraid I lost my train of thought, sir."]
    assert say(b, "and then?") == ["Ok."]
    assert_sendable(client.requests[1]["messages"])


def test_an_empty_reply_after_a_tool_keeps_what_the_tool_found():
    b, client, _ = make(
        Turn(content=[tool_use("get_weather", {"location": None, "when": "now"})], stop_reason="tool_use"),
        Turn([], content=[]), Turn(["Ok."]))
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert say(b, "weather report") == ["I'm afraid I lost my train of thought, sir."]
    assert say(b, "and then?") == ["Ok."]
    sent = client.requests[2]["messages"]
    assert_sendable(sent)
    assert sent[2]["content"][0]["type"] == "tool_result"


@pytest.mark.parametrize("chunks, content", [
    ([], []),
    # Refused part-way: what came before goes too, and its tool call is neither run nor sent back unanswered.
    (["Let me see. "], [text_block("Let me see."), tool_use("get_weather", {"location": None, "when": "now"})]),
])
def test_a_refused_turn_leaves_the_history(chunks, content):
    b, client, _ = make(Turn(chunks, content=content, stop_reason="refusal"), Turn(["Ok."]))
    with patch("jarvis.tools.registry.get_weather") as gw:
        assert say(b, "something bad")[-1] == "I'm afraid I can't help with that, sir."
    gw.assert_not_called()
    assert say(b, "and then?") == ["Ok."]
    assert client.requests[1]["messages"] == [{"role": "user", "content": "and then?"}]


@pytest.mark.parametrize("chunks, before, said", [
    (["Let me see. "], [text_block("Let me see.")], ["Let me see."]),
    ([], [_thinking()], ["I'm afraid I lost my train of thought, sir."]),  # the limit includes thinking
    ([], [], ["I'm afraid I lost my train of thought, sir."]),
])
def test_a_tool_call_cut_off_by_max_tokens_is_neither_run_nor_kept(tmp_path, chunks, before, said):
    cut_off = tool_use("set_reminder", {"text": "call mum", "in_minutes": 20})
    b, client, ctx = make(Turn(chunks, content=[*before, cut_off], stop_reason="max_tokens"), Turn(["Ok."]))
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "long question") == said
    assert ctx.reminders.items() == []
    assert say(b, "and then?") == ["Ok."]
    sent = client.requests[1]["messages"]
    assert_sendable(sent)
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert all(_part(x, "type") == "text" for x in sent[1]["content"])  # only words are left of the cut-off reply
    if chunks:
        assert [_part(x, "text") for x in sent[1]["content"]] == ["Let me see."]


def test_music_tool_success_ends_turn_silently():
    b, client, ctx = make(
        Turn(content=[tool_use("spotify_volume", {"level": 50, "step": None})], stop_reason="tool_use"))
    ctx.spotify.volume.return_value = "Volume set to 50 percent"
    ctx.spotify.last_ok = True
    assert say(b, "turn the music up to 50 percent") == []
    assert len(client.requests) == 1  # no second round trip just to say "done"
    assert b.messages[-1]["role"] == "assistant"


def test_music_tool_failure_lets_claude_explain():
    b, client, ctx = make(
        Turn(content=[tool_use("spotify_play_playlist", {"name": "jazz"})], stop_reason="tool_use"),
        Turn(["I couldn't find that playlist, sir."]))
    ctx.spotify.play_playlist.return_value = "I couldn't find a playlist called jazz."
    ctx.spotify.last_ok = False
    assert say(b, "play my playlist jazz") == ["I couldn't find that playlist, sir."]
    assert len(client.requests) == 2


def test_music_plus_question_still_answers():
    b, client, ctx = make(
        Turn(content=[tool_use("spotify_pause"), tool_use("get_weather", {"location": None, "when": "now"})],
             stop_reason="tool_use"),
        Turn(["Paused, and it's 3 degrees, sir."]))
    ctx.spotify.last_ok = True
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert say(b, "pause and tell me the weather") == ["Paused, and it's 3 degrees, sir."]


# --- interface: links and silent results ---------------------------------------------

from types import SimpleNamespace as NS  # noqa: E402


def cited(text, *urls):
    return NS(type="text", text=text,
              citations=[NS(type="web_search_result_location", url=u, title=f"Title {u[-1]}") for u in urls])


def test_citation_links_collected():
    b, _, _ = make(Turn(["Verstappen won, sir."], content=[
        cited("Verstappen won", "https://bbc.co.uk/a", "https://bbc.co.uk/a"), text_block(", sir.")]))
    say(b, "who won the race")
    assert b.last_links == [{"title": "Title a", "url": "https://bbc.co.uk/a", "kind": "web"}]


def test_search_results_used_when_no_citations():
    results = NS(type="web_search_tool_result", tool_use_id="srv_1",
                 content=[NS(type="web_search_result", url=f"https://s.com/{i}", title=f"S{i}") for i in range(5)])
    b, _, _ = make(Turn(["Done."], content=[results, text_block("Done.")]))
    say(b, "x")
    assert [link["url"] for link in b.last_links] == ["https://s.com/0", "https://s.com/1", "https://s.com/2"]


def test_links_capped_at_five():
    urls = [f"https://n.com/{i}" for i in range(8)]
    b, _, _ = make(Turn(["News."], content=[cited("News.", *urls)]))
    say(b, "news")
    assert len(b.last_links) == 5


def test_spotify_link_added_and_silent_text_set():
    b, _, ctx = make(Turn(content=[tool_use("spotify_play", {"query": "daft punk", "kind": None})],
                          stop_reason="tool_use"))
    ctx.spotify.play.return_value = "Playing the artist Daft Punk"
    ctx.spotify.last_ok = True
    ctx.spotify.last_link = {"title": "Daft Punk", "url": "https://open.spotify.com/artist/dp", "kind": "spotify"}
    assert say(b, "play daft punk") == []
    assert b.last_silent_text == "Playing the artist Daft Punk"
    assert b.last_links == [ctx.spotify.last_link]


def test_fast_path_sets_silent_text():
    b, _, ctx = make()
    ctx.spotify.pause.return_value = "Paused"
    ctx.spotify.last_ok = True
    ctx.spotify.last_link = None
    say(b, "pause")
    assert b.last_silent_text == "Paused" and b.last_links == []


def test_spoken_turn_has_no_silent_text_and_state_resets():
    b, _, ctx = make(Turn(["Hello, sir."]))
    b.last_silent_text, b.last_links = "old", [{"url": "old"}]
    say(b, "hello")
    assert b.last_silent_text is None and b.last_links == []


def test_respond_fills_result_for_this_turn():
    b, _, ctx = make()
    ctx.spotify.pause.return_value = "Paused"
    ctx.spotify.last_ok = True
    ctx.spotify.last_link = None
    r = {}
    list(b.respond("pause", result=r))
    assert r == {"links": [], "silent_text": "Paused"}


# --- local mode ---------------------------------------------------------------------------
from jarvis.brain import LOCAL_PERSONA, PERSONA  # noqa: E402
from jarvis.tools.registry import TOOLS  # noqa: E402


def make_local(*turns, ollama=None, **cfg):
    claude, local = FakeClient(), FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode="local", **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config)
    b = Brain(claude, config, ctx, clock=lambda: 0.0, local_client=local, ollama=ollama)
    return b, claude, local, ctx


def test_local_mode_uses_local_client_and_model():
    b, claude, local, _ = make_local(Turn(["Hello, sir."]))
    assert say(b, "hello") == ["Hello, sir."]
    req = local.requests[0]
    assert req["model"] == "qwen3:14b" and req["thinking"] == {"type": "disabled"}
    assert req["beta"] is False and "output_config" not in req and "betas" not in req
    assert claude.requests == []


def test_local_tools_have_no_web_search_or_escalate():
    b, _, local, _ = make_local(Turn(["Hi."]))
    say(b, "hi")
    # no senior model to hand over to; cad_view and project_picture are pictures only Claude looks at (other CAD
    # tools since 2026-12-09)
    left_out = {"escalate", "cad_view", "project_picture"}
    assert [t["name"] for t in local.requests[0]["tools"]] == [t["name"] for t in TOOLS if t["name"] not in left_out] \
        + ["cad_script"]  # local only (2026-12-17)


def test_local_persona():
    b, _, local, _ = make_local(Turn(["Hi."]))
    say(b, "hi")
    text = local.requests[0]["system"][0]["text"]
    assert "no internet access" in text and "Tallinn" in text
    assert "web_search" not in text and "escalate" not in text
    assert LOCAL_PERSONA.split("Tools:")[0] == PERSONA.split("Tools:")[0]


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_know_reminders_and_not_the_time(persona):
    assert "set_reminder" in persona and "cancel_reminder" in persona
    assert "don't know the time of day" in persona


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_ask_for_short_answers(persona):
    assert "one short sentence, two at most" in persona
    assert "at most one short question" in persona
    assert "three short spoken sentences" not in persona


def test_local_think_hard_turns_thinking_on():
    b, _, local, _ = make_local(Turn(["Hmm."]))
    say(b, "Think hard: is P equal to NP?")
    assert local.requests[0]["thinking"] == {"type": "enabled", "budget_tokens": 2048}
    assert local.requests[0]["model"] == "qwen3:14b"


def test_local_history_trimmed_to_6_turns():
    b, _, local, _ = make_local(*[Turn([f"Answer {i}."]) for i in range(8)])
    for i in range(8):
        say(b, f"question {i}")
    user_texts = [m["content"] for m in local.requests[-1]["messages"]
                  if m["role"] == "user" and isinstance(m["content"], str)]
    assert user_texts == [f"question {i}" for i in range(2, 8)]


def test_local_escalate_never_switches_model():
    b, claude, local, _ = make_local(
        Turn(content=[tool_use("escalate", {"reason": "hard"})], stop_reason="tool_use"), Turn(["My best answer."]))
    assert say(b, "prove it") == ["My best answer."]
    assert local.requests[1]["model"] == "qwen3:14b" and claude.requests == []
    assert local.requests[1]["messages"][-1]["content"][0]["content"] == "Not available in local mode."


def test_local_weather_tool_round_trip():
    b, claude, local, _ = make_local(
        Turn(content=[tool_use("get_weather", {"when": "now"})], stop_reason="tool_use"),
        Turn(["Three degrees, sir."]))
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert say(b, "weather report") == ["Three degrees, sir."]
    assert local.requests[1]["messages"][-1]["content"][0]["type"] == "tool_result" and claude.requests == []


def test_claude_has_room_for_a_whole_cad_build_in_one_call():
    # A whole object is one cad_build call with every step in it; cut off by max_tokens it would not run at all.
    b, client, _ = make(Turn(["Hi."]))
    say(b, "hi")
    assert client.requests[0]["max_tokens"] >= 8192


def test_api_request_shape_unchanged():
    b, client, _ = make(Turn(["Hi."]))
    say(b, "hi")
    assert set(client.requests[0]) == {"model", "max_tokens", "system", "tools", "tool_choice", "output_config",
                                       "messages", "beta"}


# --- switching brains -----------------------------------------------------------------------
def test_switch_phrase_goes_to_hook_without_any_model_call():
    b, claude, _ = make(Turn(raise_exc=conn_error()))  # Claude is down: switching still works
    b.on_switch = MagicMock(return_value="Local mode, sir.")
    assert say(b, "Jarvis, go local.") == ["Local mode, sir."]
    b.on_switch.assert_called_once_with("local")
    assert claude.requests == [] and b.messages == []


def test_switch_phrase_without_hook():
    b, claude, _ = make()
    assert say(b, "back to Claude") == ["I can't switch brains right now, sir."] and claude.requests == []


def test_switch_hook_failure_says_error():
    b, _, _ = make()
    b.on_switch = MagicMock(side_effect=RuntimeError("disk full"))
    assert say(b, "go local") == ["Something went wrong on my end, sir."]


def test_go_back_is_still_previous_track():
    b, claude, ctx = make()
    b.on_switch = MagicMock()
    say(b, "go back")
    ctx.spotify.previous.assert_called_once()
    b.on_switch.assert_not_called()


def test_mode_change_starts_new_conversation():
    b, claude, _ = make(Turn(["A."]))
    b.local_client = FakeClient(Turn(["B."]))
    say(b, "one")
    b.config = dataclasses.replace(b.config, brain_mode="local")
    assert say(b, "two") == ["B."]
    req = b.local_client.requests[0]
    assert [m["content"] for m in req["messages"]] == ["two"]
    assert "no internet access" in req["system"][0]["text"]


def test_home_city_change_starts_new_conversation():
    b, claude, _ = make(Turn(["A."]), Turn(["B."]))
    say(b, "one")
    b.config = dataclasses.replace(b.config, home_city="Tartu")
    say(b, "two")
    assert [m["content"] for m in claude.requests[1]["messages"]] == ["two"]
    assert "Tartu" in claude.requests[1]["system"][0]["text"]


def test_switch_mid_turn_stops_before_next_request():
    b, claude, _ = make(Turn(content=[tool_use("get_weather", {"when": "now"})], stop_reason="tool_use"))
    b.local_client = FakeClient()

    def flip(*args, **kwargs):  # the phone switches to local while the weather tool runs
        b.config = dataclasses.replace(b.config, brain_mode="local")
        return {"temperature": 3}

    with patch("jarvis.tools.registry.get_weather", side_effect=flip):
        assert say(b, "weather report") == []
    assert len(claude.requests) == 1 and b.local_client.requests == []


# --- local errors, cold model, restarting Ollama ----------------------------------------------
class FakeOllama:
    def __init__(self, loaded=True, start_ok=True, local=True, warming=False):
        self.loaded, self.start_ok, self.local, self.starts = loaded, start_ok, local, 0
        self.is_warming = warming

    def is_loaded(self, model):
        return self.loaded

    def warming(self, model):
        return self.is_warming

    def can_start(self):
        return self.local

    def start(self):
        self.starts += 1
        return self.start_ok


def status_error(cls, code, message):
    return cls(message, response=httpx.Response(code, request=REQ), body=None)


def test_cold_local_model_says_one_moment_first():
    b, *_ = make_local(Turn(["Hi."]), ollama=FakeOllama(loaded=False))
    assert say(b, "hi") == ["One moment, sir.", "Hi."]


@pytest.mark.parametrize("loaded", [True, None])
def test_model_still_loading_says_one_moment_first(loaded):
    # Right after "go local" the preload is still running: Ollama may already list the model, or not answer yet.
    b, *_ = make_local(Turn(["Hi."]), ollama=FakeOllama(loaded=loaded, warming=True))
    assert say(b, "hi") == ["One moment, sir.", "Hi."]


@pytest.mark.parametrize("loaded", [True, None])
def test_warm_or_unknown_model_says_nothing_extra(loaded):
    b, *_ = make_local(Turn(["Hi."]), ollama=FakeOllama(loaded=loaded))
    assert say(b, "hi") == ["Hi."]


def test_stopped_ollama_is_started_and_request_retried_once():
    o = FakeOllama(loaded=None)
    b, claude, local, _ = make_local(Turn(raise_exc=conn_error()), Turn(["Hi."]), ollama=o)
    assert say(b, "hi") == ["One moment, sir.", "Hi."]
    assert o.starts == 1 and len(local.requests) == 2 and claude.requests == []



def loading_error():
    return status_error(anthropic.InternalServerError, 503, "Loading model")


def test_a_model_still_loading_is_waited_for_then_asked_again():
    # llama-server answers "503 Loading model" for its first ~30 s instead of waiting like Ollama: the owner
    # heard "Something went wrong on my end" twice right after "go local AI mode".
    o = FakeOllama(loaded=None)
    b, claude, local, _ = make_local(Turn(raise_exc=loading_error()), Turn(["Rock and roll it is."]), ollama=o)
    assert say(b, "play rock and roll") == ["One moment, sir.", "Rock and roll it is."]
    assert o.starts == 1 and len(local.requests) == 2 and claude.requests == []


def test_a_model_that_never_finishes_loading_says_it_is_too_slow():
    o = FakeOllama(loaded=None, start_ok=False)
    b, _, local, _ = make_local(Turn(raise_exc=loading_error()), ollama=o)
    assert say(b, "hi") == ["One moment, sir.", "The local model is taking too long, sir."]
    assert len(local.requests) == 1 and b.messages == []


def test_loading_is_waited_for_once_per_turn():
    o = FakeOllama(loaded=None)
    b, _, local, _ = make_local(Turn(raise_exc=loading_error()), Turn(raise_exc=loading_error()), ollama=o)
    assert say(b, "hi") == ["One moment, sir.", "The local model is taking too long, sir."]
    assert o.starts == 1 and len(local.requests) == 2

def test_unreachable_local_ai_after_one_restart():
    o = FakeOllama(loaded=None)
    b, claude, _, _ = make_local(Turn(raise_exc=conn_error()), Turn(raise_exc=conn_error()), ollama=o)
    assert say(b, "hi") == ["One moment, sir.", "I can't reach the local AI, sir."]
    assert o.starts == 1 and claude.requests == [] and b.messages == []


def test_switch_while_starting_ollama_sends_nothing_more():
    o = FakeOllama(loaded=None)
    b, claude, local, _ = make_local(Turn(raise_exc=conn_error()), Turn(["Loaded the model anyway."]), ollama=o)

    def start():  # the phone switches back to Claude while Ollama is starting
        b.config = dataclasses.replace(b.config, brain_mode="api")
        return True

    o.start = start
    assert say(b, "hi") == ["One moment, sir."]
    assert len(local.requests) == 1 and claude.requests == []


def test_stop_while_starting_ollama_sends_nothing_more():
    stop = threading.Event()
    o = FakeOllama(loaded=None)
    b, _, local, _ = make_local(Turn(raise_exc=conn_error()), Turn(["Hi."]), ollama=o)
    o.start = lambda: stop.set() or True
    assert list(b.respond("hi", stop=stop)) == ["One moment, sir."]
    assert len(local.requests) == 1 and b.messages == []


def test_failed_start_does_not_retry():
    b, _, local, _ = make_local(Turn(raise_exc=conn_error()), ollama=FakeOllama(loaded=None, start_ok=False))
    assert say(b, "hi") == ["One moment, sir.", "I can't reach the local AI, sir."]
    assert len(local.requests) == 1


def test_remote_ollama_is_not_started():
    o = FakeOllama(loaded=None, local=False)
    b, *_ = make_local(Turn(raise_exc=conn_error()), ollama=o)
    assert say(b, "hi") == ["I can't reach the local AI, sir."] and o.starts == 0


def test_cold_and_restart_say_one_moment_once():
    b, *_ = make_local(Turn(raise_exc=conn_error()), Turn(["Hi."]), ollama=FakeOllama(loaded=False))
    assert say(b, "hi") == ["One moment, sir.", "Hi."]


def test_unreachable_local_ai_keeps_keyword_weather():
    b, claude, _, _ = make_local(Turn(raise_exc=conn_error()))
    weather = {"location": "Tallinn", "temperature": 3.2, "condition": "rain"}
    with patch("jarvis.tools.registry.get_weather", return_value=weather):
        assert say(b, "what's the weather") == ["It's 3 degrees and rain in Tallinn, sir."]
    assert claude.requests == []


def test_missing_local_model_named():
    b, *_ = make_local(Turn(raise_exc=status_error(anthropic.NotFoundError, 404, "model 'qwen3:14b' not found")))
    assert say(b, "hi") == ["The local model qwen3:14b isn't downloaded, sir."]


def test_slow_local_model():
    o = FakeOllama()
    b, *_ = make_local(Turn(raise_exc=anthropic.APITimeoutError(request=REQ)), ollama=o)
    assert say(b, "hi") == ["The local model is taking too long, sir."] and o.starts == 0


def test_other_local_error_gives_error_line():
    b, claude, _, _ = make_local(Turn(raise_exc=status_error(anthropic.InternalServerError, 500, "boom")))
    assert say(b, "hi") == ["Something went wrong on my end, sir."] and claude.requests == []


def test_model_without_thinking_or_tools_retried_without_them():
    b, _, local, _ = make_local(
        Turn(raise_exc=status_error(anthropic.BadRequestError, 400, '"x" does not support thinking')),
        Turn(raise_exc=status_error(anthropic.BadRequestError, 400, "x does not support tools")),
        Turn(["Plain answer."]))
    assert say(b, "Think hard: why?") == ["Plain answer."]
    assert "thinking" in local.requests[0] and "tools" in local.requests[0]
    assert "thinking" not in local.requests[1] and "tools" in local.requests[1]
    assert "thinking" not in local.requests[2] and "tools" not in local.requests[2]


def test_drop_mid_answer_is_not_retried():
    o = FakeOllama()
    b, claude, local, _ = make_local(Turn(["Partly. "], raise_mid=conn_error()), ollama=o)
    assert say(b, "hi") == ["Partly.", "I can't reach the local AI, sir."]
    assert o.starts == 0 and len(local.requests) == 1 and claude.requests == []


# While an answer is streaming the SDK doesn't wrap what httpx raises: a drop or a stall arrives as httpx's own error.
DROPS = [httpx.ReadError("connection reset"), httpx.RemoteProtocolError("peer closed connection")]
STALL = httpx.ReadTimeout("timed out")


@pytest.mark.parametrize("drop", [*DROPS, STALL], ids=lambda e: type(e).__name__)
def test_a_connection_lost_mid_answer_is_a_connection_error(drop):
    b, client, _ = make(Turn(["Partly. "], raise_mid=drop), Turn(["Fine."]))
    assert say(b, "tell me a story") == ["Partly.", "I can't reach the internet right now, sir."]
    assert b.messages == []
    assert say(b, "and now?") == ["Fine."]
    assert client.requests[1]["messages"] == [{"role": "user", "content": "and now?"}]


def test_a_connection_lost_mid_answer_keeps_the_keyword_fallback():
    b, _, _ = make(Turn(["It's "], raise_mid=DROPS[0]))
    weather = {"location": "Tallinn", "temperature": 3.2, "condition": "rain"}
    with patch("jarvis.tools.registry.get_weather", return_value=weather):
        assert say(b, "what's the weather") == ["It's 3 degrees and rain in Tallinn, sir."]


@pytest.mark.parametrize("drop, line", [
    (DROPS[0], "I can't reach the local AI, sir."),
    (DROPS[1], "I can't reach the local AI, sir."),
    (STALL, "The local model is taking too long, sir."),
], ids=["reset", "closed", "stalled"])
def test_local_connection_lost_or_stalled_mid_answer(drop, line):
    o = FakeOllama()
    b, claude, local, _ = make_local(Turn(["Partly. "], raise_mid=drop), ollama=o)
    assert say(b, "hi") == ["Partly.", line]
    assert o.starts == 0 and len(local.requests) == 1 and claude.requests == [] and b.messages == []


@pytest.mark.parametrize("mode", ["api", "local"])
def test_a_connection_lost_mid_answer_after_a_tool_did_its_work_keeps_the_turn(tmp_path, mode):
    turns = (Turn(content=[tool_use("set_timer", {"minutes": 10, "label": "pasta"})], stop_reason="tool_use"),
             Turn(["Your pasta timer "], raise_mid=DROPS[0]))
    b, *_, ctx = make_local(*turns) if mode == "local" else make(*turns)
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "set a pasta timer for 10 minutes") == [
        "That's done, sir, but I lost the connection before I could confirm it."]
    assert len(ctx.reminders.items()) == 1 and b.messages[-1]["role"] == "assistant"


# --- timers without the AI ------------------------------------------------------------------------
from jarvis.reminders import Reminders  # noqa: E402


@pytest.mark.parametrize("mode", ["api", "local"])
def test_simple_timer_skips_the_ai(tmp_path, mode):
    if mode == "api":
        b, claude, ctx = make()
        local = None
    else:
        b, claude, local, ctx = make_local()
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "Set a timer for 10 minutes.") == ["Timer set for 10 minutes, sir."]
    assert claude.requests == [] and (local is None or local.requests == [])
    assert [i.seconds for i in ctx.reminders.items()] == [600]
    assert b.last_links == []  # no Spotify chip for a timer


def test_snooze_with_nothing_to_snooze(tmp_path):
    b, claude, ctx = make()
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "snooze") == ["There's nothing to snooze, sir."] and claude.requests == []


def test_labelled_timer_goes_to_the_ai(tmp_path):
    b, claude, ctx = make(Turn(["Pasta timer set, sir."]))
    ctx.reminders = Reminders(tmp_path / "r.json")
    say(b, "set a pasta timer for 10 minutes")
    assert len(claude.requests) == 1


# --- a reply to what Jarvis said unprompted (a reminder going off) ----------------------------------
NOTE = '[You just said, unprompted: "Sir, a reminder: call mum."]\n'


def test_a_reply_to_an_announcement_carries_what_was_said():
    b, client, _ = make(Turn(["Reminder set, sir."]))
    b.note_said("Sir, a reminder: call mum.")
    say(b, "remind me in 10 minutes")
    assert client.requests[0]["messages"][-1] == {"role": "user", "content": NOTE + "remind me in 10 minutes"}


def test_what_was_said_is_passed_once():
    b, client, _ = make(Turn(["Very good, sir."]), Turn(["Why not."]))
    b.note_said("Sir, a reminder: call mum.")
    say(b, "okay thanks")
    say(b, "tell me a joke")
    assert client.requests[1]["messages"][-1] == {"role": "user", "content": "tell me a joke"}


def test_what_was_said_goes_stale():
    t = [0.0]
    b, client, _ = make(Turn(["Hm."]), clock=lambda: t[0])
    b.note_said("Sir, a reminder: call mum.")
    t[0] += 301
    say(b, "okay")
    assert client.requests[0]["messages"][-1] == {"role": "user", "content": "okay"}


def test_a_keyword_command_leaves_what_was_said_for_the_ai(tmp_path):
    b, client, ctx = make(Turn(["Reminder set, sir."]))
    ctx.reminders = Reminders(tmp_path / "r.json")
    b.note_said("Sir, a reminder: call mum.")
    say(b, "what timers do i have")
    say(b, "remind me in 10 minutes")
    assert client.requests[0]["messages"][-1]["content"] == NOTE + "remind me in 10 minutes"


def test_what_was_said_does_not_spoil_the_offline_fallback():
    b, _, _ = make(Turn(raise_exc=auth_error()))
    b.note_said("Sir, a reminder: call mum.")
    with patch("jarvis.tools.registry.get_weather", return_value={"error": "I couldn't reach the weather service"}):
        assert say(b, "weather") == ["I couldn't reach the weather service, sir."]



# --- long-term memory ----------------------------------------------------------------------------
from jarvis.memory import Memory  # noqa: E402


def test_memories_are_in_the_system_prompt(tmp_path):
    from datetime import datetime
    b, client, ctx = make(Turn(["Of course, sir."]))
    ctx.memory = Memory(tmp_path / "m.json", clock=lambda: datetime(2026, 12, 4, 20, 0).timestamp())
    ctx.memory.add("my sister is called Anna")
    ctx.memory.add("I take my coffee black")
    say(b, "what should I get my sister")
    system = client.requests[0]["system"][0]["text"]
    assert "What you know about the user" in system and "each with the day" in system
    assert system.endswith("- [4 Dec 2026] my sister is called Anna\n- [4 Dec 2026] I take my coffee black")


def test_no_memories_no_section(tmp_path):
    b, client, ctx = make(Turn(["Hi."]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, "hi")
    assert "remember" not in client.requests[0]["system"][0]["text"].split("Today is")[1]


def test_local_mode_sees_every_memory(tmp_path):
    from jarvis.brain import MEMORY_CHARS_LOCAL
    b, _, local, ctx = make_local(Turn(["Hi."]))
    ctx.memory = Memory(tmp_path / "m.json")
    for n in range(100):  # memory is full: the most it holds, each as long as it may be
        ctx.memory.add((f"fact number {n} " + "x" * 200)[:200])
    say(b, "hi")
    section = local.requests[0]["system"][0]["text"].split("remember")[-1]
    assert len(section) <= MEMORY_CHARS_LOCAL and "fact number 99" in section and "fact number 0 " in section


def test_forgetting_does_not_reset_the_conversation(tmp_path):
    b, client, ctx = make(Turn(["Noted."]), Turn(["Hm."]), Turn(["Yes?"]))
    ctx.memory = Memory(tmp_path / "m.json")
    fact = ctx.memory.add("my sister is called Anna")
    say(b, "hello")
    say(b, "and again")
    assert len(client.requests[1]["messages"]) == 3  # one conversation so far
    ctx.memory.forget(fact.id)  # e.g. from the page
    say(b, "who is my sister")
    assert len(client.requests[2]["messages"]) == 5  # the same conversation: a forget no longer wipes it
    assert client.requests[2]["system"] == client.requests[0]["system"]  # and nothing is re-prompted


def test_remember_that_skips_the_ai(tmp_path):
    b, client, ctx = make()
    ctx.memory = Memory(tmp_path / "m.json")
    assert say(b, "Remember that my sister is called Anna.") == ["I'll remember that, sir."]
    assert say(b, "What do you remember about me?") == ["I remember one thing: my sister is called Anna, sir."]
    assert client.requests == [] and b.last_links == []


def test_forget_skips_the_ai(tmp_path):
    b, client, ctx = make()
    ctx.memory = Memory(tmp_path / "m.json")
    ctx.memory.add("my sister is called Anna")
    assert say(b, "Forget my sister's name.") == ["Forgotten: my sister is called Anna, sir."]
    assert ctx.memory.items() == [] and client.requests == []


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_know_memory(persona):
    assert "call remember" in persona and "forget" in persona and "own words" in persona
    assert "Never say you've remembered or forgotten" in persona  # a local model said so without the tool
    assert "not a memory" in persona  # "remember to take the pizza out in 10 minutes" is a reminder


def test_a_memory_saved_mid_conversation_stays_known(tmp_path):
    b, client, ctx = make(Turn(["Hello."]), Turn(["Anna, sir."]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, "hello")
    ctx.memory.add("my sister is called Anna")  # by the remember tool, "remember that", or another window
    say(b, "who is my sister")
    assert len(client.requests[1]["messages"]) == 3  # the same conversation, and the chat keeps what was said in it
    assert client.requests[1]["system"] == client.requests[0]["system"]  # the open chat is not re-prompted


def test_a_memory_saved_mid_conversation_reaches_ollamas_prompt_at_once(tmp_path):
    b, _, local, ctx = make_local(Turn(["Hello."]), Turn(["Anna, sir."]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, "hello")
    ctx.memory.add("my sister is called Anna")  # its six-turn window could lose it, so the prompt takes it now
    say(b, "who is my sister")
    assert "Anna" in local.requests[1]["system"][0]["text"]


def test_a_local_model_that_says_it_will_remember_without_the_tool_gets_it_kept(tmp_path):
    # Live, qwen3:14b answered "My birthday is on the 3rd of March" with "I'll remember that ..." and no tool call.
    b, _, _, ctx = make_local(Turn(["I'll remember that your birthday is on the 3rd of March, sir."]))
    ctx.memory = Memory(tmp_path / "m.json")
    assert say(b, "Jarvis, my birthday is on the 3rd of March, by the way.") == [
        "I'll remember that your birthday is on the 3rd of March, sir."]
    assert [f.text for f in ctx.memory.items()] == ["my birthday is on the 3rd of March"]


def test_a_code_it_said_it_would_remember_is_turned_down_aloud(tmp_path):
    b, _, _, ctx = make_local(Turn(["Noted, sir. I've noted your door code."]))
    ctx.memory = Memory(tmp_path / "m.json")
    out = say(b, "My door code is 4512.")
    assert out[-1].startswith("I don't keep passwords, PINs or codes") and ctx.memory.items() == []


def test_kept_once_when_the_local_model_did_call_remember(tmp_path):
    b, _, _, ctx = make_local(Turn(content=[tool_use("remember", {"fact": "my birthday is on 3 March"})],
                                   stop_reason="tool_use"),
                              Turn(["I'll remember that, sir."]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, "My birthday is on the 3rd of March.")
    assert [f.text for f in ctx.memory.items()] == ["my birthday is on 3 March"]


@pytest.mark.parametrize("reply", ["I have noted it, sir. I will remind you in half an hour.",
                                   "I've noted it, sir. Reminder set in thirty minutes.",
                                   "I'll remember to remind you, sir."])
def test_a_command_another_tool_carried_out_is_not_kept_as_a_memory(tmp_path, reply):
    b, _, _, ctx = make_local(
        Turn(content=[tool_use("set_reminder", {"text": "call the dentist", "in_minutes": 30})], stop_reason="tool_use"),
        Turn([reply]))
    ctx.memory = Memory(tmp_path / "m.json")
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "Remind me to call the dentist in half an hour.")[0].startswith("I")
    assert ctx.memory.items() == []  # "noted" was about the reminder, and that is set
    assert [i.text for i in ctx.reminders.items()] == ["call the dentist"]


@pytest.mark.parametrize("text, reply", [
    ("Will you remember my birthday?", "I'll remember it, sir."),  # a question isn't a fact
    ("I'm tired today.", "Sorry to hear that, sir. Rest well."),  # no claim
    ("Do you remember my sister?", "I remember she's called Anna, sir."),  # recalling, not keeping
])
def test_nothing_kept_without_a_claim_to_keep_a_statement(tmp_path, text, reply):
    b, _, _, ctx = make_local(Turn([reply]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, text)
    assert ctx.memory.items() == []


def test_claude_is_left_to_call_remember_itself(tmp_path):
    b, _, ctx = make(Turn(["I'll remember that, sir."]))
    ctx.memory = Memory(tmp_path / "m.json")
    say(b, "My birthday is on the 3rd of March.")
    assert ctx.memory.items() == []


# --- the PC ------------------------------------------------------------------------------------
class _PC:
    """Stands in for jarvis.pc.PC: its replies are marked as the real ones are."""

    def __init__(self):
        self.calls = []

    def lock(self):
        self.calls.append("lock")
        return Changed("Locking the PC")

    def volume(self, level=None, step=None, mute=None):
        self.calls.append(("volume", level, step, mute))
        return Changed("PC sound muted")


def test_pc_keyword_commands_skip_the_ai():
    b, client, ctx = make()
    ctx.pc = _PC()
    assert say(b, "Lock the PC.") == ["Locking the PC, sir."]
    assert say(b, "mute the computer") == ["PC sound muted, sir."]
    assert ctx.pc.calls == ["lock", ("volume", None, None, True)] and client.requests == []


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_know_the_pc(persona):
    from jarvis.tools.registry import TOOLS
    assert "PC tools" in persona and "shut down" in persona and "type for the user" in persona
    said = {t["name"]: t["description"] for t in TOOLS}  # which volume is which: in the tools themselves
    assert "not just Spotify" in said["pc_volume"] and "Not for Spotify" in said["media_key"]
    assert "never one browser tab" in said["close_app"]


# --- screen vision -----------------------------------------------------------------------------
from jarvis.ollama import ModelMissing  # noqa: E402
from jarvis.screen import Shot  # noqa: E402


class _Screen:
    def __init__(self):
        self.taken = 0

    def capture(self, max_side):
        self.taken += 1
        return Shot(b"\xff\xd8jpeg", 1568, 882, "Cyberpunk 2077")


def _images(messages):
    return [b for m in messages if isinstance(m["content"], list) for r in m["content"]
            if isinstance(r, dict) and r.get("type") == "tool_result" and isinstance(r["content"], list)
            for b in r["content"] if b.get("type") == "image"]


def test_claude_looks_at_the_screen_when_asked():
    b, client, ctx = make(Turn(content=[tool_use("look_at_screen", {"question": "what quest is this"})],
                               stop_reason="tool_use"),
                          Turn(["That's a side job, sir."]))
    ctx.screen = _Screen()
    assert say(b, "Jarvis, what quest is this?") == ["One moment, sir.", "That's a side job, sir."]
    assert ctx.screen.taken == 1
    sent = _images(client.requests[1]["messages"])
    assert len(sent) == 1 and sent[0]["source"]["media_type"] == "image/jpeg"
    assert _images(b.messages) == []  # dropped from the history once answered: not re-sent with every question


def test_local_vision_answer_is_spoken_without_a_second_trip():
    vision = MagicMock()
    vision.is_loaded.return_value = True
    vision.see.return_value = "A quest log with three entries, sir. The top one is marked."
    b, _, local, ctx = make_local(Turn(content=[tool_use("look_at_screen", {"question": "what is this"})],
                                       stop_reason="tool_use"), ollama=vision)
    ctx.screen = _Screen()
    assert say(b, "what's on my screen") == [
        "One moment, sir.", "A quest log with three entries, sir.", "The top one is marked."]
    assert len(local.requests) == 1  # qwen3 isn't asked again: that would swap models on the graphics card
    assert vision.see.call_args.args[0] == "qwen2.5vl:7b"
    assert b.messages[-1] == {"role": "assistant", "content": "A quest log with three entries, sir. The top one is marked."}


def test_local_vision_model_missing():
    vision = MagicMock()
    vision.is_loaded.return_value = True
    vision.see.side_effect = ModelMissing("qwen2.5vl:7b")
    b, _, _, ctx = make_local(Turn(content=[tool_use("look_at_screen", {"question": "what is this"})],
                                   stop_reason="tool_use"), ollama=vision)
    ctx.screen = _Screen()
    assert say(b, "what's on my screen") == ["One moment, sir.",
                                             "The local vision model qwen2.5vl:7b isn't downloaded, sir."]


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_look_only_when_asked(persona):
    assert "look_at_screen only when the user asks" in persona


# --- morning briefing ----------------------------------------------------------------------------
def _not_given_yet():
    mornings = MagicMock()
    mornings.given_today.return_value = False
    return mornings


def test_good_morning_comes_with_the_briefing_so_the_ai_cant_make_one_up():
    b, client, ctx = make(Turn(["Good morning, sir. Snow from two."]))
    ctx.reminders, ctx.mornings = None, _not_given_yet()
    with patch("jarvis.tools.registry.briefing.today", return_value=["Good morning, sir.", "Snow from 2 pm."]):
        assert say(b, "Good morning, Jarvis.") == ["Good morning, sir.", "Snow from two."]
    ctx.mornings.given.assert_called_once()  # asked for: no second one by itself this morning
    assert len(client.requests) == 1  # no tool round trip
    content = client.requests[0]["messages"][-1]["content"]
    assert "Good morning, sir. Snow from 2 pm." in content and content.endswith("Good morning, Jarvis.")


def test_local_mode_gets_the_briefing_with_the_message_too():
    b, _, local, ctx = make_local(Turn(["Morning, sir. Snow from two."]))
    ctx.reminders, ctx.mornings = None, _not_given_yet()
    with patch("jarvis.tools.registry.briefing.today", return_value=["Good morning, sir.", "Snow from 2 pm."]):
        assert say(b, "good morning") == ["Morning, sir.", "Snow from two."]
    assert "Snow from 2 pm." in local.requests[0]["messages"][-1]["content"]


def test_good_morning_after_todays_briefing_is_just_a_greeting():
    b, client, ctx = make(Turn(["Good morning again, sir."]))
    ctx.mornings = MagicMock()
    ctx.mornings.given_today.return_value = True
    with patch("jarvis.tools.registry.briefing.today") as today:
        assert say(b, "good morning") == ["Good morning again, sir."]
    today.assert_not_called()
    content = client.requests[0]["messages"][-1]["content"]
    assert "already gave today's briefing" in content and content.endswith("good morning")


def test_a_briefing_asked_for_is_given_even_after_todays():
    b, client, ctx = make(Turn(["Snow from two, sir."]))
    ctx.reminders, ctx.mornings = None, MagicMock()
    ctx.mornings.given_today.return_value = True
    with patch("jarvis.tools.registry.briefing.today", return_value=["Good morning, sir.", "Snow from 2 pm."]):
        say(b, "brief me")
    assert "Snow from 2 pm." in client.requests[0]["messages"][-1]["content"]


def test_the_briefing_comes_after_what_jarvis_just_said():
    clock = [0.0]
    b, client, ctx = make(Turn(["Morning, sir."]), clock=lambda: clock[0])
    ctx.reminders, ctx.mornings = None, _not_given_yet()
    b.note_said("Sir, your tea timer is done.")
    with patch("jarvis.tools.registry.briefing.today", return_value=["It's Saturday."]):
        say(b, "good morning")
    content = client.requests[0]["messages"][-1]["content"]
    assert content.index("tea timer") < content.index("It's Saturday.") < content.index("good morning")


def test_offline_the_briefing_is_said_as_it_is():
    import httpx as _httpx
    b, _, ctx = make(Turn(raise_exc=anthropic.APIConnectionError(request=_httpx.Request("POST", "http://x"))))
    ctx.mornings = MagicMock()
    with patch("jarvis.tools.registry.briefing.today", return_value=["Good morning, sir.", "It's Saturday."]) as today:
        assert say(b, "morning briefing") == ["Good morning, sir. It's Saturday."]
    today.assert_called_once()  # fetched for the AI, then said as it is: not fetched twice (two weather waits)
    ctx.mornings.given.assert_called_once()


@pytest.mark.parametrize("failure, usual_line", [
    (lambda: anthropic.APITimeoutError(request=REQ), "The local model is taking too long, sir."),
    (lambda: status_error(anthropic.NotFoundError, 404, "model 'qwen3:14b' not found"),
     "The local model qwen3:14b isn't downloaded, sir."),
    (lambda: status_error(anthropic.InternalServerError, 500, "boom"), "Something went wrong on my end, sir."),
], ids=["timeout", "missing", "500"])
def test_local_a_failed_good_morning_does_not_use_up_todays_briefing(failure, usual_line):
    b, _, _, ctx = make_local(Turn(raise_exc=failure()), Turn(raise_exc=failure()))
    ctx.reminders, ctx.mornings = None, _not_given_yet()
    with patch("jarvis.tools.registry.briefing.today", return_value=["Good morning, sir.", "Snow from 2 pm."]) as today:
        out = say(b, "good morning")
    # Fetching it for the AI is what marks it as today's, so it is said as it is (as when Ollama can't be
    # reached, and as in Claude mode): never marked as given and not said.
    assert out == ["Good morning, sir. Snow from 2 pm."]
    assert ctx.mornings.given.call_count == today.call_count == 1
    assert b.messages == []
    assert say(b, "hi") == [usual_line]  # anything else still gets the usual line, with no keyword fallback


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_know_the_briefing(persona):
    assert "morning_briefing" in persona and "birthday" in persona.split("morning_briefing")[1][:300]
    assert "comes with today's briefing" in persona  # Jarvis fetches it: a small model can't skip the tool

# Live, after a plain-text answer, qwen3:14b with thinking off wrote calls out as text ('spotify_play_playlist
# "My Playlist"', 'spotify_playLiked songs.') instead of calling the tool. Jarvis said them aloud and nothing played.
@pytest.mark.parametrize("written", ['spotify_play_playlist "My Playlist"', "spotify_playLiked songs on shuffle.",
                                     "`spotify_resume`"])
def test_a_tool_call_written_as_text_is_asked_again_with_thinking(written):
    b, _, local, ctx = make_local(Turn([written]),
                                  Turn(content=[tool_use("spotify_play_liked", {})], stop_reason="tool_use"),
                                  Turn(["Playing your liked songs, sir."]))
    out = say(b, "Can you start music?")
    assert not any("spotify" in s.lower() for s in out)
    assert out[0] == "One moment, sir."  # the second try thinks: a few seconds
    assert local.requests[0]["thinking"] == {"type": "disabled"}
    assert local.requests[1]["thinking"]["type"] == "enabled"
    ctx.spotify.play_liked.assert_called_once()
    assert all("spotify" not in str(m["content"]).lower() or m["role"] != "assistant" or "tool_use" in str(m["content"])
               for m in b.messages)  # the written call isn't kept in the history to be copied again


def test_asked_again_only_once():
    b, _, local, _ = make_local(Turn(["spotify_play_liked"]), Turn(["spotify_play_liked"]))
    assert say(b, "Can you start music?") == ["One moment, sir.", "I'm afraid I lost my train of thought, sir."]
    assert len(local.requests) == 2


def test_an_answer_that_only_mentions_a_tool_is_said():
    b, _, local, _ = make_local(Turn(["I can use spotify_play for that, sir."]))
    assert say(b, "What can you do with music?") == ["I can use spotifyplay for that, sir."]
    assert len(local.requests) == 1


def test_claude_is_never_asked_again_for_text():
    b, client, _ = make(Turn(["spotify_play_liked"]))
    assert say(b, "Can you start music?") == ["spotifyplayliked"]
    assert len(client.requests) == 1


# --- calendar: Jarvis asks before removing, and only a yes removes ------------------------------
from datetime import datetime, timedelta  # noqa: E402

from jarvis.gcal import Event  # noqa: E402
from jarvis.tools.calendar import Calendar  # noqa: E402
from jarvis.brain import KEYWORD_DONE  # noqa: E402

CAL_NOW = datetime(2026, 12, 5, 20, 0).astimezone()


class _CalClient:
    def __init__(self):
        start = datetime(2026, 12, 7, 18, 0).astimezone()
        self.stored = [Event("abc", "presentation", start, start + timedelta(hours=1), False, False)]
        self.deleted = []

    def events(self, start, end):
        return [e for e in self.stored if e.end > start and e.start < end]

    def delete(self, event_id):
        self.deleted.append(event_id)


class _CalClock:
    def __init__(self):
        self.t = CAL_NOW.timestamp()

    def __call__(self):
        return self.t


REMOVE = Turn(content=[tool_use("calendar_remove", {"which": "presentation", "date": None})],
              stop_reason="tool_use")
QUESTION = "Remove presentation at 6 pm on Monday, sir?"


def with_calendar(made, local=False):
    ctx = made[-1]
    client, clock = _CalClient(), _CalClock()
    ctx.calendar = Calendar(client, clock=clock)
    return client, clock


@pytest.fixture(params=["api", "local"])
def asked(request):
    """A brain that has just asked about removing the presentation, in either mode."""
    if request.param == "local":
        b, _, ai, ctx = make_local(REMOVE, Turn(["Something else, sir."]))
    else:
        b, ai, ctx = make(REMOVE, Turn(["Something else, sir."]))
    client, clock = with_calendar((ctx,))
    assert say(b, "remove the presentation") == [QUESTION]
    return b, ai, client, clock


def test_the_removal_question_is_said_by_jarvis_and_ends_the_turn(asked):
    b, ai, client, _ = asked
    assert len(ai.requests) == 1 and client.deleted == []
    assert b.messages[-1] == {"role": "assistant", "content": QUESTION}


def test_yes_removes_without_the_ai(asked):
    b, ai, client, _ = asked
    assert say(b, "Yes, please.") == ["Removed, sir."]
    assert client.deleted == ["abc"] and len(ai.requests) == 1
    # the model reads later that the app removed it itself (it never called anything that removes)
    assert b.messages[-2:] == [{"role": "user", "content": KEYWORD_DONE + "\nYes, please."},
                               {"role": "assistant", "content": "Removed, sir."}]


def test_no_keeps_it(asked):
    b, ai, client, _ = asked
    assert say(b, "no") == ["Kept it, sir."]
    assert client.deleted == [] and len(ai.requests) == 1


def test_anything_else_drops_it_and_goes_to_the_ai(asked):
    b, ai, client, _ = asked
    assert say(b, "what's on tonight") == ["Something else, sir."]
    assert len(ai.requests) == 2
    assert b.ctx.calendar.pending is None  # so a later "yes" removes nothing
    assert client.deleted == []


def test_the_ai_cannot_remove_on_its_own():
    b, ai, ctx = make(REMOVE, Turn(["Removed it, sir."]))
    client, _ = with_calendar((ctx,))
    say(b, "remove the presentation")
    assert client.deleted == []  # only the user's yes, through confirm(), deletes


def test_drop_pending_removal(asked):
    b, _, client, _ = asked
    assert b.drop_pending_removal() is True and b.drop_pending_removal() is False
    assert client.deleted == []


def test_drop_pending_removal_without_a_calendar():
    b, _, _ = make()
    assert b.drop_pending_removal() is False


def test_a_shared_event_is_refused_by_the_ai_as_usual():
    b, ai, ctx = make(REMOVE, Turn(["That one has other people on it, sir."]))
    client, _ = with_calendar((ctx,))
    client.stored = [dataclasses.replace(client.stored[0], shared=True)]
    assert say(b, "remove the presentation") == ["That one has other people on it, sir."]
    assert len(ai.requests) == 2 and ctx.calendar.pending is None


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_both_personas_know_the_calendar(persona):
    assert "calendar_add" in persona and "set_reminder" in persona and "washing machine" in persona
    assert "never say you removed" in persona


def test_a_question_never_heard_cannot_be_confirmed():
    stop = __import__("threading").Event()
    b, ai, ctx = make(REMOVE)
    client, _ = with_calendar((ctx,))
    original = client.events
    client.events = lambda s, e: (stop.set(), original(s, e))[1]  # "stop" while the tool runs
    assert list(b.respond("remove the presentation", stop=stop)) == []
    assert ctx.calendar.pending is None and client.deleted == []


def test_a_lapsed_yes_is_not_taken_as_a_removal(asked):
    b, ai, client, clock = asked
    clock.t += 121
    assert say(b, "yes") == ["That question has lapsed, sir. Ask me again to remove it."]
    assert client.deleted == [] and len(ai.requests) == 1


TIMER_DONE = "Sir, your pasta timer is done."


def test_a_yes_after_jarvis_said_something_else_removes_nothing(asked):
    # The question went unanswered, a timer went off within the two minutes, and the yes is to the timer.
    b, ai, client, clock = asked
    clock.t += 60
    b.note_said(TIMER_DONE)
    assert b.ctx.calendar.pending is None
    assert say(b, "Yeah, thanks.") == ["Something else, sir."]  # to the AI, as a reply to the timer
    assert client.deleted == []
    assert ai.requests[1]["messages"][-1]["content"] == f'[You just said, unprompted: "{TIMER_DONE}"]\nYeah, thanks.'


def test_a_yes_to_an_announcement_is_not_told_the_question_lapsed(asked):
    b, ai, client, _ = asked
    b.drop_pending_removal()  # a spoken "no": the voice loop drops it, and the question stays Jarvis's last line
    b.note_said(TIMER_DONE)
    assert say(b, "Yes.") == ["Something else, sir."]
    assert client.deleted == []


def test_a_brain_switch_drops_the_removal_question(asked):
    b, ai, client, _ = asked
    b.on_switch = MagicMock(return_value="Local mode, sir.")
    assert say(b, "Jarvis, go local.") == ["Local mode, sir."]
    assert b.ctx.calendar.pending is None
    assert say(b, "yes") == ["That question has lapsed, sir. Ask me again to remove it."]
    assert client.deleted == [] and len(ai.requests) == 1


def test_local_persona_knows_the_calendar_needs_internet():
    assert "calendar tools still work" in LOCAL_PERSONA


# --- a tool did its work, then the model call that would confirm it fails ---------------------------
from jarvis.gcal import CalendarError  # noqa: E402

DONE = "That's done, sir, but I lost the connection before I could confirm it."
OFFLINE = "I can't reach the internet right now, sir."
REMIND = Turn(content=[tool_use("set_reminder", {"text": "call mum", "in_minutes": 20, "at": None, "period": None,
                                                 "date": None})], stop_reason="tool_use")


def _everything(ctx, tmp_path):
    """Give the tools something real to change: an egg timer, a memory, a calendar and a PC."""
    ctx.reminders = Reminders(tmp_path / "r.json")
    ctx.reminders.add_timer(180, "egg")
    ctx.memory = Memory(tmp_path / "m.json")
    ctx.memory.add("I take my coffee black")
    ctx.pc = _PC()
    client, _ = with_calendar((ctx,))
    client.add = lambda title, start, end, all_day: Event("new", title, start, end, all_day, False)
    return client


@pytest.mark.parametrize("mode", ["api", "local"])
@pytest.mark.parametrize("failure", [
    conn_error,
    lambda: anthropic.APITimeoutError(request=REQ),
    lambda: status_error(anthropic.RateLimitError, 429, "slow down"),
    lambda: status_error(anthropic.InternalServerError, 529, "overloaded"),
], ids=["connection", "timeout", "429", "529"])
def test_a_failure_after_a_reminder_was_set_does_not_forget_it(tmp_path, mode, failure):
    turns = (REMIND, Turn(raise_exc=failure()), Turn(["In twenty minutes, sir."]))
    if mode == "local":
        b, _, ai, ctx = make_local(*turns)
    else:
        b, ai, ctx = make(*turns)
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "remind me to call mum in 20 minutes") == [DONE]
    assert [i.text for i in ctx.reminders.items()] == ["call mum"]
    assert b.messages[-1] == {"role": "assistant", "content": DONE}
    assert say(b, "when was that again?") == ["In twenty minutes, sir."]
    sent = ai.requests[2]["messages"]
    assert_sendable(sent)
    assert "call mum" in sent[2]["content"][0]["content"]  # the AI still knows it is set: no second one on asking again


@pytest.mark.parametrize("name, args", [
    ("set_timer", {"minutes": 10, "label": "pasta"}),
    ("cancel_reminder", {"which": "egg"}),
    ("remember", {"fact": "my sister is called Anna"}),
    ("forget", {"which": "coffee"}),
    ("calendar_add", {"title": "dentist", "date": "2026-12-11", "at": "15:00", "period": None,
                      "duration_minutes": None, "all_day": None}),
    ("lock_pc", {}),
    ("pc_volume", {"level": None, "step": None, "mute": True}),
])
def test_a_failure_after_any_tool_that_changed_something_keeps_the_turn(tmp_path, name, args):
    b, _, ctx = make(Turn(content=[tool_use(name, args)], stop_reason="tool_use"), Turn(raise_exc=conn_error()))
    _everything(ctx, tmp_path)
    assert say(b, "sort that out for me") == [DONE]
    assert_sendable(b.messages)
    assert [m["role"] for m in b.messages] == ["user", "assistant", "user", "assistant"]
    assert b.messages[-1] == {"role": "assistant", "content": DONE}


def test_a_failure_after_music_that_worked_keeps_the_turn():
    b, _, ctx = make(Turn(content=[tool_use("spotify_pause"), tool_use("get_weather", {"location": None, "when": "now"})],
                          stop_reason="tool_use"), Turn(raise_exc=conn_error()))
    ctx.spotify.pause.return_value = "Paused"
    ctx.spotify.last_ok = True
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        assert say(b, "pause it, and is it cold out?") == [DONE]
    assert b.messages[-1] == {"role": "assistant", "content": DONE}


@pytest.mark.parametrize("name, args", [
    ("calendar_events", {"date": None, "days": None}),  # only looks
    ("list_reminders", {}),
    ("calendar_remove", {"which": "presentation", "date": None}),  # shared: refused, and nothing was asked
    ("cancel_reminder", {"which": "pasta"}),  # there is no pasta timer
    ("set_reminder", {"text": "call mum", "in_minutes": None, "at": "25:99", "period": None, "date": None}),
    ("remember", {"fact": "my door code is 4512"}),  # turned down
    ("calendar_add", {"title": "dentist", "date": None, "at": None}),  # no day given
    ("calendar_add", {"title": "unreachable", "date": "2026-12-11", "at": "15:00"}),
    ("spotify_play_playlist", {"name": "jazz"}),  # reported a problem
    ("open_app", {"name": "Steam"}),  # the PC isn't available
])
def test_a_failure_after_a_tool_that_changed_nothing_forgets_the_turn_as_before(tmp_path, name, args):
    b, _, ctx = make(Turn(content=[tool_use(name, args)], stop_reason="tool_use"), Turn(raise_exc=conn_error()))
    client = _everything(ctx, tmp_path)
    client.stored = [dataclasses.replace(client.stored[0], shared=True)]
    ctx.pc = None
    ctx.spotify.play_playlist.return_value = "I couldn't find a playlist called jazz."
    ctx.spotify.last_ok = False

    def add(title, start, end, all_day):
        raise CalendarError("I can't reach Google Calendar right now, sir.")

    if args.get("title") == "unreachable":
        client.add = add
    assert say(b, "sort that out for me") == [OFFLINE]
    assert b.messages == []
    assert len(ctx.reminders.items()) == 1 and len(ctx.memory.items()) == 1


def test_every_media_key_counts_as_done():
    from types import SimpleNamespace

    from jarvis.pc import _MEDIA, PC
    from jarvis.tools.registry import run_tool
    ctx = make()[2]
    ctx.pc = PC(SimpleNamespace(media_key=lambda action: None))
    for action, said in _MEDIA.items():
        outcome = run_tool("media_key", {"action": action}, ctx)
        assert outcome.content == said and outcome.changed is True, action


def test_a_request_the_api_rejects_is_never_kept(tmp_path):
    # A 400 says the history itself is wrong: keeping it would fail every later question too.
    b, _, ctx = make(REMIND, Turn(raise_exc=status_error(anthropic.BadRequestError, 400, "messages.1: bad block")))
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "remind me to call mum in 20 minutes") == ["Something went wrong on my end, sir."]
    assert b.messages == []


def test_a_failure_while_a_paused_reply_is_continued_leaves_a_sendable_history(tmp_path):
    b, _, ctx = make(REMIND, Turn(["Checking. "], stop_reason="pause_turn"), Turn(raise_exc=conn_error()))
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "remind me to call mum in 20 minutes") == ["Checking.", DONE]
    assert_sendable(b.messages)
    assert b.messages[-1] == {"role": "assistant", "content": DONE}


def test_offline_weather_says_snow_and_tomorrow_when_the_result_says_so():
    import json
    from jarvis.brain import _speak_weather
    base = {"location": "Tartu, Estonia", "when": "now", "temperature": -3.4, "condition": "overcast"}
    snow = {**base, "rain_starts": "13:00", "precip_kind": "snow", "rain_starts_day": "today"}
    assert list(_speak_weather(json.dumps(snow)))[1] == "Snow is likely from 1 pm."
    late = {**base, "rain_starts": "01:00", "precip_kind": "rain", "rain_starts_day": "tomorrow"}
    assert list(_speak_weather(json.dumps(late)))[1] == "Rain is likely from 1 am tomorrow."
    asked = {**late, "when": "tomorrow", "temperature": None, "low": 1, "high": 4}
    assert list(_speak_weather(json.dumps(asked)))[-1] == "Rain is likely from 1 am."


def test_a_device_move_counts_as_a_change_and_a_listing_or_miss_does_not():
    from jarvis.tools.registry import run_tool
    ctx = make()[2]
    ctx.spotify.device.return_value = "Moved to Living Room TV, sir."
    ctx.spotify.last_moved = True
    assert run_tool("spotify_device", {"device": "tv"}, ctx).changed is True
    ctx.spotify.device.return_value = "Spotify can play on A, sir."
    for not_moved in (False, MagicMock()):  # a listing, a miss, an "already there"; a fake that says nothing
        ctx.spotify.last_moved = not_moved
        assert run_tool("spotify_device", {"device": None}, ctx).changed is False


def test_both_personas_tell_the_ai_it_can_switch_devices():
    from jarvis.brain import LOCAL_PERSONA, PERSONA
    assert "spotify_device" in PERSONA and "spotify_device" in LOCAL_PERSONA


# --- the llama.cpp engine ------------------------------------------------------------------------
LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")


class TouchedOllama(FakeOllama):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.touched = 0

    def touch(self):
        self.touched += 1


def test_llama_history_keeps_the_whole_chat_within_its_budget():
    b, _, local, _ = make_local(*[Turn([f"Answer {i}."]) for i in range(24)], **LLAMA)
    for i in range(24):
        say(b, f"question {i}")
    user_texts = [m["content"] for m in local.requests[-1]["messages"]
                  if m["role"] == "user" and isinstance(m["content"], str)]
    assert user_texts[:23] == [f"question {i}" for i in range(23)]  # the last one carries the cache mark


def test_llama_history_over_its_budget_drops_the_oldest(monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_LLAMA", 1000)
    b, _, local, _ = make_local(*[Turn(["ok"]) for _ in range(12)], **LLAMA)
    for i in range(12):
        say(b, f"question {i} " + "x" * 600)
    from jarvis.brain import estimate_tokens
    assert estimate_tokens(local.requests[-1]["messages"]) <= 1000


def test_every_local_request_marks_the_engine_as_used():
    o = TouchedOllama()
    turns = (Turn(content=[tool_use("spotify_pause", id="t1")], stop_reason="tool_use"), Turn(["Paused, sir."]))
    b, _, local, _ = make_local(*turns, ollama=o, **LLAMA)
    say(b, "what a lovely evening")
    assert len(local.requests) == 2 and o.touched == 2


def test_an_engine_without_touch_is_fine():
    b, *_ = make_local(Turn(["Hi."]), ollama=FakeOllama())  # Ollama has no idle stop
    assert say(b, "hi") == ["Hi."]


def test_llama_never_claims_a_model_isnt_downloaded():
    b, *_ = make_local(Turn(raise_exc=status_error(anthropic.NotFoundError, 404, "not found")), **LLAMA)
    assert say(b, "hi") == ["Something went wrong on my end, sir."]


def test_llama_that_wont_start_is_the_local_ai_being_unreachable():
    b, _, local, _ = make_local(Turn(raise_exc=conn_error()), ollama=FakeOllama(loaded=None, start_ok=False), **LLAMA)
    assert say(b, "hi") == ["One moment, sir.", "I can't reach the local AI, sir."]
    assert len(local.requests) == 1


def _day(label, high, low, kind=None, condition="overcast", chance=10):
    return {"day": label, "date": "2026-12-11", "condition": condition, "high": high, "low": low,
            "precip_chance": chance, "precip_kind": kind}


def test_offline_weather_for_a_weekday_is_one_short_sentence():
    import json
    from jarvis.brain import _speak_weather
    friday = {"location": "Tallinn, Estonia", "when": "friday", "day": "Friday", "temperature": None,
              "condition": "light rain", "high": 5, "low": 2, "precip_chance": 80, "rain_starts": None,
              "precip_kind": "rain"}
    assert list(_speak_weather(json.dumps(friday))) == ["Friday: light rain, 2 to 5 degrees, rain likely, sir."]
    dry = {**friday, "condition": "overcast", "low": -3, "high": 1, "precip_chance": 10, "precip_kind": None}
    assert list(_speak_weather(json.dumps(dry))) == ["Friday: overcast, minus 3 to 1 degrees, sir."]
    snow = {**friday, "condition": "snow", "precip_kind": "snow"}
    assert list(_speak_weather(json.dumps(snow))) == ["Friday: snow, 2 to 5 degrees, snow likely, sir."]


def test_offline_weather_for_a_week_or_weekend_is_a_short_summary():
    import json
    from jarvis.brain import _speak_weather

    def say_days(when, days):
        return list(_speak_weather(json.dumps({"location": "Tallinn, Estonia", "when": when, "days": days})))

    week = [_day("today", 2, -3), _day("tomorrow", 4, 0), _day("Sunday", 5, 1, "rain"),
            _day("Monday", 3, 1, "rain"), _day("Tuesday", 7, 2), _day("Wednesday", 4, 0), _day("Thursday", 3, -1)]
    assert say_days("week", week) == ["Rain on Sunday and Monday, dry otherwise.",
                                      "Between minus 3 and 7 degrees, warmest on Tuesday, sir."]
    assert say_days("week", [_day("today", 2, -3, "snow"), _day("tomorrow", 2, -3, "snow")]) == [
        "Snow all week.", "Between minus 3 and 2 degrees, sir."]
    assert say_days("week", [_day("today", 2, 0, "rain"), _day("tomorrow", 4, 1, "snow"), _day("Sunday", 3, 1)])[0] \
        == "Rain and snow today and tomorrow, dry otherwise."
    assert say_days("weekend", [_day("Saturday", 1, -2), _day("Sunday", 4, 0)]) == [
        "Dry all weekend.", "Between minus 2 and 4 degrees, warmest on Sunday, sir."]
    assert say_days("weekend", [_day("today", 4, 0, "rain")]) == ["Rain today.", "Between 0 and 4 degrees, sir."]
    assert say_days("week", []) == ["I couldn't get the weather, sir."]


# --- the first chunk of a turn may stop at a clause, so the voice starts sooner ---------------

def _split(chunks, **kw):
    s = SentenceSplitter(**kw)
    out = []
    for c in chunks:
        out += s.feed(c)
    return out, s.flush()


def test_splitter_first_chunk_stops_at_a_clause():
    out, rest = _split(["Well, sir, the weather in Tallinn is cold today, with some snow. Wrap up."], clause_first=True)
    assert out == ["Well, sir, the weather in Tallinn is cold today,", "with some snow."]
    assert rest == ["Wrap up."]


def test_splitter_clause_split_waits_for_the_next_word_and_four_words():
    s = SentenceSplitter(clause_first=True)
    assert s.feed("Yes, sir, right away") == []  # no clause with 4 words yet
    assert s.feed(", I") == []  # the next word is not whole yet
    assert s.feed(" will do it now. Done") == ["Yes, sir, right away,", "I will do it now."]
    # "Yes," and "Yes, sir," are too short; a trailing ", sir." is never cut off
    out, rest = _split(["Yes, sir, right away, then more."], clause_first=True)
    assert out == ["Yes, sir, right away,"] and rest == ["then more."]
    out, rest = _split(["It is three degrees and raining, sir. Bye"], clause_first=True)
    assert out == ["It is three degrees and raining, sir."]


def test_splitter_only_the_first_chunk_is_split_at_clauses():
    out, rest = _split(["One two three four, five six seven eight, nine ten eleven twelve, end. "], clause_first=True)
    assert out == ["One two three four,", "five six seven eight, nine ten eleven twelve, end."]


def test_splitter_clause_split_leaves_numbers_times_and_off_alone():
    for text in ["It costs 1,000 euros today and 3,5 later on. Ok", "It starts at 10:30 sharp today and ends. Ok",
                 "Ask Dr. Smith, he knows. Ok"]:
        out, _ = _split([text], clause_first=True)
        assert len(out) == 1, out
    # default behaviour: sentences only
    out, rest = _split(["Well, sir, the weather is cold today, with snow. Ok"])
    assert out == ["Well, sir, the weather is cold today, with snow."]


def test_brain_splits_only_the_first_chunk_of_a_turn_at_a_clause():
    """Later streams of the same turn (after a tool) and later chunks stay whole sentences."""
    b, _, _ = make(Turn(["Right, sir, let me look that up, one moment. Then more, and more, and more words."]))
    out = say(b, "hello")
    assert out[0] == "Right, sir, let me look that up,"
    assert out[1:] == ["one moment.", "Then more, and more, and more words."]


def test_after_a_spoken_lead_in_and_a_tool_the_answer_is_whole_sentences():
    from tests.fakes import text_block
    b, _, _ = make(
        Turn(["Checking the forecast for you right now. "],
             content=[text_block("Checking the forecast for you right now. "),
                      tool_use("get_weather", {"location": None, "when": "now"})], stop_reason="tool_use"),
        Turn(["Right now it is cold and cloudy, with a light breeze today. Bye."]),
    )
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 3}):
        out = say(b, "weather report")
    assert out == ["Checking the forecast for you right now.",
                   "Right now it is cold and cloudy, with a light breeze today.", "Bye."]


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_the_persona_sends_next_lesson_questions_to_calendar_next(persona):
    assert "call calendar_next" in persona and "next lesson" in persona


def test_claude_persona_teaches_the_cad_tools():
    for word in ("cad_status", "cad_build", "cad_export", "1 mm", "1.5", "8.4 mm", "simulation", "inside corner",
                 "set_dimension", "near"):
        assert word in PERSONA, word


def test_claude_persona_plans_a_whole_object_before_building_it():
    # The user's choice (2026-12-08): Jarvis says his plan, sizes and parts, and waits for the go.
    cad = PERSONA.split("- SolidWorks:")[1].split(chr(10))[0]
    assert "first say your plan" in cad and "wait" in cad
    assert "Only when the user says yes, call cad_build once with steps" in cad
    assert "needs no plan" in cad  # a single change is just done
    assert "top: x and z, front: x and y, right: z and y" in cad
    assert "After a build call cad_status" in cad


def test_local_persona_makes_new_parts_with_cad_script_and_changes_with_cad_build():
    # 2026-12-17 (cad-script): local mode makes a new part as one CadQuery script, straight away (hands-off); the
    # step-by-step tools stay for changes to the open part, and a mechanism still gets a plan and a yes first
    cad = next(line for line in LOCAL_PERSONA.splitlines() if line.startswith("- New parts"))
    assert "call cad_script straight away" in cad and "no plan first" in cad and "can't make that reliably" in cad
    assert "Claude mode" not in cad and "cad_build" in cad and "After a cad_build call cad_status" in cad
    assert "Never claim a simulation" in cad and "cad_calc" in cad and "cad_assembly" in cad and "on yes" in cad


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_persona_points_at_cad_lookup_and_cad_api(persona):
    assert ("For anything in SolidWorks my building blocks can't do, use cad_lookup to find the command, then "
            "cad_api; tell the user when a step is outside the tested tools.") in persona


def test_cad_tools_fit_in_4000_tokens():
    import json
    assert sum(len(json.dumps(t)) for t in TOOLS if t["name"] in {"cad_build", "cad_api", "cad_lookup"}) / 4 <= 4000



def test_a_cad_build_turn_may_use_more_than_eight_rounds():
    turns = [Turn(content=[tool_use("cad_build", {"action": "extrude", "depth": 5}, id=f"c{i}")],
                  stop_reason="tool_use") for i in range(12)]
    b, client, ctx = make(*turns, Turn(["All twelve parts are built, sir."]))
    ctx.cad = MagicMock()
    ctx.cad.run.return_value = Changed("Extruded 5 mm, sir.")  # as the real Cad marks it
    assert say(b, "build the gearbox") == ["All twelve parts are built, sir."]
    assert ctx.cad.run.call_count == 12


def test_other_turns_still_stop_at_eight():
    turns = [Turn(content=[tool_use("calendar_events", {}, id=f"e{i}")], stop_reason="tool_use") for i in range(12)]
    b, client, ctx = make(*turns, Turn(["Never said."]))
    said = say(b, "what's on")
    assert len(client.requests) == 8 and "Never said." not in said


def test_prompt_teaches_calc_first_and_projects():
    # Mechanisms (2026-12-08): numbers from cad_calc, the plan said first, a project per mechanism, changes as v2.
    mech = PERSONA.split("- Mechanisms")[1].split(chr(10))[0]
    for phrase in ("cad_calc first", "never invent", "wait for yes", "new_project", "own Y axis", "frame first",
                   "stand-ins", "on_shaft", "mesh", "check", "export_stl", "v2", "12 parts"):
        assert phrase in mech, phrase



# --- assist batch, 2026-12-09 -----------------------------------------------------------------------
def system_text(request):
    system = request["system"]
    return system if isinstance(system, str) else "".join(b["text"] for b in system)


def test_the_running_game_is_in_the_system_prompt_from_the_next_turn():
    b, client, _ = make(Turn(["Hello, sir."]), Turn(["Like this, sir."]))
    playing = [None]
    b.playing = lambda: playing[0]
    say(b, "hello")
    assert "The user is playing" not in system_text(client.requests[-1])
    playing[0] = "War Thunder"
    say(b, "how do I bind flaps")
    assert ("The user is playing War Thunder right now: questions about controls, settings or how to do "
            "something are about War Thunder unless they say otherwise.") in system_text(client.requests[-1])


def test_game_and_app_how_to_questions_are_searched_first():
    line = ("- How to do something in a game or an app (controls, settings, builds, loadouts, what changed in an "
            "update) changes with patches: call web_search first, even if you think you know, and say how recent "
            "the source is when that matters.")
    assert line in PERSONA
    assert "web_search first" not in LOCAL_PERSONA  # local mode has no web search


def test_memory_gets_the_same_room_in_both_modes():
    from jarvis import brain as jb
    assert jb.MEMORY_CHARS_API == jb.MEMORY_CHARS_LOCAL == 22000


def test_local_mode_offers_the_cad_tools():
    from jarvis.brain import LOCAL_TOOLS
    names = {t["name"] for t in LOCAL_TOOLS}
    assert {"cad_status", "cad_build", "cad_export", "cad_assembly", "cad_calc"} <= names
    assert "escalate" not in names


def test_warm_up_sends_the_next_turns_prompt_once_and_keeps_no_history():
    b, _, local, _ = make_local(Turn(["."]), Turn(["Hello, sir."]))
    b.warm_up()
    sent = local.requests[-1]
    assert sent["max_tokens"] == 1 and sent["messages"] == [{"role": "user", "content": "."}]
    assert b.messages == []
    say(b, "hello")
    assert local.requests[-1]["system"] == sent["system"] and local.requests[-1]["tools"] == sent["tools"]


def test_warm_up_soon_runs_on_its_own_thread_and_a_turn_never_waits_for_it():
    import threading
    b, _, local, _ = make_local(Turn(["Hello, sir."]))
    sending, release = threading.Event(), threading.Event()

    def slow_warm_up():
        sending.set()
        release.wait(5)  # llama-server reading ~10,000 tokens
    b.warm_up = slow_warm_up
    worker = b.warm_up_soon()
    assert sending.wait(2) and worker is not threading.current_thread()
    answered = []
    turn = threading.Thread(target=lambda: answered.append(say(b, "hello")))
    turn.start()
    turn.join(2)
    release.set()
    worker.join(2)
    assert answered == [["Hello, sir."]]  # the turn didn't queue behind the warm-up


def test_warm_up_does_nothing_in_claude_mode_or_during_a_turn():
    b, _, local, _ = make_local()
    b.config = dataclasses.replace(b.config, brain_mode="api")
    b.warm_up()
    b2, _, local2, _ = make_local()
    with b2._lock:
        b2.warm_up()
    assert local.requests == [] and local2.requests == []


# --- a picture the user sent from the page -------------------------------------------------------------------
class _Sent:
    def jpeg_b64(self, max_side):
        return "U0VOVA=="


def _user_images(messages):
    return [b for m in messages if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"] if isinstance(b, dict) and b.get("type") == "image"]


def test_claude_sees_a_sent_picture():
    from jarvis.brain import PICTURE_GONE
    b, client, _ = make(Turn(["A fern, sir."]))
    assert list(b.respond("what plant is this?", picture=_Sent())) == ["A fern, sir."]
    last = client.requests[0]["messages"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "image"
    assert last["content"][0]["source"]["data"] == "U0VOVA=="
    assert last["content"][1]["text"].endswith("what plant is this?")
    assert _user_images(b.messages) == []  # not re-sent with every later question
    assert b.messages[0] == {"role": "user", "content": PICTURE_GONE + "\nwhat plant is this?"}


def test_blank_text_with_picture_asks_whats_in_it():
    b, client, _ = make(Turn(["A cat, sir."]))
    list(b.respond("  ", picture=_Sent()))
    assert client.requests[0]["messages"][-1]["content"][1]["text"].endswith("What's in this picture?")


@pytest.mark.parametrize("text", ["pause", "go local", "lock the PC"])
def test_picture_text_that_looks_like_a_command_goes_to_the_ai(text):
    b, client, ctx = make(Turn(["It says that, sir."]))
    assert list(b.respond(text, picture=_Sent())) == ["It says that, sir."]
    assert len(client.requests) == 1
    assert ctx.spotify.method_calls == [] and b.config.brain_mode == "api"


def test_picture_turn_offline_runs_no_command():
    from jarvis.brain import OFFLINE_MSG
    b, _, ctx = make(Turn(raise_exc=anthropic.APIConnectionError(request=REQ)))
    assert list(b.respond("pause", picture=_Sent())) == [OFFLINE_MSG]
    assert ctx.spotify.method_calls == []
    assert b.messages == []


def test_local_picture_goes_to_the_vision_model():
    vision = MagicMock()
    vision.see.return_value = "A fern, sir. It likes shade."
    b, claude, local, _ = make_local(ollama=vision)
    assert list(b.respond("what plant is this?", picture=_Sent())) == [
        "One moment, sir.", "A fern, sir.", "It likes shade."]
    assert local.requests == [] and claude.requests == []
    assert vision.see.call_args.args[0] == "qwen2.5vl:7b"
    assert vision.see.call_args.args[2] == "what plant is this?"
    assert [m["role"] for m in b.messages] == ["user", "assistant"]
    assert all(isinstance(m["content"], str) for m in b.messages)
    assert b.messages[0]["content"].endswith("what plant is this?") and "picture" in b.messages[0]["content"]
    assert b.messages[1]["content"] == "A fern, sir. It likes shade."


def test_picture_turns_trim_like_others(monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 200)
    b, _, _ = make(*[Turn(["Yes, sir. " + "x" * 300]) for _ in range(6)])
    for _ in range(6):
        list(b.respond("and this?", picture=_Sent()))
    assert 2 <= len(b.messages) < 12 and b.messages[0]["role"] == "user"


def test_local_picture_turn_cancelled_leaves_no_history():
    stop = __import__("threading").Event()
    vision = MagicMock()

    def see(*args):
        stop.set()  # the user moved on while the vision model was loading
        return "A fern, sir."
    vision.see.side_effect = see
    b, _, _, _ = make_local(ollama=vision)
    assert list(b.respond("what plant is this?", stop=stop, picture=_Sent())) == ["One moment, sir."]
    assert b.messages == []


@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA])
def test_persona_builds_curved_shapes_by_loft(persona):
    # live 2026-12-10: a rowboat from a picture came out as a pentagon extruded and shelled
    assert ("- Curved or tapering shapes (a boat hull, a bottle, a handle) are never an outline extruded: make "
            "planes along the length, sketch a cross-section on each (an outline with arcs, or a spline), loft them "
            "in order, then shell. An open-topped shape's sections end in a straight line across the top (an "
            "outline from one rim down through the bottom and up to the other closes itself with it), so the loft "
            "has a top face to open; a closed spline has none.") in persona


def test_only_claude_looks_at_the_part():
    from jarvis.brain import LOCAL_TOOLS
    assert "cad_view" not in {t["name"] for t in LOCAL_TOOLS} and "cad_view" not in LOCAL_PERSONA
    assert ("- To build from a picture the user sent, name in your plan what in it sets the shape (the ends, the "
            "cross-section, how the top edge rises) and build those: the picture is gone by the time you build. "
            "After building a whole object, call cad_view and compare it with what the user asked for, or with what "
            "you saw in their picture; if it looks wrong, say what differs and offer to fix it.") in PERSONA


def test_claude_looks_at_the_part_and_the_picture_isnt_kept():
    b, client, ctx = make(Turn(content=[tool_use("cad_view", {})], stop_reason="tool_use"),
                          Turn(["The bow should rise more, sir."]))
    ctx.cad = MagicMock()
    ctx.cad.run.return_value = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                             "data": "QUJD"}}, {"type": "text", "text": "The part."}]
    assert say(b, "Does it look like the boat?") == ["The bow should rise more, sir."]
    ctx.cad.run.assert_called_once_with("cad_view", {})
    assert len(_images(client.requests[1]["messages"])) == 1
    assert _images(b.messages) == []


def test_brain_does_not_re_export_the_persona_names_it_no_longer_reads():
    import jarvis.brain as brain_module
    assert not hasattr(brain_module, "NO_RECORD") and not hasattr(brain_module, "PROJECT_SECTION")


# --- the unrestricted local model -----------------------------------------------------------
def test_unrestricted_phrases_go_to_their_hook_without_any_model_call():
    b, claude, _ = make(Turn(raise_exc=conn_error()))
    assert say(b, "go unrestricted") == ["I can't switch brains right now, sir."]
    b.on_unrestricted = MagicMock(return_value="Unrestricted local mode, sir.")
    assert say(b, "Jarvis, go unrestricted.") == ["Unrestricted local mode, sir."]
    b.on_unrestricted.assert_called_once_with(True)
    b.config = dataclasses.replace(b.config, unrestricted=True, brain_mode="api")
    b.on_unrestricted.reset_mock()
    say(b, "back to normal")  # on Claude it is about something else
    b.on_unrestricted.assert_not_called()
    claude.requests.clear()
    b.messages.clear()
    b.config = dataclasses.replace(b.config, brain_mode="local")
    say(b, "back to normal")
    b.on_unrestricted.assert_called_with(False)
    assert claude.requests == [] and b.messages == []


def test_warm_up_after_a_switch_waits_for_the_turn_that_asked():
    b, _, _ = make()
    warmed = threading.Event()
    b.warm_up = warmed.set
    with b._lock:  # the turn that says "Unrestricted local mode, sir."
        worker = b.warm_up_soon(after_turn=True)
        assert not warmed.wait(0.1)
    worker.join(5)
    assert warmed.is_set()
