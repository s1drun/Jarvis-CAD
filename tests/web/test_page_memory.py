"""The Memory view's page checks: its module, its sentences, its routes and its stylesheet."""
import re

from test_page import read, top_level_selectors

JS = "js/views/memory.js"
CSS = "css/memory.css"


def test_memory_uses_the_routes():
    js = read(JS)
    assert "/api/memories/add" in js
    assert "/edit`" in js and "/forget`" in js
    assert "/api/memories/clear" in js
    assert "encodeURIComponent(" in js


def test_forget_everything_asks_in_the_page():
    js = read(JS)
    assert "askConfirm(" in js
    assert "Forget everything Jarvis remembers about you?" in js
    assert "The one fact goes. This can't be undone." in js
    assert "go. This can't be undone." in js
    assert "Forget it" in js and "Forget all ${" in js


def test_memory_sentences():
    js = read(JS)
    for text in [
        "Jarvis will remember that.",
        "Jarvis already remembers that.",
        "That fact was forgotten meanwhile.",
        "Something Jarvis should remember",
        "Search memories",
        "Forget everything",
        "Jarvis doesn't remember anything about you yet.",
        "Facts help him answer the way you like: say",
        "Remember that I take my coffee black",
        "Say “Remember that…” or “Forget that…”.",
    ]:
        assert text in js, text
    assert 'maxlength: 200' in js or "maxLength: 200" in js
    assert "Edit: ${" in js and "Forget: ${" in js


def test_memory_one_click_actions_tell_the_user():
    js = read(JS)
    assert ".catch(failed)" in js
    assert re.search(r"/forget`\)\s*\.catch\(failed\)", js) or re.search(r"/forget`[^;]*\.catch\(failed\)", js)
    assert re.search(r"/api/memories/clear\"[^;]*\.catch\(failed\)", js)
    assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", js)


def test_memory_keeps_an_open_edit():
    js = read(JS)
    assert "holdsInput(" in js
    assert 'on("memories"' in js or "on(\"memories\"" in js
    assert "sortMemories(" in js and "filterMemories(" in js
    assert "setCount(" in js and "setSummary(" in js


def test_memory_builds_no_html_strings():
    js = read(JS)
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js
    assert "alert(" not in js and "confirm(" not in js.replace("askConfirm(", "")


def test_memory_stylesheet_is_scoped():
    text = read(CSS)
    parts = [p.strip() for sel in top_level_selectors(text) for p in sel.split(",")]
    assert parts
    for part in parts:
        assert "#view-memory" in part or ".dlg-memory" in part, part
    assert "var(--space-" in text
    assert not re.search(r"(?:padding|margin|gap)[a-z-]*:[^;]*\b(?:[3-9]|\d{2,})px", text)


def test_memory_review_fixes():
    css = read(CSS)
    js = read(JS)
    assert re.search(r"\.l-date\s*\{[^}]*white-space:\s*nowrap", css)
    assert re.search(r"\.l-date\s*\{[^}]*min-width:\s*76px", css)
    assert "state.memories.length !== n" in js          # a fact arrived while the dialog was open
    assert "editing.value !== editing.original" in js   # a second Edit does not drop typed text
    assert "editError" in js                            # one reused role=alert node
    assert ".edit-foot .btn:first-of-type { margin-left: auto; }" in css


def test_memory_marks_the_facts_jarvis_saved_by_himself():
    js = read(JS)
    assert 'fact.source === "auto"' in js
    assert '"Auto"' in js and "Saved by Jarvis from a chat" in js
    assert re.search(r"#view-memory [^{]*\.l-auto\s*\{", read(CSS))
