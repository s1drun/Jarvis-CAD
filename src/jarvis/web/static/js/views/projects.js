// The Projects view (#/projects): the list with last used and counts; open, close, new, rename, delete.
// Event-driven: the rows follow state.projects (the `projects` topic); every action is a POST.
import { h, icon, busy } from "../dom.js";
import { post, failed } from "../api.js";
import { state, on } from "../store.js";
import { go } from "../router.js";
import { register } from "../views.js";
import { askConfirm, formDialog } from "../dialogs.js";
import { menuButton } from "../menus.js";
import { toast } from "../toasts.js";
import { holdsInput } from "../connection.js";
import { plural, when } from "../format.js";
import { filterByName } from "../lists.js";

const NAME_MAX = 40;
const PHONE = "(max-width: 719px)";

let ctx = null;
let list = null; // the <ul> of rows
let emptyBox = null;
let noMatch = null;
let search = null;
let hint = null;
const rows = new Map(); // name -> { li, name, open, ... } (keyed by the project's name)
let query = "";
let editing = null; // { name, value, error } while a rename field is open
let pendingFocus = null; // { name, what }: focus this row's control once the row exists

const nowSeconds = () => Date.now() / 1000;

// "6 messages" with the number in bold, as the mockup shows it.
function counted(n, word) {
  const text = plural(n, word);
  const cut = text.indexOf(" ");
  return h("span", {}, h("b", { text: text.slice(0, cut) }), text.slice(cut));
}

function summary(items, open) {
  if (!items.length) return "No projects yet";
  const total = plural(items.length, "project");
  return open ? `${total} · ${open} is open` : `${total} · none open`;
}

function openProject(name) {
  return post("/api/projects/open", { name });
}

function closeProject() {
  return post("/api/projects/close");
}

function toggle(name, isOpen, button) {
  const work = () => (isOpen ? closeProject() : openProject(name));
  return (button ? busy(button, work) : work()).catch(failed).finally(() => {
    // busy() disabled the focused button, so the browser dropped focus to the body: give it back
    const lost = !document.activeElement || document.activeElement === document.body;
    if (button && lost && ctx && ctx.isShown()) {
      pendingFocus = { name, what: "open" };
      if (focusRow(name, "open")) pendingFocus = null;
      else document.getElementById("h-projects")?.focus({ preventScroll: true });
    }
  });
}

async function deleteProject(name, isOpen) {
  const ok = await askConfirm({
    title: `Delete ${name}?`,
    text: (isOpen ? "It is open: Jarvis closes it first. " : "")
      + "Its chat, record, pictures and notes go to the Recycle Bin, where Restore brings them back. "
      + "Its CAD folder in Documents is not touched.",
    yes: "Delete",
  });
  if (!ok) return;
  try {
    await post("/api/projects/delete", { name });
    toast(`${name} is in the Recycle Bin.`);
  } catch (err) {
    failed(err);
  }
}

function newProject() {
  formDialog({
    title: "New project",
    cls: "dlg-projects",
    fields: [{ name: "name", label: "Name", kind: "text", max: NAME_MAX, counter: true,
      hint: "Letters, digits, spaces and dashes." }],
    submit: "Create and open",
    onSubmit: (values) => post("/api/projects/new", { name: values.name }),
  }).then((answer) => {
    if (answer && answer.said) toast(answer.said);
    if (answer && answer.name) {
      pendingFocus = { name: answer.name, what: "open" };
      if (focusRow(answer.name, "open")) pendingFocus = null;
    }
  });
}

// ---- focus -----------------------------------------------------------------------------------------

function control(name, what) {
  const row = rows.get(name);
  if (!row) return null;
  if (what === "edit") return row.input;
  if (what === "open") return row.openBtn.offsetParent ? row.openBtn : row.more;
  return row.more;
}

function focusRow(name, what) {
  const el = control(name, what);
  if (el) {
    el.focus();
    return true;
  }
  return false;
}

// ---- rename ----------------------------------------------------------------------------------------

function startRename(name) {
  if (editing && editing.name !== name) stopRename(false); // repaints the old row
  editing = { name, value: name, error: "" };
  const row = rows.get(name);
  if (!row) return;
  paintTitle(row);
  row.input.focus();
  row.input.select();
}

function stopRename(returnFocus = true) {
  const was = editing;
  editing = null;
  if (!was) return;
  const row = rows.get(was.name);
  if (row) {
    paintTitle(row);
    if (returnFocus) row.more.focus();
  }
}

async function submitRename(row) {
  const to = row.input.value;
  editing.value = to;
  editing.error = "";
  row.error.textContent = "";
  try {
    const answer = await busy(row.renameBtn, () => post("/api/projects/rename", { name: row.name, to }));
    if (editing && editing.name === row.name) { // (the projects event may already have closed the edit)
      editing = null;
      paintTitle(row);
    }
    if (answer.name !== row.name) toast(`Renamed to ${answer.name}.`);
    pendingFocus = { name: answer.name, what: "more" };
    if (focusRow(answer.name, "more")) pendingFocus = null;
  } catch (err) {
    if (editing && editing.name === row.name) {
      editing.error = err.message;
      row.error.textContent = err.message;
      row.input.focus();
    } else {
      failed(err);
    }
  }
}

// ---- rows ------------------------------------------------------------------------------------------

function buildRow(name) {
  const row = { name, open: false };
  row.tile = h("span", { class: "row-ic" }, icon("folder"));
  row.title = h("span", { class: "pj-name" });
  row.tag = h("span", { class: "tag accent", text: "Open" });
  row.heading = h("div", { class: "row-title" }, row.title, row.tag);
  row.meta = h("div", { class: "row-meta" });
  row.input = h("input", { class: "input", type: "text", maxLength: NAME_MAX, autocomplete: "off",
    spellcheck: false, "aria-label": `New name for ${name}` });
  row.renameBtn = h("button", { type: "button", class: "btn primary sm", text: "Rename" });
  row.cancelBtn = h("button", { type: "button", class: "btn ghost sm", text: "Cancel" });
  row.error = h("p", { class: "form-error", role: "alert" });
  row.edit = h("div", { class: "pj-edit" },
    h("div", { class: "pj-edit-line" }, row.input, row.renameBtn, row.cancelBtn), row.error);
  row.main = h("div", { class: "row-main" }, row.heading, row.meta);
  row.openBtn = h("button", { type: "button", class: "btn sm pj-open" });
  row.more = menuButton(`More for ${name}`, () => menuItems(row));
  row.li = h("li", { class: "row", "data-project": name },
    row.tile, row.main, h("div", { class: "row-actions" }, row.openBtn, row.more));

  row.openBtn.addEventListener("click", () => toggle(row.name, row.open, row.openBtn));
  row.renameBtn.addEventListener("click", () => submitRename(row));
  row.cancelBtn.addEventListener("click", () => stopRename());
  row.input.addEventListener("input", () => { if (editing && editing.name === row.name) editing.value = row.input.value; });
  row.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (!row.renameBtn.disabled) submitRename(row);
    } else if (e.key === "Escape") {
      e.preventDefault();
      stopRename();
    }
  });
  // On the phone a tap on the row opens the project.
  row.li.addEventListener("click", (e) => {
    if (!window.matchMedia(PHONE).matches || row.open || editing) return;
    if (e.target.closest("button, input, a")) return;
    toggle(row.name, false, null);
  });
  return row;
}

function menuItems(row) {
  const name = row.name;
  return [
    { label: row.open ? "Close the project" : "Open the project", icon: "folder", run: () => toggle(name, row.open, null) },
    { label: "Go to its chat", icon: "chat", run: () => {
      if (row.open) return go("chat");
      return openProject(name).then(() => go("chat")).catch(failed);
    } },
    { label: "Show its notes", icon: "note", run: () => go("notes", name) },
    { label: "Rename", icon: "pencil", run: () => startRename(name) },
    "divider",
    { label: "Delete…", icon: "trash", danger: true, run: () => deleteProject(name, row.open) },
  ];
}

function paintTitle(row) {
  const edit = editing && editing.name === row.name;
  const first = edit ? row.edit : row.heading;
  if (row.main.firstChild !== first) row.main.replaceChildren(first, row.meta); // never re-insert a focused field
  if (edit) {
    if (row.input.value !== editing.value) row.input.value = editing.value;
    row.error.textContent = editing.error;
  }
  row.li.classList.toggle("editing", !!edit);
}

function paintRow(row, item) {
  const open = item.open === true;
  row.open = open;
  row.title.textContent = item.name;
  row.title.title = item.name;
  row.tag.hidden = !open;
  row.li.classList.toggle("current", open);
  if (open) row.li.setAttribute("aria-current", "true");
  else row.li.removeAttribute("aria-current");
  row.openBtn.textContent = open ? "Close" : "Open";
  row.openBtn.setAttribute("aria-label", `${open ? "Close" : "Open"} the project ${item.name}`);
  row.openBtn.classList.toggle("pj-open-only", !open);
  const used = when(item.used, nowSeconds());
  row.meta.replaceChildren(
    h("span", { text: `Used ${used}` }),
    counted(item.messages || 0, "message"),
    counted(item.notes || 0, "note"),
    counted(item.pictures || 0, "picture"));
  paintTitle(row);
}

// ---- the whole list --------------------------------------------------------------------------------

function emptyState() {
  return h("div", { class: "empty" },
    h("div", { class: "empty-ic" }, icon("folder")),
    h("h2", { text: "No projects yet" }),
    h("p", { text: "A project keeps its own chat, notes and pictures, and Jarvis remembers what it is about." }),
    h("p", { class: "say", text: "Or say “Start a project called boat”." }),
    h("button", { type: "button", class: "btn primary", on: { click: newProject } }, icon("plus", "ic sm"), "New project"));
}

function render() {
  if (!list) return;
  const items = state.projects.items || [];
  const all = items.length;
  ctx.setCount(all);
  ctx.setSummary(summary(items, state.projects.open));

  const hadFocus = list.contains(document.activeElement);
  const shown = filterByName(items, query);
  const names = new Set(items.map((item) => item.name));

  // a rename of a project that is gone closes
  if (editing && !names.has(editing.name)) editing = null;
  for (const [name, row] of rows) {
    if (!names.has(name)) {
      row.li.remove();
      rows.delete(name);
    }
  }
  let at = 0;
  for (const item of shown) {
    let row = rows.get(item.name);
    if (!row) {
      row = buildRow(item.name);
      rows.set(item.name, row);
    }
    paintRow(row, item);
    if (list.children[at] !== row.li) list.insertBefore(row.li, list.children[at] || null);
    at++;
  }
  // rows hidden by the search are detached, but kept for their edit state
  for (const [name, row] of rows) {
    if (!shown.some((item) => item.name === name) && row.li.parentNode === list) row.li.remove();
  }

  const none = all === 0;
  emptyBox.hidden = !none;
  list.hidden = none;
  hint.hidden = none;
  search.hidden = none;
  ctx.actions.querySelector(".pj-new").hidden = none;
  noMatch.hidden = none || shown.length > 0;
  if (!noMatch.hidden) noMatch.textContent = `No project matches “${query.trim()}”.`;

  if (pendingFocus && focusRow(pendingFocus.name, pendingFocus.what)) pendingFocus = null;
  else if (hadFocus && !list.contains(document.activeElement) && ctx.isShown()) {
    const heading = document.getElementById("h-projects");
    if (heading) heading.focus({ preventScroll: true });
  }
}

register("projects", {
  title: "Projects",
  mount(root, context) {
    ctx = context;
    search = h("label", { class: "search pj-search" }, icon("search", "ic sm"),
      h("input", { class: "input", type: "search", placeholder: "Find a project", "aria-label": "Find a project",
        autocomplete: "off", spellcheck: false,
        on: {
          input: (e) => { query = e.target.value; render(); },
          keydown: (e) => {
            if (e.key === "Escape" && e.target.value) {
              e.preventDefault();
              e.target.value = "";
              query = "";
              render();
            }
          },
        } }));
    context.actions.append(search,
      h("button", { type: "button", class: "btn primary pj-new", on: { click: newProject } },
        icon("plus", "ic sm"), h("span", { text: "New project" })));

    list = h("ul", { class: "rows", "aria-label": "Projects" });
    emptyBox = emptyState();
    noMatch = h("p", { class: "pj-nomatch", role: "status" });
    hint = h("p", { class: "foot-hint" }, icon("info", "ic sm"),
      "Deleting a project moves its folder to the Recycle Bin. The CAD folder in Documents is never touched.");
    root.append(h("div", { class: "wrap" }, list, noMatch, emptyBox, hint));

    holdsInput(() => editing !== null);
    on("projects", render);
    render();
  },
  show() {
    render();
  },
  hide() {
    if (editing) stopRename(false);
  },
});
