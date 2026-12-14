// The chat list's pure rules: what a row says, the older chats by month, which rows show.
import { when } from "./format.js";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];

// The text of a row: its title ("New chat" when it has none), when it was last used, the project it belongs to.
export function rowLabel(row, nowSec) {
  const r = row && typeof row === "object" ? row : {};
  const title = typeof r.title === "string" && r.title.trim() ? r.title.trim() : "New chat";
  const stamp = typeof r.updated === "number" ? when(r.updated, nowSec) : "";
  const badge = typeof r.project === "string" && r.project ? r.project : null;
  return { title, when: stamp, badge };
}

// Rows grouped by the month they were last used, the newest month first (and within it the newest chat first).
export function byMonth(rows) {
  const months = new Map();
  for (const row of Array.isArray(rows) ? rows : []) {
    if (!row || typeof row.updated !== "number") continue;
    const d = new Date(row.updated * 1000);
    const month = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    if (!months.has(month)) months.set(month, { month, label: `${MONTHS[d.getMonth()]} ${d.getFullYear()}`, items: [] });
    months.get(month).items.push(row);
  }
  for (const m of months.values()) m.items.sort((a, b) => b.updated - a.updated);
  return [...months.values()].sort((a, b) => (a.month < b.month ? 1 : a.month > b.month ? -1 : 0));
}

// While a project is open the list shows its sub-chats; `showAll` (the "Show all chats" button) shows everything.
export function visibleRows(listing, project, showAll) {
  const rows = listing && Array.isArray(listing.items) ? listing.items : [];
  return project && !showAll ? rows.filter((r) => r.project === project) : rows;
}
