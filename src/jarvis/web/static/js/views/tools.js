// The Tools & skills view: the owner's own tools and skills (spec 12.4), and the built-in tools by area, read only.
// Own items come from GET /api/addons and the `addons` event; built-in tools keep coming from GET /api/tools/builtin.
// A row only opens an item (and switches off one that is on); switching on happens inside the opened item, after the
// whole file was shown, and sends the hash of the text on screen. What only Jarvis's own window may do (switch a tool
// on, test-run it, open a folder) is disabled elsewhere, with one sentence saying why. All text the server sends,
// tool code and skill text included, reaches the page through h(), textContent or a textarea's value.
import { busy, h, icon } from "../dom.js";
import { GENERIC, get, post } from "../api.js";
import { copyText } from "../clipboard.js";
import { holdsInput } from "../connection.js";
import { askConfirm, openDialog } from "../dialogs.js";
import { on, state } from "../store.js";
import { toast } from "../toasts.js";
import { register } from "../views.js";
import {
  CANT_SHOW, CHANGED_ON, CHANGED_OPEN, LOOK_ONLY, PC_LINE, RULE_LINE, STATE_LABELS, TOOLS_SUB, argsTemplate,
  askedText, boxLabel, buttons, deleteText, gutterParts, ignoredText, movedText, nameProblem, readArgs, sameText,
  saveHint, savedText, skillNameFromFile, skippedText, sortRows, splitQuestion, stateTone, summaryText,
  switchOnText, testRunText, titleParts, wideLines, wideText, farLines, changedOnDisk,
} from "./tools-own.js";

const view = { builtin: null, own: null, loading: false, open: new Set(), ownSeq: 0, ownError: null, tab: "tools" };
let ctx = null;
let ownHost = null;
let builtinHost = null;
let topHost = null;
let skillsHost = null;
let wrap = null;
let toolsHead = null;
let skillsHead = null;
let reloadButton = null;
let fileInput = null;
let ed = null; // the opened item (one at a time)

const FILE_BYTES = 50000;
const WORD = { tools: "tool", skills: "skill" };
const GONE = "It isn't in the folder any more.";
const NOT_SAVED_CLOSE = "Your changes in this box aren't saved. Close it anyway?";

const AREA_ICONS = {
  "Music": "music", "Weather": "weather", "Timers and reminders": "timer", "Memory": "memory", "PC": "pc",
  "Screen": "image", "Calendar": "bell", "SolidWorks": "cube", "Notes and projects": "note", "Briefing": "sun",
  "Claude only": "brain",
};

export function totalOf(builtin) {
  return (builtin || []).reduce((n, area) => n + (area.tools || []).length, 0);
}

const heading = () => document.getElementById("h-tools");
const encode = (name) => encodeURIComponent(name);
const errorOf = (err) => (err && err.message ? err.message : GENERIC);

// --- the built-in tools ------------------------------------------------------------------------------

function toolRow(tool) {
  return h("li", { class: "tool-row" + (tool.local === false ? " claude-only" : "") },
    h("code", { class: "tool-name", text: tool.name }),
    h("span", { class: "tool-sum", text: tool.summary }),
    tool.local === false ? h("span", { class: "tag", text: "Claude only" }) : null);
}

function areaGroup(area, index) {
  const open = view.open.has(area.area);
  const listId = `tools-area-${index}`;
  const list = h("ul", { class: "tool-list", id: listId, hidden: !open }, area.tools.map(toolRow));
  const head = h("button", {
    type: "button", class: "area-head", "aria-expanded": String(open), "aria-controls": listId,
    on: {
      click() {
        const now = head.getAttribute("aria-expanded") !== "true";
        head.setAttribute("aria-expanded", String(now));
        list.hidden = !now;
        if (now) view.open.add(area.area);
        else view.open.delete(area.area);
      },
    },
  },
  h("span", { class: "area-ic" }, icon(AREA_ICONS[area.area] || "tools", "ic sm")),
  h("span", { class: "area-name", text: area.area }),
  h("span", { class: "count", text: String(area.tools.length) }),
  icon("chev", "ic sm chev"));
  return h("div", { class: "area" }, head, list);
}

// The built-in list: one collapsible group per area. Everything built-in is drawn here and nowhere else.
export function renderBuiltin(host, builtin) {
  const areas = (builtin || []).filter((a) => a && Array.isArray(a.tools) && a.tools.length);
  host.replaceChildren(
    h("h2", { class: "sec-title", text: `Built in · ${totalOf(areas)}` }),
    h("p", { class: "lockline" }, icon("lock", "ic sm"), "Part of Jarvis. Always on; they can't be edited."),
    areas.length ? h("div", { class: "areas" }, areas.map(areaGroup)) : h("p", { class: "hint", text: "No built-in tools to show." }));
}

function renderFailure(host, message) {
  host.replaceChildren(
    h("div", { class: "tools-fail", role: "alert" },
      h("p", { text: `Jarvis couldn't list his tools: ${message}` }),
      h("button", { type: "button", class: "btn", text: "Retry", on: { click: () => load() } })));
}

async function load() {
  if (view.loading || !builtinHost) return;
  view.loading = true;
  const hadFocus = builtinHost.contains(document.activeElement);
  builtinHost.replaceChildren(h("p", { class: "hint", text: "Loading the list…" }));
  try {
    const data = await get("/api/tools/builtin");
    view.builtin = data && Array.isArray(data.builtin) ? data.builtin : [];
    renderBuiltin(builtinHost, view.builtin);
  } catch (err) {
    view.builtin = null;
    renderFailure(builtinHost, errorOf(err));
  } finally {
    view.loading = false;
    summarise();
    renderHeads();
    if (hadFocus && !builtinHost.contains(document.activeElement)) {
      const target = heading();
      if (target) target.focus({ preventScroll: true });
    }
  }
}

// --- the own lists -----------------------------------------------------------------------------------

// The view as the page knows it: the last GET (folders, templates, what this page may do) with the newest rows,
// which an `addons` event may have brought since.
function own() {
  const base = view.own;
  if (!base) return null;
  const live = state.addons;
  if (!live.known || live.version < base.version) return base;
  return { ...base, version: live.version, waiting: live.waiting, tools: live.tools, skills: live.skills,
    notice: live.notice, feature_off: live.feature_off };
}

function loadOwn() {
  const mine = ++view.ownSeq;
  return get("/api/addons").then((data) => {
    if (mine !== view.ownSeq) return;
    view.own = data && typeof data === "object" ? data : null;
    view.ownError = null;
  }, (err) => {
    if (mine !== view.ownSeq) return;
    view.ownError = errorOf(err);
  }).then(() => {
    if (mine !== view.ownSeq) return;
    renderOwn();
  });
}

function summarise() {
  if (!ctx) return;
  const builtin = view.builtin === null ? null : totalOf(view.builtin);
  ctx.setSummary(summaryText(builtin, own()));
}

function chip(stateName) {
  const tone = stateTone(stateName);
  return h("span", { class: `tag state ${tone}`.trim() },
    stateName === "on" ? h("span", { class: "dot", "aria-hidden": "true" }) : null,
    STATE_LABELS[stateName] || stateName);
}

function gate(button, rule) {
  button.disabled = !rule.enabled;
  if (rule.hint) button.title = rule.hint;
  else button.removeAttribute("title");
  return button;
}

function switchOff(kind, name, button) {
  return busy(button, () => post(`/api/addons/${kind}/${encode(name)}/off`))
    .then(() => toast(`${name} is off.`))
    .catch((err) => toast(errorOf(err), { kind: "error" }));
}

function ownRow(kind, row, data) {
  const key = `${kind}:${row.name}`;
  const open = h("button", { type: "button", class: "btn sm open-btn", "data-key": `open:${key}`,
    "aria-label": `Open ${row.name}`, on: { click: (e) => openItem(kind, row.name, e.currentTarget) } },
  icon("pencil", "ic sm"), h("span", { text: "Open" }));
  let off = null;
  if (row.state === "on") {
    off = gate(h("button", { type: "button", class: "btn sm ghost off-btn", "data-key": `off:${key}`,
      "aria-label": `Switch off ${row.name}`, on: { click: (e) => switchOff(kind, row.name, e.currentTarget) } },
    h("span", { text: "Switch off" })), buttons(data, row, { kind }).act);
  }
  const broken = row.state === "broken";
  return h("li", { class: `own-row st-${row.state}`, "data-row": key },
    h("div", { class: "or-main" },
      h("div", { class: "or-top" },
        h("span", { class: "or-id" },
          h(kind === "tools" ? "code" : "span", { class: "or-name", text: row.name }),
          kind === "tools" ? h("span", { class: "or-called", text: `as ${row.called}` }) : null),
        chip(row.state)),
      row.description ? h("p", { class: "or-desc", text: row.description }) : null,
      broken && row.problems && row.problems.length
        ? h("p", { class: "or-problem" }, icon("alert", "ic xs"), h("span", { text: row.problems[0] })) : null,
      (row.warnings || []).map((w) => h("p", { class: "or-warn" }, icon("shield", "ic xs"), h("span", { text: w }))),
      row.state === "draft" && row.asked ? h("p", { class: "or-asked", text: askedText(row.asked) }) : null),
    h("div", { class: "row-actions" }, off, open));
}

const FOLDER_WORDS = { tools: "tools folder's", skills: "skills folder's", removed: "deleted items folder's" };

function folderLine(kind, data) {
  const path = (data.folders && data.folders[kind]) || "";
  const rule = buttons(data, null, { kind: "tools" }).openFolder;
  const openFolder = gate(h("button", { type: "button", class: "btn sm ghost", "data-key": `folder:${kind}`,
    on: { click: (e) => busy(e.currentTarget, () => post("/api/pc/addons/open", { kind }))
      .catch((err) => toast(errorOf(err), { kind: "error" })) } },
  icon("folder", "ic sm"), h("span", { text: "Open folder" })), rule);
  const copy = h("button", { type: "button", class: "icon-btn", "aria-label": `Copy the ${FOLDER_WORDS[kind]} path`,
    title: "Copy the path", "data-key": `copy:${kind}`,
    on: { click: () => copyText(path).then((ok) => toast(ok ? "Copied." : "Copying isn't possible here: select the path and copy it instead.",
      { kind: ok ? "ok" : "error" })) } }, icon("copy", "ic sm"));
  return h("div", { class: "folder-line" },
    icon("folder", "ic sm fl-ic"),
    h("code", { class: "fl-path", text: path, title: path }),
    copy, openFolder);
}

function emptyLine(kind) {
  return h("p", { class: "own-empty", text: kind === "tools"
    ? "No tools of your own yet. Write one with New tool, drop a .py file in the folder and press Reload, or ask Jarvis to make one."
    : "No skills yet. Write one with New skill, add a .md file, or ask Jarvis to draft one." });
}

function ownList(kind, data) {
  const rows = sortRows(data[kind]);
  return rows.length ? h("ul", { class: "own-list" }, rows.map((row) => ownRow(kind, row, data))) : emptyLine(kind);
}

function renderTop(data) {
  const lines = [];
  if (view.ownError && !data) {
    lines.push(h("div", { class: "tools-fail", role: "alert" },
      h("p", { text: `Jarvis couldn't list your own tools and skills: ${view.ownError}` }),
      h("button", { type: "button", class: "btn", "data-key": "own-retry", text: "Retry",
        on: { click: (e) => busy(e.currentTarget, loadOwn) } })));
  }
  if (data) {
    if (data.feature_off) lines.push(h("p", { class: "addon-note" }, icon("info", "ic sm"), h("span", { text: data.feature_off })));
    if (data.notice) lines.push(h("p", { class: "addon-note attn", role: "alert" }, icon("alert", "ic sm"), h("span", { text: data.notice })));
    lines.push(h("p", { class: "rule-line" }, icon("shield", "ic sm"), h("span", { text: RULE_LINE })));
    const access = !data.owner_device ? LOOK_ONLY : !data.here ? PC_LINE : "";
    if (access) lines.push(h("p", { class: "addon-note access" }, icon("lock", "ic sm"), h("span", { text: access })));
    if (view.ownError) lines.push(h("p", { class: "hint", role: "alert", text: `Jarvis couldn't refresh this list: ${view.ownError}` }));
    if (data.ignored && data.ignored.length) lines.push(h("p", { class: "hint", text: ignoredText(data.ignored) }));
    const skipped = skippedText(data.skipped);
    if (skipped) lines.push(h("p", { class: "hint", text: skipped }));
  }
  topHost.replaceChildren(...lines);
  topHost.hidden = lines.length === 0;
}

function headButton(text, iconName, key, onClick, primary = false) {
  return h("button", { type: "button", class: primary ? "btn sm primary" : "btn sm", "data-key": key, on: { click: onClick } },
    icon(iconName, "ic sm"), h("span", { text }));
}

function renderHeads() {
  const data = own();
  const builtin = view.builtin === null ? 0 : totalOf(view.builtin);
  const act = buttons(data, null, {}).act;
  const ready = !!data;
  const newTool = gate(headButton("New tool", "plus", "new:tools", () => newItem("tools")), act);
  const newSkill = gate(headButton("New skill", "plus", "new:skills", () => newItem("skills")), act);
  const fromFile = gate(headButton("Add from file", "down", "file:skills", () => fileInput.click()), act);
  if (!ready) newTool.disabled = newSkill.disabled = fromFile.disabled = true;
  toolsHead.replaceChildren(
    h("h2", { class: "col-title" }, h("span", { text: "Tools" }),
      h("span", { class: "count", text: String(builtin + (data ? data.tools.length : 0)) })),
    newTool);
  skillsHead.replaceChildren(
    h("h2", { class: "col-title" }, h("span", { text: "Skills" }),
      h("span", { class: "count", text: String(data ? data.skills.length : 0) })),
    h("div", { class: "col-actions" }, fromFile, newSkill));
  if (reloadButton) gate(reloadButton, act);
  for (const b of wrap.querySelectorAll(".ts-tabs button")) {
    const kind = b.dataset.tab;
    const n = kind === "tools" ? builtin + (data ? data.tools.length : 0) : (data ? data.skills.length : 0);
    b.querySelector(".count").textContent = String(n);
  }
}

function findKey(key) {
  for (const el of wrap.querySelectorAll("[data-key]")) if (el.dataset.key === key) return el;
  return null;
}

function renderOwn() {
  if (!ownHost) return;
  const active = document.activeElement;
  const focusKey = active && wrap.contains(active) && active.dataset ? active.dataset.key : null;
  const data = own();
  renderTop(data);
  renderHeads();
  if (!data) {
    const waiting = view.ownError ? [] : [h("p", { class: "hint", text: "Loading…" })];
    ownHost.replaceChildren(h("h3", { class: "sub-title", text: "Your tools" }), ...waiting);
    skillsHost.replaceChildren(...waiting.map((n) => n.cloneNode(true)));
  } else {
    ownHost.replaceChildren(h("p", { class: "col-sub", text: TOOLS_SUB }),
      h("h3", { class: "sub-title", text: "Your tools" }), folderLine("tools", data), ownList("tools", data),
      h("div", { class: "deleted-items" }, h("h3", { class: "sub-title", text: "Deleted items" }), folderLine("removed", data)));
    skillsHost.replaceChildren(
      h("p", { class: "col-sub", text: "Instructions Jarvis loads when a request fits: good for “how I like things done”." }),
      folderLine("skills", data), ownList("skills", data));
  }
  summarise();
  ctx.setCount(data ? data.waiting : state.addons.waiting);
  if (focusKey) {
    const again = findKey(focusKey);
    if (again) again.focus({ preventScroll: true });
    else if (heading()) heading().focus({ preventScroll: true });
  }
}

// --- adding a skill from a file ----------------------------------------------------------------------

async function addFromFile(file) {
  if (!file) return;
  const name = skillNameFromFile(file.name);
  if (name === null) {
    toast(`${file.name} isn't a .md file: a skill is one Markdown file.`, { kind: "error" });
    return;
  }
  const problem = nameProblem("skills", name);
  if (problem) {
    toast(`${file.name} can't be saved as a skill: ${problem} Rename the file and try again.`, { kind: "error" });
    return;
  }
  if (file.size > FILE_BYTES) {
    toast(`${file.name} is over 50,000 bytes: too big for a skill.`, { kind: "error" });
    return;
  }
  try {
    const text = await file.text();
    const item = await post(`/api/addons/skills/${encode(name)}/save`, { text, new: true, sha256_before: null });
    toast(savedText(item, false));
    showItem("skills", item, null);
  } catch (err) {
    toast(errorOf(err), { kind: "error" });
  }
}

// --- the opened item ---------------------------------------------------------------------------------

function dirtyNow(e) {
  if (!e) return false;
  if (!e.item) return !sameText(e.box.value, e.start) || (e.nameInput && e.nameInput.value.trim() !== "");
  return !sameText(e.box.value, e.item.text);
}

holdsInput(() => dirtyNow(ed)); // a new build never wipes text that isn't saved

// The line numbers: as wide as the last number and a mark, scrolled with the box (the box never wraps, so they stay
// aligned). The numbers of lines wider than the box are marked.
function paintGutter(e) {
  const parts = gutterParts(e.box.value, e.wide);
  e.gutter.replaceChildren(...parts.map((p) => (p.wide ? h("span", { class: "wide", text: p.text }) : p.text)));
  const digits = String(e.box.value.split("\n").length).length;
  e.gutterCell.style.width = `calc(${Math.max(digits, 2) + 1}ch + 2 * var(--space-3))`; // room for the mark, always
  e.gutter.scrollTop = e.box.scrollTop;
}

let charWidth = { font: "", width: 0, pen: null };

// How many columns fit across the box as it is laid out now (0 while it isn't shown), and how many columns a piece
// of a line takes in the box's real font: a wide or full-width character is measured, not counted.
function boxColumns(box) {
  if (!box.isConnected || !box.clientWidth) return { columns: 0 };
  const style = getComputedStyle(box);
  const font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
  if (charWidth.font !== font) {
    const pen = document.createElement("canvas").getContext("2d");
    pen.font = font;
    charWidth = { font, width: pen.measureText("0".repeat(100)).width / 100, pen };
  }
  if (!charWidth.width) return { columns: 0 };
  const inner = box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  const { pen, width } = charWidth;
  return { columns: Math.floor((inner + 0.5) / width), measure: (piece) => pen.measureText(piece).width / width };
}

// The box's lines past its right edge (spec 12.4: it never wraps): the gutter marks each; the note names those
// whose visible part may look like the whole line. Both follow edits and the box's size.
function paintWide(e) {
  const { columns, measure } = boxColumns(e.box);
  e.wide = wideLines(e.box.value, columns, measure);
  e.far = farLines(e.box.value, columns, measure);
  const text = wideText(e.far);
  e.wideText.textContent = text;
  e.wideNote.hidden = !text;
}

// A file Jarvis can't show as it is: the box only shows it, under its own label, with the sentence by it.
function paintBox(e) {
  const item = e.item;
  const readonly = !!(item && item.readonly);
  e.box.readOnly = readonly;
  const label = boxLabel(item);
  e.label.textContent = label;
  e.box.setAttribute("aria-label", label);
  e.cantNote.hidden = !readonly;
  e.hint.hidden = readonly;
}

// A key in the box: the numbers follow; the panel and the buttons change only when the box turns edited or back.
function edited(e) {
  paintWide(e);
  paintGutter(e);
  const dirty = dirtyNow(e);
  if (dirty !== e.wasDirty) {
    e.wasDirty = dirty;
    paintNotes(e);
    paintSees(e);
  }
  paintFoot(e);
}

function seesTool(item) {
  if (item.state === "broken" || item.sees === null) {
    return [h("p", { class: "sees-none", text: "Jarvis can't read it until the problems below are fixed." })];
  }
  const params = item.parameters || [];
  return [
    h("dl", { class: "sees-list" },
      h("dt", { text: "Called" }), h("dd", {}, h("code", { text: item.called })),
      h("dt", { text: "Description" }), h("dd", { text: item.description || "" }),
      h("dt", { text: "Parameters" }),
      h("dd", {}, params.length
        ? h("ul", { class: "sees-params" }, params.map((p) => h("li", {},
          h("span", { class: "sp-head" }, h("code", { text: p.name }), h("span", { class: "sp-type", text: p.type }),
            h("span", { class: "sp-req", text: p.required ? "required" : "optional" })),
          h("span", { class: "sp-desc", text: p.description }),
          p.enum ? h("span", { class: "sp-enum", text: `One of: ${p.enum.join(", ")}` }) : null)))
        : h("span", { class: "sp-none", text: "None" })),
      h("dt", { text: "Changes things" }),
      h("dd", { text: item.changes_things ? "Yes: a run changes something outside the tool." : "No: it only answers." })),
    h("details", { class: "sees-raw" }, h("summary", {}, icon("chev", "ic xs chev"), h("span", { text: "Exactly what the AI is sent" })),
      h("pre", { class: "raw", text: item.sees })),
  ];
}

function seesSkill(item) {
  if (item.state === "broken" || item.sees === null) {
    return [h("p", { class: "sees-none", text: "Jarvis can't read it until the problems below are fixed." })];
  }
  return [
    h("dl", { class: "sees-list" },
      h("dt", { text: "Name" }), h("dd", {}, h("code", { text: item.name })),
      h("dt", { text: "When to use it" }), h("dd", { text: item.description || "" }),
      h("dt", { text: "Instructions" }), h("dd", { text: `${Number(item.chars || 0).toLocaleString("en-US")} of 6,000 characters` })),
    h("details", { class: "sees-raw" }, h("summary", {}, icon("chev", "ic xs chev"), h("span", { text: "Its line in Jarvis's skills list" })),
      h("pre", { class: "raw", text: item.sees })),
  ];
}

function issues(title, list, cls) {
  if (!list || !list.length) return null;
  return h("div", { class: `sees-issues ${cls}` },
    h("h4", { text: title }),
    h("ul", {}, list.map((text) => h("li", {}, icon(cls === "warn" ? "shield" : "alert", "ic xs"), h("span", { text })))));
}

function paintSees(e) {
  const item = e.item;
  const parts = [h("h3", { class: "sees-title" }, icon("brain", "ic sm"), h("span", { text: "What Jarvis sees" }))];
  if (!item) {
    parts.push(h("p", { class: "sees-none", text: "Save it to see what Jarvis reads from it." }));
  } else {
    if (dirtyNow(e)) parts.push(h("p", { class: "sees-stale" }, icon("info", "ic xs"), h("span", { text: "From the saved text: save to see your changes here." })));
    parts.push(...(e.kind === "tools" ? seesTool(item) : seesSkill(item)));
    parts.push(issues("Problems", item.problems, "problem"));
    parts.push(issues(e.kind === "tools" ? "Red warnings" : "Warnings", item.warnings, "warn"));
  }
  e.sees.replaceChildren(...parts.filter(Boolean));
}

function paintNotes(e) {
  const item = e.item;
  const notes = [];
  if (e.changedOpen) {
    notes.push(h("div", { class: "ed-note attn", role: "status" }, icon("retry", "ic sm"),
      h("span", { text: e.changedOpen === "gone" ? GONE : `${CHANGED_OPEN}.` }),
      e.changedOpen === "changed" && e.newer // a newer text is held: offered, also once the edits are undone
        ? h("button", { type: "button", class: "btn sm", "data-act": "reload-item", text: "Show the new text",
          on: { click: () => reloadItem(e, true) } }) : null));
  }
  if (item && item.state === "changed") notes.push(h("p", { class: "ed-note attn" }, icon("alert", "ic sm"), h("span", { text: CHANGED_ON })));
  if (item && item.origin === "jarvis") {
    notes.push(h("p", { class: "ed-note" }, icon("info", "ic sm"),
      h("span", { text: item.asked ? `Jarvis wrote it, not you. ${askedText(item.asked)}` : "Jarvis wrote it, not you." })));
  }
  if (item && item.origin === "found") {
    notes.push(h("p", { class: "ed-note" }, icon("info", "ic sm"),
      h("span", { text: "It wasn't written in this window: another program or device put it there." })));
  }
  e.notes.replaceChildren(...notes);
  e.notes.hidden = notes.length === 0;
}

function paintHead(e) {
  const item = e.item;
  const word = WORD[e.kind];
  const parts = item ? titleParts(item.name) : [`New ${word}`]; // a name breaks only after an underscore
  e.title.replaceChildren(...parts.flatMap((part, i) => (i ? [h("wbr"), part] : [part])));
  e.chip.replaceChildren(...(item ? [chip(item.state)] : []));
  if (item && e.nameField) {
    e.nameField.remove();
    e.nameField = null;
    e.nameInput = null;
  }
}

function paintFoot(e) {
  const item = e.item;
  const data = own() || view.own || {};
  const dirty = dirtyNow(e);
  const rules = buttons(data, item, { dirty, kind: e.kind });
  e.save.disabled = !rules.save.enabled || e.gone || (!!item && !dirty); // nothing to save until the text changes
  e.del.hidden = !item;
  gate(e.del, rules.act);
  if (e.gone) e.del.disabled = true;
  const isOn = item && item.state === "on";
  e.on.hidden = !item || isOn;
  e.off.hidden = !isOn;
  gate(e.on, rules.switchOn);
  gate(e.off, rules.act);
  if (e.gone) e.on.disabled = e.off.disabled = true;
  if (e.run) gate(e.run, rules.testRun);
  if (e.gone && e.run) e.run.disabled = true;
  const why = [rules.act.hint, item && item.readonly ? rules.save.hint : "", saveHint(data, item, { dirty, kind: e.kind }),
    item && !isOn ? rules.switchOn.hint : ""].find((t) => t) || "";
  e.why.textContent = why;
  e.why.hidden = !why;
  if (e.runWhy) {
    e.runWhy.textContent = rules.testRun.hint;
    e.runWhy.hidden = !rules.testRun.hint;
  }
  if (e.test) e.test.hidden = !item;
}

function paint(e) {
  e.wasDirty = dirtyNow(e);
  paintBox(e);
  paintHead(e);
  paintNotes(e);
  paintSees(e);
  paintFoot(e);
}

// The item's text, hash and "What Jarvis sees" from a GET or a save; the box's text too unless it is being edited.
function setItem(e, item, { replaceText }) {
  e.item = item;
  if (replaceText) {
    e.box.value = item.text;
    paintWide(e);
    paintGutter(e);
  }
  if (e.args && !e.argsTouched) {
    e.args.value = argsTemplate(item);
    e.args.rows = Math.min(Math.max(e.args.value.split("\n").length, 2), 10);
  }
  paint(e);
}

async function reloadItem(e, discard) {
  if (discard && dirtyNow(e)) {
    const yes = await askConfirm({ title: "Throw away your changes?", text: "The box will show the text that is saved now.", yes: "Throw away" });
    if (!yes || ed !== e) return;
  }
  const token = ++e.token;
  try {
    const item = await get(`/api/addons/${e.kind}/${encode(e.item.name)}`);
    if (ed !== e || token !== e.token) return;
    const keep = !discard && dirtyNow(e); // unsaved edits stay; a Save then gets the 409 and says so
    if (keep) {
      e.newer = item;
      e.item = { ...e.item, state: item.state, origin: item.origin, asked: item.asked }; // the chip tells the truth
      paint(e);
      return;
    }
    e.newer = null;
    e.changedOpen = discard ? null : e.changedOpen;
    showError(e, ""); // a 409's "have another look" is done: the box shows the file as it is now
    setItem(e, item, { replaceText: true });
    if (discard) focusAfter(e, e.box); // "Show the new text" is gone now
  } catch (err) {
    if (ed === e) showError(e, errorOf(err));
  }
}

// After a 409 (the file changed on disk, which nothing watches): the folders are read again, so the row behind the
// dialog is up to date, and the item is fetched; unsaved edits stay and the newer text is offered.
async function afterConflict(e) {
  e.busyCount += 1;
  try {
    const data = await post("/api/addons/reload").catch(() => null);
    if (data && typeof data === "object" && ed === e) {
      view.own = data;
      view.ownError = null;
      renderOwn();
      const row = (data[e.kind] || []).find((r) => r.name === e.item.name);
      if (row) e.rowSha = row.sha256;
    }
  } finally {
    e.busyCount -= 1;
  }
  if (ed !== e) return;
  e.changedOpen = "changed";
  await reloadItem(e, false);
}

// An `addons` event while the item is open: its row is compared with the row seen at opening (or since), not with
// the item's own hash, which was read from disk and may be newer than the list.
function syncItem() {
  const e = ed;
  if (!e || !e.item || e.busyCount > 0) return;
  const rows = state.addons[e.kind] || [];
  const row = rows.find((r) => r.name === e.item.name);
  if (!row) {
    if (state.addons.known && !e.gone) {
      e.gone = true;
      e.changedOpen = "gone";
      paint(e);
    }
    return;
  }
  if (e.gone) {
    e.gone = false;
    e.changedOpen = null;
  }
  const shown = e.newer || e.item;
  // A row that now names the text the box shows (read from disk at opening, or switched on here) is the list
  // catching up, not a change since opening (PGE-4).
  if (row.sha256 !== e.rowSha && row.sha256 !== shown.sha256) {
    e.rowSha = row.sha256;
    e.changedOpen = "changed";
    paint(e);
    reloadItem(e, false);
    return;
  }
  e.rowSha = row.sha256;
  if (row.sha256 === shown.sha256 && (row.state !== e.item.state || row.origin !== e.item.origin)) {
    e.item = { ...e.item, state: row.state, origin: row.origin, asked: row.asked };
    paint(e);
  }
}

function showError(e, text) {
  e.error.textContent = text || "";
}

async function act(e, button, work) {
  showError(e, "");
  e.busyCount += 1;
  try {
    return await busy(button, work);
  } catch (err) {
    showError(e, errorOf(err));
    if (changedOnDisk(err) && ed === e && e.item) await afterConflict(e);
    return null;
  } finally {
    e.busyCount -= 1;
    if (ed === e) syncItem(); // an event that came while the request was out
  }
}

// Focus after an action hid or disabled the button that had it: the one that took its place, else the title.
function focusAfter(e, target) {
  if (ed !== e) return;
  const to = target && !target.hidden && !target.disabled ? target : e.title;
  to.focus({ preventScroll: true });
}

function save(e) {
  return act(e, e.save, async () => {
    const isNew = !e.item;
    const wasOn = !isNew && e.item.state === "on";
    const name = isNew ? e.nameInput.value.trim() : e.item.name;
    if (isNew) {
      const problem = nameProblem(e.kind, name);
      if (problem) {
        showError(e, problem);
        e.nameInput.focus();
        return;
      }
    }
    const item = await post(`/api/addons/${e.kind}/${encode(name)}/save`, {
      text: e.box.value, new: isNew, sha256_before: isNew ? null : e.item.sha256,
    });
    if (ed !== e) return;
    e.newer = null;
    e.changedOpen = null;
    e.rowSha = item.sha256; // the list's event after this save carries this hash: not someone else's change
    setItem(e, item, { replaceText: true });
    toast(savedText(item, wasOn));
    focusAfter(e, e.box);
  });
}

async function switchOn(e) {
  const item = e.item;
  const q = splitQuestion(switchOnText(e.kind, item, { wide: e.far.length > 0 }));
  const yes = await askConfirm({ title: q.title, text: q.text, yes: "Switch on" });
  if (!yes || ed !== e || e.item !== item) return;
  const path = e.kind === "tools" ? `/api/pc/addons/tools/${encode(item.name)}/on` : `/api/addons/skills/${encode(item.name)}/on`;
  await act(e, e.on, async () => {
    const row = await post(path, { sha256: item.sha256 }); // the hash of the text this box was loaded with
    if (ed !== e) return;
    e.item = { ...e.item, ...row };
    paint(e);
    toast(`${item.name} is on.`);
    focusAfter(e, e.off);
  });
}

function switchItemOff(e) {
  const item = e.item;
  return act(e, e.off, async () => {
    const row = await post(`/api/addons/${e.kind}/${encode(item.name)}/off`);
    if (ed !== e) return;
    e.item = { ...e.item, ...row };
    paint(e);
    toast(`${item.name} is off.`);
    focusAfter(e, e.on);
  });
}

async function removeItem(e) {
  const item = e.item;
  const data = own() || {};
  const removed = data.folders ? data.folders.removed : "the addons_removed folder";
  const q = splitQuestion(deleteText(item.name, removed));
  const yes = await askConfirm({ title: q.title, text: q.text, yes: "Move it" });
  if (!yes || ed !== e) return;
  await act(e, e.del, async () => {
    const answer = await post(`/api/addons/${e.kind}/${encode(item.name)}/delete`);
    if (ed !== e) return;
    e.closing = true;
    e.dialog.close();
    toast(movedText(answer.moved_to));
  });
}

function showResult(e, result) {
  const ok = !!result.ok;
  const seconds = typeof result.seconds === "number" ? `${result.seconds.toFixed(2)} s` : "";
  e.result.replaceChildren(...[
    h("p", { class: `res-head ${ok ? "ok" : "fail"}` }, icon(ok ? "check" : "alert", "ic sm"),
      h("span", { text: ok ? `It answered${seconds ? ` in ${seconds}` : ""}:` : `It didn't answer${seconds ? ` (${seconds})` : ""}:` })),
    h("pre", { class: "raw res-text", text: ok ? String(result.text ?? "") : String(result.error || result.text || "") }),
    result.printed ? h("h4", { text: "Printed" }) : null,
    result.printed ? h("pre", { class: "raw", text: result.printed }) : null,
    result.traceback ? h("h4", { text: "Traceback" }) : null,
    result.traceback ? h("pre", { class: "raw", text: result.traceback }) : null,
  ].filter(Boolean)); // replaceChildren would write a null as the text "null"
  e.result.hidden = false;
  e.result.scrollIntoView({ block: "nearest" });
}

async function testRun(e) {
  const item = e.item;
  const read = readArgs(e.args.value);
  if (read.error) {
    e.result.replaceChildren(h("p", { class: "form-error", text: read.error }));
    e.result.hidden = false;
    e.args.focus();
    return;
  }
  const q = splitQuestion(testRunText(item));
  const yes = await askConfirm({ title: q.title, text: q.text, yes: "Run it" });
  if (!yes || ed !== e || e.item !== item) return;
  e.result.replaceChildren(h("p", { class: "hint", text: "Running…" }));
  e.result.hidden = false;
  const answer = await act(e, e.run, () => post(`/api/pc/addons/tools/${encode(item.name)}/test`, { sha256: item.sha256, args: read.args }));
  if (ed !== e) return;
  if (answer) showResult(e, answer);
  else e.result.hidden = true;
}

async function closeEditor(e) {
  if (dirtyNow(e)) {
    const yes = await askConfirm({ title: "Close without saving?", text: NOT_SAVED_CLOSE, yes: "Close" });
    if (!yes || ed !== e) return;
  }
  e.closing = true;
  e.dialog.close();
}

function testSection(e) {
  e.args = h("textarea", { class: "textarea mono args", id: "ed-args", rows: 4, spellcheck: false, autocomplete: "off",
    on: { input: () => { e.argsTouched = true; } } });
  e.run = h("button", { type: "button", class: "btn", "data-act": "run", on: { click: () => testRun(e) } },
    icon("play", "ic sm"), h("span", { text: "Run once" }));
  e.runWhy = h("p", { class: "hint why", hidden: true });
  e.result = h("div", { class: "ed-result", role: "status", hidden: true });
  e.test = h("details", { class: "ed-test" },
    h("summary", {}, icon("chev", "ic xs chev"), h("span", { text: "Test run" }),
      h("span", { class: "hint", text: "Run the saved file once" })),
    h("div", { class: "test-in" },
      h("p", { class: "hint", text: "Runs the saved file once, with these arguments, and shows what it answers." }),
      h("label", { for: "ed-args", class: "label", text: "Arguments (JSON)" }), e.args,
      h("div", { class: "test-foot" }, e.run, e.runWhy),
      e.result));
  return e.test;
}

function showItem(kind, item, start) {
  if (ed) {
    ed.closing = true;
    ed.dialog.close();
  }
  const seen = item ? ((own() || {})[kind] || []).find((r) => r.name === item.name) : null;
  const e = { kind, item: null, start: start ?? "", token: 0, busyCount: 0, changedOpen: null, newer: null, gone: false,
    argsTouched: false, closing: false, wide: [], far: [], rowSha: seen ? seen.sha256 : item ? item.sha256 : null };
  e.title = h("span", { id: "ed-title", tabindex: "-1" });
  e.chip = h("span", { class: "ed-chip" });
  const close = h("button", { type: "button", class: "icon-btn", "aria-label": "Close", title: "Close",
    on: { click: () => closeEditor(e) } }, icon("x"));
  e.box = h("textarea", { class: "code-box", id: "ed-code", spellcheck: false, wrap: "off", autocomplete: "off",
    autocapitalize: "off", "aria-label": "The whole file", "aria-describedby": "ed-code-hint",
    on: { input: () => edited(e), scroll: () => { e.gutter.scrollTop = e.box.scrollTop; } } });
  e.gutter = h("pre", { class: "gutter", "aria-hidden": "true" });
  e.gutterCell = h("div", { class: "gutter-cell" }, e.gutter);
  e.label = h("label", { for: "ed-code", text: "The whole file" });
  e.cantNote = h("p", { class: "box-note attn cant", hidden: true }, icon("alert", "ic sm"), h("span", { text: CANT_SHOW }));
  e.wideText = h("span");
  e.wideNote = h("p", { class: "box-note attn wide", hidden: true }, icon("alert", "ic sm"), e.wideText);
  if (!item) {
    e.nameInput = h("input", { class: "input mono", id: "ed-name", type: "text", autocomplete: "off", spellcheck: false,
      maxLength: 40, "aria-describedby": "ed-name-hint", on: { input: () => paintFoot(e) } });
    e.nameField = h("div", { class: "field ed-name" },
      h("label", { for: "ed-name", text: "Name" }), e.nameInput,
      h("p", { class: "hint", id: "ed-name-hint", text: kind === "tools"
        ? "Lowercase letters, digits and underscores. Jarvis calls it my_<name>; the name is fixed once saved."
        : "Lowercase letters, digits, underscores and hyphens; the name is fixed once saved." }));
  }
  e.notes = h("div", { class: "ed-notes" });
  e.sees = h("aside", { class: "ed-sees", "aria-label": "What Jarvis sees" });
  e.error = h("p", { class: "form-error", role: "alert" });
  e.why = h("p", { class: "hint why", hidden: true });
  e.save = h("button", { type: "button", class: "btn primary", "data-act": "save", on: { click: () => save(e) } },
    h("span", { text: kind === "tools" ? "Save tool" : "Save skill" }));
  e.on = h("button", { type: "button", class: "btn", "data-act": "on", on: { click: () => switchOn(e) } },
    icon("check", "ic sm"), h("span", { text: "Switch on" }));
  e.off = h("button", { type: "button", class: "btn", "data-act": "off", on: { click: () => switchItemOff(e) } },
    h("span", { text: "Switch off" }));
  e.del = h("button", { type: "button", class: "btn danger", "data-act": "delete", on: { click: () => removeItem(e) } },
    icon("trash", "ic sm"), h("span", { text: "Delete" }));
  const main = h("div", { class: "ed-main" },
    e.nameField || null,
    h("div", { class: "field" },
      e.label,
      h("div", { class: "code" }, e.gutterCell, e.box),
      e.cantNote, e.wideNote,
      e.hint = h("p", { class: "hint", id: "ed-code-hint", text: kind === "tools"
        ? "Exactly this text is saved, checked and run. Only switch on code you have read and understand."
        : "Exactly this text is saved. The description line says when Jarvis loads it; the rest is what he follows." })),
    kind === "tools" ? testSection(e) : null);
  const dialog = h("dialog", { class: "modal wide dlg-tools", "aria-labelledby": "ed-title" },
    h("div", { class: "modal-in" },
      h("div", { class: "modal-head" },
        h("h2", { class: "ed-head" }, icon(kind === "tools" ? "tools" : "skill", "ic sm"), e.title), e.chip, close),
      h("div", { class: "modal-body" }, e.notes, h("div", { class: "ed-grid" }, main, e.sees)),
      h("div", { class: "modal-foot" },
        e.del,
        kind === "tools" ? h("span", { class: "runs-here" }, icon("shield", "ic sm"), h("span", { text: "Runs on this PC with your rights" })) : null,
        h("span", { class: "grow" }),
        e.off, e.on, e.save,
        h("div", { class: "foot-msgs" }, e.error, e.why))));
  e.dialog = dialog;
  document.getElementById("dialogs").append(dialog);
  dialog.addEventListener("cancel", (ev) => { // Escape, or the browser's Back: unsaved text is asked about first
    if (e.closing || !dirtyNow(e)) return;
    ev.preventDefault();
    closeEditor(e);
  });
  ed = e;
  if (item) setItem(e, item, { replaceText: true });
  else {
    e.box.value = e.start;
    paintGutter(e);
    paint(e);
  }
  openDialog(dialog, {
    mayClose: () => !dirtyNow(e),
    onClose: () => {
      if (ed === e) ed = null;
      e.resize.disconnect();
      dialog.remove();
    },
  });
  e.resize = new ResizeObserver(() => { // the dialog's width, the window's, or the box dragged taller
    if (ed !== e) return;
    paintWide(e);
    paintGutter(e);
  });
  e.resize.observe(e.box);
  (e.nameInput || e.box).focus({ preventScroll: true });
  e.box.scrollTop = 0;
  e.gutter.scrollTop = 0;
}

function openItem(kind, name, trigger) {
  return busy(trigger, () => get(`/api/addons/${kind}/${encode(name)}`))
    .then((item) => showItem(kind, item, null))
    .catch((err) => {
      toast(errorOf(err), { kind: "error" });
      loadOwn();
    });
}

function newItem(kind) {
  const data = own();
  const start = data && data.templates ? data.templates[kind === "tools" ? "tool" : "skill"] : "";
  showItem(kind, null, start);
}

// --- the view ----------------------------------------------------------------------------------------

function tabs() {
  const pick = (tab) => {
    view.tab = tab;
    wrap.dataset.tab = tab;
    for (const b of wrap.querySelectorAll(".ts-tabs button")) b.setAttribute("aria-pressed", String(b.dataset.tab === tab));
  };
  const button = (tab, label, iconName) => h("button", { type: "button", "data-tab": tab, "aria-pressed": String(view.tab === tab),
    on: { click: () => pick(tab) } }, icon(iconName, "ic sm"), h("span", { text: label }), h("span", { class: "count", text: "0" }));
  return h("div", { class: "seg ts-tabs", role: "group", "aria-label": "Show" },
    button("tools", "Tools", "tools"), button("skills", "Skills", "skill"));
}

register("tools", {
  title: "Tools & skills",
  mount(body, c) {
    ctx = c;
    topHost = h("div", { class: "tools-top", hidden: true });
    toolsHead = h("div", { class: "col-head" });
    skillsHead = h("div", { class: "col-head" });
    ownHost = h("div", { class: "tools-own" });
    builtinHost = h("div", { class: "tools-builtin" });
    skillsHost = h("div", { class: "tools-skills" });
    fileInput = h("input", { type: "file", accept: ".md,text/markdown", class: "vh", tabindex: "-1", "aria-hidden": "true",
      on: { change: () => { const file = fileInput.files && fileInput.files[0]; fileInput.value = ""; addFromFile(file); } } });
    wrap = h("div", { class: "tools-wrap", "data-tab": view.tab },
      topHost, tabs(),
      h("div", { class: "tools-cols" },
        h("section", { class: "tcol", "data-col": "tools", "aria-label": "Tools" }, toolsHead, ownHost, builtinHost),
        h("section", { class: "tcol", "data-col": "skills", "aria-label": "Skills" }, skillsHead, skillsHost)),
      fileInput);
    body.append(wrap);
    reloadButton = h("button", { type: "button", class: "btn sm", "data-key": "reload",
      on: { click: (e) => busy(e.currentTarget, () => post("/api/addons/reload").then((data) => {
        view.own = data;
        view.ownError = null;
        renderOwn();
        toast("Both folders were read again.");
      })).catch((err) => toast(errorOf(err), { kind: "error" })) } },
    icon("retry", "ic sm"), h("span", { text: "Reload" }));
    ctx.actions.append(reloadButton);
    on("addons", (s) => {
      ctx.setCount(s.addons.waiting);
      if (view.own) renderOwn();
      else if (ctx.isShown()) loadOwn();
      syncItem();
    });
    on("phase", (s) => { if (s.phase === "ready" && ctx.isShown()) loadOwn(); });
    renderOwn();
  },
  show() {
    if (view.builtin === null) load();
    loadOwn();
  },
  hide() {},
});
