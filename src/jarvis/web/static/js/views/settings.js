// The Settings view: one card per section, a section nav, and the save bar.
// The dirty rules live in settings-draft.js: unsaved edits are never wiped by a `settings` event or by leaving and
// returning; only untouched fields follow the server. Leaving with unsaved changes asks first.
import { $, busy, h, icon } from "../dom.js";
import { get, post } from "../api.js";
import { holdsInput } from "../connection.js";
import { askConfirm } from "../dialogs.js";
import { LOCAL_FREE, voiceLabel } from "../format.js";
import { parseHash } from "../router.js";
import { dispatch, on, state } from "../store.js";
import { register } from "../views.js";
import { startPush } from "../push.js";
import {
  afterSave, changes, createDraft, dirtyLabels, discard, edit, serverUpdate, unsavedText,
} from "./settings-draft.js";

const SECTIONS = [
  { id: "voice", title: "Voice" }, { id: "brain", title: "Brain" },
  { id: "weather", title: "Weather and mornings" }, { id: "reminders", title: "Reminders" },
  { id: "usage", title: "Claude usage" }, { id: "about", title: "About" },
];
const ICONS = { voice: "voice", brain: "brain", weather: "sun", reminders: "bell", usage: "gauge", about: "info" };
const SECTION_OF = {
  tts_voice: "voice", wake_threshold: "voice", audio_mode: "voice", brain_mode: "brain", local_model: "brain",
  home_city: "weather", units: "weather", morning_briefing: "weather", phone_reminders: "reminders",
  auto_memory: "brain", unrestricted: "brain",
};
const SUMMARY = "Saved on the PC, the same for every device";
const SAVED_MS = 2000;
const ARRIVED_MS = 2400;

let draft = null;          // null until the first `settings` event
let savedUntil = 0;        // "Saved" shows until then
let savedTimer = null;
let stayingInside = false; // the next route is another section of Settings: nothing is left
let heldSection = null;    // a section link chose this one: the scroll does not re-mark until the user scrolls
let asking = false;        // the leave question is open: a settings event rewrites its count and list
let visible = false;       // Settings is shown: a section link inside it fetches nothing again
const controls = {};       // key -> { row, tag, fill(value), els: [focusable controls] }
const nav = {};            // section id -> { link, dot }
const cards = {};          // section id -> { card, heading }
const el = {};             // the save bar and the other parts that change

const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// --- building blocks --------------------------------------------------------------------------------

function onEdit(key, value) {
  if (!draft) return;
  edit(draft, key, value);
  paint();
}

function row(key, label, forId, ...ctrl) {
  const tag = h("span", { class: "tag accent", text: "Changed", hidden: true });
  const name = forId ? h("label", { class: "label", for: forId }, label, tag)
    : h("span", { class: "label", id: `sl-${key || "device"}` }, label, tag);
  const r = h("div", { class: "set-row" }, name, h("div", { class: "ctrl" }, ctrl));
  if (key) r.dataset.key = key;
  return { row: r, tag };
}

function seg(key, options) {
  const buttons = options.map(([value, text]) => {
    const b = h("button", { type: "button", "aria-pressed": "false", text });
    b.dataset.value = value;
    b.addEventListener("click", () => {
      if (b.getAttribute("aria-pressed") === "true") return;
      fillSeg(buttons, value);
      onEdit(key, value);
    });
    return b;
  });
  const group = h("div", { class: "seg", role: "group", "aria-labelledby": `sl-${key}` }, buttons);
  return { group, buttons };
}

function fillSeg(buttons, value) {
  for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.value === String(value)));
}

function addControl(key, parts) {
  controls[key] = parts;
}

function card(id, ...rows) {
  const section = SECTIONS.find((s) => s.id === id);
  const heading = h("h2", { id: `sh-${id}`, tabindex: "-1" }, icon(ICONS[id]), section.title);
  const c = h("section", { class: "card set-card", id: `settings-${id}`, "aria-labelledby": `sh-${id}` },
    h("div", { class: "card-head" }, heading), h("div", { class: "set-body" }, rows));
  cards[id] = { card: c, heading };
  return c;
}

// --- the sections -----------------------------------------------------------------------------------

function voiceCard() {
  const voice = h("select", { class: "select", id: "s-voice", name: "tts_voice" });
  voice.addEventListener("change", () => onEdit("tts_voice", voice.value));
  const preview = h("button", { type: "button", class: "btn", id: "preview" }, icon("play", "ic sm"), "Preview");
  preview.addEventListener("click", () => {
    busy(preview, () => post("/api/voice/preview", { voice: voice.value })).catch((err) => {
      el.error.textContent = err.message;
    });
  });
  const v = row("tts_voice", "Voice", "s-voice", h("div", { class: "inline" }, voice, preview));
  addControl("tts_voice", { ...v, els: [voice], fill: fillVoice });
  el.voice = voice;

  const wake = h("input", { type: "range", id: "s-wake", name: "wake_threshold", min: "0.1", max: "0.95",
    step: "0.05", "aria-describedby": "s-wake-hint" });
  const out = h("output", { class: "range-val", for: "s-wake" });
  const showWake = () => {
    out.textContent = Number(wake.value).toFixed(2);
    wake.style.setProperty("--fill", `${((wake.value - wake.min) / (wake.max - wake.min)) * 100}%`);
  };
  wake.addEventListener("input", () => {
    showWake();
    onEdit("wake_threshold", wake.value);
  });
  const w = row("wake_threshold", "Wake sensitivity", "s-wake",
    h("div", { class: "inline" }, wake, out),
    // the slider's two ends say it all (and describe it to a screen reader): no hint line repeating one of them
    h("div", { class: "range-ends", id: "s-wake-hint" }, h("span", { text: "Wakes more easily" }),
      h("span", { text: "Fewer false wakes" })));
  addControl("wake_threshold", { ...w, els: [wake], fill: (value) => { wake.value = String(value); showWake(); } });

  const audio = seg("audio_mode", [["headset", "Headset"], ["speakers", "Speakers"]]);
  el.audioHint = h("p", { class: "hint" });
  const a = row("audio_mode", "Audio", null, audio.group, el.audioHint);
  addControl("audio_mode", { ...a, els: audio.buttons, fill: (value) => fillSeg(audio.buttons, value) });

  return card("voice", v.row, w.row, a.row);
}

function brainCard() {
  const mode = seg("brain_mode", [["api", "Claude"], ["local", "Local (this PC)"]]);
  el.brainHint = h("p", { class: "hint" });
  const m = row("brain_mode", "Thinks with", null, mode.group, el.brainHint);
  addControl("brain_mode", { ...m, els: mode.buttons, fill: (value) => fillSeg(mode.buttons, value) });

  const model = h("input", { class: "input mono", id: "s-model", name: "local_model", autocomplete: "off",
    spellcheck: false });
  model.setAttribute("list", "local-models"); // input.list is read-only: the attribute names the datalist
  model.addEventListener("input", () => onEdit("local_model", model.value));
  el.models = h("datalist", { id: "local-models" });
  const l = row("local_model", "Local model", "s-model", model, el.models,
    h("p", { class: "hint" }, "Used in local mode. Get more with ", h("code", { class: "mono", text: "ollama pull <name>" }), "."));
  addControl("local_model", { ...l, els: [model], fill: (value) => { model.value = value; } });

  const free = seg("unrestricted", [["false", "Normal"], ["true", "Unrestricted"]]);
  const f = row("unrestricted", "Local answers", null, free.group,
    h("p", { class: "hint", text: "Unrestricted: the local model doesn't refuse questions. It can be wrong all the same. Claude is not affected." }));
  addControl("unrestricted", { ...f, els: free.buttons, fill: (value) => fillSeg(free.buttons, value) });
  el.unrestricted = f.row;
  f.row.hidden = true; // until the server says the add-on is set up

  const auto = h("input", { type: "checkbox", id: "s-auto", name: "auto_memory", role: "switch", class: "switch",
    "aria-describedby": "s-auto-hint" });
  auto.addEventListener("change", () => onEdit("auto_memory", auto.checked));
  const a = row("auto_memory", "Remember things automatically", "s-auto",
    h("label", { class: "inline push-label", for: "s-auto" }, auto, h("span", { text: "Save lasting facts by himself" })),
    h("p", { class: "hint", id: "s-auto-hint",
      text: "Jarvis saves lasting facts from a chat by himself and tells you in the chat, with an Undo." }));
  addControl("auto_memory", { ...a, els: [auto], fill: (value) => { auto.checked = value === true; } });

  return card("brain", m.row, l.row, f.row, a.row);
}

function weatherCard() {
  const city = h("input", { class: "input", id: "s-city", name: "home_city", autocomplete: "off" });
  city.addEventListener("input", () => onEdit("home_city", city.value));
  const c = row("home_city", "Home city", "s-city", city);
  addControl("home_city", { ...c, els: [city], fill: (value) => { city.value = value; } });

  const units = seg("units", [["metric", "Metric"], ["imperial", "Imperial"]]);
  const u = row("units", "Units", null, units.group);
  addControl("units", { ...u, els: units.buttons, fill: (value) => fillSeg(units.buttons, value) });

  const brief = h("select", { class: "select", id: "s-brief", name: "morning_briefing" },
    h("option", { value: "true", text: "When I sit down in the morning" }),
    h("option", { value: "false", text: "Only when I ask" }));
  brief.addEventListener("change", () => onEdit("morning_briefing", brief.value));
  const b = row("morning_briefing", "Morning briefing", "s-brief", brief,
    h("p", { class: "hint", text: "Weather, timers and the day's reminders, once, the first time you're at the PC." }));
  addControl("morning_briefing", { ...b, els: [brief], fill: (value) => { brief.value = String(value); } });

  return card("weather", c.row, u.row, b.row);
}

function remindersCard() {
  const phone = h("select", { class: "select", id: "s-phone", name: "phone_reminders" },
    h("option", { value: "away", text: "When I'm away from the PC" }),
    h("option", { value: "always", text: "Always" }),
    h("option", { value: "off", text: "Never" }));
  phone.addEventListener("change", () => onEdit("phone_reminders", phone.value));
  const p = row("phone_reminders", "Reminders to my phone", "s-phone", phone,
    h("p", { class: "hint", text: "Away: no keyboard or mouse for 5 minutes, or Jarvis paused or muted." }));
  addControl("phone_reminders", { ...p, els: [phone], fill: (value) => { phone.value = value; } });

  // This device: not part of the draft, it applies at once (js/push.js).
  const sw = h("input", { type: "checkbox", id: "push-switch", role: "switch", class: "switch" });
  const note = h("small", { id: "push-note" });
  const d = row(null, "This device", null,
    h("label", { class: "inline push-label", for: "push-switch" }, sw, h("span", { text: "Reminders on this device" })),
    h("p", { class: "hint push-hint" }, h("span", { class: "tag", text: "Applies at once, on this device only" }), note));
  el.push = { sw, note };
  return card("reminders", p.row, d.row);
}

function usageCard() {
  el.usage = h("div", { class: "usage" });
  return card("usage", el.usage);
}

function aboutCard() {
  el.version = h("span", { class: "tnum" });
  return card("about", h("ul", { class: "usage-lines" }, h("li", {}, h("span", { text: "Version" }), el.version)));
}

// --- filling from the draft (never calls edit) --------------------------------------------------------

function fillVoice() {
  const s = state.settings || {};
  const list = Array.isArray(s.voices) ? [...s.voices] : [];
  for (const id of draft ? [draft.values.tts_voice, draft.saved.tts_voice] : []) {
    if (id && !list.includes(id)) list.push(id); // a saved voice the list lacks still gets its own option
  }
  el.voice.replaceChildren(...list.map((id) => h("option", { value: id, text: voiceLabel(id) })));
  if (draft) el.voice.value = draft.values.tts_voice;
}

function fillModels(names) {
  el.models.replaceChildren(...(Array.isArray(names) ? names : []).map((name) => h("option", { value: name })));
}

function refill(keys) {
  for (const key of keys) {
    const c = controls[key];
    if (c && draft) c.fill(draft.values[key]);
  }
}

// --- painting ---------------------------------------------------------------------------------------

function paintHints() {
  const values = draft ? draft.values : {};
  el.audioHint.textContent = values.audio_mode === "speakers"
    ? "With speakers, Jarvis can't hear “stop” while it talks. Use the Stop button instead."
    : "With a headset, you can say “stop” while Jarvis talks.";
  el.brainHint.textContent = values.brain_mode === "local"
    ? "Runs on this PC: free and private, but slower."
    : "Claude is online: the best answers. Usage is counted below.";
}

function paintSaveState(dirtyNow) {
  const st = el.state;
  if (dirtyNow) {
    const labels = dirtyLabels(draft);
    const n = labels.length;
    st.replaceChildren(h("span", { class: "changed-dot", "aria-hidden": "true" }),
      h("span", { class: "ss-t", title: unsavedText(draft) },
        h("b", { text: `${n} unsaved change${n === 1 ? "" : "s"}` }),
        h("span", { class: "ss-sep", text: ": " }),
        h("span", { class: "ss-list", text: labels.join(", ") })));
  } else if (Date.now() < savedUntil) {
    st.replaceChildren(icon("check", "ic sm"), h("span", { text: "Saved" }));
  } else {
    st.replaceChildren(icon("check", "ic sm"), h("span", { text: "No unsaved changes" }));
  }
}

function paint() {
  const dirtyNow = !!draft && draft.dirty.size > 0;
  const dirtySections = new Set();
  for (const [key, c] of Object.entries(controls)) {
    const changed = !!draft && draft.dirty.has(key);
    c.row.classList.toggle("is-changed", changed);
    c.tag.hidden = !changed;
    if (changed) dirtySections.add(SECTION_OF[key]);
    for (const control of c.els) control.disabled = !draft;
  }
  for (const [id, n] of Object.entries(nav)) n.dot.hidden = !dirtySections.has(id);
  el.bar.classList.toggle("dirty", dirtyNow);
  el.save.disabled = !dirtyNow;
  el.discard.hidden = !dirtyNow;
  paintSaveState(dirtyNow);
  paintHints();
}

function paintUsage() {
  const local = !!state.settings && state.settings.brain_mode === "local";
  const lines = Array.isArray(state.usage.lines) ? state.usage.lines : [];
  const items = lines.filter((line) => typeof line === "string" && line.trim()).map((text) => {
    const at = text.indexOf(": ");
    return at < 0 ? h("li", {}, h("span", { text })) : h("li", {}, h("span", { text: text.slice(0, at) }),
      h("span", { text: text.slice(at + 2) }));
  });
  if (!items.length) items.push(h("li", {}, h("span", { text: "No figures yet." })));
  el.usage.replaceChildren(...[ // replaceChildren would write a null as the text "null"
    local ? h("p", { class: "local-free" }, icon("chip"), h("span", { text: LOCAL_FREE })) : null,
    h("ul", { class: "usage-lines" }, items),
    state.usage.note ? h("p", { class: "hint", text: state.usage.note }) : null,
  ].filter(Boolean));
}

function paintAbout() {
  const s = state.settings;
  el.version.textContent = s && typeof s.version === "string" ? `Jarvis ${s.version}` : "";
}

// --- the server's side ------------------------------------------------------------------------------

function onSettings(_, s) {
  if (!draft) {
    draft = createDraft(s);
    refill(Object.keys(controls));
  } else {
    refill(serverUpdate(draft, s));
    fillVoice(); // the options may have changed; the selected value stays the draft's
  }
  fillModels(s && s.local_models);
  el.unrestricted.hidden = !(s && s.unrestricted_ready === true);
  if (el.unrestricted.hidden && draft.dirty.has("unrestricted")) { // no unsaved choice may stay where he can't see it
    edit(draft, "unrestricted", draft.saved.unrestricted);
    refill(["unrestricted"]);
  }
  paintUsage();
  paintAbout();
  paint();
  if (asking && draft.dirty.size > 0) { // the open question follows the draft
    const words = leaveWords();
    $("confirm-title").textContent = words.title;
    $("confirm-text").textContent = words.text;
  }
}

// --- Save and Discard -------------------------------------------------------------------------------

function flashSaved() {
  savedUntil = Date.now() + SAVED_MS;
  clearTimeout(savedTimer);
  savedTimer = setTimeout(paint, SAVED_MS + 20);
}

function save() {
  if (!draft) return;
  const sent = changes(draft);
  el.error.textContent = "";
  if (!Object.keys(sent).length) return;
  busy(el.save, () => post("/api/settings", sent)).then((answer) => {
    refill(afterSave(draft, sent, answer));
    flashSaved();
    paint();
  }, (err) => {
    el.error.textContent = err.message; // the fields stay as typed and dirty
    paint();
  });
}

function discardAll() {
  if (!draft) return;
  refill(discard(draft));
  el.error.textContent = "";
  paint();
}

function leaveWords() {
  const n = draft.dirty.size;
  return {
    title: n === 1 ? "Discard 1 unsaved change?" : `Discard ${n} unsaved changes?`,
    text: `Not saved: ${dirtyLabels(draft).join(", ")}.`,
  };
}

async function canLeave() {
  if (stayingInside) { // another section of Settings: nothing is left behind
    stayingInside = false;
    return true;
  }
  if (!draft || draft.dirty.size === 0) return true;
  asking = true;
  let ok;
  try {
    ok = await askConfirm({ ...leaveWords(), yes: "Discard", no: "Keep editing" });
  } finally {
    asking = false;
  }
  if (ok) discardAll();
  return ok;
}

// --- the section nav --------------------------------------------------------------------------------

function buildNav() {
  const list = SECTIONS.map(({ id, title }) => {
    const label = id === "weather" ? ["Weather", h("span", { class: "ph-hide-inline", text: " and mornings" })] : title;
    const dot = h("span", { class: "changed-dot", title: "Unsaved changes", hidden: true });
    const link = h("a", { href: `#/settings/${id}` }, icon(ICONS[id], "ic sm"), h("span", {}, label), dot);
    link.dataset.sec = id;
    nav[id] = { link, dot };
    return link;
  });
  // The nav sticks; the list inside it scrolls sideways on a narrow window (with a fade that says so).
  return h("nav", { class: "set-nav", "aria-label": "Settings sections" }, h("div", { class: "set-tabs" }, list));
}

function markSection(id) {
  for (const [sec, n] of Object.entries(nav)) {
    if (sec === id) n.link.setAttribute("aria-current", "true");
    else n.link.removeAttribute("aria-current");
  }
  // A narrow window's tab row scrolls sideways: keep the marked tab in it.
  const link = nav[id] && nav[id].link;
  const tabs = link && link.parentElement;
  if (!tabs || tabs.scrollWidth <= tabs.clientWidth) return;
  const left = link.offsetLeft - tabs.offsetLeft;
  if (left < tabs.scrollLeft || left + link.offsetWidth > tabs.scrollLeft + tabs.clientWidth - 40) {
    tabs.scrollLeft = Math.max(0, left - 16);
  }
}

function sectionInView(body) {
  const top = body.getBoundingClientRect().top;
  if (body.scrollTop + body.clientHeight >= body.scrollHeight - 2) return SECTIONS[SECTIONS.length - 1].id;
  // A card is marked once its top is in the upper part of the view (below 1040 px the sticky tabs take ~55 px).
  const line = Math.max(96, body.clientHeight * 0.4);
  let seen = SECTIONS[0].id;
  for (const { id } of SECTIONS) {
    if (cards[id].card.getBoundingClientRect().top - top <= line) seen = id;
  }
  return seen;
}

function goToSection(id) {
  const c = cards[id];
  if (!c) return;
  c.card.scrollIntoView({ block: "start", behavior: reduceMotion() ? "auto" : "smooth" });
  c.heading.focus({ preventScroll: true });
  markSection(id);
  heldSection = id;
  for (const other of Object.values(cards)) other.card.classList.remove("arrived");
  c.card.classList.add("arrived");
  setTimeout(() => c.card.classList.remove("arrived"), ARRIVED_MS);
}

// --- the view ---------------------------------------------------------------------------------------

function mount(body, ctx) {
  ctx.setSummary(SUMMARY);
  const form = h("form", { class: "set-cards", id: "settings", noValidate: true },
    voiceCard(), brainCard(), weatherCard(), remindersCard(), usageCard(), aboutCard());
  form.addEventListener("submit", (e) => e.preventDefault()); // Enter in a field saves nothing by surprise
  body.append(h("div", { class: "set-layout" }, buildNav(), form));

  el.state = h("div", { class: "save-state", id: "save-state", role: "status" });
  el.error = h("p", { class: "form-error", id: "settings-error", role: "alert" });
  el.discard = h("button", { type: "button", class: "btn ghost", id: "discard", text: "Discard", hidden: true });
  el.save = h("button", { type: "button", class: "btn primary", id: "save", disabled: true },
    h("span", {}, "Save", h("span", { class: "ph-hide-inline", text: " changes" })));
  el.bar = h("div", { class: "save-bar", id: "save-bar" },
    h("div", { class: "save-in" }, el.error, el.state, el.discard, el.save));
  body.after(el.bar); // pinned under the scrolling cards, above the tab bar on the phone
  el.save.addEventListener("click", save);
  el.discard.addEventListener("click", discardAll);

  body.addEventListener("scroll", () => { if (!heldSection) markSection(sectionInView(body)); }, { passive: true });
  for (const type of ["wheel", "touchstart", "keydown", "pointerdown"]) { // the user moves on: follow the scroll again
    body.addEventListener(type, () => { heldSection = null; }, { passive: true });
  }
  // The router asks canLeave() before any route change; a change to another section of Settings leaves nothing.
  window.addEventListener("hashchange", (e) => {
    stayingInside = ctx.isShown() && parseHash(new URL(e.newURL).hash).view === "settings";
  });

  startPush(el.push.sw, el.push.note);
  holdsInput(() => !!draft && draft.dirty.size > 0);
  on("settings", onSettings);
  on("usage", paintUsage);
  markSection(SECTIONS[0].id);
  paintUsage();
  paintAbout();
  paint();
  if (state.settings) onSettings(state, state.settings);
}

function show(arg) {
  // Coming from another view: fresh suggestions (after an `ollama pull`) and fresh figures; background refreshes,
  // so failures are ignored. A section link inside Settings fetches nothing again.
  if (!visible) {
    get("/api/settings").then((s) => s && fillModels(s.local_models)).catch(() => {});
    get("/api/usage").then((u) => u && dispatch({ type: "usage", ...u })).catch(() => {});
  }
  visible = true;
  stayingInside = false;
  if (arg && cards[arg]) setTimeout(() => goToSection(arg), 0); // after the view's own heading focus
}

function hide() {
  visible = false;
  stayingInside = false;
}

register("settings", { title: "Settings", mount, show, hide, canLeave });
