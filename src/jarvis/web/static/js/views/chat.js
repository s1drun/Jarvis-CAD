// The Chat view: the header (project pill, search, the more-menu), the conversation keyed by id with day separators,
// streaming replies, scroll pinning, Jump to latest, copy, search, Clear, and the finished-reply announcement.
// The private chat: the header's Private toggle, the strip over the conversation with its count-down.
// The composer is chat-composer.js; #now-body is chat-now.js; the pure search logic is chat-search.js.
import { $, busy, h, icon, safeUrl } from "../dom.js";
import { failed, get, post } from "../api.js";
import { copyText } from "../clipboard.js";
import { clock, dayKey, dayLabel, greeting, plural } from "../format.js";
import { recentProjects } from "../lists.js";
import { menuButton } from "../menus.js";
import { toast } from "../toasts.js";
import { canStop, dispatch, on, state } from "../store.js";
import { register } from "../views.js";
import { cleanQuery, matchRanges, searchMeta } from "./chat-search.js";
import { fillQuestion, mountComposer } from "./chat-composer.js";
import { deleteChat, mountChatList } from "./chat-list.js";
import { mountContext } from "./chat-context.js";
import { mountNow } from "./chat-now.js";
import { leftUnanswered, scrollEnd } from "../chat-rules.js";
import { idleLabel, leftLabel, secondsLeft, whereLine } from "../private-rules.js";

const USER_SCROLL_MS = 1000; // a scroll counts as the owner's own only this soon after their input
const PIN_PX = 24;           // this close to the bottom counts as "at the bottom"
const JUMP_PX = 120;         // further up than this, "Jump to latest" shows
const SEARCH_MS = 120;       // typing in the search field is applied this long after it stops

let ctx = null;
let head = null;       // the view's <header>
let chat = null;       // the scroller #chat
let inner = null;      // the column inside it that holds the rows
let jump = null;
let pill = null;       // the open project's pill in the header
let field = null;      // #chat-search
let searchMeta_ = null; // #search-meta
let searchBtn = null;  // the phone's search button
let thinkingEl = null;
let emptyEl = null;
let earlierEl = null;  // the "Load earlier" button at the top of the conversation
let chatList = null;   // the list of chats ({ open, close })
let privateBtn = null; // the header's Private toggle
let privateBar = null; // the strip over a private conversation
let privateNote = null; // its sentence
let privateLeft = null; // its count-down
let loadingEarlier = false;
const rows = new Map(); // id -> { el, item, meta, text, links, day }
const announced = new Set();
let lastDay = "";       // the day key of the last row (for the next separator)
let today = "";         // the day key at the last tick (separators are relabelled when it changes)
let query = "";
let searchOpen = false; // the phone's search row is open
let searchTimer = null;
let stopFor = null;        // the question a Stop was asked for, until Jarvis is quiet again
const stopped = new Map(); // question id -> its "Stopped." line: page only (gone on reload), never sent anywhere
let cutOff = null;         // the reply that was still being written when the connection dropped

// --- scroll pinning (today's rules) ----------------------------------------------------------------

let pinned = true;
let lastInput = 0;

const distance = () => chat.scrollHeight - chat.scrollTop - chat.clientHeight;
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function measureJump() {
  if (!jump) return;
  jump.hidden = distance() <= JUMP_PX;
}

// The end of the conversation; an empty chat (the greeting and the examples) is read from its top instead.
function toEnd() {
  chat.scrollTop = scrollEnd(rows.size, chat.scrollHeight);
}

function keepPinned() {
  if (pinned) toEnd();
  measureJump();
}

const pinWatch = new ResizeObserver(keepPinned);

function wireScroll() {
  for (const name of ["wheel", "touchstart", "touchmove", "touchend", "pointerdown", "keydown"]) {
    chat.addEventListener(name, () => { lastInput = Date.now(); }, { passive: true });
  }
  chat.addEventListener("scroll", () => {
    // Only the owner's own scrolling moves the pin; a layout change (a chip, a resize) never does.
    if (Date.now() - lastInput < USER_SCROLL_MS) pinned = distance() < PIN_PX;
    measureJump();
  }, { passive: true });
  pinWatch.observe(chat);
  pinWatch.observe(inner);
  jump.addEventListener("click", () => {
    pinned = true;
    chat.scrollTo({ top: chat.scrollHeight, behavior: reduceMotion() ? "auto" : "smooth" });
    jump.hidden = true;
  });
}

// --- one message -----------------------------------------------------------------------------------

const isUser = (item) => item.role === "user";
const isNote = (item) => item.role === "note"; // a line of Jarvis's own ("Remembered: ..."), never a message

function linkChip(link) {
  const url = link && safeUrl(link.url);
  if (!url) return null;
  const spotify = link.kind === "spotify";
  const domain = spotify ? "Spotify" : url.hostname.replace(/^www\./, "");
  return h("a", { class: `chip-link ${spotify ? "spotify" : "web"}`, href: url.href, target: "_blank",
    rel: "noopener noreferrer" },
  h("span", { class: "lk-ic" }, icon(spotify ? "spotify" : "globe")),
  h("span", { class: "lk-t" }, h("span", { class: "lk-d", text: domain }),
    h("span", { class: "lk-n", text: String(link.title || url.href) })),
  icon("ext", "ic sm ext"));
}

function safeLinks(item) {
  return (Array.isArray(item.links) ? item.links : []).filter((link) => link && safeUrl(link.url));
}

function copyButton(row) {
  const label = isUser(row.item) ? "Copy your message" : "Copy Jarvis's reply";
  const button = h("button", { type: "button", class: "icon-btn copy", "aria-label": label, title: label },
    icon("copy"));
  button.addEventListener("click", () => {
    const item = row.item;
    const text = [String(item.text || ""), ...safeLinks(item).map((link) => String(link.url))].join("\n");
    copied(copyText(text));
  });
  return button;
}

function copied(promise) {
  Promise.resolve(promise).then((ok) => {
    if (ok) toast("Copied.");
    else failed(new Error("Copying isn't possible here: select the text and copy it instead."));
  }, failed);
}

function metaFor(row) {
  const item = row.item;
  const time = h("time", { class: "tnum", text: typeof item.time === "number" ? clock(item.time) : "" });
  if (isUser(item)) {
    const typed = item.source === "typed";
    const src = h("span", { class: "src" }, icon(typed ? "keyboard" : "mic", "ic xs"), typed ? "Typed" : "Heard",
      item.picture ? " · Picture" : null);
    return h("div", { class: "msg-meta" }, src, h("span", { class: "sep", "aria-hidden": "true", text: "·" }), time,
      copyButton(row));
  }
  return h("div", { class: "msg-meta" }, h("span", { class: "rx-dot", "aria-hidden": "true" }),
    h("span", { class: "who", text: "Jarvis" }), time, copyButton(row));
}

const metaKey = (item) => `${item.role}|${item.source}|${item.picture ? 1 : 0}|${item.time}`;
const linksKey = (item) => JSON.stringify(safeLinks(item).map((l) => [l.url, l.title, l.kind]));

// The text, with the search's matches wrapped in <mark> (text nodes only, never HTML).
function paintText(row) {
  const text = String(row.item.text || "");
  const ranges = query ? matchRanges(text, query) : [];
  if (!ranges.length) {
    row.text.textContent = text;
    return 0;
  }
  const parts = [];
  let at = 0;
  for (const [start, end] of ranges) {
    if (start > at) parts.push(text.slice(at, start));
    parts.push(h("mark", { text: text.slice(start, end) }));
    at = end;
  }
  if (at < text.length) parts.push(text.slice(at));
  row.text.replaceChildren(...parts);
  return ranges.length;
}

// "Remembered: ..." with an Undo; once undone it says so instead.
function fillNote(row, item) {
  row.item = item;
  row.el.className = `msg msg-note${item.undone === true ? " undone" : ""}`;
  paintText(row);
  const shown = String(item.text || "").replace(/^Remembered:\s*/, "");
  const label = `Undo: remembered ${shown}`;
  let button = row.undo;
  if (item.undone === true) {
    if (button) button.remove();
    row.undo = null;
    if (!row.done) {
      row.done = h("span", { class: "note-done", text: "Undone." });
      row.el.append(row.done);
    }
    return;
  }
  if (!button) {
    button = h("button", { type: "button", class: "btn ghost sm note-undo", text: "Undo" });
    button.addEventListener("click", () => undoNote(row, button));
    row.undo = button;
    row.el.append(button);
  }
  button.setAttribute("aria-label", label);
  button.title = label;
}

function undoNote(row, button) {
  const chatId = state.chat.id, item = row.item; // asked about this line of this chat, whatever is on show later
  if (!chatId || !item) return;
  busy(button, () => post("/api/memories/undo", { chat: chatId, note: item.id }))
    .then(() => dispatch({ type: "note", ...item, undone: true }))
    .catch(failed);
}

function newNote(item) {
  const el = h("article", { class: "msg msg-note" });
  el.dataset.id = item.id;
  const row = { el, item: null, meta: null, text: h("span", { class: "note-text" }), links: null, note: true, undo: null,
    done: null, day: dayKey(typeof item.time === "number" ? item.time : Date.now() / 1000) };
  el.append(icon("memory", "ic sm"), row.text);
  fillNote(row, item);
  return row;
}

function fillRow(row, item) {
  if (isNote(item)) return fillNote(row, item);
  const before = row.item;
  row.item = item;
  row.el.className = `msg ${isUser(item) ? "msg-user" : "msg-jarvis"}`;
  row.el.classList.toggle("msg-streaming", !isUser(item) && item.done === false);
  if (!before || metaKey(before) !== metaKey(item)) {
    const had = row.meta && row.meta.contains(document.activeElement);
    const meta = metaFor(row);
    if (row.meta) row.meta.replaceWith(meta);
    else row.el.prepend(meta);
    row.meta = meta;
    if (had) meta.querySelector(".copy").focus();
  }
  paintText(row);
  if (!before || linksKey(before) !== linksKey(item)) {
    row.links.replaceChildren(...safeLinks(item).map(linkChip).filter(Boolean));
    row.links.hidden = row.links.childElementCount === 0;
  }
}

function newRow(item) {
  if (isNote(item)) return newNote(item);
  const el = h("article", { class: "msg" });
  el.dataset.id = item.id;
  const row = { el, item: null, meta: null, text: h("div", { class: "msg-text" }), links: h("div", { class: "msg-links" }),
    day: dayKey(typeof item.time === "number" ? item.time : Date.now() / 1000) };
  el.append(row.text, row.links);
  fillRow(row, item);
  return row;
}

// --- separators, the thinking row, the empty chat --------------------------------------------------

function separator(t) {
  const sep = h("div", { class: "day-sep", role: "separator", text: dayLabel(t, Date.now() / 1000) });
  sep.dataset.t = String(t);
  sep.hidden = !!query;
  return sep;
}

function relabelDays() {
  const now = Date.now() / 1000;
  for (const sep of inner.querySelectorAll(".day-sep")) sep.textContent = dayLabel(Number(sep.dataset.t), now);
}

function thinkingRow() {
  return h("div", { class: "msg msg-jarvis msg-thinking", "aria-hidden": "true" },
    h("div", { class: "msg-meta" }, h("span", { class: "rx-dot" }), h("span", { class: "who", text: "Jarvis" })),
    h("div", { class: "thinking" }, h("span", { class: "dots" }, h("i"), h("i"), h("i")), "Thinking…"));
}

// While Jarvis thinks and no reply has started yet, the conversation shows it (the words come later).
function paintThinking() {
  const last = lastItem();
  const replying = last && !isUser(last) && last.done === false;
  const show = state.phase === "ready" && state.state === "thinking" && !replying && !query;
  if (show && !thinkingEl) {
    const stick = pinned;
    thinkingEl = thinkingRow();
    inner.append(thinkingEl);
    if (stick) chat.scrollTop = chat.scrollHeight;
  } else if (!show && thinkingEl) {
    thinkingEl.remove();
    thinkingEl = null;
  } else if (show && thinkingEl !== inner.lastElementChild) {
    inner.append(thinkingEl);
  }
}

function examples() {
  const city = state.settings && typeof state.settings.home_city === "string" ? state.settings.home_city.trim() : "";
  const recent = recentProjects(state.projects.items || [], 1)[0];
  return [
    ["weather", city ? `What's the weather in ${city}?` : "What's the weather today?"],
    ["timer", "Set a pasta timer for 10 minutes"],
    ["music", "Play some calm music"],
    ["folder", recent ? `Open the project ${recent.name}` : "Start a project called boat"],
  ];
}

function paintEmpty() {
  const empty = rows.size === 0;
  if (!empty) {
    if (emptyEl) emptyEl.remove();
    emptyEl = null;
    chat.classList.remove("is-empty");
    return;
  }
  const project = state.chat.project;
  const next = isPrivate() ? privateWelcome() : project
    ? h("div", { class: "empty-chat" }, h("div", { class: "empty-ic" }, icon("folder")),
      h("p", { class: "empty-line", text: `No messages in ${project} yet.` }))
    : h("div", { class: "empty-chat" },
      h("h2", { text: greeting(new Date().getHours()) }),
      h("p", { text: "Say “Hey Jarvis”, or type a question below." }),
      h("div", { class: "suggest" }, examples().map(([name, text]) => {
        const b = h("button", { type: "button", title: "Put this in the box" }, icon(name), h("span", { text }),
          icon("pencil", "ic sm fill"));
        b.addEventListener("click", () => fillQuestion(text));
        return b;
      })),
      h("p", { class: "say", text: "An example goes into the box, so you can change it before you send it." }),
      startPrivateButton());
  const had = emptyEl && emptyEl.contains(document.activeElement)
    ? [...emptyEl.querySelectorAll("button")].indexOf(document.activeElement) : -1;
  if (emptyEl) emptyEl.replaceWith(next);
  else inner.prepend(next);
  emptyEl = next;
  chat.classList.add("is-empty");
  if (had >= 0) {
    const again = emptyEl.querySelectorAll("button")[had];
    if (again) again.focus();
  }
}

// --- the private chat ------------------------------------------------------------------------------

const isPrivate = () => state.chat.private === true;

// The toggle: on starts a new private chat, off erases the open one. The page follows the `history` event.
function setPrivate(on_) {
  return post("/api/chats/private", { on: on_ }).then(() => {
    const box = $("question");
    if (box && ctx.isShown()) box.focus();
  }).catch(failed);
}

function privateButton() {
  privateBtn = h("button", { type: "button", class: "btn sm private-btn", "aria-pressed": "false" }, icon("lock"),
    h("span", { class: "pv-text", text: "Private" }));
  privateBtn.addEventListener("click", () => busy(privateBtn, () => setPrivate(!isPrivate())));
  return privateBtn;
}

// On the empty chat's screen (every window size; the phone's header has no room for the toggle).
function startPrivateButton() {
  const b = h("button", { type: "button", class: "btn sm ghost start-private",
    title: "Nothing in a private chat is saved, and it is erased after 10 minutes without a message" },
  icon("lock", "ic sm"), "Private chat");
  b.addEventListener("click", () => busy(b, () => setPrivate(true)));
  return b;
}

function privateStrip() {
  privateNote = h("span", { class: "pv-note" });
  privateLeft = h("span", { class: "pv-left tnum" });
  const end = h("button", { type: "button", class: "btn sm pv-end", text: "End now",
    title: "Erase this private chat now" });
  end.addEventListener("click", () => busy(end, () => setPrivate(false)));
  // not a live region: a count-down read out every second would drown everything else
  privateBar = h("div", { class: "private-bar", hidden: true }, icon("lock", "ic sm"),
    h("strong", { text: "Private chat" }), privateNote, privateLeft, end);
  return privateBar;
}

// What a private chat opens with: what "private" covers, and the one thing it cannot (where the model runs).
function privateWelcome() {
  const idle = idleLabel(state.private.idle);
  return h("div", { class: "empty-chat empty-private" }, h("div", { class: "empty-ic" }, icon("lock")),
    h("h2", { text: "Private chat" }),
    h("p", { text: `Nothing you say or type here is saved: no history, no memory, nothing in the log. The chat is erased when you leave it, when Jarvis closes, and after ${idle} without a message.` }),
    h("p", { class: "pv-where", text: whereLine(state.settings && state.settings.brain_mode) }),
    h("p", { class: "pv-kept", text: "What you ask Jarvis to make here (a note, a reminder, a calendar event, a part) is still made and kept." }));
}

function paintPrivateLeft(nowMs) {
  if (!privateLeft || !isPrivate()) return;
  const left = secondsLeft(state.private, nowMs);
  privateLeft.textContent = left === null ? "" : `${leftLabel(left)} left`;
}

function paintPrivate() {
  if (!privateBtn) return;
  const on_ = isPrivate();
  const label = on_ ? "End the private chat (it is erased now)" : "Start a private chat (nothing in it is saved)";
  privateBtn.classList.toggle("on", on_);
  privateBtn.setAttribute("aria-pressed", on_ ? "true" : "false");
  privateBtn.setAttribute("aria-label", label);
  privateBtn.title = label;
  head.classList.toggle("is-private", on_);
  privateBar.hidden = !on_;
  if (!on_) return;
  privateNote.textContent = state.private.offline === true
    ? "Hidden while Jarvis can't be reached. If Jarvis has closed, this chat is gone."
    : `Nothing here is saved. Erased after ${idleLabel(state.private.idle)} without a message.`;
  paintPrivateLeft(Date.now());
}

// --- "Stopped." under a question that got no reply ---------------------------------------------------

function lastItem() { // the last message (a "Remembered" line is none)
  for (let i = state.chat.order.length - 1; i >= 0; i--) {
    const item = state.chat.items.get(state.chat.order[i]);
    if (item && !isNote(item)) return item;
  }
  return null;
}

function stopLine(id) {
  const line = h("p", { class: "msg-stopped", text: "Stopped." });
  line.hidden = !!query;
  stopped.set(id, line);
  return line;
}

function noteStop() {
  const last = lastItem();
  stopFor = last && isUser(last) ? last.id : null; // a reply already under way has its own text
}

function paintStopped() {
  if (stopFor === null || state.state === "thinking" || state.state === "speaking") return;
  const id = stopFor;
  stopFor = null;
  const row = rows.get(id);
  if (!leftUnanswered(state.chat.order, id) || !row || stopped.has(id)) return; // a reply came after all
  row.el.after(stopLine(id));
}

// After a history: the lines go back under questions that are still unanswered, the rest are dropped.
function restoreStopped() {
  for (const [id, line] of [...stopped]) {
    const at = state.chat.order.indexOf(id);
    const next = at >= 0 ? state.chat.items.get(state.chat.order[at + 1]) : null;
    const row = rows.get(id);
    if (!row || (next && !isUser(next) && !isNote(next))) {
      stopped.delete(id);
      continue;
    }
    line.hidden = !!query;
    row.el.after(line);
  }
}

// --- the header ------------------------------------------------------------------------------------

function paintHead() {
  const project = state.chat.project;
  const count = plural(state.chat.order.filter((id) => (state.chat.items.get(id) || {}).role !== "note").length, "message");
  ctx.setSummary(isPrivate() ? `Private · ${count}` : project ? `Project chat · ${count}` : `General · ${count}`);
  head.classList.toggle("in-project", !!project);
  if (!project) {
    if (pill) pill.remove();
    pill = null;
    return;
  }
  if (pill && pill.dataset.name === project) return;
  const close = h("button", { type: "button", class: "x", "aria-label": `Close the project ${project}`,
    title: `Close the project ${project}` }, icon("x", "ic sm"));
  close.addEventListener("click", () => {
    post("/api/projects/close").catch(failed);
  });
  const next = h("span", { class: "project-pill", title: `Project: ${project}` }, icon("folder", "ic sm"),
    h("span", { class: "pill-name", text: project }), close);
  next.dataset.name = project;
  if (pill) pill.replaceWith(next);
  else head.querySelector("h1").after(next);
  pill = next;
}

// --- showing the store -----------------------------------------------------------------------------

function appendRow(item) {
  const row = newRow(item);
  if (row.day !== lastDay) {
    inner.insertBefore(separator(typeof item.time === "number" ? item.time : Date.now() / 1000), thinkingEl);
    lastDay = row.day;
  }
  inner.insertBefore(row.el, thinkingEl);
  rows.set(item.id, row);
  pinWatch.observe(row.el);
  return row;
}

// The connection dropped: a reply still being written stops blinking (nothing more comes until it is back).
function markCut() {
  if (state.phase !== "offline") return;
  for (const row of rows.values()) {
    if (isUser(row.item) || row.item.done !== false) continue;
    row.el.classList.remove("msg-streaming");
    cutOff = row.item.id;
  }
}

// Back after a drop: the history has the reply finished in the gap, read out once like any finished reply.
function announceCut() {
  if (cutOff === null) return;
  const item = state.chat.items.get(cutOff) || lastItem();
  cutOff = null;
  if (item && !isUser(item) && item.done !== false) announce(item);
}

// Every row again, from the store (a chat opened, or older lines added in front).
function renderAll() {
  for (const row of rows.values()) pinWatch.unobserve(row.el);
  rows.clear();
  if (thinkingEl) thinkingEl.remove();
  thinkingEl = null;
  emptyEl = null;
  earlierEl = null;
  inner.replaceChildren();
  lastDay = "";
  for (const id of state.chat.order) {
    const item = state.chat.items.get(id);
    if (item) appendRow(item);
  }
  paintEarlier();
  restoreStopped();
  paintEmpty();
  paintHead();
  paintPrivate();
  applySearch();
  paintThinking();
}

function showHistory() {
  const live = $("reply-live"); // the last reply kept for a screen reader belongs to the chat that was on show
  if (live) live.textContent = "";
  renderAll();
  pinned = true;
  toEnd();
  measureJump();
  announceCut();
}

// --- "Load earlier" ----------------------------------------------------------------------------------

function paintEarlier() {
  if (!state.chat.more || !state.chat.id) return;
  earlierEl = h("button", { type: "button", class: "btn sm earlier" }, icon("down", "ic sm"), "Load earlier");
  earlierEl.addEventListener("click", loadEarlier);
  inner.prepend(earlierEl);
}

async function loadEarlier() {
  const chatId = state.chat.id, first = state.chat.order[0];
  if (loadingEarlier || !chatId || first === undefined) return;
  loadingEarlier = true;
  earlierEl.setAttribute("aria-busy", "true");
  try {
    const data = await get(`/api/chats/${encodeURIComponent(chatId)}/history?before=${encodeURIComponent(first)}`);
    if (state.chat.id !== chatId) return; // another chat is on show by now
    const anchor = rows.get(first);
    const before = anchor ? anchor.el.getBoundingClientRect().top : 0;
    dispatch({ type: "earlier", chat: chatId, items: data && data.items, more: !!(data && data.more) });
    pinned = false; // the owner is reading the top: the conversation stays where it is
    renderAll();
    const same = rows.get(first);
    if (same) chat.scrollTop += same.el.getBoundingClientRect().top - before; // the line that was first stays put
    measureJump();
  } catch (err) {
    failed(err);
    if (earlierEl) earlierEl.removeAttribute("aria-busy");
  } finally {
    loadingEarlier = false;
  }
}

function announce(item) {
  if (announced.has(item.id)) return;
  announced.add(item.id);
  const live = $("reply-live");
  if (!live) return;
  live.textContent = "";
  requestAnimationFrame(() => { live.textContent = `Jarvis: ${item.text}`; });
}

function showMessage(detail) {
  const { item, finished } = detail;
  const stick = pinned;
  const known = rows.get(item.id);
  let row;
  if (known) {
    row = known;
    fillRow(row, item); // in place: a row never moves
  } else {
    row = appendRow(item);
    paintEmpty();
    paintHead();
    if (!isUser(item) && !isNote(item)) { // a reply after all: its question was not left unanswered
      const asked = state.chat.order[state.chat.order.length - 2];
      if (stopped.has(asked)) {
        stopped.get(asked).remove();
        stopped.delete(asked);
      }
    }
  }
  if (query) {
    row.el.hidden = paintText(row) === 0;
    paintSearchMeta();
  }
  paintThinking();
  if (stick) chat.scrollTop = chat.scrollHeight;
  measureJump();
  if (finished) announce(item);
}

// --- search ----------------------------------------------------------------------------------------

function paintSearchMeta() {
  if (!query) {
    searchMeta_.textContent = ""; // kept in the page (empty), so the status is read out when it fills
    return;
  }
  let shown = 0;
  for (const row of rows.values()) if (!row.el.hidden) shown += 1;
  searchMeta_.textContent = searchMeta(shown, rows.size);
}

function paintSearching() {
  const on_ = ctx.isShown() && (query !== "" || searchOpen);
  document.body.classList.toggle("searching", on_);
  head.classList.toggle("search-open", searchOpen || query !== "");
}

function applySearch() {
  const before = query;
  query = cleanQuery(field.value);
  for (const row of rows.values()) {
    const matches = paintText(row);
    row.el.hidden = !!query && matches === 0;
  }
  for (const sep of inner.querySelectorAll(".day-sep")) sep.hidden = !!query;
  for (const line of stopped.values()) line.hidden = !!query;
  if (emptyEl) emptyEl.hidden = !!query;
  paintSearchMeta();
  paintSearching();
  paintThinking();
  if (before && !query) {
    pinned = true; // back to the whole conversation, at its end
    keepPinned();
  }
}

function openSearch() {
  searchOpen = true;
  paintSearching();
  field.focus();
}

function closeSearch(focusButton) {
  clearTimeout(searchTimer);
  field.value = "";
  searchOpen = false;
  applySearch();
  keepPinned();
  if (focusButton && searchBtn && searchBtn.offsetParent !== null) searchBtn.focus();
}

function searchField() {
  field = h("input", { id: "chat-search", class: "input", type: "search", placeholder: "Search the conversation",
    "aria-label": "Search this chat", autocomplete: "off", spellcheck: false });
  field.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(applySearch, SEARCH_MS);
  });
  field.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!field.value && !searchOpen) return; // nothing to clear: the shell takes the field's focus away
    e.preventDefault(); // the shell's Escape (Stop) leaves it alone
    closeSearch(true);
  });
  field.addEventListener("blur", () => {
    if (!field.value.trim() && searchOpen) {
      setTimeout(() => {
        if (document.activeElement !== field && !field.value.trim()) closeSearch(false);
      }, 0);
    }
  });
  searchMeta_ = h("span", { id: "search-meta", class: "search-meta", role: "status" });
  searchBtn = h("button", { type: "button", class: "icon-btn search-btn", "aria-label": "Search this chat",
    title: "Search this chat" }, icon("search"));
  searchBtn.addEventListener("click", openSearch);
  return [searchMeta_, h("label", { class: "search chat-search" }, icon("search", "ic sm"), field), searchBtn];
}

// --- new chat, the chat list, copy and delete --------------------------------------------------------------------------------

function chatButtons() {
  const fresh = h("button", { type: "button", class: "btn sm new-chat", "aria-label": "New chat", title: "New chat" },
    icon("plus"), h("span", { class: "nc-text", text: "New chat" }));
  fresh.addEventListener("click", newChat);
  const list = h("button", { type: "button", class: "icon-btn chats-btn", "aria-label": "Chats", title: "Chats",
    "aria-haspopup": "dialog" }, icon("chat"));
  list.addEventListener("click", () => chatList.open());
  return [fresh, list];
}

function copyAll() {
  const lines = [];
  for (const id of state.chat.order) {
    const item = state.chat.items.get(id);
    if (!item || isNote(item)) continue; // a "Remembered" line is not part of the talk
    const who = isUser(item) ? "You" : "Jarvis";
    lines.push(`${who}, ${typeof item.time === "number" ? clock(item.time) : ""}: ${item.text || ""}`);
  }
  copied(copyText(lines.join("\n")));
}

const newChat = () => post("/api/chats/new").then(() => {
  const box = $("question");
  if (box && ctx.isShown()) box.focus();
}).catch(failed);

// The search button can step aside (a short phone window with Stop showing): then the menu offers search.
const searchReachable = () => (field && field.offsetParent !== null) || (searchBtn && searchBtn.offsetParent !== null);

function menuItems() {
  const items = [];
  if (!searchReachable()) items.push({ label: "Search this chat", icon: "search", run: openSearch });
  // the Private toggle is here too: the header's button has no room in every window
  items.push({ label: isPrivate() ? "End the private chat" : "Start a private chat", icon: "lock",
    run: () => setPrivate(!isPrivate()) },
  { label: "Copy the whole chat", icon: "copy", disabled: rows.size === 0, run: copyAll }, "divider",
  // a private chat is never saved, so there is nothing to delete: ending it erases it
  { label: "Delete this chat…", icon: "trash", danger: true, disabled: rows.size === 0 || isPrivate(),
    run: () => deleteChat(state.chat.id) });
  return items;
}

// --- the phone's top bar ---------------------------------------------------------------------------

// In a short phone window and while the keyboard is open the chat's search and menu sit in the top bar, left of
// the shell's Mute, Pause and Stop: this measures how much room those take.
function placeHead() {
  const controls = $("phone-controls");
  if (!controls || !head) return;
  const r = controls.getBoundingClientRect();
  const room = r.width > 0 ? Math.max(0, Math.round(window.innerWidth - r.left)) : 0;
  head.style.setProperty("--qroom", `${room}px`);
  head.classList.toggle("live", canStop(state));
}

// ---------------------------------------------------------------------------------------------------

function mount(body, context) {
  ctx = context;
  head = ctx.actions.parentElement;
  head.classList.add("chat-head");
  // a named region, never a live one: only the finished reply is announced (#reply-live)
  chat = h("div", { id: "chat", class: "chat", tabindex: "-1", role: "region", "aria-label": "Conversation" });
  inner = h("div", { class: "chat-in" });
  chat.append(inner);
  jump = h("button", { type: "button", class: "btn sm jump", hidden: true }, icon("down", "ic sm"), "Jump to latest");
  // the pill floats just above the composer, whatever the composer's height
  body.append(privateStrip(), chat, h("div", { class: "jump-wrap" }, jump), mountComposer());
  const side = h("aside", { id: "chat-side", class: "chat-side", "aria-label": "Chats" });
  body.parentElement.append(side); // the column beside the conversation at 1040 px and wider
  chatList = mountChatList(side, { newChat });
  ctx.actions.append(mountContext(), privateButton(), ...chatButtons(), ...searchField(),
    menuButton("More chat actions", menuItems));
  mountNow();
  wireScroll();

  const controls = $("phone-controls");
  if (controls) new ResizeObserver(placeHead).observe(controls);
  window.addEventListener("resize", placeHead);

  on("history", showHistory);
  on("message", (_, detail) => showMessage(detail));
  on("stopping", noteStop);
  on("private", (_, detail) => {
    paintPrivate();
    paintHead();
    if (detail && detail.ended === "expired") {
      toast(`The private chat was erased: ${idleLabel(detail.idle)} passed without a message.`);
    }
  });
  for (const topic of ["state", "phase"]) {
    on(topic, () => {
      paintThinking();
      paintStopped();
      markCut();
      placeHead();
    });
  }
  for (const topic of ["settings", "projects"]) {
    on(topic, () => {
      if (rows.size === 0 && !state.chat.project) paintEmpty();
    });
  }
  on("tick", (_, nowMs) => {
    paintPrivateLeft(nowMs);
    const key = dayKey(nowMs / 1000);
    if (key !== today) {
      if (today) relabelDays();
      today = key;
    }
  });
  today = dayKey(Date.now() / 1000);
  showHistory();
}

register("chat", {
  title: "Chat",
  mount,
  show() {
    paintSearching();
    placeHead();
    keepPinned(); // the scroller had no size while hidden
  },
  hide() {
    document.body.classList.remove("searching");
  },
});

