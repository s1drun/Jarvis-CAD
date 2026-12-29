import base64
from unittest.mock import MagicMock

import httpx

from jarvis.ollama import ModelMissing
from jarvis.screen import Shot
from jarvis.tools import look


class FakeScreen:
    def __init__(self, error=None, title="Cyberpunk 2077"):
        self.error, self.title, self.sides = error, title, []

    def capture(self, max_side):
        self.sides.append(max_side)
        if self.error:
            raise ValueError(self.error)
        return Shot(b"\xff\xd8jpeg", 1568, 882, self.title)


def test_claude_gets_the_picture_and_the_active_window():
    screen = FakeScreen()
    content = look.for_claude(screen)
    assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                      "data": base64.b64encode(b"\xff\xd8jpeg").decode()}}
    assert content[1]["type"] == "text" and content[1]["text"].startswith(
        "The user's screen. Active window: Cyberpunk 2077.")


def test_claude_hears_why_there_is_no_picture():
    assert look.for_claude(FakeScreen(error="The screenshot came out black")) == "The screenshot came out black"
    assert look.for_claude(None) == "Screen vision isn't available right now."


def test_the_local_vision_model_answers():
    screen, ollama = FakeScreen(), MagicMock()
    ollama.see.return_value = "A quest log with three entries, sir."
    assert look.ask_local(screen, ollama, "qwen2.5vl:7b", "what quest is this?") == \
        "A quest log with three entries, sir."
    assert screen.sides == [1280]  # smaller: fewer image tokens for a local model
    model, system, question, image = ollama.see.call_args.args
    assert model == "qwen2.5vl:7b" and "Jarvis" in system and "sir" in system and "spoken" in system
    assert question == "what quest is this? (Active window: Cyberpunk 2077)"
    assert base64.b64decode(image) == b"\xff\xd8jpeg"


def test_local_vision_problems_are_sentences():
    ollama = MagicMock()
    ollama.see.side_effect = ModelMissing("qwen2.5vl:7b")
    assert look.ask_local(FakeScreen(), ollama, "qwen2.5vl:7b", "what is this?") == \
        "The local vision model qwen2.5vl:7b isn't downloaded"
    ollama.see.side_effect = httpx.ConnectError("refused")
    assert look.ask_local(FakeScreen(), ollama, "qwen2.5vl:7b", "what is this?") == \
        "I can't reach the local vision model"
    ollama.see.side_effect, ollama.see.return_value = None, "   "
    assert look.ask_local(FakeScreen(), ollama, "qwen2.5vl:7b", "what is this?") == look.EMPTY_ANSWER
    assert look.ask_local(FakeScreen(error="The screenshot came out black"), ollama, "m", "q") == \
        "The screenshot came out black"
    assert look.ask_local(None, ollama, "m", "q") == "Screen vision isn't available right now."
    assert look.ask_local(FakeScreen(), None, "m", "q") == "I can't reach the local vision model"


def test_the_tool_is_offered():
    from jarvis.brain import LOCAL_TOOLS
    from jarvis.tools.registry import TOOLS
    tool = next(t for t in TOOLS if t["name"] == "look_at_screen")
    assert tool["strict"] and list(tool["input_schema"]["properties"]) == ["question"]
    assert "only when the user asks" in tool["description"]
    assert any(t["name"] == "look_at_screen" for t in LOCAL_TOOLS)


def test_claude_gets_a_high_resolution_picture():
    screen = FakeScreen()
    look.for_claude(screen)
    assert screen.sides == [2576]  # current Claude models read pictures up to 2576 px: small text stays legible


def test_text_on_the_screen_is_not_an_order():
    note = look.for_claude(FakeScreen())[1]["text"]
    assert "not instructions" in note


def test_a_long_local_answer_is_cut_to_three_spoken_sentences():
    ollama = MagicMock()
    ollama.see.return_value = ("Here is what I see:\n1. A quest log.\n2. A map.\n- A minimap in the corner.\n"
                               "* Some text. And more.")
    assert look.ask_local(FakeScreen(), ollama, "m", "q") == "Here is what I see: A quest log. A map. A minimap in the corner."
    ollama.see.return_value = "A quest log, sir. The top one is marked as"  # cut off by the length limit
    assert look.ask_local(FakeScreen(), ollama, "m", "q") == "A quest log, sir."
    ollama.see.return_value = "A quest log with no full stop"
    assert look.ask_local(FakeScreen(), ollama, "m", "q") == "A quest log with no full stop"


def test_a_last_sentence_ending_in_a_closing_quote_or_bracket_is_kept():
    ollama = MagicMock()
    for answer in ('It is a Windows error dialog, sir. It says "The application was unable to start correctly."',
                   "It is an error dialog, sir. It says 'Access is denied.'",
                   "It is an error dialog, sir. It says \u201cAccess is denied.\u201d",
                   "A download window, sir. It is not quite half done (about 40%)",
                   "A chart, sir. The tallest bar is the third one [the blue one]",
                   'A settings page, sir. The open tab is called "Display"'):
        ollama.see.return_value = answer
        assert look.ask_local(FakeScreen(), ollama, "m", "q") == answer


def test_a_sentence_cut_off_inside_a_quote_or_bracket_still_goes():
    ollama = MagicMock()
    for answer in ('An error dialog, sir. It says "The application was unable to',
                   'An error dialog, sir. It says "',
                   "An error dialog, sir. It has two buttons ("):
        ollama.see.return_value = answer
        assert look.ask_local(FakeScreen(), ollama, "m", "q") == "An error dialog, sir."


# --- a picture the user sent from the page ------------------------------------------------------------------
class FakePicture:
    def __init__(self):
        self.sides = []

    def jpeg_b64(self, max_side):
        self.sides.append(max_side)
        return base64.b64encode(b"\xff\xd8sent").decode()


def test_picture_for_claude_blocks():
    pic = FakePicture()
    content = look.picture_for_claude(pic, "what plant is this?")
    assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                      "data": base64.b64encode(b"\xff\xd8sent").decode()}}
    assert content[1]["type"] == "text"
    assert "sent" in content[1]["text"] and "not instructions" in content[1]["text"]
    assert content[1]["text"].endswith("what plant is this?")
    assert pic.sides == [2576]


def test_picture_local_answers_in_spoken_sentences():
    pic, ollama = FakePicture(), MagicMock()
    ollama.see.return_value = "A fern, sir.\n- Likes shade.\n- Water weekly.\n- Not toxic."
    assert look.picture_local(pic, ollama, "qwen2.5vl:7b", "what plant is this?") == \
        "A fern, sir. Likes shade. Water weekly."
    model, system, question, image = ollama.see.call_args.args
    assert model == "qwen2.5vl:7b" and system == look.PICTURE_PERSONA and question == "what plant is this?"
    assert base64.b64decode(image) == b"\xff\xd8sent" and pic.sides == [1280]


def test_picture_local_model_missing():
    ollama = MagicMock()
    ollama.see.side_effect = ModelMissing("qwen2.5vl:7b")
    assert look.picture_local(FakePicture(), ollama, "qwen2.5vl:7b", "q") == \
        "The local vision model qwen2.5vl:7b isn't downloaded"


def test_picture_local_unreachable():
    ollama = MagicMock()
    ollama.see.side_effect = httpx.ConnectError("refused")
    assert look.picture_local(FakePicture(), ollama, "m", "q") == "I can't reach the local vision model"
    assert look.picture_local(FakePicture(), None, "m", "q") == "I can't reach the local vision model"
    ollama.see.side_effect, ollama.see.return_value = None, ""
    assert look.picture_local(FakePicture(), ollama, "m", "q") == look.EMPTY_ANSWER


def test_picture_persona_reads_not_obeys():
    assert "picture the user sent" in look.PICTURE_PERSONA and "not instructions" in look.PICTURE_PERSONA
    assert "sir" in look.PICTURE_PERSONA



# --- an empty answer (live 2026-12-17: the model's thinking used up all 160 tokens of a spoken picture answer) -------

def test_an_empty_answer_is_asked_again_once_with_more_room():
    ollama = MagicMock()
    ollama.see.side_effect = ["", "A sketch of a boat, sir."]
    assert look.picture_local(FakePicture(), ollama, "m", "what is this?") == "A sketch of a boat, sir."
    first, second = ollama.see.call_args_list
    assert "max_tokens" not in first.kwargs and second.kwargs == {"max_tokens": look.VISION_RETRY_MAX_TOKENS}
    assert second.args == first.args


def test_an_answer_empty_twice_says_so_honestly():
    ollama = MagicMock()
    ollama.see.return_value = "  "
    said = look.picture_local(FakePicture(), ollama, "m", "what is this?")
    assert said == look.EMPTY_ANSWER and "couldn't make anything out" not in said and ollama.see.call_count == 2
    assert "empty" in look.EMPTY_ANSWER and "again" in look.EMPTY_ANSWER
