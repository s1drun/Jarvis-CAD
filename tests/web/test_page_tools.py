"""The Tools & skills view's page checks: its module, its stylesheet and the sentences it shows."""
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


def test_the_view_registers_with_its_title_and_the_two_parts():
    js = read("js/views/tools.js")
    assert 'register("tools"' in js and 'title: "Tools & skills"' in js
    assert "tools-own" in js and "tools-builtin" in js


def test_the_next_branch_has_its_seams():
    js = read("js/views/tools.js")
    assert "export function renderBuiltin(host, builtin)" in js
    assert re.search(r"const view = \{ builtin: null, own: null", js)
    assert "function renderOwn" in js  # the named place the own-tools and skills sections go


def test_the_sentences_are_exact():
    js = read("js/views/tools.js")
    assert "Your own tools and skills arrive with the next update." not in js  # they have arrived
    assert "Part of Jarvis. Always on; they can't be edited." in js
    assert "Jarvis couldn't list his tools: " in js
    assert "Claude only" in js and "Retry" in js
    assert "Built in · " in js
    assert "Runs on this PC with your rights" in js and "What Jarvis sees" in js


def test_the_list_comes_from_the_route_and_groups_are_collapsible():
    js = read("js/views/tools.js")
    assert 'get("/api/tools/builtin")' in js
    assert "aria-expanded" in js and "aria-controls" in js


def test_nothing_here_writes_html_or_popups():
    for rel in ("js/views/tools.js", "js/views/tools-own.js", "js/pc.js"):
        js = read(rel)
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "alert(", "confirm(", "innerText", "document.write"):
            if bad == "confirm(":
                js = js.replace("askConfirm(", "")
            assert bad not in js, (rel, bad)


def test_the_stylesheet_styles_only_this_view_and_only_from_tokens():
    css = read("css/tools.css")
    selectors = top_level_selectors(css)
    assert selectors
    for sel in selectors:
        for part in sel.split(","):
            assert "#view-tools" in part or ".dlg-tools" in part, part
    for value in re.findall(r"(?:padding|margin|gap)[a-z-]*:\s*([^;}]+)", css):
        for px in re.findall(r"(\d+(?:\.\d+)?)px", value):
            assert float(px) < 3, value
    assert "focus-visible" in css
    assert "44px" in css


def test_the_summary_column_is_one_straight_column():
    css = read("css/tools.css")
    assert "grid-template-columns: 180px minmax(0, 1fr) auto" in css
    assert "minmax(150px, auto)" not in css


def test_behaviour_is_in_the_code_not_only_the_words():
    js = read("js/views/tools.js")
    assert "open: new Set()" in js and "hidden: !open" in js
    assert re.search(r'local === false \? h\("span", \{ class: "tag", text: "Claude only" \}\)', js)
    assert "`Built in · ${totalOf(" in js
    assert "list.hidden = !now" in js and 'setAttribute("aria-expanded"' in js


def test_focus_returns_to_the_heading_after_a_rebuild():
    js = read("js/views/tools.js")
    assert "hadFocus" in js and 'getElementById("h-tools")' in js


# --- own tools and skills (spec 12.4) --------------------------------------------------------------

def _function(js, name):
    """The text of a top-level function, up to the next top-level function."""
    start = js.index(f"function {name}(")
    nxt = js.find("\nfunction ", start + 1)
    nxt_async = js.find("\nasync function ", start + 1)
    ends = [n for n in (nxt, nxt_async) if n > 0]
    return js[start:min(ends) if ends else len(js)]


def test_the_view_reads_the_own_lists_and_follows_the_event():
    js = read("js/views/tools.js")
    assert 'from "./tools-own.js"' in js
    assert 'get("/api/addons")' in js and '"/api/addons/reload"' in js and '"/api/pc/addons/open"' in js
    assert 'on("addons"' in js
    assert "ctx.setCount(s.addons.waiting)" in js  # the waiting count on the rail and the More sheet
    assert 'get("/api/tools/builtin")' in js  # built-in tools still come from their own route


def test_a_row_never_switches_anything_on():
    js = read("js/views/tools.js")
    row = _function(js, "ownRow")
    assert "Switch off" in row and "Open" in row
    assert "Switch on" not in row and "/on`" not in row
    assert js.count('"Switch on"') == 2  # the opened item's button and its dialog's answer


def test_the_opened_item_acts_through_the_routes_with_the_hash_on_screen():
    js = read("js/views/tools.js")
    for piece in ("`/api/addons/skills/${encode(item.name)}/on`", "`/api/pc/addons/tools/${encode(item.name)}/on`",
                  "`/api/pc/addons/tools/${encode(item.name)}/test`", "/save`", "/off`", "/delete`",
                  "`/api/addons/${e.kind}/${encode(e.item.name)}`"):
        assert piece in js, piece
    assert "sha256_before: isNew ? null : e.item.sha256" in js
    assert "{ sha256: item.sha256 }" in js and "{ sha256: item.sha256, args: read.args }" in js
    for asked in ("switchOnText(", "testRunText(", "deleteText("):
        assert asked in js, asked
    assert js.count("askConfirm(") >= 4  # switch on, test run, delete, closing with unsaved text
    assert "holdsInput(" in js
    assert "CHANGED_OPEN" in js and "CHANGED_ON" in js


def test_tool_code_and_skill_text_reach_the_page_only_as_text():
    js = read("js/views/tools.js")
    assert "e.box.value = item.text" in js and "e.box.value = e.start" in js
    assert 'h("textarea"' in js and 'wrap: "off"' in js and "spellcheck: false" in js
    assert 'h("pre", { class: "raw", text: item.sees })' in js
    assert "text: result.traceback" in js and "text: result.printed" in js


def test_what_only_the_window_may_do_is_disabled_elsewhere_with_a_sentence():
    js = read("js/views/tools.js")
    assert "PC_LINE" in js and "LOOK_ONLY" in js
    assert "buttons(" in js and "gate(" in js
    assert "rules.switchOn" in js and "rules.testRun" in js and ").openFolder" in js


def test_the_owner_only_sentence_is_the_servers():
    from jarvis.web.errors import OWNER_ONLY

    own = read("js/views/tools-own.js")
    expected = OWNER_ONLY.replace('"', '\\"')
    assert f'export const OWNER_ONLY = "{expected}";' in own


def test_the_changed_on_disk_sentence_is_the_stores():
    """The page reads the item again only after the store's "changed since it was shown" 409, not after any 409
    (a test run that is already going is a 409 too)."""
    from jarvis.addons.files import CHANGED_SINCE

    own = read("js/views/tools-own.js")
    assert f'const CHANGED_TAIL = "{CHANGED_SINCE.replace("{name}", "")}";' in own
    assert "changedOnDisk(err)" in _function(read("js/views/tools.js"), "act")


def test_the_opened_item_is_a_dialog_of_this_view():
    js = read("js/views/tools.js")
    assert '"modal wide dlg-tools"' in js and "openDialog(dialog" in js
    css = read("css/tools.css")
    assert ".dlg-tools .code-box" in css and "white-space: pre" in css
    assert ".dlg-tools .gutter" in css and "font: 13px/20px var(--mono)" in css  # numbers and code share one line height
    assert ".dlg-tools .runs-here .ic { color: var(--danger); }" in css  # coral: attention, never amber
    assert "amber" not in css


def test_the_phone_gets_tabs_and_big_targets():
    css = read("css/tools.css")
    phone = css[css.index("@media (max-width: 719px)"):]
    assert '.ts-tabs { display: flex;' in phone and "min-height: 44px" in phone
    assert ".folder-line .icon-btn { width: 44px; height: 44px; margin-left: auto; }" in phone
    assert ".own-row .row-actions .btn { min-height: 44px; }" in phone


# --- the fix pass after the final review (the behaviour itself runs in tools/scenarios/tools.json) --------------

def test_a_file_jarvis_cant_show_is_read_only_and_never_saved():
    js = read("js/views/tools.js")
    assert "e.box.readOnly = " in js and "boxLabel(" in js and "CANT_SHOW" in js
    assert "rules.save.enabled" in js  # Save follows the save rule, which refuses a read-only item


def test_lines_wider_than_the_box_get_a_note_and_marks():
    js = read("js/views/tools.js")
    assert "new ResizeObserver(" in js and "wideLines(" in js and "wideText(" in js and "gutterParts(" in js
    assert "{ wide: e.far.length > 0 }" in js  # the switch-on question repeats it
    css = read("css/tools.css")
    assert ".dlg-tools .gutter .wide" in css and ".dlg-tools .box-note.attn" in css
    assert 'wrap: "off"' in js  # the box still never wraps (spec 12.4)


def test_a_409_reads_the_item_again_and_compares_with_the_row_seen_at_opening():
    js = read("js/views/tools.js")
    conflict = _function(js, "afterConflict")
    assert 'post("/api/addons/reload")' in conflict and "reloadItem(e, false)" in conflict
    assert "changedOnDisk(err)" in _function(js, "act")
    sync = _function(js, "syncItem")
    assert "e.rowSha" in sync and "e.item.sha256" not in sync.split("const shown")[0]


def test_focus_goes_to_the_button_that_took_the_place():
    js = read("js/views/tools.js")
    assert "focusAfter(e, e.off)" in _function(js, "switchOn")
    assert "focusAfter(e, e.on)" in _function(js, "switchItemOff")
    assert "focusAfter(e, e.box)" in _function(js, "save")


def test_the_page_says_what_a_tool_is_the_rule_and_where_deleted_items_go():
    js = read("js/views/tools.js")
    assert "TOOLS_SUB" in js and "RULE_LINE" in js
    assert 'folderLine("removed", data)' in js and '"Deleted items"' in js
    assert "saveHint(" in js and "savedText(" in js


def test_the_more_tab_shows_the_waiting_count_and_the_sheet_names_own_items():
    html = read("index.html")
    more = html[html.index('id="tab-more"'):]
    more = more[:more.index("</button>")]
    assert 'data-count-for="tools"' in more
    assert "<small>Built-in tools, and your own tools and skills</small>" in html
    assert "What Jarvis can do, grouped by area" not in html


def test_on_the_phone_names_break_only_at_underscores_and_the_summary_wraps():
    js = read("js/views/tools.js")
    assert "titleParts(" in js and 'h("wbr")' in js
    css = read("css/tools.css")
    phone = css[css.index("@media (max-width: 719px)"):]
    assert ".dlg-tools .modal-head { flex-wrap: wrap; }" in phone
    assert ".dlg-tools .ed-chip { order: 3; flex-basis: 100%; }" in phone
    assert "#view-tools .view-sub { white-space: normal; }" in phone
    assert ".dlg-tools .ed-head #ed-title { overflow-wrap: break-word; }" in css
