import test from "node:test";
import assert from "node:assert/strict";
import {
  applyEvent, applyFirst, canStop, initialState, phaseForFirst,
} from "../../../src/jarvis/web/static/js/store.js";

const NOW_MS = 1_800_000_000_000;
const topicNames = (topics) => topics.map(([t]) => t);
const detail = (topics, name) => (topics.find(([t]) => t === name) || [])[1];

test("initialState", () => {
  const s = initialState();
  assert.equal(s.phase, "connecting");
  assert.deepEqual(s.startup, { loading: null, error: null });
  assert.equal(s.state, "offline");
  assert.deepEqual(s.controls, { muted: false, paused: false, known: false });
  assert.equal(s.chat.project, null);
  assert.ok(s.chat.items instanceof Map);
  assert.deepEqual(s.chat.order, []);
  assert.deepEqual(s.reminders, { items: [], offset: 0 });
  assert.deepEqual(s.memories, []);
  assert.deepEqual(s.projects, { open: null, items: [], known: false });
  assert.equal(s.settings, null);
  assert.deepEqual(s.usage, { lines: [], note: "" });
  assert.equal(s.track, null);
  assert.deepEqual(s.notes, { stamp: 0 });
  assert.notEqual(initialState().chat.items, s.chat.items); // a fresh object each time
});

test("phaseForFirst", () => {
  assert.equal(phaseForFirst({ type: "startup", ready: false, loading: "the voice", error: null }), "starting");
  assert.equal(phaseForFirst({ type: "startup", ready: true, loading: null, error: null }), "ready");
  assert.equal(phaseForFirst({ type: "startup", ready: false, loading: null, error: "No model" }), "ready");
  assert.equal(phaseForFirst({ type: "history", items: [] }), "ready");
  assert.equal(phaseForFirst({ type: "state", state: "idle" }), "ready");
});

test("applyFirst sets the phase and clears the error, except for a failed start", () => {
  const s = initialState();
  s.startup.error = "Old trouble";
  const topics = applyFirst(s, { type: "history", items: [] });
  assert.equal(s.phase, "ready");
  assert.equal(s.startup.error, null);
  assert.ok(topicNames(topics).includes("phase"));
  const t = initialState();
  t.startup.error = "Old trouble";
  applyFirst(t, { type: "startup", ready: false, loading: null, error: "No model" });
  assert.equal(t.startup.error, "Old trouble");
  assert.equal(t.phase, "ready");
});

test("startup: error, ready and loading", () => {
  const s = initialState();
  let topics = applyEvent(s, { type: "startup", ready: false, loading: "the voice", error: null }, NOW_MS);
  assert.equal(s.phase, "starting");
  assert.equal(s.startup.loading, "the voice");
  assert.deepEqual(topicNames(topics), ["startup", "phase"]);
  topics = applyEvent(s, { type: "startup", ready: false, loading: null, error: null }, NOW_MS);
  assert.equal(s.startup.loading, "the voice"); // kept when no new step is named
  assert.deepEqual(topicNames(topics), ["startup"]); // the phase did not change
  applyEvent(s, { type: "startup", ready: false, loading: null, error: "The speech model is missing." }, NOW_MS);
  assert.equal(s.startup.error, "The speech model is missing.");
  assert.equal(s.phase, "ready");
  applyEvent(s, { type: "startup", ready: true, loading: null, error: null }, NOW_MS);
  assert.deepEqual(s.startup, { loading: null, error: null });
  assert.equal(s.phase, "ready");
});

test("history replaces the chat and forces done", () => {
  const s = initialState();
  applyEvent(s, { type: "reply", id: "old", role: "jarvis", text: "x", done: false }, NOW_MS);
  const topics = applyEvent(s, {
    type: "history", project: "boat",
    items: [{ id: "a", role: "user", text: "hi" }, { id: "b", role: "jarvis", text: "Hello", done: false }],
  }, NOW_MS);
  assert.deepEqual(topics, [["history", { project: "boat" }]]);
  assert.equal(s.chat.project, "boat");
  assert.deepEqual(s.chat.order, ["a", "b"]);
  assert.equal(s.chat.items.get("b").done, true);
  assert.equal(s.chat.items.has("old"), false);
  applyEvent(s, { type: "history", items: [] }, NOW_MS);
  assert.equal(s.chat.project, null);
});

test("a reply is upserted by id: order and position kept", () => {
  const s = initialState();
  applyEvent(s, { type: "user", id: "q", role: "user", text: "hi" }, NOW_MS);
  applyEvent(s, { type: "reply", id: "r", role: "jarvis", text: "He", done: false }, NOW_MS);
  applyEvent(s, { type: "user", id: "q2", role: "user", text: "and" }, NOW_MS);
  const topics = applyEvent(s, { type: "reply", id: "r", role: "jarvis", text: "Hello", done: true }, NOW_MS);
  assert.deepEqual(s.chat.order, ["q", "r", "q2"]);
  assert.equal(s.chat.items.get("r").text, "Hello");
  assert.equal(s.chat.items.get("r").type, undefined);
  const msg = detail(topics, "message");
  assert.equal(msg.isNew, false);
  assert.equal(msg.item.text, "Hello");
});

test("finished: once for a streamed reply and for one that arrives done; never for a user item or a repeat", () => {
  const s = initialState();
  const fin = (event) => detail(applyEvent(s, event, NOW_MS), "message").finished;
  assert.equal(fin({ type: "user", id: "q", role: "user", text: "hi" }), false);
  assert.equal(fin({ type: "reply", id: "r", role: "jarvis", text: "He", done: false }), false);
  assert.equal(fin({ type: "reply", id: "r", role: "jarvis", text: "Hello", done: false }), false);
  assert.equal(fin({ type: "reply", id: "r", role: "jarvis", text: "Hello.", done: true }), true);
  assert.equal(fin({ type: "reply", id: "r", role: "jarvis", text: "Hello.", done: true }), false); // a repeat
  assert.equal(fin({ type: "reply", id: "r2", role: "jarvis", text: "Done at once." }), true);
});

test("level only while speaking, clamped", () => {
  const s = initialState();
  applyEvent(s, { type: "state", state: "thinking" }, NOW_MS);
  assert.deepEqual(applyEvent(s, { type: "level", level: 0.5 }, NOW_MS), []);
  applyEvent(s, { type: "state", state: "speaking" }, NOW_MS);
  assert.deepEqual(applyEvent(s, { type: "level", level: 0.5 }, NOW_MS), [["level", 0.5]]);
  assert.deepEqual(applyEvent(s, { type: "level", level: 3 }, NOW_MS), [["level", 1]]);
  assert.deepEqual(applyEvent(s, { type: "level", level: -1 }, NOW_MS), [["level", 0]]);
});

test("a state that is not speaking emits level 0", () => {
  const s = initialState();
  assert.deepEqual(applyEvent(s, { type: "state", state: "speaking" }, NOW_MS), [["state", "speaking"]]);
  assert.deepEqual(applyEvent(s, { type: "state", state: "idle" }, NOW_MS), [["state", "idle"], ["level", 0]]);
  assert.equal(s.state, "idle");
});

test("reminders keep the clock offset", () => {
  const s = initialState();
  applyEvent(s, { type: "reminders", items: [{ id: "a" }], now: NOW_MS / 1000 + 5 }, NOW_MS);
  assert.equal(s.reminders.offset, 5000);
  assert.deepEqual(s.reminders.items, [{ id: "a" }]);
  applyEvent(s, { type: "reminders" }, NOW_MS);
  assert.deepEqual(s.reminders.items, []);
  assert.equal(s.reminders.offset, 5000);
});

test("controls become known; a close keeps the flags but not the knowing", () => {
  const s = initialState();
  const topics = applyEvent(s, { type: "controls", muted: true, paused: "yes" }, NOW_MS);
  assert.deepEqual(s.controls, { muted: true, paused: false, known: true });
  assert.deepEqual(topicNames(topics), ["controls"]);
  applyEvent(s, { type: "state", state: "idle" }, NOW_MS);
  const closed = applyEvent(s, { type: "closed" }, NOW_MS);
  assert.deepEqual(s.controls, { muted: true, paused: false, known: false });
  assert.equal(s.state, "offline");
  assert.ok(topicNames(closed).includes("state") && topicNames(closed).includes("controls"));
});

test("memories, projects, settings, usage", () => {
  const s = initialState();
  applyEvent(s, { type: "memories", items: [{ id: "m" }] }, NOW_MS);
  assert.deepEqual(s.memories, [{ id: "m" }]);
  applyEvent(s, { type: "projects", open: "boat", items: [{ name: "boat" }] }, NOW_MS);
  assert.deepEqual(s.projects, { open: "boat", items: [{ name: "boat" }], known: true });
  applyEvent(s, { type: "settings", brain_mode: "local", version: "1.0" }, NOW_MS);
  assert.deepEqual(s.settings, { brain_mode: "local", version: "1.0" });
  applyEvent(s, { type: "usage", lines: ["Today: about $0.01"], note: "n" }, NOW_MS);
  assert.deepEqual(s.usage, { lines: ["Today: about $0.01"], note: "n" });
  applyEvent(s, { type: "usage", lines: "bad" }, NOW_MS);
  assert.deepEqual(s.usage, { lines: ["Today: about $0.01"], note: "n" });
});

test("nowplaying null and notes stamp", () => {
  const s = initialState();
  applyEvent(s, { type: "nowplaying", track: { title: "1/1" } }, NOW_MS);
  assert.deepEqual(s.track, { title: "1/1" });
  assert.deepEqual(applyEvent(s, { type: "nowplaying", track: null }, NOW_MS), [["track", null]]);
  assert.equal(s.track, null);
  applyEvent(s, { type: "notes" }, NOW_MS);
  applyEvent(s, { type: "notes" }, NOW_MS);
  assert.equal(s.notes.stamp, 2);
});

test("an unknown type gives no topics", () => {
  assert.deepEqual(applyEvent(initialState(), { type: "nonsense" }, NOW_MS), []);
});

test("canStop: ready and thinking or speaking", () => {
  const s = initialState();
  s.phase = "ready";
  for (const [st, want] of [["thinking", true], ["speaking", true], ["idle", false], ["listening", false]]) {
    s.state = st;
    assert.equal(canStop(s), want, st);
  }
  s.state = "thinking";
  s.phase = "starting";
  assert.equal(canStop(s), false);
  s.phase = "offline";
  assert.equal(canStop(s), false);
});

test("addons: the initial state knows nothing yet", () => {
  assert.deepEqual(initialState().addons,
    { version: 0, waiting: 0, tools: [], skills: [], notice: null, feature_off: null, known: false });
});

test("addons: the event sets the rows, the waiting count and the notices, and emits addons", () => {
  const s = initialState();
  const row = { name: "inches_to_mm", state: "on", sha256: "a".repeat(64) };
  const topics = applyEvent(s, {
    type: "addons", version: 4, waiting: 2, tools: [row], skills: [], notice: "Damaged.", feature_off: null,
  }, NOW_MS);
  assert.deepEqual(topicNames(topics), ["addons"]);
  assert.deepEqual(s.addons,
    { version: 4, waiting: 2, tools: [row], skills: [], notice: "Damaged.", feature_off: null, known: true });
  assert.equal(detail(topics, "addons"), s.addons);
});

test("addons: a malformed event is read safely", () => {
  const s = initialState();
  applyEvent(s, { type: "addons", version: "x", waiting: -3, tools: null, skills: "no", notice: 5 }, NOW_MS);
  assert.deepEqual(s.addons,
    { version: 0, waiting: 0, tools: [], skills: [], notice: null, feature_off: null, known: true });
});
