"""The two personas share their bullets, and a difference between them is always on purpose."""
import json
import re
from pathlib import Path

from jarvis.brain import _NOT_LOCAL
from jarvis.persona import (CLAUDE_BULLETS, CLAUDE_ONLY_BULLETS, CLAUDE_ONLY_TOOLS, LOCAL_BULLETS, LOCAL_ONLY_BULLETS,
                            LOCAL_PERSONA, PERSONA, system_prompt)
from jarvis.tools.registry import LOCAL_ONLY_TOOLS, TOOLS

GOLDEN_FILE = Path(__file__).parent / "fixtures" / "model_strings.json"  # read only by the test that needs it
TODAY = "Friday, 11 December 2026"


def test_shared_bullets_are_in_both_personas_once():
    for bullet in set(CLAUDE_BULLETS) & set(LOCAL_BULLETS):
        assert PERSONA.count(bullet) == 1, bullet[:40]
        assert LOCAL_PERSONA.count(bullet) == 1, bullet[:40]


def test_every_bullet_is_shared_or_listed():
    assert set(CLAUDE_BULLETS) - set(LOCAL_BULLETS) == set(CLAUDE_ONLY_BULLETS)
    assert set(LOCAL_BULLETS) - set(CLAUDE_BULLETS) == set(LOCAL_ONLY_BULLETS)
    for bullet in CLAUDE_ONLY_BULLETS:
        assert bullet in PERSONA and bullet not in LOCAL_PERSONA, bullet[:40]
    for bullet in LOCAL_ONLY_BULLETS:
        assert bullet in LOCAL_PERSONA and bullet not in PERSONA, bullet[:40]


def test_every_bullet_is_one_line_of_the_prompt():
    for bullet in CLAUDE_BULLETS + LOCAL_BULLETS:
        assert bullet.startswith("- ") and "\n" not in bullet, bullet[:40]


def _named_in(text: str, names: list[str]) -> set[str]:
    return {n for n in names if re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text)}


def test_a_tool_named_in_one_persona_only_is_listed():
    names = [t["name"] for t in TOOLS + LOCAL_ONLY_TOOLS] + ["web_search"]
    claude, local = _named_in(PERSONA, names), _named_in(LOCAL_PERSONA, names)
    assert claude - local == CLAUDE_ONLY_TOOLS
    assert local - claude == {t["name"] for t in LOCAL_ONLY_TOOLS}  # cad_script
    assert CLAUDE_ONLY_TOOLS <= _NOT_LOCAL | {"web_search"}


def test_system_prompt_alone_gives_the_golden_bare_prompts():
    golden = json.loads(GOLDEN_FILE.read_bytes().decode("utf-8"))
    assert system_prompt(False, today=TODAY, city=None, playing=None, memory_lines=[]) == golden["api_bare"]
    assert system_prompt(True, today=TODAY, city="", playing=None, memory_lines=[]) == golden["ollama_bare"]


# --- the skills section (own skills) ------------------------------------------------------------------------------

import pytest  # noqa: E402

from jarvis.persona import SKILLS_SECTION  # noqa: E402

SKILL_D = ("Use when the user wants to revise for an exam or be quizzed on a subject, such as statics or "
           "thermodynamics.")


def test_the_skills_section_is_exact():
    assert len(SKILLS_SECTION) == 432
    assert SKILLS_SECTION.startswith("\n\nSkills: instructions the user saved")
    assert SKILLS_SECTION.endswith("Don't mention skills unless asked:")


def test_no_skills_is_todays_prompt():
    golden = json.loads(GOLDEN_FILE.read_bytes().decode("utf-8"))
    assert system_prompt(False, today=TODAY, city=None, playing=None, memory_lines=[], skills=()) == golden["api_bare"]


@pytest.mark.parametrize("local", [False, True])
def test_the_skills_section_is_the_very_end(local):
    prompt = system_prompt(local, today=TODAY, city="Tallinn", playing=None, memory_lines=["x"], project="boat",
                           record="r", skills=(("exam_revision", SKILL_D),))
    assert prompt.endswith(SKILLS_SECTION + "\n- exam_revision: " + SKILL_D)
    assert prompt.count(SKILLS_SECTION) == 1
    assert prompt.index("boat") < prompt.index(SKILLS_SECTION)


def test_braces_in_a_description_are_harmless():
    prompt = system_prompt(False, today=TODAY, city=None, playing=None, memory_lines=[],
                           skills=(("odd", "Use when {x} happens, {0}"),))
    assert prompt.endswith("\n- odd: Use when {x} happens, {0}")
