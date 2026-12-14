import test from "node:test";
import assert from "node:assert/strict";
import { byMonth, rowLabel, visibleRows } from "../../../src/jarvis/web/static/js/chat-list-rules.js";
import { applyEvent, initialState } from "../../../src/jarvis/web/static/js/store.js";

// Local times, so the months are the same in every time zone.
const at = (y, m, d, h = 12) => new Date(y, m - 1, d, h).getTime() / 1000;
const NOW = at(2026, 12, 14);
const NOV_5 = at(2026, 11, 5), NOV_20 = at(2026, 11, 20), DEC_1 = at(2026, 12, 1);
const item = (id) => ({ id, role: "user", text: id });

test("rowLabel: the project badge and a fallback title", () => {
  assert.deepEqual(rowLabel({ title: "", project: "boat", updated: NOW - 60 }, NOW).badge, "boat");
  assert.equal(rowLabel({ title: "", project: null, updated: NOW }, NOW).title, "New chat");
  assert.equal(rowLabel({ title: "", project: null, updated: NOW }, NOW).badge, null);
  assert.equal(rowLabel({ title: "Fix the bike", project: null, updated: NOW }, NOW).title, "Fix the bike");
  assert.match(rowLabel({ title: "x", project: null, updated: NOW }, NOW).when, /^today /);
});

test("rowLabel: a row with no time still has a label", () => {
  assert.equal(rowLabel({ title: "x" }, NOW).when, "");
  assert.equal(rowLabel(null, NOW).title, "New chat");
});

test("byMonth groups newest month first with English labels", () => {
  const out = byMonth([{ id: "a", updated: NOV_5 }, { id: "b", updated: DEC_1 }, { id: "c", updated: NOV_20 }]);
  assert.deepEqual(out.map((m) => [m.month, m.label, m.items.map((r) => r.id)]),
    [["2026-12", "December 2026", ["b"]], ["2026-11", "November 2026", ["c", "a"]]]);
});

test("byMonth of nothing is nothing", () => {
  assert.deepEqual(byMonth([]), []);
  assert.deepEqual(byMonth(null), []);
});

test("visibleRows: a project shows its own sub-chats unless all are asked for", () => {
  const listing = { items: [{ id: "g", project: null }, { id: "b1", project: "boat" }, { id: "x1", project: "other" }] };
  assert.deepEqual(visibleRows(listing, "boat", false).map((r) => r.id), ["b1"]);
  assert.deepEqual(visibleRows(listing, "boat", true).map((r) => r.id), ["g", "b1", "x1"]);
  assert.deepEqual(visibleRows(listing, null, false).map((r) => r.id), ["g", "b1", "x1"]);
  assert.deepEqual(visibleRows(null, "boat", false), []);
});

test("earlier prepends once and only for the chat on show", () => {
  const s = initialState();
  applyEvent(s, { type: "history", chat: "c1", items: [item("m3")], more: true }, 0);
  assert.equal(s.chat.id, "c1");
  assert.equal(s.chat.more, true);
  const topics = applyEvent(s, { type: "earlier", chat: "c1", items: [item("m1"), item("m2"), item("m3")], more: false }, 0);
  assert.deepEqual(s.chat.order, ["m1", "m2", "m3"]);
  assert.equal(s.chat.more, false);
  assert.deepEqual(topics.map(([t]) => t), ["earlier"]);
  const other = applyEvent(s, { type: "earlier", chat: "other", items: [item("x")], more: false }, 0);
  assert.deepEqual(s.chat.order, ["m1", "m2", "m3"]);
  assert.deepEqual(other, []);
  applyEvent(s, { type: "earlier", chat: "c1", items: [item("m1"), item("m2")], more: false }, 0);
  assert.deepEqual(s.chat.order, ["m1", "m2", "m3"]); // nothing twice
});

test("history reads the chat, its title and whether there is more", () => {
  const s = initialState();
  applyEvent(s, { type: "history", chat: "c9", title: "Boats", more: true, project: "boat", items: [] }, 0);
  assert.deepEqual([s.chat.id, s.chat.title, s.chat.more, s.chat.project], ["c9", "Boats", true, "boat"]);
  applyEvent(s, { type: "history", items: [] }, 0);
  assert.deepEqual([s.chat.id, s.chat.title, s.chat.more], [null, "", false]);
});

test("chats event", () => {
  const s = initialState();
  assert.deepEqual(s.chats, { open: null, items: [], known: false });
  const topics = applyEvent(s, { type: "chats", open: "c1", project: null, items: [{ id: "c1", title: "t" }] }, 0);
  assert.deepEqual(s.chats, { open: "c1", items: [{ id: "c1", title: "t" }], known: true });
  assert.deepEqual(topics.map(([t]) => t), ["chats"]);
  applyEvent(s, { type: "chats", items: "nonsense" }, 0);
  assert.deepEqual(s.chats.items, []);
});

test("note adds a line by id, and replaces it in place", () => {
  const s = initialState();
  applyEvent(s, { type: "history", chat: "c1", items: [item("m1")], more: false }, 0);
  const first = applyEvent(s, { type: "note", id: "n1", role: "note", kind: "remembered", text: "Remembered: x", undone: false }, 0);
  assert.deepEqual(s.chat.order, ["m1", "n1"]);
  assert.deepEqual(first.map(([t]) => t), ["message"]);
  assert.equal(first[0][1].finished, false);
  assert.equal(first[0][1].isNew, true);
  const again = applyEvent(s, { type: "note", id: "n1", role: "note", kind: "remembered", text: "Remembered: x", undone: true }, 0);
  assert.deepEqual(s.chat.order, ["m1", "n1"]);
  assert.equal(s.chat.items.get("n1").undone, true);
  assert.equal(again[0][1].isNew, false);
});
