"""Every string sent to a model, pinned byte for byte (the golden file was written once, on the code as it was).

A single changed space or newline in a system prompt breaks Claude's prompt cache and can change how a model
behaves, so the refactors that move the persona text may not alter one byte. To rewrite the golden file (only
when a prompt is meant to change): JARVIS_WRITE_GOLDEN=1 pytest tests/test_model_strings.py
"""
from __future__ import annotations

import difflib
import json
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import jarvis.brain as brain_module
from fakes import FakeClient, Turn
from jarvis.addons import files
from jarvis.addons.store import Addons
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.fold import FOLD_PROMPT, RECORD_CHARS, fold_input
from jarvis.memory import Memory
from jarvis.persona import SKILLS_SECTION
from jarvis.picture import DEFAULT_QUESTION
from jarvis.projects import Projects
from jarvis.tools import look
from jarvis.tools.registry import ToolContext, TurnExtras

GOLDEN_FILE = Path(__file__).parent / "fixtures" / "model_strings.json"
WRITE = os.environ.get("JARVIS_WRITE_GOLDEN") == "1"
TODAY = "Friday, 11 December 2026"
LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")
HEADINGS = ("What it is:", "Decided:", "Measurements:", "Built:", "Open:")


def long_record(chars: int = 2000) -> str:
    """A record of at least `chars` characters under the five headings, so Ollama's cut to 1,500 shows."""
    per = 0
    while True:
        lines: list[str] = []
        for h in HEADINGS:
            lines.append(h)
            lines.extend(f"- {h[:-1].lower()} line {i:02d}: the boat hull is 1200 mm long and 300 mm wide"
                         for i in range(per))
        if len("\n".join(lines)) >= chars:
            return "\n".join(lines)
        per += 1


# key -> how the turn is set up (kind: api, ollama or llama). Every combination the system prompt branches on:
# the persona (Claude or local), the city, the memory block, the game line and the project section (with its
# record or without; Claude with a project also swaps the picture line; Ollama cuts the record, llama does not).
VARIANTS: dict[str, dict] = {}
for _kind in ("api", "ollama", "llama"):
    VARIANTS[f"{_kind}_bare"] = dict(kind=_kind, city="")
    VARIANTS[f"{_kind}_city"] = dict(kind=_kind, city="Tartu")
    VARIANTS[f"{_kind}_memory"] = dict(kind=_kind, city="", memory=True)
    VARIANTS[f"{_kind}_playing"] = dict(kind=_kind, city="", playing="Elden Ring")
    VARIANTS[f"{_kind}_project_new"] = dict(kind=_kind, city="", project="new")
    VARIANTS[f"{_kind}_project_record"] = dict(kind=_kind, city="", project="record")
    VARIANTS[f"{_kind}_everything"] = dict(kind=_kind, city="Tartu", memory=True, playing="Elden Ring",
                                           project="record")


def _brain(tmp_path, kind, city, memory=False, playing=None, project=None, skills=False):
    """A Brain wired the way the app is, with fake clients; returns (brain, the fake client that is asked).
    `skills`: the example skill is switched on, so the skills section ends the prompt."""
    cfg = dict(home_city=city)
    if kind != "api":
        cfg["brain_mode"] = "local"
    if kind == "llama":
        cfg.update(LLAMA)
    config = Config(**cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config)
    if memory:
        ctx.memory = Memory(tmp_path / "memory.json", clock=lambda: datetime(2026, 12, 4, 20, 0).timestamp())
        ctx.memory.add("my sister is called Liis")
        ctx.memory.add("I take my coffee black")
    if project:
        store = Projects(tmp_path / "projects")
        store.open("boat")
        if project == "record":
            store.apply_fold("boat", long_record(2000))
        ctx.projects = store
    if skills:
        ctx.addons = Addons(tmp_path / "data")
        with open(ctx.addons.root / "skills" / "exam_revision.md", "w", encoding="utf-8", newline="\n") as f:
            f.write(files.SKILL_TEMPLATE)
        ctx.addons.reload()
        ctx.addons.switch_on("skills", "exam_revision", ctx.addons.item("skills", "exam_revision")["sha256"],
                             in_window=True)
    asked = FakeClient(Turn(["Fine, sir."]))
    if kind == "api":
        brain = Brain(asked, config, ctx, clock=lambda: 0.0, spawn=lambda job: job())
    else:
        brain = Brain(FakeClient(), config, ctx, clock=lambda: 0.0, local_client=asked, spawn=lambda job: job())
    if playing:
        brain.playing = lambda: playing
    return brain, asked


def _ask(tmp_path, kind, city="", **setup) -> dict:
    brain, asked = _brain(tmp_path, kind, city, **setup)
    list(brain.respond("how far is the moon"))
    assert len(asked.requests) == 1
    return asked.requests[0]


EXAMPLE_DESCRIPTION = ("Convert a length in inches to millimetres. Takes decimals or fractions like 3/8 or 1 1/4. "
                       "Use it for imperial sizes on drawings, bolts and stock.")
EXAMPLE_PARAMS = (files.Param("inches", "string", "The length in inches, e.g. 2.5, 3/8 or 1 1/4.", True, None),
                  files.Param("decimals", "integer", "Decimal places in the answer, 0 to 4; 2 if left out.", False,
                              None))
SKILL_D = ("Use when the user wants to revise for an exam or be quizzed on a subject, such as statics or "
           "thermodynamics.")


def _golden() -> dict:
    return json.loads(GOLDEN_FILE.read_bytes().decode("utf-8"))


@pytest.fixture(scope="module")
def produced(tmp_path_factory) -> dict[str, str]:
    """Everything that is pinned, as the code produces it now (with the day fixed)."""
    mp = pytest.MonkeyPatch()
    mp.setattr("jarvis.brain._today", lambda: TODAY)
    try:
        out: dict[str, str] = {}
        for key, setup in VARIANTS.items():
            system = _ask(tmp_path_factory.mktemp(key), **setup)["system"]
            assert len(system) == 1 and system[0]["type"] == "text"
            assert system[0]["cache_control"] == {"type": "ephemeral"}
            out[key] = system[0]["text"]
        brain, asked = _brain(tmp_path_factory.mktemp("warm"), "llama", "Tartu", project="record")
        asked.turns.append(Turn(["."]))
        brain.warm_up()
        assert asked.requests[-1]["system"][0]["cache_control"] == {"type": "ephemeral"}
        out["llama_warm_up"] = asked.requests[-1]["system"][0]["text"]
        out["tools_api"] = json.dumps(_ask(tmp_path_factory.mktemp("ta"), "api", "Tartu")["tools"],
                                      ensure_ascii=False)
        out["tools_local"] = json.dumps(_ask(tmp_path_factory.mktemp("tl"), "ollama", "Tartu")["tools"],
                                        ensure_ascii=False)
        out["fold_prompt"] = FOLD_PROMPT.format(name="boat", limit=RECORD_CHARS)
        out["fold_input"] = fold_input("What it is:\n- a model boat",
                                       [{"user": "it is 1.2 m long", "jarvis": "Noted, sir."},
                                        {"user": "make it oak", "jarvis": "Oak it is, sir."}])
        # The other prose a model reads: the vision models' personas, and the notes left in the history.
        out["vision_persona"] = look.VISION_PERSONA
        out["picture_persona"] = look.PICTURE_PERSONA
        out["picture_note"] = look.PICTURE_NOTE
        out["default_question"] = DEFAULT_QUESTION
        out["picture_gone"] = brain_module.PICTURE_GONE
        out["picture_sent"] = brain_module.PICTURE_SENT
        out["picture_kept"] = brain_module.PICTURE_KEPT
        out["picture_sent_kept"] = brain_module.PICTURE_SENT_KEPT
        out["screenshot_gone"] = brain_module.SCREENSHOT_GONE
        # Kept in the history as a turn's answer, so the model reads it on the next turn
        out["partly_done"] = brain_module.PARTLY_DONE_MSG
        # On the user turn of a keyword command that changed something, read on every later turn
        out["keyword_done"] = brain_module.KEYWORD_DONE
        # Own tools and skills: only while one is on (the draft tools are in tools_api and tools_local)
        for key, kind in (("api_skills", "api"), ("llama_skills", "llama")):
            out[key] = _ask(tmp_path_factory.mktemp(key), kind, "", skills=True)["system"][0]["text"]
        out["use_skill_tool"] = json.dumps(files.USE_SKILL, ensure_ascii=False)
        out["own_tool_example"] = json.dumps(files.tool_dict("inches_to_mm", EXAMPLE_DESCRIPTION, EXAMPLE_PARAMS),
                                             ensure_ascii=False)
        brain, _ = _brain(tmp_path_factory.mktemp("use_skill"), "api", "", skills=True)
        store, loaded = brain.ctx.addons, set()
        turn = TurnExtras(addons=store.snapshot(), loaded_skills=loaded)
        out["skill_loaded"] = store.call("use_skill", {"name": "exam_revision"}, turn)
        out["skill_already_loaded"] = store.call("use_skill", {"name": "exam_revision"}, turn)
        return out
    finally:
        mp.undo()


def test_write_the_golden_file_on_request(produced):
    if not WRITE:
        pytest.skip("JARVIS_WRITE_GOLDEN is not set")
    with open(GOLDEN_FILE, "w", encoding="utf-8", newline="\n") as f:
        json.dump(produced, f, ensure_ascii=False, indent=1)


def _same(key: str, now: str) -> None:
    then = _golden()[key]
    if now != then:
        diff = "".join(difflib.unified_diff(then.splitlines(keepends=True), now.splitlines(keepends=True),
                                            "golden", "now"))
        pytest.fail(f"{key} is not byte-identical to the golden file:\n{diff or '(only line endings differ)'}")


def test_the_golden_file_pins_exactly_these_keys(produced):
    assert set(_golden()) == set(produced)


@pytest.mark.parametrize("key", sorted(VARIANTS))
def test_system_prompt_is_byte_identical(produced, key):
    _same(key, produced[key])


def test_warm_up_prompt_is_byte_identical(produced):
    _same("llama_warm_up", produced["llama_warm_up"])


@pytest.mark.parametrize("key", ["tools_api", "tools_local"])
def test_tool_schemas_are_byte_identical(produced, key):
    _same(key, produced[key])


@pytest.mark.parametrize("key", ["api_skills", "llama_skills"])
def test_skill_prompts_are_byte_identical(produced, key):
    _same(key, produced[key])


def test_fold_prompt_is_byte_identical(produced):
    _same("fold_prompt", produced["fold_prompt"])


@pytest.mark.parametrize("key", ["fold_input", "vision_persona", "picture_persona", "picture_note",
                                 "default_question", "picture_gone", "picture_sent", "picture_kept",
                                 "picture_sent_kept", "screenshot_gone", "partly_done",
                                 "keyword_done", "use_skill_tool", "own_tool_example", "skill_loaded",
                                 "skill_already_loaded"])
def test_the_other_model_texts_are_byte_identical(produced, key):
    _same(key, produced[key])


def test_the_variants_differ_where_they_should(produced):
    p = produced
    assert "Tartu" in p["api_city"] and "unknown" in p["api_bare"]
    assert "Liis" in p["api_memory"] and "Liis" not in p["api_bare"]
    assert "Elden Ring" in p["api_playing"] and "Elden Ring" not in p["api_bare"]
    assert "(nothing yet: the project is new)" in p["api_project_new"]
    assert "the picture is gone by the time you build." in p["api_bare"]
    assert "in a project the picture is kept" in p["api_project_new"]  # Claude with a project only
    assert "in a project the picture is kept" not in p["ollama_project_new"]
    assert "no internet access" in p["ollama_bare"] and "no internet access" not in p["api_bare"]
    assert len(p["ollama_project_record"]) < len(p["llama_project_record"])  # only Ollama's record is cut
    assert p["llama_warm_up"] == p["llama_project_record"].replace("unknown", "Tartu")
    assert p["api_skills"] == p["api_bare"] + SKILLS_SECTION + "\n- exam_revision: " + SKILL_D
    assert p["llama_skills"] == p["llama_bare"] + SKILLS_SECTION + "\n- exam_revision: " + SKILL_D
