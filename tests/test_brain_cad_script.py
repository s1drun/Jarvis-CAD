"""The brain and cad_script: local mode only, thinking on for CAD turns, the repair cap and the honest-failure line."""

from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.brain import (CAD_UNFINISHED_MSG, LOCAL_TOOLS, MAX_TOKENS, MAX_TOKENS_CAD_LOCAL, THINKING_CAD, Brain,
                          PERSONA, LOCAL_PERSONA)
from jarvis.config import Config
from jarvis.tools.cad_script import MAX_SCRIPT_RUNS
from jarvis.tools.outcome import Changed
from jarvis.tools.registry import TOOLS, ToolContext

LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")
ASK = "Make a plate 80 by 50 mm, 5 mm thick, with four 5 mm holes 8 mm from the corners."
ARGS = {"name": "Plate", "script": "import cadquery as cq\nresult = cq.Workplane().box(80, 50, 5)",
        "size_mm": [80, 50, 5]}
BUILT = Changed("Built Plate: 80 x 50 x 5 mm, one solid. Saved as STEP and STL in C:\\parts\\Plate.")


def failed(n):
    return f"The script stopped with a NameError. Run {n} of {MAX_SCRIPT_RUNS}.\nThe error:\nNameError: x"


def brain(*turns, replies=(), mode="llama"):
    """A local (llama-server) or Claude brain whose cad.script answers `replies` in order; the calls are kept."""
    config = Config(home_city="Tallinn", **({} if mode == "api" else {"brain_mode": "local", **LLAMA}))
    ctx = ToolContext(spotify=MagicMock(), config=config)
    ctx.cad = MagicMock()
    answers = list(replies)
    ctx.cad.script.side_effect = lambda args, failed_before, **kw: answers.pop(0)
    asked = FakeClient(*turns)
    if mode == "api":
        return Brain(asked, config, ctx, clock=lambda: 0.0), asked, ctx
    return Brain(FakeClient(), config, ctx, clock=lambda: 0.0, local_client=asked), asked, ctx


def call(i=0):
    return Turn(content=[tool_use("cad_script", ARGS, id=f"s{i}")], stop_reason="tool_use")


def _thinking():
    return NS(type="thinking", thinking="the plate is 80 by 50", signature="")


# --- the tool lists --------------------------------------------------------------------------------------------------

def test_cad_script_is_offered_to_the_local_model_only():
    assert "cad_script" in {t["name"] for t in LOCAL_TOOLS}
    assert "cad_script" not in {t["name"] for t in TOOLS}
    b, asked, _ = brain(Turn(["Hello, sir."]), mode="api")
    list(b.respond("hello"))
    assert "cad_script" not in {t.get("name") for t in asked.requests[0]["tools"]}


def test_the_local_persona_sends_new_parts_to_cad_script_and_claudes_is_unchanged():
    assert "cad_script" in LOCAL_PERSONA and "cad_script" not in PERSONA


# --- thinking -------------------------------------------------------------------------------------------------------

def test_a_local_part_request_runs_with_thinking_on_and_room_for_a_script():
    b, asked, _ = brain(call(), Turn(["Built it, sir."]), replies=[BUILT])
    assert list(b.respond(ASK)) == ["Built it, sir."]
    for req in asked.requests:
        assert req["thinking"] == THINKING_CAD and req["max_tokens"] == MAX_TOKENS_CAD_LOCAL
    assert THINKING_CAD["type"] == "enabled" and THINKING_CAD["budget_tokens"] >= 8192
    assert MAX_TOKENS_CAD_LOCAL > THINKING_CAD["budget_tokens"] + 2000


@pytest.mark.parametrize("text", ["What's the weather tomorrow?", "What is a good name for a cat?"])
def test_other_local_turns_keep_thinking_off(text):
    b, asked, _ = brain(Turn(["Fine, sir."]))
    list(b.respond(text))
    assert asked.requests[0]["thinking"] == {"type": "disabled"} and asked.requests[0]["max_tokens"] == MAX_TOKENS


@pytest.mark.parametrize("text", ["A spacer 20 mm across", "make it 3.5 millimetres thicker", "open solidworks",
                                  "something I can 3D print for my desk", "a box 10 cm wide"])
def test_cad_words_or_sizes_make_a_cad_turn(text):
    b, asked, _ = brain(Turn(["Fine, sir."]))
    list(b.respond(text))
    assert asked.requests[0]["thinking"] == THINKING_CAD


def test_a_script_written_without_thinking_is_dropped_and_asked_again_with_thinking():
    b, asked, ctx = brain(call(0), call(1), Turn(["Built the hook, sir."]), replies=[BUILT])
    said = list(b.respond("I need a little wall hook"))  # no size and no making verb: not known to be CAD
    assert said == ["One moment, sir.", "Built the hook, sir."]  # thinking takes a while
    assert asked.requests[0]["thinking"] == {"type": "disabled"}
    assert asked.requests[1]["thinking"] == THINKING_CAD
    assert ctx.cad.script.call_count == 1  # the script written without thinking never ran
    assert all("s0" not in str(m) for m in b.messages)  # nor is it kept


def test_claude_mode_is_left_as_it_was():
    b, asked, _ = brain(Turn(["Plan: a plate, sir. Shall I build it?"]), mode="api")
    list(b.respond(ASK))
    assert "thinking" not in asked.requests[0]


# --- the repair cap and the honest line ------------------------------------------------------------------------------

def test_failed_runs_are_counted_and_passed_to_the_tool_and_a_success_ends_well():
    b, asked, ctx = brain(call(0), call(1), Turn(["Built the plate, sir."]), replies=[failed(1), BUILT])
    assert list(b.respond(ASK)) == ["Built the plate, sir."]
    assert [c.args[1] for c in ctx.cad.script.call_args_list] == [0, 1]


def test_the_last_allowed_run_failing_ends_the_turn_with_the_honest_line():
    turns = [call(i) for i in range(MAX_SCRIPT_RUNS)] + [Turn(["It is built, sir."])]
    b, asked, ctx = brain(*turns, replies=[failed(i + 1) for i in range(MAX_SCRIPT_RUNS)])
    said = list(b.respond(ASK))
    line = CAD_UNFINISHED_MSG.format(reason="the script stopped with a NameError")
    assert said == [line]
    assert ctx.cad.script.call_count == MAX_SCRIPT_RUNS
    assert len(asked.requests) == MAX_SCRIPT_RUNS  # the model isn't asked again after the last run
    assert b.messages[-1] == {"role": "assistant", "content": line}


def test_giving_up_after_a_failed_run_still_gets_the_honest_line():
    b, _, _ = brain(call(0), Turn(["Here is your plate, sir."]), replies=[failed(1)])
    said = list(b.respond(ASK))
    assert said == ["Here is your plate, sir.",
                    CAD_UNFINISHED_MSG.format(reason="the script stopped with a NameError")]


def test_a_wrong_size_is_the_reason_said():
    wrong = f"The part measured 80 x 50 x 8 mm, not 80 x 50 x 5. Run 1 of {MAX_SCRIPT_RUNS}. Fix the script."
    b, _, _ = brain(call(0), Turn(["Done, sir."]), replies=[wrong])
    assert list(b.respond(ASK))[-1] == CAD_UNFINISHED_MSG.format(reason="the part measured 80 x 50 x 8 mm, not 80 x 50 x 5")


def test_a_missing_cadquery_ends_the_turn_at_once():
    from jarvis.tools.cad_script import CADQUERY_MISSING
    b, asked, ctx = brain(call(0), Turn(["Trying again, sir."]),
                          replies=[f"{CADQUERY_MISSING} The CadQuery Python isn't there. Tell the user; don't try again."])
    said = list(b.respond(ASK))
    assert said == [CAD_UNFINISHED_MSG.format(reason="I can't run CadQuery scripts on this PC")]
    assert len(asked.requests) == 1


def test_a_second_part_after_a_success_gets_its_own_runs():
    turns = [call(0), call(1)] + [call(i + 2) for i in range(MAX_SCRIPT_RUNS - 1)] + [Turn(["Two parts, sir."])]
    replies = [failed(1), BUILT] + [failed(i + 1) for i in range(MAX_SCRIPT_RUNS - 1)] + [BUILT]
    b, _, ctx = brain(*turns[:-1], call(9), turns[-1], replies=replies)
    assert list(b.respond("make a plate 80 mm and a lid 80 mm")) == ["Two parts, sir."]
    assert [c.args[1] for c in ctx.cad.script.call_args_list] == [0, 1, 0, 1, 2, 3]


def test_a_script_that_came_with_thinking_runs_at_once_even_in_a_turn_without_sizes():
    # llama-server thinks even when asked not to (live 2026-12-17: thinking "disabled" still gave a thinking block):
    # a script written after thinking isn't thrown away
    thought = Turn(content=[_thinking(), tool_use("cad_script", ARGS, id="s0")], stop_reason="tool_use")
    b, asked, ctx = brain(thought, Turn(["Built the hook, sir."]), replies=[BUILT])
    assert list(b.respond("I need a little wall hook")) == ["Built the hook, sir."]
    assert ctx.cad.script.call_count == 1 and len(asked.requests) == 2
    assert asked.requests[1]["thinking"] == THINKING_CAD  # a CAD tool ran: the rest of the turn has room to think


def test_the_honest_line_says_where_the_closest_attempt_is():
    from jarvis.brain import CAD_CLOSEST_MSG
    from jarvis.tools.cad_script import CLOSEST_KEPT
    kept = (f"The part measured 3000 x 1205 x 450 mm, not 3000 x 1200 x 450. Run 4 of {MAX_SCRIPT_RUNS}. That was the "
            f"last run. {CLOSEST_KEPT}C:\\data\\cad_parts\\Boat - not accepted.\nMeasured on your part: ...")
    turns = [call(i) for i in range(MAX_SCRIPT_RUNS)]
    b, _, _ = brain(*turns, replies=[failed(1), failed(2), failed(3), kept])
    line = CAD_UNFINISHED_MSG.format(reason="the part measured 3000 x 1205 x 450 mm, not 3000 x 1200 x 450") \
        + CAD_CLOSEST_MSG.format(name="Boat - not accepted")
    assert list(b.respond(ASK)) == [line]
    assert "CAD parts folder" in line


# --- only the final answer is spoken once cad_script has run (live 2026-12-17: every repair's narration was said) ---
from fakes import text_block  # noqa: E402


def talk_and_call(words, i):
    return Turn([words], content=[text_block(words), tool_use("cad_script", ARGS, id=f"t{i}")], stop_reason="tool_use")


def test_narration_between_cad_script_runs_is_not_spoken_but_kept():
    b, _, _ = brain(talk_and_call("Building the plate now, sir.", 0),
                    talk_and_call("The size was off, so I am fixing the script.", 1),
                    Turn(["Built the plate, sir."]), replies=[failed(1), BUILT])
    said = list(b.respond(ASK))
    # a local CAD turn holds speech from its start (live 2026-12-17: "I'll take the proportions from your drawing..."
    # was spoken before the build): only the filler and the final answer are heard
    assert said == ["One moment, sir.", "Built the plate, sir."]
    kept = " ".join(str(getattr(x, "text", "")) for m in b.messages if m["role"] == "assistant"
                    for x in (m["content"] if isinstance(m["content"], list) else []))
    assert "fixing the script" in kept  # still in the history


def test_narration_between_cad_build_steps_is_spoken_as_before():
    from jarvis.tools.outcome import Changed as Ch
    config_turns = [Turn(["Making the hole now."], content=[text_block("Making the hole now."),
                                                             tool_use("cad_build", {"action": "hole"}, id="a")],
                         stop_reason="tool_use"),
                    Turn(["Now the fillet."], content=[text_block("Now the fillet."),
                                                        tool_use("cad_build", {"action": "fillet"}, id="b")],
                         stop_reason="tool_use"),
                    Turn(["Both done, sir."])]
    b, _, ctx = brain(*config_turns)
    ctx.cad.run.side_effect = lambda name, args: Ch("Done, sir.")
    assert list(b.respond("add a 5 mm hole and round the edges")) == ["Making the hole now.", "Now the fillet.",
                                                                        "Both done, sir."]


# --- a part asked for with no size is a CAD turn too (live 2026-12-17: "make an airplane" ran out of tokens) -------

@pytest.mark.parametrize("text", ["make an airplane", "Build me a phone stand", "model a gear", "Jarvis, design a hook",
                                  "could you 3D print a cable clip", "please make a box for my screws",
                                  "create a bracket for the shelf", "make a phone stand"])
def test_a_request_to_make_a_thing_is_a_cad_turn_without_a_size(text):
    b, asked, _ = brain(Turn(["Fine, sir."]))
    list(b.respond(text))
    assert asked.requests[0]["thinking"] == THINKING_CAD and asked.requests[0]["max_tokens"] == MAX_TOKENS_CAD_LOCAL


@pytest.mark.parametrize("text", ["make a reminder to call mum", "make a playlist of rock songs", "make me a coffee",
                                  "build a schedule for my exams", "make a note that the bus is late",
                                  "make a phone call to dad", "make it louder", "create a calendar event for Friday",
                                  "make me a cup of tea", "build a list of things to pack", "make a joke"])
def test_ordinary_requests_with_make_or_build_stay_ordinary(text):
    b, asked, _ = brain(Turn(["Fine, sir."]))
    list(b.respond(text))
    assert asked.requests[0]["thinking"] == {"type": "disabled"} and asked.requests[0]["max_tokens"] == MAX_TOKENS


def test_a_reply_cut_off_inside_a_cad_script_call_is_asked_again_with_the_cad_allowance():
    # with thinking in it, as llama-server's replies have (so the no-thinking re-ask doesn't apply)
    cut = Turn(content=[_thinking(), tool_use("cad_script", {"name": "Plane"}, id="cut")], stop_reason="max_tokens")
    b, asked, ctx = brain(cut, call(1), Turn(["Built it, sir."]), replies=[BUILT])
    said = list(b.respond("what's a nice thing you could do for me"))
    assert "I'm afraid I lost my train of thought, sir." not in said and said[-1] == "Built it, sir."
    assert asked.requests[0]["max_tokens"] == MAX_TOKENS
    assert asked.requests[1]["thinking"] == THINKING_CAD and asked.requests[1]["max_tokens"] == MAX_TOKENS_CAD_LOCAL
    assert ctx.cad.script.call_count == 1 and all("cut" not in str(m) for m in b.messages)


def test_a_second_cut_off_is_not_asked_again_forever():
    cut = lambda i: Turn(content=[_thinking(), tool_use("cad_script", {"name": "P"}, id=f"cut{i}")],  # noqa: E731
                         stop_reason="max_tokens")
    b, asked, _ = brain(cut(0), cut(1), Turn(["Unused."]))
    said = list(b.respond("what's a nice thing you could do for me"))
    assert len(asked.requests) == 2 and said[-1] == "I'm afraid I lost my train of thought, sir."


# --- a picture with a request to make it: a measured description, then a CAD turn (live 2026-12-17: the user's
# race boat sketch got three spoken sentences and no part) ---------------------------------------------------------

SKETCH_WORDS = "this is what i drew by hand, it needs to be turned into a model race boat"
BRIEF = ("- Views: top view (left), side view (right).\n- Overall: beam/length about 0.45; widest at the stern.\n"
         "- Deck: closed, with a narrow rectangular opening from 0.15 to 0.6 of the length from the stern.")


class _Sketch:
    def jpeg_b64(self, max_side):
        return "U0tFVENI"


def picture_brain(*turns, replies=(), see=BRIEF):
    b, asked, ctx = brain(*turns, replies=replies)
    vision = MagicMock()
    if isinstance(see, Exception):
        vision.see.side_effect = see
    else:
        vision.see.return_value = see
    b.ollama = vision
    return b, asked, ctx, vision


def test_a_sketch_with_a_make_request_is_described_for_cad_and_built_in_one_turn():
    from jarvis.tools.look import CAD_BRIEF_MAX_TOKENS, CAD_BRIEF_PERSONA
    b, asked, ctx, vision = picture_brain(call(1), Turn(["Built your race boat, sir."]), replies=[BUILT])
    said = list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    assert said == ["One moment, sir.", "Built your race boat, sir."]
    (see,) = vision.see.call_args_list
    assert see.args[1] == CAD_BRIEF_PERSONA and see.args[3] == "U0tFVENI"
    assert SKETCH_WORDS in see.args[2] and see.kwargs == {"max_tokens": CAD_BRIEF_MAX_TOKENS, "think": False}
    first = asked.requests[0]
    assert first["thinking"] == THINKING_CAD and first["max_tokens"] == MAX_TOKENS_CAD_LOCAL
    sent = first["messages"][-1]["content"]
    assert isinstance(sent, str) and SKETCH_WORDS in sent and BRIEF in sent  # the description, as text
    assert ctx.cad.script.call_count == 1
    assert all(isinstance(m["content"], str) or all(getattr(x, "type", None) != "image" for x in m["content"])
               for m in b.messages)


def test_the_cad_description_persona_asks_for_measurements_not_style():
    from jarvis.tools.look import CAD_BRIEF_PERSONA
    for wanted in ("beam/length", "widest", "open or closed", "cut-out", "fraction", "side", "chine", "list"):
        assert wanted in CAD_BRIEF_PERSONA, wanted
    assert "style" in CAD_BRIEF_PERSONA  # it is told not to name a style ("dinghy")


def test_the_whole_cad_description_reaches_the_model_not_three_spoken_sentences():
    long_brief = "\n".join(f"- Feature {i}: something measured." for i in range(12))
    b, asked, _, _ = picture_brain(call(1), Turn(["Done, sir."]), replies=[BUILT], see=long_brief)
    list(b.respond("turn this into a model", picture=_Sketch()))
    assert long_brief in asked.requests[0]["messages"][-1]["content"]


@pytest.mark.parametrize("text", [SKETCH_WORDS, "turn this into a model", "make this", "Model this for me",
                                  "can you 3D print this", "make a phone stand like this one",
                                  "could you build this please", "convert this drawing into a 3D part"])
def test_a_picture_with_a_make_request_goes_to_the_cad_model(text):
    b, asked, _, vision = picture_brain(Turn(["Fine, sir."]))
    list(b.respond(text, picture=_Sketch()))
    assert len(asked.requests) == 1 and asked.requests[0]["thinking"] == THINKING_CAD


@pytest.mark.parametrize("text", ["what is this?", "make this brighter", "turn this into a poem",
                                  "is this a good drawing?", "what does it say", ""])
def test_a_picture_without_a_make_request_is_answered_by_the_vision_model_as_before(text):
    from jarvis.tools.look import PICTURE_PERSONA
    b, asked, _, vision = picture_brain(see="A sketch of a boat, sir.")
    said = list(b.respond(text, picture=_Sketch()))
    assert asked.requests == [] and said == ["One moment, sir.", "A sketch of a boat, sir."]
    assert vision.see.call_args.args[1] == PICTURE_PERSONA and "max_tokens" not in vision.see.call_args.kwargs


def test_a_sketch_the_vision_model_cant_see_says_so_and_builds_nothing():
    import httpx
    from jarvis.tools.look import VISION_UNREACHABLE
    b, asked, ctx, _ = picture_brain(see=httpx.ConnectError("down"))
    said = list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    assert asked.requests == [] and ctx.cad.script.call_count == 0
    assert said[0] == "One moment, sir." and VISION_UNREACHABLE in said[-1]


def test_claude_mode_still_gets_the_picture_itself():
    b, asked, _ = brain(Turn(["A boat, sir."]), mode="api")
    b.ollama = MagicMock()
    list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    assert asked.requests[0]["messages"][-1]["content"][0]["type"] == "image" and not b.ollama.see.called


# --- a second picture correcting the part just built (live 2026-12-17: "this is how it should look at bottom and
# side" with a bottom/side sketch got "I looked, but couldn't make anything out") -----------------------------------

FIX_WORDS = "this is how it should look at bottom and side"
FIX_BRIEF = "- Views: bottom (left), side (right).\n- Bottom: a centre line the full length; two lines from 0.5 aft."


def built_then(*turns, replies=(BUILT, BUILT), see=(BRIEF, FIX_BRIEF)):
    """A brain that built a part from a first sketch in this conversation; the vision model answers `see` in order."""
    b, asked, ctx, vision = picture_brain(call(1), Turn(["Built your race boat, sir."]), *turns, replies=replies)
    vision.see.side_effect = list(see)
    list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    return b, asked, ctx, vision


@pytest.mark.parametrize("text", [FIX_WORDS, "make it like this", "no, more like this", "change the bottom to this",
                                  "it should look like this", "fix the side to match this"])
def test_a_picture_correcting_the_part_just_built_updates_it(text):
    from jarvis.brain import CAD_UPDATE_HEAD
    from jarvis.tools.look import CAD_BRIEF_PERSONA
    b, asked, ctx, vision = built_then(call(2), Turn(["Changed it, sir."]))
    said = list(b.respond(text, picture=_Sketch()))
    assert said == ["One moment, sir.", "Changed it, sir."]
    assert vision.see.call_args.args[1] == CAD_BRIEF_PERSONA
    req = asked.requests[2]
    assert req["thinking"] == THINKING_CAD and req["max_tokens"] == MAX_TOKENS_CAD_LOCAL
    last = req["messages"][-1]["content"]
    assert CAD_UPDATE_HEAD in last and FIX_BRIEF in last and text in last
    earlier = [blk for m in req["messages"][:-1] if isinstance(m["content"], list) for blk in m["content"]]
    assert any(getattr(blk, "name", None) == "cad_script" for blk in earlier)  # the last part's script is in context
    assert ctx.cad.script.call_count == 2


class _BottomSketch(_Sketch):
    def __init__(self):
        from test_drawing_measure import race_plan_side
        self.image = race_plan_side()


def test_an_update_from_a_bottom_view_keeps_the_cockpit_of_the_part_before():
    # live 2026-12-17: the bottom-and-side picture dropped the first boat's cockpit
    first = Turn(content=[tool_use("cad_script", {"name": "Boat", "size_mm": [500, 240, 64], "script":
                 'from jarvis_cad import hull\nresult = hull(500, 240, 64, deck="closed", '
                 'cockpit=(0.1, 0.6, 0.25, 38))'}, id="s1")], stop_reason="tool_use")
    b, asked, ctx, vision = picture_brain(first, Turn(["Built, sir."]), call(2), Turn(["Changed it, sir."]),
                                          replies=[BUILT, BUILT])
    vision.see.side_effect = [BRIEF, FIX_BRIEF]
    list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    list(b.respond(FIX_WORDS, picture=_BottomSketch()))
    last = asked.requests[2]["messages"][-1]["content"]
    assert "Kept from the part before (this drawing doesn't show them): cockpit." in last
    assert "cockpit=(0.1, 0.6, 0.25, 2" in last  # no deeper than 0.6 of the new depth


def test_the_cad_message_says_to_use_the_computed_call_as_is():
    # live v8 2026-12-17: the model added chine=0.4, which the drawing doesn't show
    from jarvis.brain import CAD_BRIEF_HEAD, CAD_MEASURED_HINT
    assert "use the computed hull() call as is" in CAD_MEASURED_HINT
    assert "add or change an option only if the user's words ask for it" in CAD_MEASURED_HINT
    assert "when a computed hull() call is given, it already holds what the drawing shows" in CAD_BRIEF_HEAD


class _ShortSideSketch(_Sketch):
    def __init__(self):
        from test_drawing_measure import plan_and_short_side
        self.image = plan_and_short_side()


def test_the_scale_reading_is_said_in_the_machine_sentence():
    b, asked, ctx, vision = picture_brain(call(1), Turn(["I took the height from the side view's own proportions."]),
                                          replies=[HULL_BUILT])
    said = list(b.respond(SKETCH_WORDS, picture=_ShortSideSketch()))
    assert said == ["One moment, sir.", "Done, sir: 500 by 230 by 80 millimetres (the height taken at the plan "
                                        "view's scale), pointed bow, closed deck."]


def test_a_question_about_a_boat_drawing_gets_no_hull_call_or_default_size():
    b, asked, ctx, vision = picture_brain()
    vision.see.return_value = "A boat sketch, sir."
    list(b.respond("what is this?", picture=_BottomSketch()))
    question = vision.see.call_args.args[2]
    assert "View 1" in question and "hull(" not in question and "500 mm" not in question


def test_a_plain_question_about_a_picture_after_a_build_is_still_just_answered():
    from jarvis.tools.look import PICTURE_PERSONA
    b, asked, _, vision = built_then(see=(BRIEF, "A pencil sketch, sir."))
    said = list(b.respond("what is this?", picture=_Sketch()))
    assert said == ["One moment, sir.", "A pencil sketch, sir."] and len(asked.requests) == 2
    assert vision.see.call_args.args[1] == PICTURE_PERSONA


def test_correction_words_with_no_part_built_in_this_conversation_get_the_spoken_answer():
    b, asked, _, vision = picture_brain(see="A bottom view of a hull, sir.")
    said = list(b.respond(FIX_WORDS, picture=_Sketch()))
    assert asked.requests == [] and said == ["One moment, sir.", "A bottom view of a hull, sir."]


def test_the_hull_notes_say_what_lines_on_a_drawn_hull_bottom_mean():
    # live 2026-12-17: a bottom view's centre line and two side lines were built as nothing (a rounded stern instead)
    from jarvis.tools.cad_script import TOOL
    text = TOOL["description"]
    assert ("In a drawing of a hull's bottom, a line down the centre is the keel of a V bottom (deadrise, about "
            "12-20); lines parallel to it are lifting strakes (strakes); a line along the side is a chine.") in text


def test_the_cad_description_takes_the_view_names_from_the_users_words():
    # live 2026-12-17: "this is how it should look at bottom and side" - the vision model called the bottom a top view
    from jarvis.tools.look import CAD_BRIEF_PERSONA
    assert "If the user's words name the views (\"bottom and side\"), use those names" in CAD_BRIEF_PERSONA
    assert "Lines drawn inside an outline" in CAD_BRIEF_PERSONA



# --- the 2026-12-17 fixes after the bottom/side sketch ---------------------------------------------------------------

def test_the_picture_build_message_says_every_listed_line_must_be_in_the_part():
    from jarvis.brain import CAD_BRIEF_HEAD, CAD_UPDATE_HEAD
    for words in ("Every line and feature the description lists must appear in the part",
                  "a centre line is deadrise (a V bottom with a keel)", "lines parallel to it are strakes",
                  "a line along the side is a chine", "Before calling cad_script, check each listed line and feature "
                  "against your call", "describe only what your call does"):
        assert words in CAD_BRIEF_HEAD, words
    assert "describe only what your call does" in CAD_UPDATE_HEAD


def test_the_vision_description_ends_with_a_checklist_of_features():
    from jarvis.tools.look import CAD_BRIEF_PERSONA
    assert "- Features to reproduce:" in CAD_BRIEF_PERSONA


def test_an_update_passes_the_last_part_built_so_its_name_is_kept():
    built = Changed("Built Model race boat: 500 x 220 x 70 mm, one solid. Saved as STEP and STL in C:\\parts.")
    b, asked, ctx, _ = built_then(call(2), Turn(["Changed it, sir."]), replies=(built, BUILT))
    assert ctx.cad.script.call_args_list[0].kwargs.get("last_part") is None  # the first part: a new request
    list(b.respond(FIX_WORDS, picture=_Sketch()))
    assert ctx.cad.script.call_args_list[1].kwargs == {"last_part": "Model race boat"}


def test_a_new_conversation_forgets_the_last_part():
    built = Changed("Built Model race boat: 500 x 220 x 70 mm, one solid. Saved as STEP and STL in C:\\parts.")
    b, asked, ctx, _ = built_then(replies=(built,))
    b.reset()
    asked.turns.extend([call(3), Turn(["A new one, sir."])])
    ctx.cad.script.side_effect = lambda args, failed_before, **kw: BUILT
    list(b.respond(ASK))
    assert ctx.cad.script.call_args_list[-1].kwargs.get("last_part") is None


# --- the spoken size is the measured one (live 2026-12-17: "two hundred and sixty" said for a 200 mm beam) ---------

BOAT = Changed("Built Boat: 550 x 200.02 x 60.01 mm, one solid. Saved as STEP and STL in C:\\parts\\Boat.")


def _said_after_build(final):
    b, asked, _ = brain(call(1), Turn([final]), replies=[BOAT])
    return list(b.respond(ASK))


@pytest.mark.parametrize("final", [
    "Done, sir: the boat is five hundred and fifty by two hundred and sixty millimetres.",
    "Done, sir: 550 x 260 x 60 mm, saved as files.",
    "Built it, sir: five hundred millimetres long by two hundred wide by sixty deep.",
    "Built it at four hundred by two hundred and fifty mil, sir.",
])
def test_a_spoken_size_that_differs_from_the_measured_part_is_corrected(final):
    said = _said_after_build(final)
    assert " ".join(said[:-1]) == final and said[-1] == "To be exact, sir: it measures 550 by 200 by 60 millimetres."


@pytest.mark.parametrize("final", [
    "Done, sir: the boat is five hundred and fifty by two hundred by sixty millimetres.",
    "Done, sir: 550 x 200 x 60 mm.",
    "Done, sir: sixty by five hundred and fifty by two hundred millimetres, in another order.",
    "Done, sir: five hundred and fifty long and two hundred wide.",  # no "by": not a stated size, nothing added
    "Done, sir: a fine boat with three millimetre walls and two strakes.",
    "Done, sir: two hundred by sixty at the transom.",  # a pair that matches two of the sizes
])
def test_a_matching_size_or_no_size_is_left_alone(final):
    assert " ".join(_said_after_build(final)) == final


HULL_BUILT = Changed("Built Boat: 500 x 230 x 80 mm, one solid. Saved as STEP and STL in C:\\parts\\Boat. What was "
                     "built (describe the part only from this): a boat hull.\nJarvis says this to the user itself: "
                     "Done, sir: 500 by 230 by 80 millimetres, pointed bow, closed deck.\nYour answer: at most one "
                     "short sentence on which reading of the drawing you used, or nothing.")


@pytest.mark.parametrize("final, remark", [
    ("Built it, sir: a sleek racer with sides parallel over the aft fifth. I took the height from the side view's "
     "own proportions.", "I took the height from the side view's own proportions."),
    ("Done, sir: five hundred by two hundred and sixty millimetres, with a lovely sheer.", None),
    ("", None),
])
def test_a_hull_is_said_from_its_summary_with_only_the_models_remark_on_the_reading(final, remark):
    b, asked, _ = brain(call(1), Turn([final] if final else []), replies=[HULL_BUILT])
    said = list(b.respond(ASK))
    spoken = "Done, sir: 500 by 230 by 80 millimetres, pointed bow, closed deck."
    assert said == [spoken] + ([remark] if remark else [])


def test_a_remark_that_describes_the_part_again_keeps_only_its_reading_clause():
    # live 2026-12-17: after the spoken summary the model's remark said the size all over again
    final = ("Done, sir: five hundred by two hundred and thirty by eighty millimetres, taking the height against the "
             "bottom view's length as the views share one scale \u2014 it's open in SolidWorks.")
    b, asked, _ = brain(call(1), Turn([final]), replies=[HULL_BUILT])
    said = list(b.respond(ASK))
    assert said == ["Done, sir: 500 by 230 by 80 millimetres (taking the height against the bottom view's length as "
                    "the views share one scale), pointed bow, closed deck."]


def test_a_failed_build_gets_no_size_correction():
    b, asked, _ = brain(call(1), Turn(["It came out at eighty by sixty by five, sir, but failed."]),
                        replies=["The script stopped with a NameError. Run 1 of 4."])
    said = list(b.respond(ASK))
    assert not any(s.startswith("To be exact") for s in said)


def test_straight_parallel_sides_are_asked_for_and_built_as_full_beam():
    # live 2026-12-17: the sketch's parallel aft sides came out tapering (widest_at=0.5)
    from jarvis.brain import CAD_BRIEF_HEAD
    from jarvis.tools.cad_script import TOOL
    from jarvis.tools.look import CAD_BRIEF_PERSONA
    assert "straight and parallel over part of the length" in CAD_BRIEF_PERSONA
    assert "sides drawn straight and parallel are the full beam over that stretch (hull: parallel_to)" in CAD_BRIEF_HEAD
    assert "parallel_to=None" in TOOL["description"]


# --- the drawing measured in code reaches both prompts (live 2026-12-17: height/length read as 0.2, drawn ~0.07) ----

class _DrawnSketch(_Sketch):
    def __init__(self):
        from test_drawing_measure import two_views
        self.image = two_views()


def test_the_measured_drawing_reaches_the_vision_model_and_the_cad_model():
    pytest.importorskip("PIL")
    from jarvis.drawing import MEASURED_HEAD
    b, asked, _, vision = picture_brain(call(1), Turn(["Built, sir."]), replies=[BUILT])
    list(b.respond(SKETCH_WORDS, picture=_DrawnSketch()))
    question = vision.see.call_args.args[2]
    assert MEASURED_HEAD in question and "short/long side 0.10" in question
    assert "trust these numbers over your own estimate" in question
    sent = asked.requests[0]["messages"][-1]["content"]
    assert MEASURED_HEAD in sent and "short/long side 0.10" in sent
    assert "a side view's short/long side is its height/length" in sent


def test_a_picture_that_cant_be_measured_is_described_as_before():
    from jarvis.drawing import MEASURED_HEAD
    b, asked, _, vision = picture_brain(call(1), Turn(["Built, sir."]), replies=[BUILT])
    list(b.respond(SKETCH_WORDS, picture=_Sketch()))  # no image to measure
    assert MEASURED_HEAD not in vision.see.call_args.args[2]
    assert MEASURED_HEAD not in asked.requests[0]["messages"][-1]["content"]


def test_an_empty_cad_description_is_asked_again_with_more_room():
    # live 2026-12-17: the description to build from used up its 1,500 tokens thinking and came back empty
    from jarvis.tools.look import CAD_BRIEF_MAX_TOKENS, CAD_BRIEF_RETRY_MAX_TOKENS
    b, asked, ctx, vision = picture_brain(call(1), Turn(["Built, sir."]), replies=[BUILT])
    vision.see.side_effect = ["", BRIEF]
    said = list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    assert said == ["One moment, sir.", "Built, sir."] and ctx.cad.script.call_count == 1
    first, second = vision.see.call_args_list
    assert first.kwargs == {"max_tokens": CAD_BRIEF_MAX_TOKENS, "think": False}
    assert second.kwargs == {"max_tokens": CAD_BRIEF_RETRY_MAX_TOKENS, "think": False}
    assert CAD_BRIEF_MAX_TOKENS >= 3000 and CAD_BRIEF_RETRY_MAX_TOKENS > CAD_BRIEF_MAX_TOKENS


def test_the_cad_message_says_to_name_the_reading_used_when_views_differ_in_scale():
    from jarvis.brain import CAD_MEASURED_HINT
    assert "by default the views share one scale" in CAD_MEASURED_HINT
    assert "say in your answer in one short clause which reading you used" in CAD_MEASURED_HINT


def test_the_cad_message_says_to_start_from_the_computed_hull_call():
    from jarvis.brain import CAD_MEASURED_HINT
    assert "use the computed hull() call as is" in CAD_MEASURED_HINT
    assert "fractions from the stern" in CAD_MEASURED_HINT


def test_a_question_about_a_measurable_drawing_tells_the_vision_model_its_views():
    # live 2026-12-17: the race boat sketch (top and side views) was called a sailboat
    from jarvis.drawing import MEASURED_HEAD
    from jarvis.tools.look import PICTURE_PERSONA
    pytest.importorskip("PIL")
    b, asked, _, vision = picture_brain(see="A two-view sketch of a boat hull, sir.")
    said = list(b.respond("what is this?", picture=_DrawnSketch()))
    assert said == ["One moment, sir.", "A two-view sketch of a boat hull, sir."] and asked.requests == []
    question = vision.see.call_args.args[2]
    assert question.startswith("what is this?") and MEASURED_HEAD in question
    assert "one object drawn from several sides" in question and vision.see.call_args.args[1] == PICTURE_PERSONA
    list(b.respond("what is this?", picture=_Sketch()))  # nothing to measure: the question as it was
    assert vision.see.call_args.args[2] == "what is this?"



def test_a_picture_build_says_the_filler_once_and_no_thinking_line():
    b, asked, _, _ = picture_brain(talk_and_call("I'll take the proportions from your drawing, sir.", 1),
                                   Turn(["Built your race boat, sir."]), replies=[BUILT])
    said = list(b.respond(SKETCH_WORDS, picture=_Sketch()))
    assert said == ["One moment, sir.", "Built your race boat, sir."]


def test_a_cad_turn_that_answers_without_building_is_still_spoken():
    b, _, _ = brain(Turn(["A plate that size would weigh about 50 grams, sir."]))
    assert list(b.respond(ASK)) == ["A plate that size would weigh about 50 grams, sir."]
