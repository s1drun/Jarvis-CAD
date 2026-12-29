"""The Settings view's page checks: js/views/settings.js, js/views/settings-draft.js, js/push.js, css/settings.css.

The draft's dirty rules themselves are run in tests/web/js/settings-draft.test.mjs.
"""
import re
from pathlib import Path

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def settings_js():
    return read("js/views/settings.js")


def top_level_selectors(text):
    """Selectors of rules outside @media and other @-blocks, in order (comments stripped)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                out.append(" ".join(text[start:i].split()))
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                start = i + 1
    return [s for s in out if not s.startswith("@")]


# --- layout ------------------------------------------------------------------------------------------

def test_settings_are_grouped_in_sections_with_about_last():
    assert """const SECTIONS = [
  { id: "voice", title: "Voice" }, { id: "brain", title: "Brain" },
  { id: "weather", title: "Weather and mornings" }, { id: "reminders", title: "Reminders" },
  { id: "usage", title: "Claude usage" }, { id: "about", title: "About" },
];""" in settings_js()


def test_settings_hints_are_short():
    code = settings_js()
    assert "Higher: fewer false wakes." not in code  # the slider's end labels already say it
    assert re.search(r'class: "range-ends", id: "s-wake-hint"', code) and '"aria-describedby": "s-wake-hint"' in code
    assert "Away: no keyboard or mouse for 5 minutes, or Jarvis paused or muted." in code
    assert "Lower: hears you more easily" not in code
    for piece in ("Wakes more easily", "Fewer false wakes", 'min: "0.1"', 'max: "0.95"', 'step: "0.05"'):
        assert piece in code, piece


def test_save_confirms_with_saved_and_the_version_shows():
    code = settings_js()
    assert '"Saved"' in code and "SAVED_MS = 2000" in code and "`Jarvis ${" in code


def test_settings_have_the_brain_controls():
    code = settings_js()
    for piece in ("brain_mode", "local_model", "local_models", "ollama pull", '"Local (this PC)"', '"api"', '"local"'):
        assert piece in code, piece


def test_settings_have_the_morning_briefing():
    assert "morning_briefing" in read("js/views/settings-draft.js")
    code = settings_js()
    assert "morning_briefing" in code
    assert "When I sit down in the morning" in code and "Only when I ask" in code


def test_settings_have_the_phone_reminder_controls():
    code = settings_js()
    for piece in ("phone_reminders", '"away"', '"always"', '"off"', "When I'm away from the PC", "push-switch",
                  "Reminders on this device", "push-note", "Applies at once, on this device only"):
        assert piece in code, piece
    push = read("js/push.js")
    for piece in ("/api/push/key", "/api/push/subscribe", "/api/push/unsubscribe", "/sw.js", "pushManager.subscribe",
                  "requestPermission", "Add Jarvis to your home screen to get reminders here",
                  "This browser can't show reminders from Jarvis", "Reminders will reach this device",
                  "Notifications are blocked for Jarvis in this browser's settings",
                  "export function startPush(switchEl, noteEl)"):
        assert piece in push, piece


def test_the_page_sends_its_subscription_again_when_it_loads_with_the_switch_on():
    push = read("js/push.js")
    show = push[push.index("async function pushShow"):push.index("async function pushOn")]
    assert 'post("/api/push/subscribe", sub.toJSON())' in show
    assert "startPush(" in settings_js()


def test_settings_have_a_claude_usage_section():
    code = settings_js()
    assert '"Claude usage"' in code and "state.usage" in code and "LOCAL_FREE" in code
    assert '"/api/usage"' in code


def test_showing_settings_refreshes_the_models_and_the_figures_quietly():
    code = settings_js()
    assert re.search(r'get\("/api/settings"\)[^;]*\.catch\(\(\) => \{\}\)', code)
    assert re.search(r'get\("/api/usage"\)[^;]*\.catch\(\(\) => \{\}\)', code)


def test_the_voice_preview_reports_failures_in_the_save_bar():
    code = settings_js()
    assert 'post("/api/voice/preview", { voice: ' in code
    assert 'id: "settings-error", role: "alert"' in code


# --- the draft and the save bar ----------------------------------------------------------------------

def test_the_save_bar_says_what_is_unsaved():
    code = settings_js()
    for piece in ('id: "save-bar"', 'id: "save-state", role: "status"', '"No unsaved changes"', '"Discard"',
                  '"Save"', '" changes"', 'id: "save"', "unsavedText(", 'post("/api/settings", '):
        assert piece in code, piece


def test_unsaved_rows_say_changed():
    code = settings_js()
    assert '"is-changed"' in code and '"Changed"' in code and "changed-dot" in code
    assert "#view-settings .set-row.is-changed" in read("css/settings.css")


def test_leaving_with_unsaved_changes_asks_first():
    code = settings_js()
    for piece in ("canLeave", "askConfirm(", '"Discard 1 unsaved change?"', "`Discard ${n} unsaved changes?`",
                  "`Not saved: ${", 'yes: "Discard"', 'no: "Keep editing"', "holdsInput("):
        assert piece in code, piece


def test_the_draft_module_is_pure():
    draft = read("js/views/settings-draft.js")
    for name in ("document", "window", "navigator", "location"):
        assert not re.search(rf"\b{name}\b", draft), name
    for name in ("FIELDS", "LABELS", "fromServer", "normalise", "createDraft", "edit", "serverUpdate", "changes",
                 "afterSave", "discard", "unsavedText"):
        assert re.search(rf"export (?:const|function) {name}\b", draft), name


def test_settings_styles_only_itself():
    for sel in top_level_selectors(read("css/settings.css")):
        for part in sel.split(","):
            assert "#view-settings" in part or ".dlg-settings" in part, part


def test_settings_touch_targets_are_big_enough_on_the_phone():
    css = read("css/settings.css")
    assert "min-height: 44px" in css
    coarse = css[css.index("@media (pointer: coarse)"):]
    assert "input[type=range]" in coarse  # the wake slider too (the scenario measures every control)


def test_settings_have_the_automatic_memory_switch():
    code = settings_js()
    assert "Remember things automatically" in code and "auto_memory" in code
    assert 'role: "switch"' in code
    assert "auto_memory" in read("js/views/settings-draft.js")


def test_settings_offer_unrestricted_answers_only_when_an_addon_is_set_up():
    code = settings_js()
    assert '["true", "Unrestricted"]' in code and "unrestricted_ready === true" in code
    assert 'edit(draft, "unrestricted", draft.saved.unrestricted)' in code  # no unsaved choice left in a hidden row
    assert "#view-settings .set-row[hidden] { display: none; }" in read("css/settings.css")  # the grid beats hidden
