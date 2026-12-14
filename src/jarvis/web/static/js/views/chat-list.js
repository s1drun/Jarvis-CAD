// The list of chats: the recent ones (newest first), a search over all of them, "Older chats…" by month, and a row
// menu with Rename… and Delete…. From 1040 px wide it is a column of the Chat view; narrower it is a sheet that the
// Chats button in the header opens (the same list, moved into the sheet while it is open).
import { h, icon } from "../dom.js";
import { failed, get, post } from "../api.js";
import { askConfirm, formDialog, openSheet } from "../dialogs.js";
import { menuButton } from "../menus.js";
import { on, state } from "../store.js";
import { dayKey } from "../format.js";
import { rowLabel, visibleRows } from "../chat-list-rules.js";

const WIDE = "(min-width: 1040px)";
const SEARCH_MS = 200;     // typing in the search box is sent this long after it stops
const TITLE_MAX = 60;

let host = null;           // the aside the list lives in at 1040 px and wider
let el = null;             // the list itself (moved into the sheet while it is open)
let field = null;          // the search box
let body = null;           // the rows, the months, the search results
let sheet = null;          // the open sheet, if any
let newChat = () => {};
let mode = "recent";       // "recent" | "older" | "search"
let showAll = false;       // while a project is open: its sub-chats only, or every chat
let older = null;          // { months } read for the older chats view
let found = null;          // { items } read for the search on show
let asked = 0;             // a newer search or older-chats read wins over one still on its way
let searchTimer = null;

const nowSec = () => Date.now() / 1000;
const openId = () => state.chat.id || state.chats.open;
const project = () => state.projects.open || null;

// --- the actions -----------------------------------------------------------------------------------

export async function deleteChat(id) {
  if (!id) return;
  const ok = await askConfirm({ title: "Delete this chat?", text: "It goes to the Recycle Bin.", yes: "Delete" });
  if (!ok) return;
  try {
    await post("/api/chats/delete", { id });
  } catch (err) {
    failed(err);
  }
}

async function renameChat(row) {
  await formDialog({
    title: "Rename chat", submit: "Rename",
    fields: [{ name: "title", label: "Name", kind: "text", value: row.title || "", max: TITLE_MAX, required: true }],
    onSubmit: async ({ title }) => {
      if (!title) throw new Error("A chat needs a name.");
      await post("/api/chats/rename", { id: row.id, title });
    },
  });
}

function openRow(row) {
  if (sheet) sheet.close();
  if (row.id === openId()) return;
  post("/api/chats/open", { id: row.id }).catch(failed);
}

// --- painting --------------------------------------------------------------------------------------

function rowItem(row, snippet) {
  const label = rowLabel(row, nowSec());
  const current = row.id === openId();
  const pick = h("button", { type: "button", class: "cl-open", "aria-label": `Open ${label.title}` },
    h("span", { class: "cl-title", text: label.title }),
    h("span", { class: "cl-meta" }, h("span", { class: "cl-when", text: label.when }),
      label.badge ? h("span", { class: "tag accent cl-badge", title: `Project: ${label.badge}` }, icon("folder", "ic xs"),
        h("span", { text: label.badge })) : null),
    snippet ? h("span", { class: "cl-snippet", text: snippet }) : null);
  if (current) pick.setAttribute("aria-current", "true");
  pick.addEventListener("click", () => openRow(row));
  const menu = menuButton(`Actions for ${label.title}`, () => [
    { label: "Rename…", icon: "pencil", run: () => renameChat(row) },
    { label: "Delete…", icon: "trash", danger: true, run: () => deleteChat(row.id) },
  ]);
  menu.classList.add("cl-menu");
  const li = h("li", { class: `row cl-row${current ? " current" : ""}` }, pick, menu);
  li.dataset.id = row.id;
  return li;
}

const rowList = (rows, label) => {
  const ul = h("ul", { class: "rows cl-rows", "aria-label": label });
  for (const row of rows) ul.append(rowItem(row, row.snippet));
  return ul;
};

function note(text) {
  return h("p", { class: "cl-note", text });
}

function paintRecent() {
  const rows = visibleRows(state.chats, project(), showAll);
  const nodes = [];
  if (project() && !showAll) {
    nodes.push(h("p", { class: "cl-scope" }, icon("folder", "ic sm"), h("span", { text: `Chats of ${project()}` })));
  }
  nodes.push(rows.length ? rowList(rows, "Recent chats") : note(project() && !showAll
    ? "No chats in this project yet." : state.chats.known ? "No chats yet. Say something to Jarvis to start one." : ""));
  const foot = h("div", { class: "cl-foot" });
  if (project()) {
    const toggle = h("button", { type: "button", class: "btn ghost sm", text: showAll ? `Only ${project()}` : "Show all chats" });
    toggle.addEventListener("click", () => { showAll = !showAll; paint(); });
    foot.append(toggle);
  }
  const more = h("button", { type: "button", class: "btn ghost sm", text: "Older chats…" });
  more.addEventListener("click", showOlder);
  foot.append(more);
  nodes.push(foot);
  return nodes;
}

function paintOlder() {
  const back = h("button", { type: "button", class: "btn ghost sm cl-back", text: "Back to recent" });
  back.addEventListener("click", () => { mode = "recent"; paint(); });
  const nodes = [back];
  if (!older) nodes.push(note("Looking…"));
  else if (!older.months.length) nodes.push(note("Nothing older yet."));
  else for (const month of older.months) nodes.push(h("h3", { class: "cl-month", text: month.label }), rowList(month.items, month.label));
  return nodes;
}

function paintFound() {
  if (!found) return [note("Searching…")];
  return found.items.length ? [rowList(found.items, "Search results")] : [note("No chat has those words.")];
}

function paint() {
  if (!body) return;
  const active = document.activeElement;
  const had = active && body.contains(active) ? active.closest(".cl-row") : null;
  const hadId = had ? had.dataset.id : null;
  const hadMenu = !!(active && active.classList && active.classList.contains("cl-menu"));
  const nodes = mode === "older" ? paintOlder() : mode === "search" ? paintFound() : paintRecent();
  body.replaceChildren(...nodes);
  if (hadId) { // a repaint (a new chat on the list, a rename) never drops the focus
    const again = body.querySelector(`[data-id="${CSS.escape(hadId)}"]`);
    const target = again && again.querySelector(hadMenu ? ".cl-menu" : ".cl-open");
    if (target) target.focus();
  }
}

// --- older chats and search ------------------------------------------------------------------------

async function loadOlder() {
  const mine = ++asked;
  try {
    const data = await get("/api/chats/older");
    if (mine === asked && mode === "older") older = { months: Array.isArray(data && data.months) ? data.months : [] };
  } catch (err) {
    if (mine === asked) {
      mode = "recent";
      failed(err);
    }
  }
  paint();
}

function showOlder() {
  mode = "older";
  older = null;
  paint();
  loadOlder();
}

async function runSearch(q) {
  const mine = ++asked;
  try {
    const data = await get(`/api/chats/search?q=${encodeURIComponent(q)}`);
    if (mine === asked && mode === "search") found = { items: Array.isArray(data && data.items) ? data.items : [] };
  } catch (err) {
    if (mine === asked) failed(err);
  }
  paint();
}

function onSearchInput() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    const q = field.value.trim();
    if (!q) {
      asked += 1;
      mode = "recent";
      found = null;
      paint();
      return;
    }
    mode = "search";
    found = null;
    paint();
    runSearch(q);
  }, SEARCH_MS);
}

// A chat list change (a switch, a rename, a delete) while the older months are on show: read them again.
function refresh() {
  if (mode === "older") loadOlder();
  else if (mode === "search" && field.value.trim()) runSearch(field.value.trim());
  else paint();
}

// --- mounting --------------------------------------------------------------------------------------

export function mountChatList(container, options = {}) {
  host = container;
  newChat = options.newChat || newChat;
  field = h("input", { class: "input", type: "search", placeholder: "Search all chats", "aria-label": "Search all chats",
    autocomplete: "off", spellcheck: false });
  field.addEventListener("input", onSearchInput);
  field.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && field.value) {
      e.preventDefault();
      field.value = "";
      onSearchInput();
    }
  });
  const add = h("button", { type: "button", class: "btn sm primary cl-new" }, icon("plus"), "New chat");
  add.addEventListener("click", () => {
    if (sheet) sheet.close();
    newChat();
  });
  body = h("div", { class: "cl-body" });
  el = h("div", { class: "chatlist" },
    h("div", { class: "cl-top" }, h("label", { class: "search cl-search" }, icon("search", "ic sm"), field), add), body);
  container.append(el);
  on("chats", refresh);
  on("history", () => paint());
  on("projects", () => {
    if (!project()) showAll = false;
    paint();
  });
  let today = dayKey(nowSec());
  on("tick", (_, nowMs) => { // "today 14:05" becomes "yesterday" at midnight
    const key = dayKey(nowMs / 1000);
    if (key !== today) {
      today = key;
      paint();
    }
  });
  paint();
  return { open, close };
}

function open() {
  if (!host || window.matchMedia(WIDE).matches || sheet) return;
  sheet = openSheet({ title: "Chats", cls: "dlg-chat chats-sheet", body: el });
  sheet.dialog.addEventListener("close", () => {
    host.append(el);
    sheet = null;
    if (mode !== "recent" || field.value) { // the next time it opens, it shows the recent chats again
      clearTimeout(searchTimer);
      asked += 1;
      mode = "recent";
      found = null;
      field.value = "";
      paint();
    }
  });
}

function close() {
  if (sheet) sheet.close();
}
