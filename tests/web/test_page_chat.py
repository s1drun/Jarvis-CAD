"""The Chat view's page checks: js/views/chat.js, chat-composer.js, chat-now.js, chat-search.js and css/chat.css.

The behaviour of the pure search module runs in tests/web/js/chat-search.test.mjs (through test_page_js.py).
"""
import re
from pathlib import Path

from jarvis.web import server

STATIC = Path(server.__file__).parent / "static"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def chat():
    return read("js/views/chat.js")


def composer():
    return read("js/views/chat-composer.js")


def now():
    return read("js/views/chat-now.js")


def css():
    return read("css/chat.css")


def body_of(code, head):
    """The text of a top-level function from its head to the next line that is a lone closing brace."""
    start = code.index(head)
    end = code.index("\n}\n", start)
    return code[start:end]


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


# --- the conversation -------------------------------------------------------------------------------

def test_the_view_registers_as_chat():
    code = chat()
    assert 'register("chat"' in code and 'title: "Chat"' in code
    assert "`General · ${count}`" in code


def test_chat_stays_pinned_to_the_bottom_when_the_layout_changes():
    code = chat()
    for needle in ("new ResizeObserver(keepPinned)", "pinWatch.observe(", "let pinned = true", 'addEventListener("scroll"',
                   '"wheel"', '"touchmove"', "Date.now() - lastInput < USER_SCROLL_MS",
                   "if (pinned) toEnd()", "scrollEnd(rows.size, chat.scrollHeight)", "const stick = pinned",
                   "const USER_SCROLL_MS = 1000"):
        assert needle in code, needle
    assert "pinned = true" in body_of(code, "function showHistory")


def test_the_conversation_is_keyed_by_id_and_not_a_live_region():
    code = chat()
    assert 'id: "chat"' in code and "aria-live" not in code
    assert "rows.get(" in code and "dataset.id" in code
    assert 'role: "separator"' in code and "dayLabel(" in code and "dayKey(" in code


def test_only_the_finished_reply_is_announced_once():
    code = chat()
    assert '$("reply-live")' in code and "Jarvis: ${" in code
    assert "announced.has(" in code and "announced.add(" in code
    assert "requestAnimationFrame" in code


def test_messages_say_heard_or_typed_and_can_be_copied():
    code = chat()
    for needle in ('"Heard"', '"Typed"', " · Picture", "Copy Jarvis's reply", "Copy your message", "copyText(",
                   "Copied.", "Copying isn't possible here: select the text and copy it instead.",
                   "Copy the whole chat", "safeUrl(", 'rel: "noopener noreferrer"', 'target: "_blank"'):
        assert needle in code, needle


def test_search_filters_marks_and_counts():
    code = chat()
    for needle in ('id: "chat-search"', 'type: "search"', "Search this chat", 'id: "search-meta"', 'role: "status"',
                   "matchRanges(", "searchMeta(", 'h("mark"', "SEARCH_MS = 120", '"Escape"', "preventDefault()",
                   "keepPinned()"):
        assert needle in code, needle


def test_jump_to_latest():
    code = chat()
    assert "Jump to latest" in code and "JUMP_PX = 120" in code
    assert "prefers-reduced-motion: reduce" in code


def test_header_has_the_project_controls():
    code = chat()
    assert "Close the project ${" in code and "/api/projects/close" in code
    assert 'post("/api/projects/close").catch(failed)' in code
    assert 'menuButton("More chat actions"' in code and "Delete this chat…" in code and "Clear this chat" not in code


def test_deleting_a_chat_asks_first_and_the_menu_names_the_chat_on_show():
    body = body_of(read("js/views/chat-list.js"), "export async function deleteChat")
    ask = body.index("askConfirm(")
    send = body.index('post("/api/chats/delete", { id })')
    assert ask < send
    assert '"Delete this chat?"' in body and '"It goes to the Recycle Bin."' in body
    assert "run: () => deleteChat(state.chat.id)" in chat()  # the id is read when the item is clicked


def test_the_header_has_new_chat_and_chats_buttons():
    code = chat()
    assert '"New chat"' in code and 'post("/api/chats/new")' in code
    assert re.search(r'h\("button"[^;]*"aria-label": "New chat"', code, re.S)
    assert '"Chats"' in code and "mountChatList(" in code and "chatList.open()" in code
    assert 'icon("plus")' in code


def test_nothing_on_the_page_posts_to_the_old_clear_route():
    for path in STATIC.rglob("*.js"):
        assert "/api/history/clear" not in path.read_text(encoding="utf-8"), path.name


def test_load_earlier_pages_back_and_keeps_the_scroll_position():
    code = chat()
    assert "Load earlier" in code and "/history?before=" in code
    assert 'type: "earlier"' in code and "state.chat.more" in code


def test_the_empty_chat_greets_and_offers_examples_that_fill_the_box():
    code = chat()
    for needle in ("greeting(", "Say “Hey Jarvis”, or type a question below.", "What's the weather in ${",
                   "What's the weather today?", "Set a pasta timer for 10 minutes", "Play some calm music",
                   "Open the project ${", "Start a project called boat", "No messages in ${", "fillQuestion("):
        assert needle in code, needle


# --- the composer -----------------------------------------------------------------------------------

def test_the_composer_is_a_multi_line_box():
    code = composer()
    for needle in ('id: "ask"', 'id: "question"', "rows: 1", '"Ask Jarvis…"', "placeholder: PLACEHOLDER", '"aria-label": "Ask Jarvis"',
                   'id: "send"', 'id: "pick"', 'id: "picture-file"', 'accept: "image/*"', '"Send a picture"',
                   '" to send · "', '{ text: "Shift" }', "for a new line", "Or say “Hey Jarvis”", "e.isComposing", "keyCode === 229",
                   "scrollHeight"):
        assert needle in code, needle


def test_the_private_chat_has_a_toggle_a_strip_and_says_what_it_cannot_hide():
    code, rules, sheet = chat(), read("js/private-rules.js"), css()
    assert 'post("/api/chats/private", { on: on_ })' in code
    assert 'class: "btn sm private-btn", "aria-pressed": "false"' in code  # the header's toggle
    assert '"End the private chat" : "Start a private chat"' in code  # the same toggle in the more-menu
    assert 'class: "btn sm ghost start-private"' in code  # and on the empty chat's screen
    assert 'class: "private-bar", hidden: true' in code and '"End now"' in code
    assert "no history, no memory, nothing in the log" in code
    assert "is still made and kept" in code
    assert "rows.size === 0 || isPrivate()" in code  # nothing to delete: ending it erases it
    assert 'detail.ended === "expired"' in code and "The private chat was erased" in code
    assert "sent to Anthropic to be answered" in rules and "Only local mode keeps the chat on this PC" in rules
    assert "#view-chat .private-bar[hidden] { display: none; }" in sheet
    # the phone's header row is shared with the timers: no toggle there, the menu and the empty screen have it
    phone = sheet[sheet.index("the phone's header row is shared with the timers"):]
    assert "#view-chat .private-btn { display: none; }" in phone[:400]


def test_typing_in_a_private_chat_counts_as_activity_and_a_gone_chat_is_said():
    code = composer()
    assert 'post("/api/chats/private/touch", { id: state.chat.id })' in code
    assert "shouldTouch(state.chat, lastTouch, now)" in code
    assert "err.status === 409" in code and "touchPrivate();" in code


def test_nothing_of_a_private_chat_stays_in_the_page_when_it_ends():
    code = composer()
    drop = body_of(code, "function dropPrivateDraft(p)")
    assert 'box.value = "";' in drop and "setPicture(null);" in drop  # a draft written for it is not left to be sent
    assert 'on("private", (_, p) => dropPrivateDraft(p));' in code
    assert 'if (live) live.textContent = "";' in body_of(chat(), "function showHistory()")  # nor the last reply
    assert "Hidden while Jarvis can't be reached" in chat()  # Jarvis closed or out of reach: the page hides it


def test_sending_clears_at_once_and_puts_back_on_failure():
    code = composer()
    assert "const body = askBody(text, pic, state.chat);" in code  # the body: private.test.mjs
    assert 'post("/api/ask", body)' in code
    # a question for a private chat that has ended is not put back into the box (keepsDraft: private.test.mjs)
    assert "if (!keepsDraft(body.private, state.chat, err && err.status)) {" in code
    assert "holdsInput(" in code
    assert "Jarvis is offline. Your text will wait here." in code
    assert "The microphone is muted. Typed questions still work." in code


def test_send_becomes_stop():
    code = composer()
    assert "canStop(state)" in code and "askStop();" in code
    assert '"Stop"' in code and "is-stop" in code


def test_pictures_keep_todays_limits():
    code = composer()
    for needle in ("PICTURE_SIDE = 2576", 'toDataURL("image/jpeg", 0.85)', 'startsWith("image/")',
                   "That picture can't be read here.", "The picture to send", "Picture added. Ask about it, or just send.",
                   "Remove the picture", "Ask about the picture…", '"paste"', '"dragover"', '"drop"', "fillRect"):
        assert needle in code, needle


# --- the Now panel ----------------------------------------------------------------------------------

def test_the_now_panel_shows_running_items_and_cancels_them():
    code = now()
    for needle in ("/api/reminders/", "encodeURIComponent(item.id)", ".catch(failed)", "runningItems(", "lengthLabel(",
                   "countdown(", "No timers or reminders.", "All reminders", "Cancel ${", "Timer · ", "Reminder · "):
        assert needle in code, needle


def test_the_now_panel_shows_the_project_and_recent_ones():
    code = now()
    for needle in ("recentProjects(", "/api/projects/open", "/api/projects/close", "Recent projects", "All projects",
                   "No projects yet.", 'plural(', '"message"', '"note"', '"picture"'):
        assert needle in code, needle


def test_the_player_follows_the_track_and_its_buttons_tell_the_user():
    code = now()
    for needle in ("/api/spotify/pause", "/api/spotify/resume", "/api/spotify/previous", "/api/spotify/next",
                   "/api/spotify/volume", "{ level: Number(", "Pause the music", "Play the music", '"Volume"',
                   "playerControls(", "openSheet(", '"dlg-chat"', "document.activeElement"):
        assert needle in code, needle
    assert len(re.findall(r"\.catch\(failed\)", code)) >= 5


def test_local_mode_says_it_is_free():
    code = now()
    assert "LOCAL_FREE" in code and "costLine(" in code and "#/settings/usage" in code


def test_offline_marks_the_panel_as_last_known():
    code = now()
    assert '"stale"' in code and "Last known, before the connection dropped." in code


def test_nothing_fails_silently():
    for code in (chat(), composer(), now()):
        assert not re.search(r"post\([^;]*\)\.catch\(\(\) => \{\}\)", code)
        assert "innerHTML" not in code


# --- the look ---------------------------------------------------------------------------------------

def test_chat_styles_only_itself():
    for sel in top_level_selectors(css()):
        for part in sel.split(","):
            assert "#view-chat" in part or ".dlg-chat" in part, part


def test_chat_has_room_under_the_last_bubble_and_beside_the_scrollbar():
    m = re.search(r"#view-chat #chat \{([^}]*)\}", css())
    assert m and re.search(r"padding[^;]*var\(--space-3\)", m.group(1))


def test_running_names_wrap_to_two_lines_and_text_can_be_selected():
    text = css()
    assert "-webkit-line-clamp: 2" in text
    assert "user-select: text" in text


def test_copy_buttons_show_on_touch():
    assert "@media (hover: none)" in css()


def test_the_offline_placeholder_fits_one_line_on_the_phone():
    code = composer()
    assert '"Offline. Your text will wait."' in code
    assert 'matchMedia("(max-width: 719px)")' in code
    assert re.search(r"#view-chat #question::placeholder \{[^}]*white-space: nowrap[^}]*text-overflow: ellipsis", css())


def test_key_behaviour_is_in_the_code():
    code, panel = composer(), now()
    assert 'send.type = asStop ? "button" : "submit"' in code
    assert re.search(r"\bRUN_MAX = 3\b", panel)
    assert 'dataset.focusKey = "all"' in panel and "projectSec.contains(document.activeElement)" in panel


# --- the lines Jarvis adds himself: "Remembered: ..." with Undo --------------------------------------

def test_a_remembered_line_has_an_undo_that_names_the_fact():
    code = chat()
    assert 'role === "note"' in code or 'item.role === "note"' in code
    assert 'post("/api/memories/undo", { chat:' in code and "note:" in code
    assert "`Undo: remembered ${" in code or "`Undo: ${" in code
    assert '"Undone."' in code and '"Undo"' in code


def test_remembered_lines_are_not_messages_and_are_not_copied():
    code = chat()
    body = body_of(code, "function copyAll")
    assert 'role === "note"' in body or "isNote(" in body
    assert "isNote(" in code
    assert "const isNote" in code
    assert "!isNote(" in body or "isNote(item)) continue" in body


def test_remembered_lines_are_hidden_while_searching_unless_they_match():
    body = body_of(chat(), "function applySearch")
    assert "matches === 0" in body
    assert "row.note" in chat() or "isNote(" in chat()
