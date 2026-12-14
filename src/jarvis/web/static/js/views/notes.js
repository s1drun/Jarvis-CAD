// The Notes view: the notes grouped by place (the Desktop, then one group per project), a filter, a note reader
// with the path of the file, Copy, adding a line and deleting, and a form for a new note.
import { busy, h, icon } from "../dom.js";
import { failed, get, post } from "../api.js";
import { copyText } from "../clipboard.js";
import { askConfirm, formDialog, openSheet } from "../dialogs.js";
import { plural, when } from "../format.js";
import { countNotes, filterNotes } from "../lists.js";
import { on, state } from "../store.js";
import { toast } from "../toasts.js";
import { register } from "../views.js";

const REFRESH_MS = 300; // after the last ping, so a burst of changes is one fetch
const COPY_FAILED = "Copying isn't possible here: select the text and copy it instead.";

let ctx = null;
let root = null; // the view body
let list = null; // the wrapper the groups are drawn into
let filterInput = null;
let groups = null; // the last list from the server (null until the first answer)
let problem = null; // the sentence of a failed list
let query = "";
let arrived = null; // the project whose group was linked to (#/notes/<project>), null for none
let pendingArrive = null; // the same, until the list has been drawn and the group focused
let lastArg = null; // the project of the last show(arg): where a new note goes first
let seq = 0; // a list answer that is not the newest one is dropped
let timer = 0;
let reader = null; // the open reader: { project, name, sheet, note, loaded, token, ... }
const choice = new Map(); // group key -> open (true) or closed (false), kept for the page's life

const keyOf = (group) => (group.project === null ? "" : group.project);
const nowSec = () => Date.now() / 1000;
const linesLabel = (note) => (note.lines === null ? "large file" : plural(note.lines, "line"));
const placeOf = (project) => (project === null ? "Desktop" : `Project ${project}`);
const hintOf = (group) => (group.project === null ? "General notes, saved on the Desktop" : `In the project ${group.project}`);
const heading = () => document.getElementById("h-notes");

function readParams(project, name) {
  return new URLSearchParams(project === null ? { name } : { project, name });
}

function isOpen(group) {
  const key = keyOf(group);
  if (choice.has(key)) return choice.get(key);
  return query.trim() ? true : key === "" || group.notes.length > 0;
}

function findByKey(key) {
  for (const el of document.querySelectorAll("#view-notes [data-key]")) {
    if (el.dataset.key === key) return el;
  }
  return null;
}

// --- the list --------------------------------------------------------------------------------------

function load() {
  const mine = ++seq;
  return get("/api/notes").then((data) => {
    if (mine !== seq) return;
    groups = Array.isArray(data.groups) ? data.groups : [];
    problem = null;
  }, (err) => {
    if (mine !== seq) return;
    problem = err.message;
  }).then(() => {
    if (mine !== seq) return;
    summarise();
    render();
    syncReader();
  });
}

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(load, REFRESH_MS);
}

function summarise() {
  if (!groups) return;
  const count = countNotes(groups);
  const places = groups.filter((g) => g.notes.length > 0).length;
  ctx.setSummary(count === 0 ? "No notes yet" : `${plural(count, "note")} in ${plural(places, "place")}`);
  ctx.setCount(count);
}

function emptyState() {
  return h("div", { class: "empty" },
    h("div", { class: "empty-ic" }, icon("note")),
    h("h2", { text: "No notes yet" }),
    h("p", { text: "Notes Jarvis makes go on your Desktop, or into the open project." }),
    h("p", { class: "say", text: "Or say “Make a note: buy epoxy”." }),
    h("button", { type: "button", class: "btn primary", "data-key": "new", on: { click: () => newNote() } },
      icon("plus", "ic sm"), "New note"));
}

function card(group, note) {
  return h("button", {
    type: "button", class: "note-card", "data-key": `n:${keyOf(group)}:${note.name}`,
    on: { click: (e) => openNote(group, note, e.currentTarget) },
  },
  h("span", { class: "nc-title", text: note.name }),
  note.preview ? h("span", { class: "nc-preview", text: note.preview }) : null,
  h("span", { class: "nc-foot" },
    h("span", { text: `Edited ${when(note.modified, nowSec())}` }),
    h("span", { "aria-hidden": "true", text: "·" }),
    h("span", { text: linesLabel(note) })));
}

function groupBlock(group, index) {
  const key = keyOf(group);
  const open = isOpen(group);
  const bodyId = `nt-group-${index}`;
  const content = h("div", { class: "group-body", id: bodyId, hidden: !open },
    group.notes.length
      ? h("div", { class: "notes-grid" }, group.notes.map((note) => card(group, note)))
      : h("p", { class: "nt-none", text: group.project === null
        ? "No notes on the Desktop yet. Say “Make a note: …”, or use New note."
        : `No notes in ${group.project} yet. Say “Make a note in ${group.project}: …”, or use New note.` }));
  const head = h("button", {
    type: "button", class: "group-head", "aria-expanded": String(open), "aria-controls": bodyId, "data-key": `g:${key}`,
  },
  icon("chev", "ic sm chev"),
  icon(group.project === null ? "pc" : "folder", "ic sm g-ic"),
  h("span", { class: "g-title", text: group.title }),
  h("span", { class: "count", text: String(group.notes.length) }),
  h("span", { class: "hint", text: hintOf(group) }));
  const block = h("section", { class: "note-group" + (open ? " open" : "") + (arrived === key && group.project !== null ? " arrived" : "") },
    h("h2", { class: "group-title" }, head), content);
  head.addEventListener("click", () => {
    const now = head.getAttribute("aria-expanded") !== "true";
    choice.set(key, now);
    head.setAttribute("aria-expanded", String(now));
    content.hidden = !now;
    block.classList.toggle("open", now);
  });
  block.dataset.group = key;
  return block;
}

function retryButton() {
  return h("button", { type: "button", class: "btn", "data-key": "retry", on: { click: (e) => busy(e.currentTarget, load) } },
    icon("retry", "ic sm"), "Retry");
}

function listed() {
  if (countNotes(groups) === 0 && !query.trim()) return [emptyState()];
  const shown = filterNotes(groups, query);
  if (shown.length === 0) return [h("p", { class: "nt-none", text: `No notes match “${query.trim()}”.` })];
  return shown.map(groupBlock);
}

function content() {
  if (problem && !groups) {
    return [h("div", { class: "nt-problem", role: "alert" },
      h("p", { text: `Jarvis couldn't list the notes: ${problem}` }), retryButton())];
  }
  if (!groups) return [h("p", { class: "nt-none", text: "Loading the notes…" })];
  if (problem) { // a later load failed: the list already shown stays, marked as last known
    return [h("div", { class: "nt-problem nt-stale", role: "alert" },
      h("span", { class: "tag", text: "Last known" }),
      h("p", { text: `Jarvis couldn't refresh the notes: ${problem}` }), retryButton()),
    ...listed()];
  }
  return listed();
}

function render() {
  if (!list) return;
  const active = document.activeElement;
  const focusKey = active && list.contains(active) ? active.dataset.key : null;
  const top = root.scrollTop;
  list.replaceChildren(...content());
  root.scrollTop = top;
  if (focusKey === null || focusKey === undefined) return;
  const again = findByKey(focusKey);
  if (again) again.focus({ preventScroll: true });
  else if (heading()) heading().focus({ preventScroll: true });
}

function settleArrival() {
  if (pendingArrive === null) return;
  const key = pendingArrive;
  pendingArrive = null;
  if (!ctx.isShown()) return;
  setTimeout(() => {
    const head = findByKey(`g:${key}`);
    if (!head) return;
    const block = head.closest(".note-group");
    if (block) block.scrollIntoView({ block: "start" });
    head.focus({ preventScroll: true });
  }, 0);
}

// --- the reader ------------------------------------------------------------------------------------

function entryFor(project, name) {
  const group = (groups || []).find((g) => g.project === project);
  return group ? group.notes.find((n) => n.name === name) || null : null;
}

function paintMeta(r) {
  r.meta.textContent = `Edited ${when(r.note.modified, nowSec())} · ${linesLabel(r.note)}`;
}

// The line under a note that was sent cut short. `chars` (the whole length) is null for a note over 1 MiB: the
// server did not count it, so the line says only how much is shown. Pure: Node tests it.
export function cutLine(data) {
  if (!data || !data.cut) return "";
  const shown = String(data.text ?? "").length;
  const how = typeof data.chars === "number"
    ? `${shown.toLocaleString("en-US")} of ${data.chars.toLocaleString("en-US")} characters`
    : plural(shown, "character");
  return `Showing the first ${how}. Open it in Notepad on the PC for the rest.`;
}

function paintText(r, data) {
  r.shown = data.text.replace(/\r\n?/g, "\n").trimEnd(); // Windows line ends, and the closing newline is no blank line
  r.text.textContent = r.shown;
  r.path.textContent = data.path;
  r.cut.hidden = !data.cut;
  r.cut.textContent = cutLine(data);
  r.data = data;
}

async function reread(r) {
  const token = ++r.token;
  const data = await get(`/api/notes/read?${readParams(r.project, r.name)}`);
  if (reader !== r || r.token !== token) return;
  paintText(r, data);
}

// A list answer arrived while a note is open: its line count and time follow, and the text is read again when
// the note was changed (by the voice, or by the Add below) since it was read.
function syncReader() {
  const r = reader;
  if (!r) return;
  const note = entryFor(r.project, r.name);
  if (!note) {
    if (!problem) {
      r.sheet.close();
      toast(`There's no note called ${r.name} there any more.`);
    }
    return;
  }
  r.note = note;
  paintMeta(r);
  if (note.modified !== r.loaded) {
    r.loaded = note.modified;
    reread(r).catch(() => {}); // a background refresh: the next ping or Add tries again
  }
}

function addLine(r, input, error, button) {
  error.textContent = "";
  return busy(button, async () => {
    await post("/api/notes/append", { project: r.project, name: r.name, text: input.value });
    input.value = "";
    try {
      await reread(r);
    } catch (err) {
      error.textContent = err.message;
    }
    if (r.data && r.data.cut) toast(`Added to ${r.name}.`);
    const scroller = r.sheet.dialog.querySelector(".sheet-body");
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
    load();
  }).catch((err) => { error.textContent = err.message; });
}

function removeNote(r, button) {
  return askConfirm({
    title: `Delete ${r.name}?`,
    text: "The note goes to the Recycle Bin, where Restore brings it back.",
    yes: "Delete",
  }).then((yes) => {
    if (!yes) return null;
    return busy(button, () => post("/api/notes/delete", { project: r.project, name: r.name })).then(() => {
      r.sheet.close();
      toast(`${r.name} is in the Recycle Bin.`);
    }).catch(failed).finally(load);
  });
}

function copyNote(r) {
  return copyText(r.shown).then((ok) => {
    if (ok) toast("Copied.");
    else toast(COPY_FAILED, { kind: "error" });
  });
}

function showReader(group, note, data, trigger) {
  const r = { project: group.project, name: note.name, note, loaded: note.modified, token: 0, data };
  const titleEl = h("h3", { class: "note-title", text: note.name });
  r.meta = h("p", { class: "note-meta" });
  r.path = h("code", { class: "np-path" });
  r.text = h("div", { class: "note-text" });
  r.cut = h("p", { class: "hint", hidden: true });
  const pathBox = h("div", { class: "note-path" },
    icon(group.project === null ? "pc" : "folder", "ic sm"),
    h("span", { class: "np-label", text: "Saved in " }), r.path);
  const input = h("input", { class: "input", type: "text", id: "nt-addline", maxLength: 2000, autocomplete: "off",
    placeholder: "Add a line to this note…" });
  const error = h("p", { class: "form-error", role: "alert" });
  const add = h("button", { type: "submit", class: "btn primary" }, icon("plus", "ic sm"), "Add");
  const form = h("form", { class: "addline", on: { submit: (e) => { e.preventDefault(); addLine(r, input, error, add); } } },
    h("label", { class: "vh", for: "nt-addline", text: "Add a line to this note" }), input, add);
  const foot = h("div", { class: "nt-foot" }, form, error);
  r.sheet = openSheet({
    title: placeOf(group.project),
    cls: "dlg-notes",
    body: [h("div", { class: "nt-top" }, titleEl, r.meta, pathBox), r.text, r.cut],
    actions: [foot],
  });
  const dialog = r.sheet.dialog;
  const head = dialog.querySelector(".sheet-head");
  const tag = head.querySelector("h2");
  tag.classList.add("nt-tag");
  tag.replaceChildren(icon(group.project === null ? "pc" : "folder", "ic sm"), placeOf(group.project));
  titleEl.id = "nt-title";
  dialog.setAttribute("aria-labelledby", "nt-title");
  const copy = h("button", { type: "button", class: "btn sm", on: { click: () => copyNote(r) } }, icon("copy", "ic sm"), "Copy");
  const del = h("button", { type: "button", class: "icon-btn danger", "aria-label": "Delete the note", title: "Delete the note",
    on: { click: () => removeNote(r, del) } }, icon("trash"));
  const close = head.querySelector("button[aria-label=\"Close\"]");
  head.insertBefore(copy, close);
  head.insertBefore(del, close);
  paintMeta(r);
  paintText(r, data);
  reader = r;
  const key = trigger && trigger.dataset ? trigger.dataset.key : null;
  dialog.addEventListener("close", () => { // runs after the dialog put the focus back on the card that opened it
    if (reader === r) reader = null;
    const again = key ? findByKey(key) : null;
    const lost = document.activeElement === document.body || document.activeElement === heading();
    if (again && lost) again.focus({ preventScroll: true });
  });
}

function openNote(group, note, trigger) {
  return busy(trigger, () => get(`/api/notes/read?${readParams(group.project, note.name)}`))
    .then((data) => showReader(group, note, data, trigger))
    .catch((err) => { // a note that is gone gives the server's sentence, and the list is read again
      failed(err);
      load();
    });
}

// --- a new note ------------------------------------------------------------------------------------

function projectNames() {
  if (groups) return groups.filter((g) => g.project !== null).map((g) => g.project);
  return (state.projects.items || []).map((p) => p.name);
}

function newNote() {
  const names = projectNames();
  let where = "";
  if (lastArg !== null && names.includes(lastArg)) where = lastArg;
  else if (state.projects.open && names.includes(state.projects.open)) where = state.projects.open;
  return formDialog({
    title: "New note",
    cls: "dlg-notes",
    fields: [
      { name: "name", label: "Title", kind: "text", max: 60, counter: true, required: true },
      { name: "where", label: "Where", kind: "select", value: where,
        options: [{ value: "", label: "Desktop" }, ...names.map((name) => ({ value: name, label: `Project: ${name}` }))] },
      { name: "text", label: "Text", kind: "textarea", max: 20000, required: true },
    ],
    submit: "Save note",
    onSubmit: async (values) => {
      const answer = await post("/api/notes/new", { project: values.where || null, name: values.name, text: values.text });
      toast(`Saved ${answer.name}.`);
      return answer;
    },
  });
}

// --- the view --------------------------------------------------------------------------------------

register("notes", {
  title: "Notes",
  mount(body, viewCtx) {
    ctx = viewCtx;
    root = body;
    list = h("div", { class: "nt-wrap" });
    body.append(list);
    filterInput = h("input", {
      class: "input", type: "search", placeholder: "Filter notes", "aria-label": "Filter notes", autocomplete: "off",
      spellcheck: false,
      on: {
        input: () => { query = filterInput.value; render(); },
        keydown: (e) => { // Escape clears the filter here; never Stop (shell.js)
          if (e.key !== "Escape" || !filterInput.value) return;
          e.preventDefault();
          filterInput.value = "";
          query = "";
          render();
        },
      },
    });
    ctx.actions.append(
      h("label", { class: "search" }, icon("search", "ic sm"), filterInput),
      h("button", { type: "button", class: "btn primary", on: { click: () => newNote() } }, icon("plus", "ic sm"), h("span", { text: "New note" })));
    on("phase", (s) => { if (s.phase === "ready") schedule(); });
    on("notes", schedule);
    on("projects", schedule);
    render();
    if (state.phase === "ready") schedule();
  },
  show(arg) {
    lastArg = arg || null;
    arrived = lastArg;
    pendingArrive = lastArg;
    if (lastArg !== null) {
      choice.set(lastArg, true);
      query = "";
      filterInput.value = "";
    }
    render();
    load().then(settleArrival);
  },
  hide() {
    if (reader) reader.sheet.close();
    pendingArrive = null;
  },
});
