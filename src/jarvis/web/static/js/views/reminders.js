// The Reminders view: running timers (counting down), coming reminders by day, and the Add card.
import { h, icon, busy } from "../dom.js";
import { post, failed } from "../api.js";
import { state, on } from "../store.js";
import { register } from "../views.js";
import { toast } from "../toasts.js";
import { clock, countdown, lengthLabel, dueLabel, dayKey, plural } from "../format.js";
import { groupReminders } from "../lists.js";

const QUICK_MINUTES = [5, 10, 15, 25, 45, 60];
const HINT = "Reminders also reach your phone when you're away from the PC (Settings, Reminders).";

// --- pure helpers (no document): exported so Node can test them -------------------------------------

// The 24-hour text the person typed ("9:30", "09.30", "0930") as "HH:MM", or null when it is no clock time.
export function timeFromText(text) {
  const t = String(text ?? "").trim();
  const m = /^(\d{1,2})[:.](\d{2})$/.exec(t) || /^(\d{1,2})(\d{2})$/.exec(t);
  if (!m) return null;
  const hour = Number(m[1]), minute = Number(m[2]);
  if (hour > 23 || minute > 59) return null;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

// "in 19 hours", "in 5 minutes", "in 3 days": how far away `due` is from `now` (epoch seconds).
export function awayLabel(due, now) {
  const s = due - now;
  if (s <= 0) return "already past";
  if (s < 60) return "in under a minute";
  if (s < 3600) return `in ${plural(Math.round(s / 60), "minute")}`;
  if (s < 48 * 3600) return `in ${plural(Math.round(s / 3600), "hour")}`;
  return `in ${plural(Math.round(s / 86400), "day")}`;
}

// The line under the date and time: the choice in words ("Monday 14 December, 09:30"), and how far away it is.
// `date` is "YYYY-MM-DD", `text` what is typed in the time field. Null parts when they are not a real time yet.
export function whenLine(date, text, now, locale) {
  const time = timeFromText(text);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(date || ""));
  if (!time || !m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const at = new Date(y, mo - 1, d, Number(time.slice(0, 2)), Number(time.slice(3)));
  if (at.getFullYear() !== y || at.getMonth() !== mo - 1 || at.getDate() !== d) return null;
  const day = `${at.toLocaleDateString(locale, { weekday: "long" })} ${at.toLocaleDateString(locale, { day: "numeric" })} `
    + at.toLocaleDateString(locale, { month: "long" });
  return { when: `${day}, ${time}`, away: awayLabel(at.getTime() / 1000, now) };
}

const nowSeconds = () => (Date.now() + state.reminders.offset) / 1000;
const nameOf = (item) => item.text || (item.kind === "timer" ? lengthLabel(item.seconds) : "Reminder");
const barWidth = (item, left) => `${(100 * Math.min(1, Math.max(0, 1 - left / (item.seconds || 1)))).toFixed(1)}%`;
const todayText = (now) => dayKey(now);

// --- the view ---------------------------------------------------------------------------------------

let ctxRef = null;
let main = null;          // the left column
let mode = "timer";       // "timer" or "reminder": which form the Add card shows
let live = [];            // the timer cards on screen: { item, card, time, bar }
let renderedDay = "";
let heading = null;
let pendingFocusId = null; // the row whose cancel button had focus when it was pressed
const ui = {};            // the Add card's elements

function cancelButton(item) {
  const name = nameOf(item);
  const btn = h("button", { class: "icon-btn", type: "button", "aria-label": `Cancel ${name}`, title: `Cancel ${name}`, "data-id": item.id },
    icon("x"));
  btn.addEventListener("click", () => {
    // busy() disables the button and the browser drops focus to <body>: remember where it was for render()
    if (document.activeElement === btn) pendingFocusId = item.id;
    busy(btn, () => post(`/api/reminders/${encodeURIComponent(item.id)}/cancel`)).catch((err) => {
      pendingFocusId = null;
      if (btn.isConnected) btn.focus({ preventScroll: true });
      failed(err);
    });
  });
  return btn;
}

function timerCard(item, now) {
  const left = item.due - now;
  const time = h("div", { class: "t-time" }, countdown(left));
  const bar = h("i", { style: `width:${barWidth(item, left)}` });
  const card = h("article", { class: "tcard" + (left < 60 ? " soon" : ""), "data-id": item.id },
    h("div", { class: "t-top" }, icon("timer", "ic sm"), h("span", { class: "t-len", text: lengthLabel(item.seconds) }), cancelButton(item)),
    time,
    item.text ? h("div", { class: "t-name", text: item.text }) : null,
    h("div", { class: "run-bar", "aria-hidden": "true" }, bar));
  live.push({ item, card, time, bar });
  return card;
}

function reminderRow(item) {
  return h("div", { class: "rrow", "data-id": item.id },
    h("time", {}, icon("bell", "ic xs"), clock(item.due)),
    h("span", { text: item.text }),
    cancelButton(item));
}

function section(title, n, ...children) {
  return h("section", { class: "rem-sec" }, h("h2", { class: "sec-title" }, title, " ", h("span", { class: "count", text: String(n) })), children);
}

function emptyState() {
  return h("div", { class: "empty" },
    h("div", { class: "empty-ic" }, icon("timer")),
    h("h2", { text: "Nothing running" }),
    h("p", { class: "say", text: "Say “Set a timer for 10 minutes”, or add one here." }));
}

function render() {
  if (!main) return;
  const active = document.activeElement;
  const pending = pendingFocusId && (!active || active === document.body) ? pendingFocusId : null;
  pendingFocusId = null;
  const hadFocus = main.contains(active) || pending !== null;
  const keepId = pending || (hadFocus && active.dataset ? active.dataset.id : null);
  const now = nowSeconds();
  const items = state.reminders.items;
  const { timers, days } = groupReminders(items, now);
  const reminderCount = items.length - timers.length;
  live = [];
  renderedDay = todayText(now);
  const parts = [];
  if (!items.length) parts.push(emptyState());
  if (timers.length) parts.push(section("Timers", timers.length, h("div", { class: "timer-cards" }, timers.map((t) => timerCard(t, now)))));
  if (reminderCount) {
    parts.push(section("Reminders", reminderCount, days.map((d) => h("div", { class: "day-list" },
      h("h3", { text: d.label }), d.items.map((r) => reminderRow(r))))));
  }
  main.replaceChildren(...parts);
  ctxRef.setSummary(items.length ? `${plural(timers.length, "timer")} · ${plural(reminderCount, "reminder")}` : "Nothing running");
  ctxRef.setCount(items.length);
  if (hadFocus) {
    const again = keepId ? main.querySelector(`button[data-id="${CSS.escape(keepId)}"]`) : null;
    (again || heading)?.focus({ preventScroll: true });
  }
}

// every second: the countdowns, the bars, the urgent look, the line under the date, a new day
function onTick() {
  if (!ctxRef || !ctxRef.isShown()) return;
  const now = nowSeconds();
  if (todayText(now) !== renderedDay) {
    ui.date.min = todayInputValue();
    keepDateCurrent();
    render();
  } else {
    for (const t of live) {
      const left = t.item.due - now;
      t.time.textContent = countdown(left);
      t.bar.style.width = barWidth(t.item, left);
      t.card.classList.toggle("soon", left < 60);
    }
  }
  showWhen();
}

// --- the Add card -----------------------------------------------------------------------------------

function setError(text) {
  ui.timerError.textContent = text || "";
  ui.reminderError.textContent = text || "";
}

function setMode(next) {
  mode = next;
  ui.timerTab.setAttribute("aria-pressed", String(next === "timer"));
  ui.reminderTab.setAttribute("aria-pressed", String(next === "reminder"));
  ui.timerForm.hidden = next !== "timer";
  ui.reminderForm.hidden = next !== "reminder";
  setError("");
  showWhen();
}

function markQuick() {
  const value = ui.minutes.value.trim();
  for (const b of ui.quick) b.setAttribute("aria-pressed", String(value === b.dataset.minutes));
}

function showWhen() {
  if (!ui.when) return;
  const line = whenLine(ui.date.value, ui.time.value, nowSeconds());
  ui.when.replaceChildren(...(line ? [h("b", { text: line.when }), ` · ${line.away}`] : []));
}

// The date is a real date from the start (never an empty "dd-mm-yyyy"): today, or the later day the owner picked.
function keepDateCurrent() {
  if (!ui.date.value || ui.date.value < ui.date.min) ui.date.value = ui.date.min;
}

function todayInputValue() {
  const d = new Date(nowSeconds() * 1000);
  return dayKey(d.getTime() / 1000);
}

async function addTimer(e) {
  e.preventDefault();
  setError("");
  const name = ui.name.value.trim();
  const hadFocus = document.activeElement === ui.timerSubmit;
  try {
    const item = await busy(ui.timerSubmit, () => post("/api/reminders/timer", { minutes: Number(ui.minutes.value), name: name || null }));
    ui.minutes.value = "";
    ui.name.value = "";
    markQuick();
    toast(`Timer set: ${item.text || lengthLabel(item.seconds)}.`);
  } catch (err) {
    setError(err.message);
  }
  if (hadFocus) ui.timerSubmit.focus({ preventScroll: true });
}

async function addReminder(e) {
  e.preventDefault();
  setError("");
  const typed = ui.time.value.trim();
  const hadFocus = document.activeElement === ui.reminderSubmit;
  try {
    const item = await busy(ui.reminderSubmit, () => post("/api/reminders/reminder",
      { text: ui.text.value, date: ui.date.value, time: timeFromText(typed) || typed }));
    ui.text.value = "";
    ui.date.value = todayInputValue(); // the most common next reminder is later today
    ui.time.value = "";
    showWhen();
    toast(`Reminder set for ${dueLabel(item.due, nowSeconds())}.`);
  } catch (err) {
    setError(err.message);
  }
  if (hadFocus) ui.reminderSubmit.focus({ preventScroll: true });
}

function buildAddCard() {
  ui.timerTab = h("button", { type: "button", "aria-pressed": "true", on: { click: () => setMode("timer") } }, icon("timer", "ic sm"), "Timer");
  ui.reminderTab = h("button", { type: "button", "aria-pressed": "false", on: { click: () => setMode("reminder") } }, icon("bell", "ic sm"), "Reminder");

  ui.minutes = h("input", { class: "input tnum", id: "rem-minutes", type: "number", min: "1", max: "1440", step: "1", inputMode: "numeric",
    placeholder: "How many minutes", on: { input: markQuick } });
  ui.quick = QUICK_MINUTES.map((m) => h("button", { type: "button", "data-minutes": String(m), "aria-pressed": "false",
    on: { click: () => { ui.minutes.value = String(m); markQuick(); } } }, `${m} min`));
  ui.name = h("input", { class: "input", id: "rem-name", type: "text", maxLength: 40, autocomplete: "off", placeholder: "Tea, laundry, break…" });
  ui.timerError = h("p", { class: "form-error", role: "alert" });
  ui.timerSubmit = h("button", { class: "btn primary", type: "submit" }, icon("timer", "ic sm"), "Start timer");
  ui.timerForm = h("form", { class: "rem-form", noValidate: true, on: { submit: addTimer } },
    h("div", { class: "field" }, h("label", { for: "rem-minutes", text: "Minutes" }), ui.minutes,
      h("div", { class: "quick", role: "group", "aria-label": "Quick lengths" }, ui.quick)),
    h("div", { class: "field" }, h("label", { for: "rem-name" }, "Name ", h("span", { class: "hint", text: "(optional)" })), ui.name),
    ui.timerError, ui.timerSubmit);

  ui.text = h("input", { class: "input", id: "rem-text", type: "text", maxLength: 200, autocomplete: "off", placeholder: "Call the dentist" });
  ui.date = h("input", { class: "input tnum", id: "rem-date", type: "date", on: { input: showWhen } });
  // the time is the page's own 24-hour field: a native time input follows the browser's locale and can show "09:30 AM"
  ui.time = h("input", { class: "input tnum", id: "rem-time", type: "text", inputMode: "numeric", maxLength: 5, autocomplete: "off",
    placeholder: "hh:mm", on: { input: showWhen } });
  ui.when = h("p", { class: "hint rem-when", "aria-live": "off" });
  ui.reminderError = h("p", { class: "form-error", role: "alert" });
  ui.reminderSubmit = h("button", { class: "btn primary", type: "submit" }, icon("plus", "ic sm"), "Add reminder");
  ui.reminderForm = h("form", { class: "rem-form", noValidate: true, hidden: true, on: { submit: addReminder } },
    h("div", { class: "field" }, h("label", { for: "rem-text", text: "Remind me to" }), ui.text),
    h("div", { class: "two" },
      h("div", { class: "field" }, h("label", { for: "rem-date", text: "Date" }), ui.date),
      h("div", { class: "field" }, h("label", { for: "rem-time" }, "Time ", h("span", { class: "hint", text: "(24-hour)" })), ui.time)),
    ui.when, ui.reminderError, ui.reminderSubmit);

  return h("div", { class: "card add-card" },
    h("h2", { text: "Add" }),
    h("div", { class: "seg full", role: "group", "aria-label": "What to add" }, ui.timerTab, ui.reminderTab),
    ui.timerForm, ui.reminderForm,
    h("p", { class: "hint", text: HINT }));
}

register("reminders", {
  title: "Reminders",
  mount(body, ctx) {
    ctxRef = ctx;
    heading = document.getElementById("h-reminders");
    main = h("div", { class: "rem-main" });
    body.append(h("div", { class: "rem-layout" }, main, buildAddCard()));
    on("reminders", render);
    on("tick", onTick);
    render();
  },
  show() {
    ui.date.min = todayInputValue();
    keepDateCurrent();
    render();
    showWhen();
  },
  hide() {},
});
