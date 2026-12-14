"""The Notes view's page checks: its module, its stylesheet and the sentences it promises."""
import re
from pathlib import Path

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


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


def test_the_view_registers_itself_and_uses_the_core():
    js = read("js/views/notes.js")
    assert 'register("notes"' in js
    for name in ("filterNotes", "countNotes", "plural", "when", "copyText", "askConfirm", "formDialog", "openSheet",
                 "busy", "failed"):
        assert name in js, name


def test_the_view_talks_to_the_notes_routes():
    js = read("js/views/notes.js")
    assert 'get("/api/notes")' in js
    assert "/api/notes/read?" in js
    for route in ("/api/notes/new", "/api/notes/append", "/api/notes/delete"):
        assert f'post("{route}"' in js, route
    assert 'on("notes"' in js and 'on("phase"' in js


def test_the_view_says_what_the_spec_says():
    js = read("js/views/notes.js")
    for sentence in (
        "Filter notes",
        "New note",
        "Save note",
        "General notes, saved on the Desktop",
        "In the project ",
        "Jarvis couldn't list the notes: ",
        "Retry",
        "No notes yet",
        "Notes Jarvis makes go on your Desktop, or into the open project.",
        "Or say “Make a note: buy epoxy”.",
        "No notes match “",
        "Add a line to this note…",
        "Saved in ",
        "Open it in Notepad on the PC for the rest.",
        "The note goes to the Recycle Bin, where Restore brings it back.",
        " is in the Recycle Bin.",
        "Copied.",
        "Copying isn't possible here: select the text and copy it instead.",
        "Project: ",
    ):
        assert sentence in js, sentence
    assert "maxLength: 2000" in js
    assert "max: 60" in js and "max: 20000" in js
    assert 'cls: "dlg-notes"' in js


def test_the_view_never_swallows_a_failed_action():
    js = read("js/views/notes.js")
    assert ".catch(failed)" in js
    assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", js)


def test_groups_are_buttons_that_say_whether_they_are_open():
    js = read("js/views/notes.js")
    assert "aria-expanded" in js
    assert "aria-controls" in js


def test_the_reader_text_and_path_can_be_selected():
    css = read("css/notes.css")
    assert len(re.findall(r"user-select:\s*text", css)) >= 2
    assert re.search(r"\.dlg-notes \.note-text", css)
    assert re.search(r"\.dlg-notes \.note-path", css)


def test_every_notes_selector_names_the_view_or_its_dialogs():
    selectors = top_level_selectors(read("css/notes.css"))
    assert selectors
    for sel in selectors:
        for part in sel.split(","):
            assert "#view-notes" in part or ".dlg-notes" in part, part


def test_the_stylesheet_uses_the_phone_rules():
    css = read("css/notes.css")
    assert "@media (max-width: 719px)" in css
    assert "-webkit-line-clamp" in css


def test_the_view_keeps_its_guards_and_follows_the_reader():
    js = read("js/views/notes.js")
    for piece in ("mine !== seq", "setTimeout(load, REFRESH_MS)", "findByKey(", "query.trim()",
                  "there any more.", "Added to "):
        assert piece in js, piece
    assert "sheet-foot" in read("css/notes.css")
