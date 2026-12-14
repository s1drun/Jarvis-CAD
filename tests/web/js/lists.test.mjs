import test from "node:test";
import assert from "node:assert/strict";
import {
  countNotes, filterByName, filterMemories, filterNotes, groupReminders, recentProjects, runningItems, sortMemories,
} from "../../../src/jarvis/web/static/js/lists.js";

const L = "en-GB";
const at = (y, m, d, h = 12, min = 0) => new Date(y, m, d, h, min).getTime() / 1000;
const NOW = at(2026, 11, 13, 14, 38); // Sunday 13 December 2026

const projects = [
  { name: "boat", open: false }, { name: "gearbox", open: true }, { name: "thesis", open: false },
  { name: "kevadkoristus", open: false }, { name: "Harbour ferry", open: false },
];

test("recentProjects skips the open one, keeps the server's order, at most n", () => {
  assert.deepEqual(recentProjects(projects).map((p) => p.name), ["boat", "thesis", "kevadkoristus"]);
  assert.deepEqual(recentProjects(projects, 2).map((p) => p.name), ["boat", "thesis"]);
  assert.deepEqual(recentProjects([]), []);
});

test("filterByName is case-insensitive and trims; empty gives all", () => {
  assert.deepEqual(filterByName(projects, "  BOX ").map((p) => p.name), ["gearbox"]);
  assert.deepEqual(filterByName(projects, "ha").map((p) => p.name), ["Harbour ferry"]);
  assert.equal(filterByName(projects, "").length, 5);
  assert.equal(filterByName(projects, "   ").length, 5);
});

test("runningItems sorts by due and adds what is left", () => {
  const items = [{ id: "b", due: NOW + 600 }, { id: "a", due: NOW + 30 }];
  const out = runningItems(items, NOW);
  assert.deepEqual(out.map((i) => i.id), ["a", "b"]);
  assert.deepEqual(out.map((i) => i.left), [30, 600]);
  assert.equal(items[0].id, "b"); // the input is not reordered
});

test("groupReminders keeps timers apart and groups reminders by day", () => {
  const items = [
    { id: "r3", kind: "reminder", due: at(2026, 11, 17, 9, 0) },
    { id: "t2", kind: "timer", due: NOW + 900 },
    { id: "r2", kind: "reminder", due: at(2026, 11, 14, 8, 0) },
    { id: "r1", kind: "reminder", due: at(2026, 11, 13, 18, 0) },
    { id: "t1", kind: "timer", due: NOW + 60 },
    { id: "r0", kind: "reminder", due: at(2026, 11, 13, 16, 0) },
  ];
  const g = groupReminders(items, NOW, L);
  assert.deepEqual(g.timers.map((i) => i.id), ["t1", "t2"]);
  assert.deepEqual(g.days.map((d) => d.label), ["Today", "Tomorrow", "Thursday 17 December"]);
  assert.deepEqual(g.days.map((d) => d.key), ["2026-12-13", "2026-12-14", "2026-12-17"]);
  assert.deepEqual(g.days[0].items.map((i) => i.id), ["r0", "r1"]);
});

const groups = [
  { project: null, title: "Desktop", notes: [{ name: "Shopping", preview: "milk" }, { name: "Gift ideas", preview: "Aunt: a scarf." }] },
  { project: "boat", title: "boat", notes: [{ name: "Boat build log", preview: "Day 1: sanded" }] },
  { project: "thesis", title: "thesis", notes: [] },
];

test("filterNotes by name or preview, dropping groups left empty", () => {
  const byName = filterNotes(groups, "gift");
  assert.deepEqual(byName.map((g) => g.title), ["Desktop"]);
  assert.deepEqual(byName[0].notes.map((n) => n.name), ["Gift ideas"]);
  const byPreview = filterNotes(groups, "SANDED");
  assert.deepEqual(byPreview.map((g) => g.title), ["boat"]);
  assert.equal(filterNotes(groups, ""), groups);
  assert.equal(filterNotes(groups, "  "), groups);
});

test("countNotes", () => {
  assert.equal(countNotes(groups), 3);
  assert.equal(countNotes([]), 0);
});

const facts = [
  { id: "b", text: "Wake word is Hey Jarvis.", created: 100 },
  { id: "c", text: "Prefers tea to coffee.", created: 300 },
  { id: "a", text: "Speaks Estonian and English.", created: 100 },
];

test("sortMemories: newest first, ties by id", () => {
  assert.deepEqual(sortMemories(facts).map((f) => f.id), ["c", "a", "b"]);
  assert.deepEqual(facts.map((f) => f.id), ["b", "c", "a"]); // the input is not reordered
});

test("filterMemories by text, case-insensitive", () => {
  assert.deepEqual(filterMemories(facts, "TEA").map((f) => f.id), ["c"]);
  assert.equal(filterMemories(facts, "").length, 3);
});
