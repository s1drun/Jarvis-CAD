"""A guide ("how do I make ...") is a full, ordered guide on the page; only its lead-in sentence is spoken.

The model writes one spoken sentence, a line with only [page], then the guide. Everything after the mark is page
text: shown with its line breaks, kept in the chat, never handed to the voice. Answers with no mark are as before."""
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn
from jarvis.brain import Brain
from jarvis.chats import Chats
from jarvis.config import Config
from jarvis.persona import LOCAL_PERSONA, PERSONA
from jarvis.sentences import PAGE_MARK, PageText, SentenceSplitter, shown
from jarvis.tools.registry import ToolContext

LEAD = "Here is how to make pancakes, sir; the full guide is on the page."
GUIDE = ("Pancakes (makes about 8)\n"
         "\n"
         "What you need\n"
         "- 200 g plain flour\n"
         "- 2 eggs\n"
         "- 400 ml milk\n"
         "\n"
         "Steps\n"
         "1. Whisk the flour, eggs and half the milk until smooth, about 1 minute.\n"
         "2. Whisk in the rest of the milk. Rest the batter for 20 minutes.\n"
         "3. Heat a 24 cm pan on medium heat and fry each pancake for 1 minute a side.\n"
         "\n"
         "Watch out for\n"
         "- A pan that is too hot: the first pancake burns before it sets.")
REPLY = f"{LEAD}\n{PAGE_MARK}\n{GUIDE}"


def chunks(text, size=7):
    """`text` as a model streams it: in small pieces that cut through words, the mark and line ends."""
    return [text[i:i + size] for i in range(0, len(text), size)]


def split(text, size=7):
    s = SentenceSplitter()
    out = [p for c in chunks(text, size) for p in s.feed(c)]
    return out + s.flush()


def spoken(parts):
    return [p for p in parts if not isinstance(p, PageText)]


def answer(parts):
    """`parts` without the "One moment, sir." a local guide request starts with."""
    from jarvis.brain import SEARCH_FILLER

    return [p for p in parts if p != SEARCH_FILLER]


# --- the splitter ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", [1, 3, 7, 50, 10_000])
def test_text_after_the_mark_is_page_text_with_its_lines(size):
    parts = split(REPLY, size)
    assert spoken(parts) == [LEAD]
    assert all(isinstance(p, PageText) for p in parts[1:])
    assert "".join(parts[1:]) == GUIDE
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}"


def test_an_answer_with_no_mark_is_spoken_as_before():
    parts = split("It is about four degrees, sir. Rain is coming at five.")
    assert parts == ["It is about four degrees, sir.", "Rain is coming at five."]
    assert not any(isinstance(p, PageText) for p in parts)
    assert shown(parts) == "It is about four degrees, sir. Rain is coming at five."


def test_the_mark_is_never_spoken_or_shown_however_it_is_written():
    for mark in ("[page]", "[PAGE]", "[Page]:", "**[page]**", "  [page]  "):
        parts = split(f"Here you are, sir.\n{mark}\nWhat you need\n- a pan")
        assert spoken(parts) == ["Here you are, sir."], mark
        assert shown(parts) == "Here you are, sir.\n\nWhat you need\n- a pan", mark


def test_the_mark_on_the_same_line_as_the_sentence():
    parts = split("Here you are, sir. [page]\nSteps\n1. Whisk the eggs.")
    assert spoken(parts) == ["Here you are, sir."]
    assert shown(parts) == "Here you are, sir.\n\nSteps\n1. Whisk the eggs."


def test_markdown_signs_in_the_guide_are_taken_out_and_blank_lines_kept_single():
    parts = split("Here you are, sir.\n[page]\n\n\n## What you need\n* **200 g** `flour`\n\n\n\n### Steps\n"
                  "1. **Whisk** it.\n")
    assert shown(parts) == "Here you are, sir.\n\nWhat you need\n- 200 g flour\n\nSteps\n1. Whisk it."


def test_a_guide_with_no_sentence_before_it_is_still_page_text():
    parts = split("[page]\nSteps\n1. Whisk the eggs.")
    assert spoken(parts) == []
    assert shown(parts) == "Steps\n1. Whisk the eggs."


def test_the_kept_text_has_the_mark_so_the_model_reads_its_own_format_back():
    parts = split(REPLY)
    assert shown(parts, mark=True) == REPLY
    assert shown(["Four, sir."], mark=True) == "Four, sir."


def test_words_after_a_guide_in_a_later_reply_start_a_new_paragraph():
    parts = split(REPLY) + ["Shall I set a timer, sir?"]
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}\n\nShall I set a timer, sir?"


# --- what both models are told -----------------------------------------------------------------------------------

@pytest.mark.parametrize("persona", [PERSONA, LOCAL_PERSONA], ids=["claude", "local"])
def test_both_personas_ask_for_a_full_guide_on_the_page(persona):
    rule = next(line for line in persona.splitlines() if line.startswith("- A guide"))
    assert PAGE_MARK in rule
    for word in ("What you need", "numbered steps", "Watch out for", "amounts", "not read aloud"):
        assert word in rule, word
    # everyday questions stay short: the short-answer rule is still the first one, and the guide rule says so too
    assert "- Answer in one short sentence, two at most." in persona
    assert persona.index("- Answer in one short sentence") < persona.index("- A guide")
    assert "quick fact" in rule


# --- the brain, both modes ---------------------------------------------------------------------------------------

def claude_brain(*turns):
    client = FakeClient(*turns)
    ctx = ToolContext(spotify=MagicMock(), config=Config(home_city="Tallinn"))
    return Brain(client, ctx.config, ctx, clock=lambda: 0.0), client


def local_brain(*turns):
    claude, local = FakeClient(), FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode="local", local_engine="llama",
                    llama_server=r"C:\llama\llama-server.exe")
    ctx = ToolContext(spotify=MagicMock(), config=config)
    b = Brain(claude, config, ctx, clock=lambda: 0.0, local_client=local)
    assert claude.requests == []
    return b, local


@pytest.mark.parametrize("make", [claude_brain, local_brain], ids=["claude", "local"])
def test_a_guide_comes_out_as_one_spoken_sentence_and_the_guide_for_the_page(make):
    b, client = make(Turn(chunks(REPLY)))
    parts = answer(list(b.respond("how do I make pancakes")))  # the local filler aside
    assert " ".join(spoken(parts)) == LEAD  # the voice may start at the first clause: still the one sentence
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}"
    assert "- A guide" in client.requests[0]["system"][0]["text"]


@pytest.mark.parametrize("make", [claude_brain, local_brain], ids=["claude", "local"])
def test_a_short_question_still_gets_a_short_spoken_answer(make):
    b, _ = make(Turn(["Six minutes for a soft yolk, sir."]))
    parts = list(b.respond("how long do I boil an egg"))
    assert parts == ["Six minutes for a soft yolk, sir."]
    assert not any(isinstance(p, PageText) for p in parts)


@pytest.mark.parametrize("make", [claude_brain, local_brain], ids=["claude", "local"])
def test_the_model_reads_its_guide_back_whole_at_the_next_turn(make):
    b, client = make(Turn(chunks(REPLY)), Turn(["Twenty minutes, sir."]))
    list(b.respond("how do I make pancakes"))
    assert list(b.respond("how long does the batter rest?")) == ["Twenty minutes, sir."]
    earlier = client.requests[1]["messages"][1]["content"]
    text = earlier if isinstance(earlier, str) else "".join(getattr(blk, "text", "") for blk in earlier)
    assert "Rest the batter for 20 minutes." in text and PAGE_MARK in text


@pytest.mark.parametrize("mode", ["api", "local"])
def test_the_chat_keeps_the_whole_guide_and_a_restart_reads_it_back(tmp_path, mode):
    chats = Chats(tmp_path)

    def brain(*turns):
        client = FakeClient(*turns)
        config = Config(home_city="Tallinn", brain_mode=mode, local_engine="llama",
                        llama_server=r"C:\llama\llama-server.exe")
        ctx = ToolContext(spotify=MagicMock(), config=config, chats=chats)
        return Brain(FakeClient() if mode == "local" else client, config, ctx, clock=lambda: 0.0,
                     local_client=client if mode == "local" else None, spawn=lambda job: job()), client

    b, _ = brain(Turn(chunks(REPLY)))
    chats.before_user("how do I make pancakes")
    list(b.respond("how do I make pancakes"))
    kept = chats.exchanges(chats.current().id)[-1]["jarvis"]
    assert kept == REPLY  # the spoken sentence, the mark, the guide line by line

    b2, client2 = brain(Turn(["Twenty minutes, sir."]))
    chats.before_user("how long does the batter rest?")
    list(b2.respond("how long does the batter rest?"))
    assert client2.requests[0]["messages"][1]["content"] == REPLY


def test_a_guide_after_a_web_search_keeps_the_filler_out_of_the_chat(tmp_path):
    chats = Chats(tmp_path)
    client = FakeClient(Turn(chunks(REPLY), search=True))
    config = Config(home_city="Tallinn")
    ctx = ToolContext(spotify=MagicMock(), config=config, chats=chats)
    b = Brain(client, config, ctx, clock=lambda: 0.0, spawn=lambda job: job())
    chats.before_user("how do I make pancakes")
    parts = list(b.respond("how do I make pancakes"))
    assert shown(parts).endswith(GUIDE)
    assert chats.exchanges(chats.current().id)[-1]["jarvis"] == REPLY


# --- by voice: the lead-in is spoken, the guide is only shown ------------------------------------------------------

def guide_parts():
    return split(REPLY)


def test_by_voice_only_the_lead_in_is_spoken_and_the_page_gets_the_whole_guide():
    from test_assistant import FakeBrain, finish, make

    a, _, _, _ = make(brain=FakeBrain(guide_parts()))
    a.hub = MagicMock()
    a.hub.reply.return_value = "r1"
    a.on_wake()
    a.run_turn()
    finish(a)
    assert a.speaker.spoken == [LEAD]
    assert not any(isinstance(s, PageText) for s in a.speaker.spoken)
    done = [c for c in a.hub.reply.call_args_list if c.kwargs.get("done")]
    assert len(done) == 1 and done[0].args[0] == f"{LEAD}\n\n{GUIDE}"
    growing = [c.args[0] for c in a.hub.reply.call_args_list if not c.kwargs.get("done")]
    assert growing[0] == LEAD and growing[-1] == f"{LEAD}\n\n{GUIDE}"  # the guide grows on the page as it is written


def test_by_voice_a_guide_stopped_part_way_shows_what_was_written_and_no_more():
    from test_assistant import FakeBrain, finish, make

    parts = guide_parts()

    class Stopping(FakeBrain):
        def respond(self, text, stop=None, result=None):
            for i, p in enumerate(parts):
                if i == 3:
                    stop.set()
                yield p

    a, _, _, _ = make(brain=Stopping())
    a.hub = MagicMock()
    a.hub.reply.return_value = "r1"
    a.on_wake()
    a.run_turn()
    finish(a)
    assert a.speaker.spoken == [LEAD]
    done = [c for c in a.hub.reply.call_args_list if c.kwargs.get("done")]
    assert done[-1].args[0] == shown(parts[:3])


# --- typed (the page and the phone): the whole guide as text -------------------------------------------------------

def test_a_typed_guide_is_shown_whole_and_nothing_is_spoken(tmp_path):
    from web.test_service import Brain as PageBrain, make

    svc, hub, _, _, speaker, _, assistant = make(tmp_path, brain=PageBrain(reply=guide_parts()))
    assistant.state = "idle"
    svc.ask("how do I make pancakes")
    assert hub.done.wait(2)
    replies = [c for c in hub.calls if c[0] == "reply"]
    assert replies[-1][1] == f"{LEAD}\n\n{GUIDE}" and replies[-1][3] is True
    assert replies[0][1] == LEAD
    speaker.speak.assert_not_called()


def test_a_typed_guide_stopped_part_way_is_finished_with_what_was_written(tmp_path):
    import threading

    from web.test_service import Brain as PageBrain, make

    parts, reached, go = guide_parts(), threading.Event(), threading.Event()

    class Slow(PageBrain):
        def respond(self, text, stop=None, result=None, picture=None):
            yield from parts[:3]
            reached.set()
            go.wait(2)
            yield from parts[3:]

    svc, hub, _, _, _, _, assistant = make(tmp_path, brain=Slow())
    assistant.state = "idle"
    assistant.stop_answer.return_value = False
    svc.ask("how do I make pancakes")
    assert reached.wait(2)
    assert svc.stop() is True
    go.set()
    done = [c for c in hub.calls if c[0] == "reply" and c[3] is True]
    assert done[-1][1] == shown(parts[:3])


# --- text mode (--text) --------------------------------------------------------------------------------------------

def test_text_mode_prints_the_guide_line_by_line():
    from jarvis.__main__ import run_text_mode

    class StubBrain:
        usage = None

        def respond(self, line):
            yield from guide_parts()

    out = []
    lines = iter(["how do I make pancakes"])

    def input_fn(prompt=""):
        try:
            return next(lines)
        except StopIteration:
            raise EOFError

    run_text_mode(StubBrain(), input_fn=input_fn, print_fn=out.append)
    assert out[0] == f"jarvis> {LEAD}"
    assert "\n".join(out[1:]) == GUIDE


def test_a_reply_that_ends_with_the_mark_says_its_sentence_and_never_the_mark():
    assert split("Here you are, sir.\n[page]") == ["Here you are, sir."]
    assert split("Here you are, sir. **[page]**") == ["Here you are, sir."]


# --- local mode: a guide with sizes in it is not taken for a part to build ---------------------------------------

GUIDE_ASKS = ["give me steps for building a simple wooden wall shelf, 80 centimetres wide",
              "how do I make a 3D printed phone stand",
              "How to build a 20 cm planter box?",
              "guide me through making a bracket 80 mm wide in SolidWorks",
              "walk me through designing a gearbox",
              "can you give me instructions for building a workbench 120 cm long",
              "what are the steps to make a cutting board 30 cm long",
              "Hey Jarvis, show me how to build a birdhouse 15 cm wide"]
PART_ASKS = ["make a bracket 80 mm wide", "build me a phone stand", "can you make a spacer 12 mm thick",
             "model a gear", "make it 5 mm thicker"]


@pytest.mark.parametrize("ask", GUIDE_ASKS)
def test_a_local_guide_request_is_answered_as_it_is_written_not_held_as_a_cad_turn(ask):
    from jarvis.brain import MAX_TOKENS, THINKING_OFF, _cad_request

    assert not _cad_request(ask)
    b, local = local_brain(Turn(chunks(REPLY)))
    parts = answer(list(b.respond(ask)))  # the local filler aside
    assert local.requests[0]["thinking"] == THINKING_OFF and local.requests[0]["max_tokens"] == MAX_TOKENS
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}"


@pytest.mark.parametrize("ask", PART_ASKS[:4])
def test_a_part_asked_for_is_still_a_cad_turn(ask):
    from jarvis.brain import _cad_request

    assert _cad_request(ask)


@pytest.mark.parametrize("ask", ["make a drill guide", "design a cable guide", "make a guide rail",
                                 "build a set of steps", "make it 5 mm thicker"])
def test_a_part_with_a_guide_word_in_its_name_is_still_a_cad_turn(ask):
    from jarvis.brain import _cad_request

    assert _cad_request(ask)


# --- found in review -----------------------------------------------------------------------------------------------

NEAR_MARKS = ["[ page ]", "[**page**]", "\\[page\\]", '"[page]"', "([page])", "<[page]>", "- [page]", "[page].",
              "[Page]", "---\n[page]", "***\n[page]\n---"]


@pytest.mark.parametrize("mark", NEAR_MARKS)
@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 10_000])
def test_a_mark_written_nearly_right_still_counts_and_nothing_of_it_is_spoken_or_shown(mark, size):
    parts = split(f"Here you are, sir.\n{mark}\nWhat you need\n- a pan\n", size)
    assert spoken(parts) == ["Here you are, sir."]
    assert shown(parts) == "Here you are, sir.\n\nWhat you need\n- a pan"


@pytest.mark.parametrize("closing", ["[page]", "[/page]", "**[/page]**", "[ /page ]"])
@pytest.mark.parametrize("size", [1, 4, 10_000])
def test_a_second_or_closing_mark_is_never_shown(closing, size):
    parts = split(f"Here you are, sir.\n[page]\nSteps\n1. Whisk the eggs.\n{closing}", size)
    assert shown(parts) == "Here you are, sir.\n\nSteps\n1. Whisk the eggs."
    parts = split(f"Here you are, sir.\n[page]\nSteps\n{closing}\n1. Whisk the eggs.\n", size)
    assert shown(parts) == "Here you are, sir.\n\nSteps\n1. Whisk the eggs."


def test_a_command_in_a_guide_is_kept_as_it_was_written():
    commands = ["python __main__.py", "export A__B=1", "#!/bin/bash", "#include <stdio.h>", "git log --oneline *",
                "pip install my_package", "ls *.py"]
    for command in commands:
        parts = split(f"Here you are, sir.\n[page]\nSteps\n1. Type this:\n{command}\n2. Press Enter.")
        assert shown(parts) == f"Here you are, sir.\n\nSteps\n1. Type this:\n{command}\n2. Press Enter.", command


def test_code_fences_and_inline_code_marks_go_and_the_command_stays():
    parts = split("Here you are, sir.\n[page]\nSteps\n1. Run `pip install requests` first.\n```bash\npython "
                  "__main__.py\n```\n2. **Wait** for it.\n### Watch out for\n* the wrong folder")
    assert shown(parts) == ("Here you are, sir.\n\nSteps\n1. Run pip install requests first.\npython __main__.py\n"
                            "2. Wait for it.\nWatch out for\n- the wrong folder")


@pytest.mark.parametrize("make", [claude_brain, local_brain], ids=["claude", "local"])
@pytest.mark.parametrize("cut", [REPLY.index("Steps"), REPLY.index("the flour"), REPLY.index("\n\nWatch")])
def test_a_guide_that_goes_on_after_a_pause_stays_page_text(make, cut):
    b, _ = make(Turn(chunks(REPLY[:cut]), stop_reason="pause_turn"), Turn(chunks(REPLY[cut:])))
    parts = answer(list(b.respond("how do I make pancakes")))  # the local filler aside
    assert " ".join(spoken(parts)) == LEAD
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}"


@pytest.mark.parametrize("make", [claude_brain, local_brain], ids=["claude", "local"])
def test_a_guide_with_no_sentence_before_it_gets_one_from_jarvis(make):
    from jarvis.brain import GUIDE_LEAD

    b, client = make(Turn(chunks(f"{PAGE_MARK}\n{GUIDE}")))
    parts = answer(list(b.respond("how do I make pancakes")))  # the local filler aside
    assert spoken(parts) == [GUIDE_LEAD]
    assert shown(parts) == f"{GUIDE_LEAD}\n\n{GUIDE}"


def test_a_guide_after_the_search_filler_still_gets_its_sentence():
    from jarvis.brain import GUIDE_LEAD, SEARCH_FILLER

    b, _ = claude_brain(Turn(chunks(f"{PAGE_MARK}\n{GUIDE}"), search=True))
    assert spoken(list(b.respond("how do I make pancakes"))) == [SEARCH_FILLER, GUIDE_LEAD]


def test_a_held_local_cad_turn_that_answers_with_a_guide_keeps_its_order_and_says_no_size():
    b, local = local_brain(Turn(chunks(REPLY)))
    parts = list(b.respond("make a bracket 80 mm wide"))  # a CAD turn: the reply is held until it is whole
    assert local.requests[0]["thinking"] != {"type": "disabled"}
    assert " ".join(spoken(parts)) == LEAD
    assert shown(parts) == f"{LEAD}\n\n{GUIDE}"


def test_checks_on_what_a_cad_turn_said_never_read_the_guide():
    from jarvis.brain import _said_words

    parts = split("It is built, sir.\n[page]\nBed 220 x 220 mm\n- Print it at full scale, flat side down.")
    assert _said_words(parts) == ["It is built, sir."]


def test_by_voice_a_guide_with_nothing_said_opens_no_follow_up_listening():
    from test_assistant import FakeBrain, finish, make

    heard = []
    a, _, sounds, _ = make(brain=FakeBrain(split(f"{PAGE_MARK}\n{GUIDE}")),
                           followup_recorder=lambda frames: heard.append(1))
    a.on_wake()
    a.run_turn()
    finish(a)
    assert a.speaker.spoken == [] and heard == []
    sounds.followup_tone.assert_not_called()


def test_text_mode_prints_a_sentence_after_a_guide_after_its_last_line():
    from jarvis.__main__ import run_text_mode

    class StubBrain:
        usage = None

        def respond(self, line):
            yield from split("Here you are, sir.\n[page]\nSteps\n1. Whisk the eggs.")
            yield "Shall I set a timer, sir?"

    out = []
    lines = iter(["how do I make an omelette"])

    def input_fn(prompt=""):
        try:
            return next(lines)
        except StopIteration:
            raise EOFError

    run_text_mode(StubBrain(), input_fn=input_fn, print_fn=out.append)
    assert out == ["jarvis> Here you are, sir.", "Steps", "1. Whisk the eggs.", "jarvis> Shall I set a timer, sir?"]


def test_the_search_of_old_chats_never_shows_the_mark(tmp_path):
    chats = Chats(tmp_path)
    chats.before_user("how do I make pancakes")
    chat = chats.current().id
    chats.add_exchange(chat, "how do I make pancakes", REPLY)
    hits = chats.search("pancakes (makes")
    assert hits and "[page]" not in hits[0]["snippet"]
    assert chats.search("[page]") == []


# --- local mode thinks for a while before a guide's first word (live 2026-12-29: 17 to 24 s): the filler first -----

def test_a_local_guide_request_gets_the_filler_before_the_model_is_asked():
    from jarvis.brain import SEARCH_FILLER

    b, local = local_brain(Turn(chunks(REPLY)))
    turn = b.respond("how do I make pancakes")
    assert next(turn) == SEARCH_FILLER and local.requests == []  # said at once, before the model's first word
    parts = [SEARCH_FILLER] + list(turn)
    assert spoken(parts) == [SEARCH_FILLER, LEAD]  # after the filler the sentence is said whole
    assert shown(parts) == f"{SEARCH_FILLER} {LEAD}\n\n{GUIDE}"


def test_the_filler_is_not_kept_in_the_chat_and_is_no_lead_in(tmp_path):
    from jarvis.brain import GUIDE_LEAD, SEARCH_FILLER

    b, _ = local_brain(Turn(chunks(f"{PAGE_MARK}\n{GUIDE}")))
    assert spoken(list(b.respond("how do I make pancakes"))) == [SEARCH_FILLER, GUIDE_LEAD]


def test_no_filler_for_a_short_local_question_or_for_a_guide_from_claude():
    from jarvis.brain import SEARCH_FILLER

    b, _ = local_brain(Turn(["Six minutes, sir."]))
    assert list(b.respond("how long do I boil an egg")) == ["Six minutes, sir."]
    b, _ = claude_brain(Turn(chunks(REPLY)))
    assert SEARCH_FILLER not in list(b.respond("how do I make pancakes"))
