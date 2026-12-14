// Pure: grouping, sorting and filtering of projects, reminders, notes and memories.
import { dayKey } from "./format.js";

const fold = (text) => String(text ?? "").toLocaleLowerCase();
const has = (text, query) => fold(text).includes(query);

export function recentProjects(items, n = 3) {
  return (items || []).filter((item) => !item.open).slice(0, n);
}

export function filterByName(items, query) {
  const q = fold(query).trim();
  return q ? items.filter((item) => has(item.name, q)) : items.slice();
}

export function runningItems(items, now) {
  return [...(items || [])].sort((a, b) => a.due - b.due).map((item) => ({ ...item, left: item.due - now }));
}

export function groupReminders(items, now, locale) {
  const sorted = [...(items || [])].sort((a, b) => a.due - b.due);
  const timers = sorted.filter((item) => item.kind === "timer");
  const today = dayKey(now);
  const next = new Date(now * 1000);
  next.setDate(next.getDate() + 1);
  const tomorrow = dayKey(next.getTime() / 1000);
  const days = [];
  for (const item of sorted) {
    if (item.kind === "timer") continue;
    const key = dayKey(item.due);
    let day = days.find((d) => d.key === key);
    if (!day) {
      const d = new Date(item.due * 1000);
      const label = key === today ? "Today" : key === tomorrow ? "Tomorrow"
        : `${d.toLocaleDateString(locale, { weekday: "long" })} ${d.toLocaleDateString(locale, { day: "numeric" })} `
          + d.toLocaleDateString(locale, { month: "long" });
      day = { key, label, items: [] };
      days.push(day);
    }
    day.items.push(item);
  }
  days.sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  return { timers, days };
}

export function filterNotes(groups, query) {
  const q = fold(query).trim();
  if (!q) return groups;
  return groups
    .map((group) => ({ ...group, notes: group.notes.filter((n) => has(n.name, q) || has(n.preview, q)) }))
    .filter((group) => group.notes.length > 0);
}

export function countNotes(groups) {
  return (groups || []).reduce((sum, group) => sum + (group.notes ? group.notes.length : 0), 0);
}

export function sortMemories(items) {
  return [...(items || [])].sort((a, b) => (b.created - a.created) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
}

export function filterMemories(items, query) {
  const q = fold(query).trim();
  return q ? items.filter((item) => has(item.text, q)) : items.slice();
}
