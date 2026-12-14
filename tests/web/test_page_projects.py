"""The Projects view's page checks: its routes, its sentences, the menu, the marked open row, the rename edit, the css."""
import re
from pathlib import Path

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def js():
    """The view's code with string concatenations joined (a sentence may be split over lines)."""
    return re.sub(r'"\s*\+\s*"', "", read("js/views/projects.js"))


def css():
    return read("css/projects.css")


def top_level_rules(text):
    """(selector, body) of every rule outside @-blocks (comments stripped)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, depth, start, open_at = [], 0, 0, 0
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                sel, open_at = " ".join(text[start:i].split()), i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                start = i + 1
                if not sel.startswith("@"):
                    out.append((sel, text[open_at + 1:i]))
    return out


def test_the_view_uses_every_project_route():
    code = js()
    for route in ("/api/projects/new", "/api/projects/rename", "/api/projects/delete", "/api/projects/open",
                  "/api/projects/close"):
        assert route in code, route


def test_the_view_registers_itself_and_reads_the_store():
    code = js()
    assert 'register("projects"' in code
    assert 'title: "Projects"' in code
    assert 'on("projects"' in code
    assert "state.projects" in code
    assert "filterByName(" in code
    assert "setCount(" in code and "setSummary(" in code


def test_the_summary_and_the_empty_state_use_the_specs_sentences():
    code = js()
    assert "· ${open} is open" in code and "none open" in code
    assert "No projects yet" in code
    assert "A project keeps its own chat, notes and pictures, and Jarvis remembers what it is about." in code
    assert "Or say “Start a project called boat”." in code
    assert "Find a project" in code and "New project" in code


def test_new_project_is_a_form_dialog_with_a_counter():
    code = js()
    assert "formDialog(" in code
    assert 'cls: "dlg-projects"' in code
    assert "Letters, digits, spaces and dashes." in code
    assert "NAME_MAX = 40" in code and "max: NAME_MAX" in code and "counter: true" in code
    assert "Create and open" in code
    assert "answer.said" in code or ".said" in code


def test_rows_are_marked_and_have_a_menu():
    code = js()
    assert "aria-current" in code
    assert "menuButton(" in code
    assert "`More for ${" in code
    for item in ("Open the project", "Close the project", "Go to its chat", "Show its notes", "Rename", "Delete…"):
        assert item in code, item
    assert 'go("notes"' in code and 'go("chat"' in code
    assert '"divider"' in code and "danger: true" in code


def test_rename_is_an_inline_field_that_keeps_its_errors_under_it():
    code = js()
    assert "maxLength: NAME_MAX" in code and "NAME_MAX = 40" in code
    assert "`Renamed to ${" in code
    assert 'role: "alert"' in code
    assert '"Escape"' in code and "preventDefault()" in code
    assert ".select()" in code
    assert "holdsInput(" in code


def test_delete_asks_and_names_what_is_kept():
    code = js()
    assert "askConfirm(" in code
    assert "`Delete ${" in code
    assert "It is open: Jarvis closes it first. " in code
    assert ("Its chat, record, pictures and notes go to the Recycle Bin, where Restore brings them back. "
            "Its CAD folder in Documents is not touched.") in code
    assert "is in the Recycle Bin." in code
    assert code.index("askConfirm(") < code.index("/api/projects/delete")


def test_one_click_actions_toast_their_failure_and_never_swallow_it():
    code = js()
    assert "failed" in code and ".catch(failed)" in code
    assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", code)


def test_the_view_never_writes_html_and_uses_no_popups():
    code = js()
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "alert(", "confirm(", "location.hash", "replaceState"):
        assert bad not in code, bad


def test_a_long_project_name_is_cut_with_an_ellipsis():
    rules = top_level_rules(css())
    cut = [sel for sel, body in rules if "text-overflow: ellipsis" in body and "overflow: hidden" in body]
    assert cut, "a rule with text-overflow: ellipsis and overflow: hidden"
    assert all("#view-projects" in sel for sel in cut)


def test_the_open_row_has_the_cyan_edge_and_the_tag():
    code = js()
    assert 'classList.toggle("current", open)' in code
    assert "row.tag.hidden = !open" in code
    assert "Open" in code and "tag" in code


def test_the_stylesheet_only_names_this_view_and_uses_the_spacing_scale():
    text = css()
    assert top_level_rules(text)
    for sel, _ in top_level_rules(text):
        for part in sel.split(","):
            assert "#view-projects" in part or ".dlg-projects" in part, part
    body = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for prop, value in re.findall(r"(?<![-\w])(padding|margin|gap)[\w-]*\s*:\s*([^;}]+)", body):
        assert not re.search(r"\b(?:[3-9]|\d\d+)px", value), f"{prop}: {value}"
    assert not re.search(r"font-size:\s*(?:[0-9]|1[01])px", body)


def test_focus_is_kept_after_open_close_and_a_second_rename():
    code = js()
    assert ".finally(" in code and "document.body" in code
    assert "editing.name !== name) stopRename(false)" in code
    assert "if (!row.renameBtn.disabled) submitRename(row)" in code
    assert "answer.name !== row.name" in code
