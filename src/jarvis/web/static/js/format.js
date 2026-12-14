// Pure formatting: times, countdowns, dates, labels, plurals, the cost line, greetings.
// Times are epoch seconds. A clock time is always 24-hour ("14:38"), whatever the device's language; dates follow
// `locale` (undefined means the device's, so day and month come in its order), and Node tests pass "en-GB".

export const LOCAL_FREE = "Local mode is free: nothing is counted.";

const DAY_MS = 86400000;
const asDate = (t) => new Date(t * 1000);
const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
// Whole local days from `now` to `t` (negative in the past); rounded, so a daylight-saving day still counts as one.
const daysFrom = (t, now) => Math.round((midnight(asDate(t)) - midnight(asDate(now))) / DAY_MS);
const part = (d, locale, opts) => d.toLocaleDateString(locale, opts);
const dayMonth = (d, locale, month) => `${part(d, locale, { day: "numeric" })} ${part(d, locale, { month })}`;

const pad2 = (n) => String(n).padStart(2, "0");

// "09:05", "14:38": the page's one clock format, never "2:38 PM".
export function clock(t) {
  const d = asDate(t);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

export function countdown(seconds) {
  const s = Math.max(0, Math.ceil(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

export function lengthLabel(seconds) {
  const s = Math.round(seconds || 0);
  if (s < 60) return `${s} s timer`;
  if (s < 3600) return s % 60 ? `${Math.floor(s / 60)} min ${s % 60} s timer` : `${s / 60} min timer`;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); // never rounded up: 90 s is not "2 min"
  return m ? `${h} h ${m} min timer` : `${h} h timer`;
}

export function dueLabel(due, now, locale) {
  const d = asDate(due);
  const time = clock(due, locale); // two-digit hours, as everywhere else
  const days = daysFrom(due, now);
  if (days === 0) return time;
  if (days > 0 && days < 7) return `${part(d, locale, { weekday: "short" })} ${time}`;
  return `${dayMonth(d, locale, "short")} ${time}`;
}

export function dayKey(t) {
  const d = asDate(t);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function shortDate(t, now, locale) {
  const d = asDate(t);
  const date = dayMonth(d, locale, "short");
  return d.getFullYear() === asDate(now).getFullYear() ? date : `${date} ${d.getFullYear()}`;
}

export function when(t, now, locale) {
  const days = daysFrom(t, now);
  if (days === 0) return `today ${clock(t)}`;
  if (days === -1) return `yesterday ${clock(t)}`;
  if (days < -1 && days >= -6) return part(asDate(t), locale, { weekday: "long" });
  return shortDate(t, now, locale);
}

export function dayLabel(t, now, locale) {
  const d = asDate(t);
  let label = `${part(d, locale, { weekday: "long" })} ${dayMonth(d, locale, "long")}`;
  if (d.getFullYear() !== asDate(now).getFullYear()) label += ` ${d.getFullYear()}`;
  const days = daysFrom(t, now);
  if (days === 0) return `Today · ${label}`;
  if (days === -1) return `Yesterday · ${label}`;
  return label;
}

export function plural(n, word, words = word + "s") {
  return `${Number(n).toLocaleString("en-US")} ${n === 1 ? word : words}`;
}

export function greeting(hour) {
  if (hour >= 5 && hour <= 11) return "Good morning.";
  if (hour >= 12 && hour <= 17) return "Good afternoon.";
  return "Good evening.";
}

export function costLine(usage, local) {
  if (local) return LOCAL_FREE;
  const lines = usage && Array.isArray(usage.lines) ? usage.lines : [];
  const today = lines.find((line) => typeof line === "string" && line.startsWith("Today: "));
  return today ? "Claude today: " + today.slice("Today: ".length) : "Claude today: no figures yet";
}

const ACCENTS = { a: "American", b: "British" };
const VOICES = { f: "female", m: "male" };

export function voiceLabel(id) {
  const m = /^([ab])([fm])_([a-z]+)$/.exec(String(id));
  if (!m) return id;
  const name = m[3].charAt(0).toUpperCase() + m[3].slice(1);
  return `${name} · ${ACCENTS[m[1]]}, ${VOICES[m[2]]}`;
}
