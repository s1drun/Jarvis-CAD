"""The page's shell: index.html, the core modules under js/, app.css and css/components.css, css/reactor.css.

Each view checks its own files in tests/web/test_page_<view>.py; the JavaScript itself is run in test_page_js.py.
"""
import json
import re
from pathlib import Path

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"
VIEWS = ["chat", "projects", "notes", "reminders", "memory", "tools", "settings"]
CSS_ORDER = ["app.css", "css/components.css", "css/reactor.css"] + [f"css/{v}.css" for v in VIEWS]


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def html():
    return read("index.html")


def js_files():
    """Every *.js under the static folder, sw.js included."""
    return sorted(STATIC.rglob("*.js"))


def all_js():
    return "\n".join(p.read_text(encoding="utf-8") for p in js_files())


def css_files():
    """The stylesheets, in the order index.html links them."""
    return [STATIC / rel for rel in CSS_ORDER]


def all_css():
    return "\n".join(p.read_text(encoding="utf-8") for p in css_files())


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


def rel(path):
    return path.relative_to(STATIC).as_posix()


# --- what the page never does ----------------------------------------------------------------------

def test_page_has_no_browser_popups():
    for path in js_files():
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"\balert\(", code) and not re.search(r"\bconfirm\(", code), rel(path)


def test_page_never_writes_html_as_text():
    for path in js_files():
        code = path.read_text(encoding="utf-8")
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            assert bad not in code, f"{rel(path)}: {bad}"


def test_close_buttons_are_drawn_not_typed():
    for path in js_files():
        assert "×" not in path.read_text(encoding="utf-8"), rel(path)
    assert "×" not in html()
    assert re.search(r'<symbol id="i-x"[^>]*>\s*<path d="M6 6l12 12M18 6 6 18"', html())
    assert "export function icon(" in read("js/dom.js")


def test_no_external_resources():
    files = [STATIC / "index.html"] + css_files() + js_files()
    for path in files:
        text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert not re.search(r"https?://[A-Za-z]", text), rel(path)


def test_the_icon_sprite_has_every_icon_the_page_draws():
    names = set(re.findall(r'<symbol id="i-([\w-]+)"', html()))
    for name in ("alert", "bell", "brain", "chat", "check", "chev", "chip", "circle", "cloud", "copy", "cube", "down",
                 "ext", "folder", "gauge", "globe", "grid", "image", "info", "loader", "lock", "memory", "mic",
                 "mic-off", "more", "music", "next", "note", "pause", "pc", "pencil", "phone", "play", "plus", "prev",
                 "retry", "search", "send", "settings", "skill", "spotify", "stop", "sun", "timer", "tools", "trash",
                 "voice", "volume", "weather", "wifi-off", "x"):
        assert name in names, name


# --- CSS rules -------------------------------------------------------------------------------------

def test_every_stylesheet_is_linked_in_order_and_none_imports():
    links = re.findall(r'<link rel="stylesheet" href="/static/([^"]+)">', html())
    assert links == CSS_ORDER
    on_disk = sorted(rel(p) for p in STATIC.rglob("*.css"))
    assert sorted(links) == on_disk
    for path in css_files():
        assert path.exists(), rel(path)
        assert "@import" not in path.read_text(encoding="utf-8"), rel(path)


def test_one_spacing_scale():
    app = read("app.css")
    for n, px in enumerate((4, 8, 12, 16, 24, 32), 1):
        assert f"--space-{n}: {px}px;" in app
    for path in css_files():
        body = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for prop, value in re.findall(r"(?<![-\w])((?:grid-)?(?:row-|column-)?(?:padding|margin|gap))[\w-]*\s*:\s*([^;}]+)", body):
            assert not re.search(r"\b(?:[3-9]|\d\d+)px", value), f"{rel(path)} {prop}: {value}"


def test_no_duplicate_rules():
    sels = []
    for path in css_files():
        sels += top_level_selectors(path.read_text(encoding="utf-8"))
    assert len(sels) == len(set(sels)), sorted({s for s in sels if sels.count(s) > 1})


def test_keyboard_focus_is_visible():
    assert re.search(r":focus-visible\s*\{[^}]*outline", read("css/components.css"))


def test_controls_match_the_hud():
    sels = " ".join(top_level_selectors(read("css/components.css")))
    for rule in ("select", 'input[type="range"]', '[role="switch"]'):
        assert rule in sels, rule


def test_each_view_styles_only_itself():
    for view in VIEWS:
        for sel in top_level_selectors(read(f"css/{view}.css")):
            for part in sel.split(","):
                assert f"#view-{view}" in part or f".dlg-{view}" in part, f"css/{view}.css: {part}"


def test_reduced_motion_is_honoured():
    assert "prefers-reduced-motion" in read("app.css") and "prefers-reduced-motion" in read("css/reactor.css")


def test_each_phase_has_a_look():
    for phase in ("connecting", "starting", "offline"):
        assert f".phase-{phase}" in all_css()


def test_status_line_is_honest_while_connecting_and_starting():
    code = read("js/reactor.js")
    for piece in ("Connecting…", "Starting…", "PHASE_STATUS", "export function statusText"):
        assert piece in code, piece
    reactor = read("css/reactor.css")
    assert "body.phase-starting" in reactor and "body.phase-connecting" in reactor


def test_a_failed_model_leaves_the_page_usable_with_a_red_banner():
    assert 'id="startup-error"' in html() and 'id="startup-error-text"' in html()
    css = all_css()
    at = css.index(".startup-error")
    assert "var(--danger)" in css[at:at + 400]


# --- index.html ------------------------------------------------------------------------------------

def test_index_has_one_module_script():
    assert re.findall(r"<script[^>]*>", html()) == ['<script type="module" src="/static/app.js">']


def test_index_has_the_shell():
    page = html()
    for view in VIEWS:
        assert re.search(rf'<section class="view" id="view-{view}" aria-labelledby="h-{view}"', page), view
    assert re.search(r'id="reply-live"[^>]*aria-live="polite"', page)
    for piece in ('id="now"', 'id="reactor"', 'id="now-card"', 'id="now-body"', 'id="update-bar"', 'id="reload"',
                  'id="rail-controls"', 'id="phone-controls"', 'id="mode-chip"', 'id="tab-more"', 'id="dlg-nav"'):
        assert piece in page, piece
    assert re.search(r'<aside[^>]*id="now"[^>]*aria-label="Jarvis now"|<aside[^>]*aria-label="Jarvis now"[^>]*id="now"',
                     page)
    viewport = re.search(r'<meta name="viewport" content="([^"]+)">', page).group(1)
    assert "interactive-widget=resizes-content" in viewport and "viewport-fit=cover" in viewport


def test_the_more_sheet_shows_the_mode_chip_and_the_version():
    sheet = re.search(r'<dialog[^>]*id="dlg-nav".*?</dialog>', html(), re.S).group(0)
    foot = re.search(r'<div class="sheet-foot">.*?</div>', sheet, re.S).group(0)
    chip = re.search(r'<span class="mode-chip" id="nav-mode"[^>]*>.*?<span class="mode-name">Claude</span></span>',
                     foot, re.S)
    assert chip and 'href="#i-cloud"' in chip.group(0)
    assert foot.index('id="nav-mode"') < foot.index('id="nav-cost"') < foot.index('id="nav-version"')
    shell = read("js/shell.js")
    assert re.search(r'for \(const chip of \[\$\("mode-chip"\), \$\("nav-mode"\)\]\)', shell)


def test_the_status_word_is_not_a_live_region():
    tag = re.search(r'<[^>]*\bid="status"[^>]*>', html()).group(0)
    assert "aria-live" not in tag and "role=" not in tag


def test_page_starts_connecting():
    page = html()
    assert 'class="offline phase-connecting"' in page
    assert 'id="boot"' in page and "Connecting to Jarvis…" in page


def test_offline_has_a_retry_button():
    page = html()
    assert 'id="offline-bar"' in page and 'id="retry"' in page and "Retry now" in page
    assert "Jarvis can't be reached. Trying again…" in page


def test_confirm_dialog_is_in_the_page():
    page = html()
    for piece in ('id="dlg-confirm"', 'id="confirm-title"', 'id="confirm-text"', 'id="confirm-yes"',
                  'id="confirm-no"'):
        assert piece in page, piece
    dialogs = read("js/dialogs.js")
    assert "showModal()" in dialogs and "export function askConfirm(" in dialogs


def test_notices_are_plain_and_go_away_by_themselves():
    page = html()
    toasts = re.search(r'<div[^>]*id="toasts"[^>]*>', page).group(0)
    assert "aria-live" not in toasts and "role=" not in toasts  # each sentence is read once, by a region below
    assert re.search(r'id="alerts"[^>]*aria-live="assertive"', page)
    assert re.search(r'id="notice-live"[^>]*aria-live="polite"', page)
    notices = re.search(r'<div id="notices">.*?\n</div>', page, re.S).group(0)
    for region in ('id="toasts"', 'id="alerts"', 'id="notice-live"', 'id="reply-live"'):
        assert region in notices, region  # moved as one into the open dialog (dialogs.js placeNotices)
    assert "TOAST_MS = 5000" in read("js/toasts.js")
    api = read("js/api.js")
    assert "Jarvis can't be reached right now." in api and "That didn't work. Please try again." in api
    assert "Error ${" not in all_js()


def test_iphone_home_screen_gets_the_180_png():
    assert '<link rel="apple-touch-icon" href="/static/icon-180.png">' in html()
    assert 'rel="apple-touch-icon" href="/static/icon.svg"' not in html()


# --- the modules -----------------------------------------------------------------------------------

def test_every_import_names_a_js_file_that_exists():
    for path in js_files():
        for spec in re.findall(r'(?:^|\n)\s*import\s+(?:[^"\';]*?\s+from\s+)?["\']([^"\']+)["\']',
                               path.read_text(encoding="utf-8")):
            assert spec.startswith("./") or spec.startswith("../"), f"{rel(path)}: {spec}"
            assert spec.endswith(".js"), f"{rel(path)}: {spec}"
            assert (path.parent / spec).resolve().exists(), f"{rel(path)}: {spec}"


def test_app_imports_the_seven_views_in_rail_order():
    app = read("app.js")
    found = re.findall(r'import "\./js/views/(\w+)\.js";', app)
    assert found == VIEWS
    body = app[app.index("function boot()"):]
    steps = [body.index(f"{step}(") for step in ("startReactor", "startShell", "mountAll", "startRouter", "connect")]
    assert steps == sorted(steps)  # the order in boot() is fixed


def test_the_window_token_is_taken_first_and_only_from_the_hash():
    app = read("app.js")
    body = app[app.index("function boot() {") + len("function boot() {"):]
    assert body.lstrip().startswith("startPc();")
    assert 'import { startPc } from "./js/pc.js";' in app
    pc = read("js/pc.js")
    assert 'history.replaceState(null, "", "#/chat")' in pc and '"jarvisPc"' in pc
    assert "localStorage" not in pc  # this tab only: other tabs and the phone never get it
    api = read("js/api.js")
    assert '"X-Jarvis-PC": token' in api and 'startsWith("/api/")' in api


def test_only_the_router_touches_the_hash():
    for path in js_files():
        if rel(path) in ("js/router.js", "js/pc.js"):  # pc.js takes the window token once, before the router starts
            continue
        code = path.read_text(encoding="utf-8")
        assert "location.hash" not in code and "replaceState" not in code, rel(path)


def test_the_conversation_is_not_a_live_region():
    assert "aria-live" not in read("js/views/chat.js")


def test_buttons_that_fail_tell_the_user():
    for path in js_files():
        if rel(path) == "js/push.js":
            continue
        assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", path.read_text(encoding="utf-8")), rel(path)
    controls = read("js/controls.js")
    assert 'post("/api/stop").catch(failed)' in controls and 'emit("stopping")' in controls


def test_every_sentence_the_server_sends_back_is_shown_not_just_the_400s():
    api = read("js/api.js")
    assert 'if (typeof data.error === "string") msg = data.error;' in api
    assert "res.status === 400 || res.status === 413" not in all_js()


def test_dialogs_return_focus_and_escape_leaves_dialogs_alone():
    dialogs = read("js/dialogs.js")
    assert "document.activeElement" in dialogs and "opener.focus()" in dialogs
    shell = read("js/shell.js")
    escape = shell[shell.index('"Escape"'):][:600]
    assert "e.defaultPrevented" in escape and "dialog[open]" in escape


def test_page_shows_what_jarvis_is_loading():
    assert 'case "startup"' in read("js/store.js")
    shell = read("js/shell.js")
    for piece in ("Starting Jarvis", "Loading ${", "Jarvis couldn't start"):
        assert piece in shell, piece


def test_the_store_handles_every_event():
    store = read("js/store.js")
    for kind in ("startup", "state", "controls", "history", "user", "reply", "reminders", "memories", "projects",
                 "settings", "usage", "nowplaying", "notes", "level", "closed", "addons"):
        assert f'case "{kind}"' in store, kind
    assert "event.project" in store


def test_the_connection_checks_the_build_and_fetches_usage():
    code = read("js/connection.js")
    assert "export function holdsInput(" in code and "location.reload()" in code
    assert '"/api/build"' in code and '"/api/usage"' in code
    assert "RETRY_START_MS = 1000" in code and "RETRY_MAX_MS = 10000" in code


def test_local_mode_says_it_is_free():
    assert 'export const LOCAL_FREE = "Local mode is free: nothing is counted.";' in read("js/format.js")


def test_menus_are_menus():
    code = read("js/menus.js")
    assert '"menuitem"' in code and '"menu"' in code and "aria-expanded" in code


def test_the_level_meter_falls_silent():
    code = read("js/reactor.js")
    assert "--level" in code and "300" in code


# --- icons, manifest -------------------------------------------------------------------------------

from PIL import Image  # noqa: E402


def test_png_icons_exist_at_their_sizes():
    for n in (180, 192, 512):
        assert Image.open(STATIC / f"icon-{n}.png").size == (n, n)


def test_manifest_lists_the_png_icons():
    icons = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))["icons"]
    assert {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"} in icons
    assert {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"} in icons
    assert any(i["src"] == "/static/icon.svg" for i in icons)


def test_icon_drawing_follows_the_design():
    from jarvis.web.icons import draw_app_icon
    img = draw_app_icon(512)
    assert img.getpixel((0, 0))[3] == 0                     # rounded corner
    assert min(img.getpixel((256, 256))[:3]) >= 230         # white-hot core
    r, g, b, a = img.getpixel((256 + 178, 256 + 10))        # inside the first dash of the ring
    assert b > 200 and r < 140 and a == 255


def test_the_banners_sit_under_the_view_header():
    # As in the mockup: the shell moves #banners under the shown view's header; in Chat they cover the
    # conversation column only, so every layout of the Chat grid names a banners row.
    assert 'class="banners" id="banners"' in html()
    shell = read("js/shell.js")
    assert re.search(r'head\.after\(banners\)', shell)
    css = re.sub(r"/\*.*?\*/", "", read("css/reactor.css"), flags=re.S)
    assert re.search(r"#view-chat > \.banners \{[^}]*grid-area: banners", css)
    areas = re.findall(r"#view-chat[^{]*\{[^}]*grid-template-areas:([^;]+);", css)
    assert areas and all('"banners' in a or ' banners' in a for a in areas), areas


def test_nav_hover_only_where_a_pointer_hovers():
    # On a touch screen :hover sticks to the tapped tab (the More tab after its sheet closes).
    app = read("app.css")
    assert ".nav-btn:hover" not in top_level_selectors(app)
    assert re.search(r"@media \(hover: hover\) \{\s*\.nav-btn:hover", app)
