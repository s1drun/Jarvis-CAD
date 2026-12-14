// The Tools & skills view's own tools and skills: the sentences, the row order, which buttons may act, and the small
// readers the opened item needs. Pure (no DOM, no fetch): Node tests every function here (spec 12.4).

export const STATE_LABELS = {
  on: "On", off: "Off", changed: "Changed", broken: "Broken", draft: "Draft from Jarvis",
  found: "Found: not written in this window",
};
const ORDER = ["broken", "changed", "draft", "found", "on", "off"];

export const PC_HINT = "Only in Jarvis's own window on the PC";
// The server's sentence (jarvis.web.errors.OWNER_ONLY), shown before a refused request is even sent.
export const OWNER_ONLY = "That can only be done in Jarvis's own window, or from your phone while phone_access is \"owner\", sir.";
export const DIRTY_HINT = "Save first: only saved text can be switched on or run.";
export const BROKEN_HINT = "Fix the problems first: a broken file can't be switched on or run.";
export const PC_LINE = "Switching a tool on, test runs and opening the folders work only in Jarvis's own window on the PC.";
export const LOOK_ONLY = "You can look here; changes work only in Jarvis's own window, or from your phone while phone_access is \"owner\".";
export const CHANGED_ON = "Changed since you switched it on. Read it and switch it on again.";
export const CHANGED_OPEN = "Changed since you opened it";
export const ARGS_BAD = 'The arguments must be one JSON object, like {"inches": "3/8"}.';
export const CANT_SHOW = "Jarvis can't show this file as it is. Fix it in an editor on the PC, or delete it here.";
export const TOOLS_SUB = "Python files Jarvis can call as my_<name>.";
export const RULE_LINE = "Nothing runs until you switch it on in Jarvis's own window, after reading the whole file. "
  + "New and changed files arrive switched off.";
const WIDE_ASK = "Some lines run past the right edge of the box. Have you read them to the end?";
const SAVE_OFF = "Saving switches it off.";
const SAVE_OFF_PHONE = "A tool can be switched on again only in Jarvis's own window on the PC.";

const DEVICE_NAMES = new Set(["con", "prn", "aux", "nul", ...Array.from({ length: 9 }, (_, i) => `com${i + 1}`),
  ...Array.from({ length: 9 }, (_, i) => `lpt${i + 1}`)]);
const NAME_RULES = {
  tools: [/^[a-z][a-z0-9_]{1,39}$/,
    "The name must be lowercase letters, digits and underscores, 2 to 40 long, starting with a letter."],
  skills: [/^[a-z][a-z0-9_-]{1,39}$/,
    "The name must be lowercase letters, digits, underscores and hyphens, 2 to 40 long, starting with a letter."],
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export function stateTone(state) {
  if (state === "on") return "accent";
  if (state === "off") return "";
  return "danger"; // changed, broken, draft, found: something waits for the owner
}

export function sortRows(rows) {
  const rank = (row) => {
    const at = ORDER.indexOf(row && row.state);
    return at < 0 ? ORDER.length : at;
  };
  return [...(Array.isArray(rows) ? rows : [])].sort((a, b) =>
    rank(a) - rank(b) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

export function ignoredText(names) {
  return `These entries were not read: tools are single .py files and skills single .md files: ${names.join(", ")}.`;
}

export function skippedText(skipped) {
  const tools = (skipped && skipped.tools) || 0;
  const skills = (skipped && skipped.skills) || 0;
  if (!tools && !skills) return "";
  const parts = [];
  if (tools) parts.push(`${plural(tools, "more file", "more files")} in the tools folder`);
  if (skills) parts.push(tools ? `${skills} more in the skills folder` : `${plural(skills, "more file", "more files")} in the skills folder`);
  return `${parts.join(" and ")} ${tools + skills === 1 ? "was" : "were"} not read: Jarvis reads at most 100 per folder.`;
}

export function askedText(asked) {
  return `Made when you said: ${asked}`;
}

// `wide`: some lines of the box run past its right edge (the note by the box says which).
export function switchOnText(kind, row, { wide = false } = {}) {
  const name = row.name;
  const more = wide ? ` ${WIDE_ASK}` : "";
  if (kind === "skills") return `Switch on ${name}? Jarvis will follow it whenever a request fits.${more}`;
  let text = `Switch on ${name}? It runs with your rights on this PC whenever Jarvis calls it. `
    + "Switch it on only if you have read all of it and trust it.";
  if (row.origin === "jarvis") text += " Jarvis wrote it, not you.";
  else if (row.origin === "found") text += " It wasn't written in this window: another program or device put it there.";
  if (row.warnings && row.warnings.length) text += " It has a red warning.";
  return text + more;
}

// The hint by Save while an item that is on has unsaved edits: a save switches it off.
export function saveHint(view, row, { dirty = false, kind = "tools" } = {}) {
  if (!row || row.state !== "on" || !dirty) return "";
  return kind === "tools" && !(view && view.here) ? `${SAVE_OFF} ${SAVE_OFF_PHONE}` : SAVE_OFF;
}

// The toast after a save; `wasOn`: the item was on before it (a save switches it off).
export function savedText(item, wasOn) {
  if (item.state === "broken") return `Saved ${item.name}, but it has problems: Jarvis can't use it until they are fixed.`;
  if (wasOn) return `Saved ${item.name}. It is off now: read it and switch it on again.`;
  return `Saved ${item.name}. It stays off until you switch it on.`;
}

// The store's 409 for a file that changed on disk since the page read it (jarvis.addons.files.CHANGED_SINCE, after
// the name). Only this one makes the page read the item again; a test run that is already going is a 409 too.
const CHANGED_TAIL = " changed since it was shown, sir. Have another look first.";
export function changedOnDisk(err) {
  return !!err && err.status === 409 && typeof err.message === "string" && err.message.endsWith(CHANGED_TAIL);
}

// The code box's label: a file Jarvis can't show is never called the whole file.
export function boxLabel(item) {
  if (!item || !item.readonly) return "The whole file";
  return item.text ? "Shown with marks, not as it is" : "This file can't be shown";
}

// East Asian wide and full-width characters (and the emoji drawn that wide): two columns in the box.
const WIDE_CHARS = [
  [0x1100, 0x115f], [0x231a, 0x231b], [0x2329, 0x232a], [0x23e9, 0x23ec], [0x23f0, 0x23f0], [0x23f3, 0x23f3],
  [0x25fd, 0x25fe], [0x2614, 0x2615], [0x2648, 0x2653], [0x267f, 0x267f], [0x2693, 0x2693], [0x26a1, 0x26a1],
  [0x26aa, 0x26ab], [0x26bd, 0x26be], [0x26c4, 0x26c5], [0x26ce, 0x26ce], [0x26d4, 0x26d4], [0x26ea, 0x26ea],
  [0x26f2, 0x26f3], [0x26f5, 0x26f5], [0x26fa, 0x26fa], [0x26fd, 0x26fd], [0x2705, 0x2705], [0x270a, 0x270b],
  [0x2728, 0x2728], [0x274c, 0x274c], [0x274e, 0x274e], [0x2753, 0x2755], [0x2757, 0x2757], [0x2795, 0x2797],
  [0x27b0, 0x27b0], [0x27bf, 0x27bf], [0x2b1b, 0x2b1c], [0x2b50, 0x2b50], [0x2b55, 0x2b55], [0x2e80, 0x303e],
  [0x3041, 0x4dbf], [0x4e00, 0xa4cf], [0xa960, 0xa97f], [0xac00, 0xd7a3], [0xf900, 0xfaff], [0xfe10, 0xfe19],
  [0xfe30, 0xfe6f], [0xff00, 0xff60], [0xffe0, 0xffe6], [0x16fe0, 0x16fe4], [0x17000, 0x18aff], [0x1b000, 0x1b2ff],
  [0x1f004, 0x1f004], [0x1f0cf, 0x1f0cf], [0x1f18e, 0x1f18e], [0x1f191, 0x1f19a], [0x1f200, 0x1f251],
  [0x1f300, 0x1f64f], [0x1f680, 0x1f6ff], [0x1f7e0, 0x1f7eb], [0x1f90c, 0x1f9ff], [0x1fa70, 0x1faff],
  [0x20000, 0x3fffd],
];

function charColumns(char) {
  if (/\p{Mn}|\p{Me}/u.test(char)) return 0;
  const code = char.codePointAt(0);
  return WIDE_CHARS.some(([from, to]) => code >= from && code <= to) ? 2 : 1;
}

// Columns a piece of a line without tabs takes when nothing else is known (the page measures the real font).
export function textColumns(piece) {
  let width = 0;
  for (const char of piece) width += charColumns(char);
  return width;
}

const PAGE_GAP = 8; // columns of blank inside a line that runs past the edge: the rest may look like the end
const LONG_CHARS = 200; // the server's long-line rule

// A line's width in columns of the box and the blanks inside it (any kind of blank; indentation and trailing
// blanks are no gap). `measure` gives the columns of a piece without tabs; a tab goes to the next stop of four.
export function lineShape(line, measure = textColumns) {
  const gaps = [];
  let column = 0;
  let textEnd = null; // where the last text ended, once there was text
  for (const piece of line.match(/\t|[^\S\t]+|\S+/gu) || []) {
    const start = column;
    if (piece === "\t") column = (Math.floor(column / 4 + 1e-9) + 1) * 4;
    else column += measure(piece);
    if (/\S/u.test(piece)) {
      if (textEnd !== null && start > textEnd) gaps.push(start - textEnd);
      textEnd = column;
    }
  }
  return { width: column, gaps };
}

// Each line's number with its shape and whether it runs past `columns` (a box not laid out yet says nothing).
function boxLines(text, columns, measure) {
  if (!(columns > 0)) return [];
  return lf(text).split("\n").map((line, i) => {
    const shape = lineShape(line, measure);
    return { n: i + 1, line, shape, wide: shape.width > columns + 0.01 };
  });
}

// The lines (counted from 1) wider than `columns` columns of the box: the gutter marks them.
export function wideLines(text, columns, measure = textColumns) {
  return boxLines(text, columns, measure).filter((l) => l.wide).map((l) => l.n);
}

// The lines past the edge whose visible part may look like the whole line: a blank of eight columns or more (or
// blanks of two or more that add up to sixteen), or a line over 200 characters. The note and the switch-on
// question name only these; a line whose text simply runs on to the edge gets the gutter mark alone.
export function farLines(text, columns, measure = textColumns) {
  return boxLines(text, columns, measure).filter(({ line, shape, wide }) => wide && (
    Math.max(0, ...shape.gaps) >= PAGE_GAP
    || shape.gaps.filter((g) => g >= 2).reduce((a, b) => a + b, 0) >= 2 * PAGE_GAP
    || [...line].length > LONG_CHARS)).map((l) => l.n);
}

function linesPhrase(lines) {
  if (lines.length === 1) return `Line ${lines[0]}`;
  if (lines.length > 6) return `Lines ${lines.slice(0, 6).join(", ")} and ${lines.length - 6} more`;
  return `Lines ${lines.slice(0, -1).join(", ")} and ${lines[lines.length - 1]}`;
}

export function wideText(lines) {
  if (!lines || !lines.length) return "";
  return lines.length === 1
    ? `${linesPhrase(lines)} runs past the right edge. Scroll right to read all of it.`
    : `${linesPhrase(lines)} run past the right edge. Scroll right to read all of each.`;
}

// The gutter's numbers in runs, the numbers of wide lines on their own so they can be marked.
export function gutterParts(text, wide) {
  const marked = new Set(wide || []);
  const total = lf(text).split("\n").length;
  const parts = [];
  let run = "";
  for (let n = 1; n <= total; n += 1) {
    const sep = n < total ? "\n" : "";
    if (marked.has(n)) {
      if (run) parts.push({ text: run, wide: false });
      parts.push({ text: String(n), wide: true });
      run = sep;
    } else {
      run += String(n) + sep;
    }
  }
  if (run) parts.push({ text: run, wide: false });
  return parts;
}

// The opened item's title in pieces that end at an underscore: the name breaks only there.
export function titleParts(name) {
  return String(name).split(/(?<=_)(?=.)/);
}

export function testRunText(row) {
  let text = `This runs the code on this PC with your rights. Run ${row.name}?`;
  if (row.changes_things) text += " It says it changes things: a test run really does them.";
  return text;
}

export function deleteText(name, removed) {
  return `Move ${name} out of Jarvis's folders? It goes to ${removed}.`;
}

export function movedText(path) {
  return `Moved to ${path}.`;
}

// The confirm dialog's title is the question; the sentences around it are its text.
// Sentences end at . ? or ! followed by a space, so a path such as C:\x\Python.3.12 stays whole.
export function splitQuestion(sentence) {
  const parts = String(sentence).trim().split(/(?<=[.?!])\s+/);
  const at = parts.findIndex((p) => p.endsWith("?"));
  if (at < 0) return { title: parts.join(" "), text: "" };
  return { title: parts[at], text: parts.filter((_, i) => i !== at).join(" ") };
}

const EMPTY_OF = { string: "", integer: 0, number: 0, boolean: false };

// The test run's arguments box: each parameter with an empty value of its type, as JSON.
export function argsTemplate(row) {
  const params = row && Array.isArray(row.parameters) ? row.parameters : [];
  if (!params.length) return "{}";
  const out = {};
  for (const p of params) out[p.name] = p.type in EMPTY_OF ? EMPTY_OF[p.type] : "";
  return JSON.stringify(out, null, 2);
}

export function readArgs(text) {
  if (!String(text).trim()) return { args: {}, error: null };
  try {
    const args = JSON.parse(text);
    if (args && typeof args === "object" && !Array.isArray(args)) return { args, error: null };
  } catch {
    // the sentence below
  }
  return { args: null, error: ARGS_BAD };
}

// Which buttons may act, and the one sentence that says why one may not (spec 12.4 "Disabled buttons").
export function buttons(view, row, { dirty = false, kind = "tools" } = {}) {
  const here = !!(view && view.here);
  const owner = !!(view && view.owner_device);
  const yes = { enabled: true, hint: "" };
  const no = (hint) => ({ enabled: false, hint });
  const act = owner ? yes : no(OWNER_ONLY);
  const pc = !owner ? no(OWNER_ONLY) : here ? yes : no(PC_HINT);
  const runnable = (gate) => {
    if (!gate.enabled) return gate;
    if (row && row.state === "broken") return no(BROKEN_HINT);
    if (dirty || !row) return no(DIRTY_HINT);
    return yes;
  };
  return {
    switchOn: runnable(kind === "tools" ? pc : act),
    testRun: kind === "tools" ? runnable(pc) : no(""),
    openFolder: pc,
    act,
    save: act.enabled && row && row.readonly ? no(CANT_SHOW) : act, // a file Jarvis can't show is never written over
  };
}

export function nameProblem(kind, name) {
  const [rule, sentence] = NAME_RULES[kind] || NAME_RULES.tools;
  if (typeof name !== "string" || !rule.test(name) || name.includes("\n")) return sentence;
  if (DEVICE_NAMES.has(name)) return `${name} is a name Windows keeps for itself; pick another.`;
  return null;
}

export function skillNameFromFile(fileName) {
  const match = /^(.+)\.md$/i.exec(String(fileName || ""));
  return match ? match[1] : null;
}

const lf = (text) => String(text ?? "").replace(/\r\n?/g, "\n");

// Whether the box still holds the saved text (a textarea turns Windows line ends into \n).
export function sameText(a, b) {
  return lf(a) === lf(b);
}

export function gutterText(text) {
  const lines = lf(text).split("\n").length;
  return Array.from({ length: lines }, (_, i) => String(i + 1)).join("\n");
}

export function summaryText(builtin, own) {
  if (!own) return typeof builtin === "number" ? `${plural(builtin, "built-in tool")}, grouped by area` : "";
  const parts = [];
  if (typeof builtin === "number") parts.push(`${builtin} built in`);
  parts.push(`${(own.tools || []).length} of your own`, plural((own.skills || []).length, "skill"));
  if (own.waiting > 0) parts.push(`${own.waiting} waiting for you`);
  return parts.join(" · ");
}
