"""The Reminders view's page checks: its routes, its sentences and its rules, and its pure helpers run in Node."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"
NODE = shutil.which("node")


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def view():
    return read("js/views/reminders.js")


def test_the_view_talks_to_the_reminder_routes():
    js = view()
    assert "/api/reminders/" in js
    assert "/api/reminders/timer" in js and "/api/reminders/reminder" in js
    assert "encodeURIComponent(item.id)}/cancel" in js


def test_cancel_is_a_one_click_action_that_tells_the_user_when_it_fails():
    js = view()
    assert re.search(r"\.catch\(\(err\) => \{[\s\S]*?failed\(err\)", js)  # the failure is shown, not swallowed
    assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", js)
    assert "askConfirm" not in js  # cancelling asks nothing


def test_the_add_card_has_its_words_and_limits():
    js = view()
    for text in ("Timer", "Reminder", "Minutes", "Name", "(optional)", "Start timer", "Remind me to", "Add reminder",
                 "Date", "Time", "(24-hour)", "Nothing running", "Say “Set a timer for 10 minutes”, or add one here.",
                 "Reminders also reach your phone when you're away from the PC (Settings, Reminders).",
                 "Timer set: ", "Reminder set for "):
        assert text in js, text
    assert 'maxLength: 40' in js and 'maxLength: 200' in js
    assert 'min: "1"' in js and 'max: "1440"' in js
    assert "[5, 10, 15, 25, 45, 60]" in js
    assert "aria-pressed" in js
    assert 'role: "alert"' in js


def test_the_view_writes_no_html_and_no_popups():
    js = view()
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert banned not in js, banned
    assert not re.search(r"\b(alert|confirm)\(", js)
    assert "×" not in js


def test_the_stylesheet_styles_only_the_view_and_has_no_stray_spacing():
    css = re.sub(r"/\*.*?\*/", "", read("css/reminders.css"), flags=re.S)
    assert "#view-reminders" in css
    for prop, value in re.findall(r"(?<![-\w])(padding|margin|gap)[\w-]*\s*:\s*([^;}]+)", css):
        assert not re.search(r"\b(?:[3-9]|\d\d+)px", value), f"{prop}: {value}"
    assert "prefers-reduced-motion" in css


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed: the view's helpers were not run")
def test_the_pure_helpers_in_node():
    code = """
import { timeFromText, awayLabel, whenLine } from %s;
const out = {
  times: ["9:30", "09.30", "0930", "930", "24:00", "9:60", "", "ab", " 18:05 "].map(timeFromText),
  away: [awayLabel(100, 200), awayLabel(130, 100), awayLabel(100 + 300, 100), awayLabel(100 + 19 * 3600, 100),
         awayLabel(100 + 3 * 86400, 100), awayLabel(100 + 3600, 100)],
};
const base = new Date(2026, 11, 13, 14, 0).getTime() / 1000;
out.line = whenLine("2026-12-14", "09:30", base, "en-GB");
out.bad = [whenLine("", "09:30", base, "en-GB"), whenLine("2026-12-14", "99", base, "en-GB"), whenLine("2026-02-31", "09:30", base, "en-GB")];
console.log(JSON.stringify(out));
""" % json.dumps((STATIC / "js/views/reminders.js").as_uri())
    run = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["times"] == ["09:30", "09:30", "09:30", "09:30", None, None, None, None, "18:05"]
    assert out["away"] == ["already past", "in under a minute", "in 5 minutes", "in 19 hours", "in 3 days", "in 1 hour"]
    assert out["line"] == {"when": "Monday 14 December, 09:30", "away": "in 20 hours"}
    assert out["bad"] == [None, None, None]


def test_keyboard_cancel_keeps_focus_and_inputmode_is_a_real_property():
    js = view()
    assert "inputMode:" in js and "inputmode:" not in js          # h() sets properties, not attributes
    assert "pendingFocusId = item.id" in js                       # busy() blurs the button before render()
    assert "btn.focus(" in js                                     # a failed cancel gives focus back
    assert js.count("ui.date.min = todayInputValue()") == 2       # on show and on a new day
