"""The `Changed` mark survives every step between a tool's sentence and registry.run_tool.

Joining or formatting strings drops a `str` subclass without a word, so each wrapper that passes a reply on, or
builds one from a marked sentence, is checked here on its own. The sweep at the end checks the raw reply of every
pinned row (tests/test_tool_outcomes.py) of a tool that marks its replies."""
from __future__ import annotations

import pytest

import test_tool_outcomes as pinned
from jarvis.tools import computer, registry, remember, timers
from jarvis.tools.outcome import Changed


def marked(value) -> bool:
    return type(value) is Changed


# --- the wrappers that pass a reply on -----------------------------------------------------------------------------
def test_the_registry_body_passes_the_mark_to_run_tool_which_drops_it(tmp_path):
    ctx = pinned.timers(tmp_path)
    assert marked(registry._run("set_timer", {"minutes": 5}, ctx))
    outcome = registry.run_tool("set_timer", {"minutes": 6}, ctx)
    assert type(outcome.content) is str and outcome.changed is True


def test_timers_run_passes_the_mark_on(tmp_path):
    r = pinned.timers(tmp_path, timer=[(10, "pasta"), (5, "tea")]).reminders
    assert marked(timers.run(r, "set_timer", {"minutes": 1}))
    assert marked(timers.run(r, "cancel_reminder", {"which": "pasta"}))
    assert marked(timers.run(r, "cancel_reminder", {"which": "everything"}))  # "Cancelled " + the joined counts
    assert not marked(timers.run(r, "cancel_reminder", {"which": "pasta"}))  # nothing left to cancel


def test_remember_run_passes_the_mark_on(tmp_path):
    m = pinned.memory(tmp_path).memory
    assert marked(remember.run(m, "remember", {"fact": "my sister is called Liis"}))
    assert not marked(remember.run(m, "remember", {"fact": "my sister is called Liis"}))
    assert marked(remember.run(m, "forget", {"which": "my sister"}))


def test_the_pc_guard_and_computer_run_pass_the_mark_on(tmp_path):
    pc = pinned.pc(tmp_path, windows=[pinned.STEAM]).pc
    for name, args in (("open_app", {"name": "Steam"}), ("close_app", {"name": "steam"}),
                       ("open_website", {"url": "youtube.com"}), ("pc_volume", {"mute": True}),
                       ("media_key", {"action": "next"}), ("lock_pc", {})):
        assert marked(computer.run(pc, name, args)), name
    assert not marked(computer.run(pc, "pc_volume", {}))  # only asked
    refused = pinned.pc(tmp_path, fail_lock="Access is denied").pc
    assert not marked(computer.run(refused, "lock_pc", {}))  # the guard's own sentence


def test_calendar_run_passes_the_mark_on(tmp_path):
    cal = pinned.calendar(tmp_path).calendar
    assert marked(cal.run("calendar_add", pinned.ADD_TIMED))


def test_notes_run_passes_the_mark_on(tmp_path):
    n = pinned.notes(tmp_path).notes
    assert marked(n.run({"action": "new", "title": "Shopping", "text": "milk"}))
    assert marked(n.run({"action": "add", "text": "eggs"}))
    assert not marked(n.run({"action": "read", "title": "Shopping"}))


def test_a_project_switch_is_marked_as_one_sentence(tmp_path):
    ctx = pinned.adopting(tmp_path)
    ctx.project_tools.open("gearbox")
    said = ctx.project_tools.run("project", {"action": "open", "name": "boat"})  # closed one, made one, adopted
    assert said.startswith("Closed the project gearbox. Made a new project") and "It uses the CAD project" in said
    assert marked(said)
    assert not marked(ctx.project_tools.run("project", {"action": "open", "name": "boat"}))  # already open
    assert marked(ctx.project_tools.run("project", {"action": "close"}))


# --- the CAD wrappers that build one reply from several sentences ------------------------------------------------
def row(case_id):
    return next(c for c in pinned.CASES if c.id == case_id)


def cad_said(case_id, tmp_path, monkeypatch):
    """What Cad.run (the CAD tools' own entry, under the registry) answers for a pinned row."""
    c = row(case_id)
    if c.prep:
        c.prep(monkeypatch)
    said = c.setup(tmp_path).cad.run(c.tool, c.args)
    assert said == c.text
    return said


@pytest.mark.parametrize("case_id, mark", [
    ("cad_build-extrude", True),
    ("cad_build-project-single-step-saved", True),  # the step's sentence + _save_touched's note
    ("cad_build-project-save-refused", False),  # a CadError said as is
    ("cad_build-steps-all-built", True),  # the steps joined + "All 3 steps are built" + _save_touched
    ("cad_build-project-part-saved", True),
    ("cad_build-steps-third-failed", True),  # the steps that worked + the failure
    ("cad_build-project-failed-not-saved", True),  # ... + _not_saved's note
    ("cad_build-steps-first-failed", False),
    ("cad_export-step", True),
    ("cad_assembly-place-turns-flipped", True),
    ("cad_assembly-steps-all-done", True),  # Assembler.run's join
    ("cad_assembly-steps-third-failed", True),
    ("cad_assembly-steps-first-failed", False),
    ("cad_api-made-and-value", True),
    ("cad_api-made-in-a-project-saves", True),  # "Done, sir: made Rib1." + _save_touched's note
    ("O7-cad_api-removed-only", True),
    ("O8-cad_api-nothing-new", False),
])
def test_cad_run_and_its_joins_carry_the_mark(case_id, mark, tmp_path, monkeypatch):
    assert marked(cad_said(case_id, tmp_path, monkeypatch)) is mark


def test_same_mark_and_steps_mark():
    from jarvis.tools.outcome import same_mark, steps_mark
    assert marked(same_mark(Changed("Extruded 5 mm, sir."), "Extruded 5 mm, sir. Saved it."))
    assert type(same_mark("No.", "No. Plate isn't saved.")) is str
    assert marked(steps_mark([Changed("Extruded 5 mm, sir.")], "Extruded 5 mm, sir. All 1 steps are built, sir."))
    assert type(steps_mark([], "Step 1 (extrude) didn't work.")) is str
    assert marked(steps_mark(["The top plane itself is at 0 mm, sir.", Changed("Extruded 8 mm, sir.")], "..."))  # O6
    assert type(steps_mark(["The top plane itself is at 0 mm, sir."], "... Step 2 didn't work.")) is str

# --- every pinned row: the raw reply is marked exactly when it changed something ----------------------------------
MARKED_ROWS = [c for c in pinned.CASES if c.tool in registry.CHANGING_TOOLS and not c.tool.startswith("spotify_")]


@pytest.mark.parametrize("case", MARKED_ROWS, ids=[c.id for c in MARKED_ROWS])
def test_a_pinned_reply_is_marked_exactly_when_it_changed_something(case, tmp_path, monkeypatch):
    if case.prep:
        case.prep(monkeypatch)
    raw = registry._run(case.tool, case.args, case.setup(tmp_path))
    assert raw == case.text and marked(raw) is case.changed


def test_partial_is_a_second_fact_on_the_mark():
    from jarvis.tools.outcome import ToolOutcome, same_mark, steps_mark
    done, part = Changed("Extruded 5 mm, sir."), Changed("Extruded 5 mm, sir.", partial=True)
    assert part == done == "Extruded 5 mm, sir." and marked(part) and str(part) == "Extruded 5 mm, sir."
    assert done.partial is False and part.partial is True
    assert same_mark(part, "Extruded 5 mm, sir. Saved it.").partial is True  # carried on, as the mark is
    assert same_mark(done, "Extruded 5 mm, sir. Saved it.").partial is False
    assert steps_mark([done], "... Step 2 didn't work.", stopped=True).partial is True
    assert steps_mark([done], "... All 1 steps are built, sir.").partial is False
    assert steps_mark([part], "... All 1 steps are built, sir.").partial is True  # a step's own partial counts
    assert type(steps_mark(["No clashes, sir."], "... Step 2 didn't work.", stopped=True)) is str  # nothing built
    assert ToolOutcome("x", True).partial is False
