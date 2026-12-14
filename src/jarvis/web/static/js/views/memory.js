// The Memory view: what Jarvis remembers about the user, one compact row per fact, newest first.
// Add and edit go through the server (the secret filter and the limits are its); the list follows the `memories`
// event. An open edit survives every re-render (its typed text is kept here) and keeps a new build from reloading.
import { register } from "../views.js";
import { h, icon, busy } from "../dom.js";
import { post, failed } from "../api.js";
import { askConfirm } from "../dialogs.js";
import { toast } from "../toasts.js";
import { holdsInput } from "../connection.js";
import { state, on } from "../store.js";
import { plural, shortDate } from "../format.js";
import { sortMemories, filterMemories } from "../lists.js";

const GONE_NOW = "That fact was forgotten meanwhile.";
const GONE_SERVER = "That one is already gone";

let ctx = null;
let root = null;
let query = "";
let editing = null;      // {id, value, original, error} while a row is being edited
let pending = new Map(); // id -> the text an edit answered, shown until the `memories` event arrives
let pendingFocus = null; // {id, act, start, end} to focus after the next render
let editError = null;    // the edit row's role=alert line, kept between renders
const els = {};

const nowSec = () => Date.now() / 1000;
const textOf = (fact) => (pending.has(fact.id) ? pending.get(fact.id) : fact.text);

function row(fact) {
  const text = textOf(fact);
  return h("li", { class: "lrow", "data-id": fact.id },
    h("span", { class: "l-text", title: text, text }),
    fact.source === "auto" ? h("span", { class: "tag l-auto", title: "Saved by Jarvis from a chat", text: "Auto" }) : null,
    h("time", { class: "l-date", text: shortDate(fact.created, nowSec()) }),
    h("div", { class: "row-actions" },
      h("button", {
        type: "button", class: "icon-btn", "data-act": "edit", "aria-label": `Edit: ${text}`, title: "Edit",
        on: { click: () => startEdit(fact) },
      }, icon("pencil", "ic sm")),
      h("button", {
        type: "button", class: "icon-btn danger", "data-act": "forget", "aria-label": `Forget: ${text}`, title: "Forget",
        on: { click: (e) => forget(fact, e.currentTarget) },
      }, icon("x", "ic sm"))));
}

function editRow(fact) {
  const area = h("textarea", {
    class: "textarea", id: "mem-edit", rows: 2, maxLength: 200, "data-act": "text", value: editing.value,
    on: {
      input: () => { editing.value = area.value; },
      keydown: (e) => {
        if (e.key === "Escape") { e.preventDefault(); cancelEdit(); }
        else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); saveEdit(save); }
      },
    },
  });
  const save = h("button", { type: "button", class: "btn primary sm", "data-act": "save", text: "Save", on: { click: () => saveEdit(save) } });
  if (!editError) editError = h("p", { class: "form-error", role: "alert" }); // one node, reused: no repeat announcement
  const error = editError;
  if (error.textContent !== (editing.error || "")) error.textContent = editing.error || "";
  return h("li", { class: "lrow editing", "data-id": fact.id },
    h("label", { class: "vh", for: "mem-edit", text: "Edit the fact" }),
    area, error,
    h("div", { class: "edit-foot" },
      h("p", { class: "hint", text: `Added ${shortDate(fact.created, nowSec())}. The date stays when you save.` }),
      h("button", { type: "button", class: "btn ghost sm", "data-act": "cancel", text: "Cancel", on: { click: cancelEdit } }),
      save));
}

function emptyState() {
  return h("div", { class: "empty" },
    h("div", { class: "empty-ic" }, icon("memory")),
    h("h2", { text: "Jarvis doesn't remember anything about you yet." }),
    h("p", { text: "Facts help him answer the way you like: say “Remember that I take my coffee black”." }));
}

function focusSnapshot() {
  const a = document.activeElement;
  if (!a || a === document.body || !els.list.contains(a)) return null;
  const li = a.closest("li[data-id]");
  return {
    id: li ? li.dataset.id : null, act: a.dataset ? a.dataset.act || null : null,
    start: typeof a.selectionStart === "number" ? a.selectionStart : null,
    end: typeof a.selectionEnd === "number" ? a.selectionEnd : null,
  };
}

function restoreFocus(want, had) {
  let target = null;
  if (want && want.id && want.act) {
    for (const li of els.list.querySelectorAll("li[data-id]")) {
      if (li.dataset.id === want.id) target = li.querySelector(`[data-act="${want.act}"]`);
    }
  }
  if (target) {
    target.focus();
    if (typeof want.start === "number" && typeof target.setSelectionRange === "function") {
      target.setSelectionRange(want.start, want.end);
    }
  } else if (had && had.id) { // the row it was in is gone
    const heading = document.getElementById("h-memory");
    if (heading) heading.focus({ preventScroll: true });
  }
}

function render() {
  const all = sortMemories(state.memories);
  const n = all.length;
  ctx.setCount(n);
  ctx.setSummary(`${plural(n, "thing")} Jarvis remembers about you`);
  const a0 = document.activeElement;
  const onForgetAll = a0 === els.forgetAll || els.foot.contains(a0);
  els.forgetAll.hidden = n === 0;
  els.foot.hidden = n === 0;
  if (n === 0 && onForgetAll) { // the button is gone: the view's heading takes the focus
    const heading = document.getElementById("h-memory");
    if (heading) heading.focus({ preventScroll: true });
  }

  const had = focusSnapshot();
  const want = pendingFocus || had;
  pendingFocus = null;

  const shown = filterMemories(all, query);
  const open = editing ? all.find((f) => f.id === editing.id) : null;
  if (open && !shown.includes(open)) { // the row being edited stays even when the search no longer matches it
    shown.push(open);
    shown.sort((a, b) => all.indexOf(a) - all.indexOf(b));
  }

  els.list.replaceChildren();
  els.empty.replaceChildren();
  els.nomatch.hidden = true;
  els.list.hidden = n === 0;
  if (n === 0) {
    els.empty.append(emptyState());
  } else if (shown.length === 0) {
    els.list.hidden = true;
    els.nomatch.hidden = false;
    els.nomatch.textContent = `No memory matches “${query.trim()}”.`;
  } else {
    const label = query.trim() ? `${shown.length} of ${plural(n, "fact")} match` : `${plural(n, "fact")}, newest first`;
    els.list.append(h("li", { class: "list-head", "aria-hidden": "true" },
      h("span", { text: label }), h("span", { class: "lh-date", text: "Added" })));
    for (const fact of shown) els.list.append(editing && editing.id === fact.id ? editRow(fact) : row(fact));
  }
  restoreFocus(want, had);
}

function startEdit(fact) {
  if (editing && editing.id !== fact.id && editing.value !== editing.original) { // keep what is typed
    const open = document.getElementById("mem-edit");
    if (open) open.focus();
    toast("Finish or cancel the open edit first.");
    return;
  }
  const text = textOf(fact);
  editing = { id: fact.id, value: text, original: text, error: "" };
  pendingFocus = { id: fact.id, act: "text", start: text.length, end: text.length };
  render();
}

function cancelEdit() {
  if (!editing) return;
  pendingFocus = { id: editing.id, act: "edit" };
  editing = null;
  render();
}

function forgottenMeanwhile() {
  editing = null;
  toast(GONE_NOW, { kind: "error" });
  render();
}

async function saveEdit(button) {
  if (!editing) return;
  const { id } = editing;
  const text = editing.value.trim();
  editing.error = "";
  try {
    const answer = await busy(button, () => post(`/api/memories/${encodeURIComponent(id)}/edit`, { text }));
    if (!editing || editing.id !== id) return;
    pending.set(id, answer && typeof answer.text === "string" ? answer.text : text);
    editing = null;
    pendingFocus = { id, act: "edit" };
    render();
  } catch (err) {
    if (!editing || editing.id !== id) return;
    if (err.message === GONE_SERVER) { forgottenMeanwhile(); return; }
    editing.error = err.message;
    pendingFocus = { id, act: "text" };
    render();
  }
}

function forget(fact, button) {
  return busy(button, () => post(`/api/memories/${encodeURIComponent(fact.id)}/forget`).catch(failed));
}

async function forgetAll(button) {
  const n = state.memories.length;
  if (n === 0) return;
  const yes = await askConfirm({
    title: "Forget everything Jarvis remembers about you?",
    text: n === 1 ? "The one fact goes. This can't be undone." : `All ${n} facts go. This can't be undone.`,
    yes: n === 1 ? "Forget it" : `Forget all ${n}`,
  });
  if (!yes) return;
  if (state.memories.length !== n) { // the list changed while the dialog was open
    toast("The list changed, so nothing was forgotten. Check it and try again.", { kind: "error" });
    return;
  }
  await busy(button, () => post("/api/memories/clear").catch(failed));
}

async function remember(button) {
  const text = els.add.value.trim();
  els.addError.textContent = "";
  try {
    const answer = await busy(button, () => post("/api/memories/add", { text }));
    els.add.value = "";
    toast(answer && answer.added === false ? "Jarvis already remembers that." : "Jarvis will remember that.");
  } catch (err) {
    els.addError.textContent = err.message;
  }
}

function onMemories() {
  pending = new Map();
  if (editing && !state.memories.some((f) => f.id === editing.id)) {
    forgottenMeanwhile();
    return;
  }
  render();
}

function mount(body, context) {
  ctx = context;
  root = body;

  els.search = h("input", {
    class: "input", type: "search", id: "mem-search", placeholder: "Search memories", autocomplete: "off",
    on: {
      input: () => { query = els.search.value; render(); },
      keydown: (e) => {
        if (e.key === "Escape" && els.search.value) { e.preventDefault(); els.search.value = ""; query = ""; render(); }
      },
    },
  });
  els.forgetAll = h("button", {
    type: "button", class: "btn danger mem-forget-head", on: { click: (e) => forgetAll(e.currentTarget) },
  }, icon("trash", "ic sm"), h("span", { text: "Forget everything" }));
  ctx.actions.append(
    h("label", { class: "search" }, icon("search", "ic sm"),
      h("span", { class: "vh", text: "Search memories" }), els.search),
    els.forgetAll);

  els.add = h("input", {
    class: "input", id: "mem-add", type: "text", maxLength: 200, autocomplete: "off",
    placeholder: "Teach Jarvis something…",
  });
  els.addError = h("p", { class: "form-error", role: "alert" });
  els.add.addEventListener("input", () => { els.addError.textContent = ""; });
  els.add.addEventListener("blur", () => { if (!els.add.value.trim()) els.addError.textContent = ""; });
  const addButton = h("button", { type: "submit", class: "btn primary" }, icon("plus", "ic sm"), "Remember");
  const form = h("form", {
    class: "add-row",
    on: { submit: (e) => { e.preventDefault(); remember(addButton); } },
  }, h("label", { class: "vh", for: "mem-add", text: "Something Jarvis should remember" }), els.add, addButton);

  els.list = h("ul", { class: "list", "aria-label": "Remembered facts, newest first" });
  els.empty = h("div", { class: "mem-empty" });
  els.nomatch = h("p", { class: "hint mem-nomatch", hidden: true });
  els.hint = h("p", { class: "foot-hint" }, icon("info", "ic sm"),
    "Say “Remember that…” or “Forget that…”.");
  els.foot = h("div", { class: "mem-forget-foot" }, h("button", {
    type: "button", class: "btn danger", on: { click: (e) => forgetAll(e.currentTarget) },
  }, icon("trash", "ic sm"), "Forget everything"));

  root.append(h("div", { class: "mem-wrap" }, form, els.addError, els.list, els.nomatch, els.empty, els.hint, els.foot));

  holdsInput(() => editing !== null || els.add.value.trim() !== "");
  on("memories", onMemories);
  render();
}

register("memory", {
  title: "Memory",
  mount,
  show() {},
  hide() {},
});
