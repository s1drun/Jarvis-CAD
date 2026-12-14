"""A keyword command that changed something leaves a note for the model on its user turn, so on later turns the
model can tell the action really happened (live, Claude read its own bare "I'll remember that" as a claim with no
remember call behind it, saved the fact again and said it hadn't been saved before). What the user hears, what
the page shows and the exchange's answer stay as they were."""
from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis.brain import KEYWORD_DONE, Brain
from jarvis.config import Config
from jarvis.fold import fold_input
from jarvis.gcal import Event
from jarvis.memory import Memory
from jarvis.projects import Projects
from jarvis.reminders import Reminders
from jarvis.tools.calendar import Calendar
from jarvis.tools.outcome import Changed
from jarvis.tools.projects import ProjectTools
from jarvis.tools.registry import ToolContext

LLAMA = dict(local_engine="llama", llama_server=r"C:\llama\llama-server.exe")
SAY = "Remember that my test word is pineapple."
ASK = "What is my test word?"
NOTED = KEYWORD_DONE + "\n" + SAY


def _brain(kind, tmp_path, projects=None, turns=(Turn(["Pineapple, sir."]),)):
    """(brain, the fake client that is asked, ctx) for kind api, ollama or llama."""
    cfg = {} if kind == "api" else dict(brain_mode="local", **(LLAMA if kind == "llama" else {}))
    config = Config(home_city="Tallinn", **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config, projects=projects)
    ctx.memory = Memory(tmp_path / "m.json")
    asked = FakeClient(*turns)
    if kind == "api":
        b = Brain(asked, config, ctx, clock=lambda: 0.0, spawn=lambda job: job())
    else:
        b = Brain(FakeClient(), config, ctx, clock=lambda: 0.0, local_client=asked, spawn=lambda job: job())
    return b, asked, ctx


def say(b, text, result=None):
    return list(b.respond(text, result=result))


KINDS = ["api", "ollama", "llama"]


@pytest.mark.parametrize("kind", KINDS)
def test_the_next_request_shows_the_remember_was_done(tmp_path, kind):
    b, asked, ctx = _brain(kind, tmp_path)
    assert say(b, SAY) == ["I'll remember that, sir."]
    assert asked.requests == []  # still no model call for the keyword turn
    say(b, ASK)
    assert asked.requests[0]["messages"] == [
        {"role": "user", "content": NOTED},
        {"role": "assistant", "content": "I'll remember that"},
        {"role": "user", "content": ASK}]
    assert [f.text for f in ctx.memory.items()] == ["my test word is pineapple"]


@pytest.mark.parametrize("kind", KINDS)
def test_what_is_heard_and_shown_is_unchanged(tmp_path, kind):
    b, _, _ = _brain(kind, tmp_path)
    result = {}
    assert say(b, SAY, result) == ["I'll remember that, sir."]
    assert result == {"links": [], "silent_text": None}


@pytest.mark.parametrize("kind", KINDS)
def test_a_project_keeps_the_note_and_a_reload_shows_it(tmp_path, kind):
    store = Projects(tmp_path / "projects")
    store.open("boat")
    b, _, _ = _brain(kind, tmp_path, projects=store)
    assert say(b, SAY) == ["I'll remember that, sir."]
    [e] = store.exchanges("boat")
    assert e["jarvis"] == "I'll remember that, sir."  # the answer kept is what was said, as before
    assert e["user"] == NOTED  # model-only, like the picture notes: the page has its own log
    # a restart: a new brain reads the project's chat back from the file
    b2, asked2, _ = _brain(kind, tmp_path, projects=store)
    say(b2, ASK)
    assert asked2.requests[0]["messages"] == [
        {"role": "user", "content": NOTED},
        {"role": "assistant", "content": "I'll remember that, sir."},
        {"role": "user", "content": ASK}]


def test_the_fold_reads_the_note_with_the_exchange():
    assert "User: " + NOTED + "\nJarvis: I'll remember that, sir." in fold_input(
        "", [{"user": NOTED, "jarvis": "I'll remember that, sir."}])


def test_the_note_leaves_with_its_turn_when_trimmed(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.brain.BUDGET_API", 600)  # tokens: about 2,400 characters
    turns = [Turn([f"Answer {i}."]) for i in range(12)]
    b, asked, _ = _brain("api", tmp_path, turns=turns)
    say(b, SAY)
    for i in range(10):
        say(b, f"question {i} " + "x" * 300)
    assert asked.requests[1]["messages"][0]["content"] == NOTED  # still in the budget in the first turns
    assert all(m["content"] != NOTED for m in asked.requests[-1]["messages"])
    assert asked.requests[-1]["messages"][0]["role"] == "user"


@pytest.mark.parametrize("text", [
    "Remember that my PIN is 1234.",  # refused: nothing saved
    "What do you remember about me?",  # a read
])
def test_a_keyword_turn_that_changed_nothing_has_no_note(tmp_path, text):
    b, _, _ = _brain("api", tmp_path)
    say(b, text)
    assert b.messages[0] == {"role": "user", "content": text}


def test_remembering_again_has_no_note(tmp_path):
    b, _, _ = _brain("api", tmp_path)
    say(b, SAY)
    assert say(b, SAY) == ["I already remember that, sir."]
    assert b.messages[2] == {"role": "user", "content": SAY}


def test_the_model_path_is_unchanged(tmp_path):
    b, asked, _ = _brain("api", tmp_path, turns=(
        Turn(content=[tool_use("remember", {"fact": "my test word is pineapple"})], stop_reason="tool_use"),
        Turn(["I'll remember that, sir."])))
    say(b, "My test word is pineapple, by the way.")
    assert b.messages[0] == {"role": "user", "content": "My test word is pineapple, by the way."}
    assert all(KEYWORD_DONE not in str(m["content"]) for m in b.messages)


def test_music_has_no_note(tmp_path):
    b, _, ctx = _brain("api", tmp_path)
    ctx.spotify.pause.return_value = "Paused."
    ctx.spotify.last_ok = True
    say(b, "pause")
    assert b.messages[0] == {"role": "user", "content": "pause"}


# --- the other keyword commands that change something ------------------------------------------------
def test_forget_has_the_note(tmp_path):
    b, _, ctx = _brain("api", tmp_path)
    ctx.memory.add("my test word is pineapple")
    assert say(b, "Forget my test word.") == ["Forgotten: my test word is pineapple, sir."]
    assert b.messages[0] == {"role": "user", "content": KEYWORD_DONE + "\nForget my test word."}


def test_a_timer_has_the_note(tmp_path):
    b, _, ctx = _brain("api", tmp_path)
    ctx.reminders = Reminders(tmp_path / "r.json")
    assert say(b, "Set a timer for 10 minutes.") == ["Timer set for 10 minutes, sir."]
    assert b.messages[0] == {"role": "user", "content": KEYWORD_DONE + "\nSet a timer for 10 minutes."}


def test_cancelling_and_snoozing_have_the_note_and_listing_has_none(tmp_path):
    b, _, ctx = _brain("api", tmp_path)
    ctx.reminders = Reminders(tmp_path / "r.json")
    say(b, "Set a timer for 10 minutes.")
    say(b, "what timers do i have")
    assert b.messages[2] == {"role": "user", "content": "what timers do i have"}
    assert say(b, "cancel the timer")[0].startswith("Cancelled")
    assert b.messages[4] == {"role": "user", "content": KEYWORD_DONE + "\ncancel the timer"}
    assert say(b, "snooze") == ["There's nothing to snooze, sir."]  # nothing changed: no note
    assert b.messages[6] == {"role": "user", "content": "snooze"}


def test_snoozing_has_the_note(tmp_path):
    b, _, ctx = _brain("api", tmp_path)
    t = [1000.0]
    ctx.reminders = Reminders(tmp_path / "r.json", clock=lambda: t[0])
    ctx.reminders.add_timer(60)
    t[0] = 1060.0
    ctx.reminders.pop_due()  # it went off
    t[0] = 1070.0
    assert say(b, "snooze") == ["Snoozed for 10 minutes, sir."]
    assert b.messages[0] == {"role": "user", "content": KEYWORD_DONE + "\nsnooze"}


class _PC:
    def lock(self):
        return Changed("Locking the PC")

    def volume(self, level=None, step=None, mute=None):
        return Changed("PC sound muted")


@pytest.mark.parametrize("text", ["Lock the PC.", "mute the computer"])
def test_pc_commands_have_the_note(tmp_path, text):
    b, _, ctx = _brain("api", tmp_path)
    ctx.pc = _PC()
    say(b, text)
    assert b.messages[0] == {"role": "user", "content": KEYWORD_DONE + "\n" + text}


def test_closing_a_project_has_the_note(tmp_path):
    store = Projects(tmp_path / "projects")
    store.open("boat")
    b, _, ctx = _brain("api", tmp_path, projects=store)
    ctx.project_tools = ProjectTools(store)
    say(b, "close the project")
    assert store.current() is None
    assert b.messages[0] == {"role": "user", "content": KEYWORD_DONE + "\nclose the project"}


class _CalClient:
    def __init__(self):
        start = datetime(2026, 12, 7, 18, 0).astimezone()
        self.stored = [Event("abc", "presentation", start, start + timedelta(hours=1), False, False)]

    def events(self, start, end):
        return [e for e in self.stored if e.end > start and e.start < end]

    def delete(self, event_id):
        return True


@pytest.mark.parametrize("answer, noted", [("Yes, please.", True), ("no", False)])
def test_a_yes_that_removes_an_event_has_the_note(tmp_path, answer, noted):
    remove = Turn(content=[tool_use("calendar_remove", {"which": "presentation", "date": None})],
                  stop_reason="tool_use")
    b, _, ctx = _brain("api", tmp_path, turns=(remove,))
    now = datetime(2026, 12, 5, 20, 0).astimezone().timestamp()
    ctx.calendar = Calendar(_CalClient(), clock=lambda: now)
    say(b, "remove the presentation")
    said = say(b, answer)
    assert said == (["Removed, sir."] if noted else ["Kept it, sir."])
    assert b.messages[-2]["content"] == (KEYWORD_DONE + "\n" + answer if noted else answer)
