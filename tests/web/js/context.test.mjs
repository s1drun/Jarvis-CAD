import test from "node:test";
import assert from "node:assert/strict";
import { applyEvent, initialState } from "../../../src/jarvis/web/static/js/store.js";
import { bars, meterText, noteText, partDetail, tokenLabel, usedShare } from "../../../src/jarvis/web/static/js/context-rules.js";

const event = (over = {}) => ({
  type: "context", chat: "c1", mode: "api", limit: 80000, total: 23000, estimated: false,
  parts: [
    { key: "instructions", label: "Instructions", tokens: 4000, count: null },
    { key: "memories", label: "Memories", tokens: 1000, count: 12 },
    { key: "tools", label: "Tools", tokens: 3000, count: 31 },
    { key: "chat", label: "This chat", tokens: 15000, count: 1 },
  ],
  ...over,
});

test("tokens are written as 23K, under a thousand as they are", () => {
  assert.equal(tokenLabel(23000), "23K");
  assert.equal(tokenLabel(23499), "23K");
  assert.equal(tokenLabel(9500), "9.5K");
  assert.equal(tokenLabel(80000), "80K");
  assert.equal(tokenLabel(850), "850");
  assert.equal(tokenLabel(0), "0");
  assert.equal(tokenLabel(1000000), "1000K");
  assert.equal(tokenLabel(NaN), "0");
});

test("the meter reads Context 23K / 80K, with no limit line for Ollama, and ~ for an estimate", () => {
  assert.equal(meterText(event()), "Context 23K / 80K");
  assert.equal(meterText(event({ limit: null })), "Context 23K");
  assert.equal(meterText(event({ estimated: true })), "Context ~23K / 80K");
  assert.equal(meterText(null), "");
});

test("a part's detail is its count with the right unit", () => {
  const [instructions, memories, tools, chat] = event().parts;
  assert.equal(partDetail(instructions), "");
  assert.equal(partDetail(memories), "12 facts");
  assert.equal(partDetail(tools), "31 tools");
  assert.equal(partDetail(chat), "1 exchange");
  assert.equal(partDetail({ key: "chat", count: 5 }), "5 exchanges");
  assert.equal(partDetail({ key: "memories", count: 1 }), "1 fact");
});

test("the bars are shares of the total, the total last, nothing wider than the whole", () => {
  const rows = bars(event());
  assert.deepEqual(rows.map((r) => r.label), ["Instructions", "Memories", "Tools", "This chat", "Total"]);
  assert.equal(rows.at(-1).value, "23K");
  assert.equal(rows[3].share, 15000 / 23000);
  assert.ok(rows.every((r) => r.share >= 0 && r.share <= 1));
  assert.equal(rows[1].detail, "12 facts");
  assert.equal(bars(event({ total: 0, parts: [] })).at(-1).share, 0);
});

test("the note names the limit, or says what Ollama does, and says when it is an estimate", () => {
  assert.equal(noteText(event()), "Older messages are summarised at 80K.");
  assert.match(noteText(event({ limit: null })), /Ollama/);
  assert.match(noteText(event({ estimated: true })), /estimated/i);
});

test("usedShare is how full the limit is, none without a limit", () => {
  assert.equal(usedShare(event()), 23000 / 80000);
  assert.equal(usedShare(event({ total: 90000 })), 1);
  assert.equal(usedShare(event({ limit: null })), null);
});

test("the store keeps the open chat's context and forgets it when another chat opens", () => {
  const s = initialState();
  assert.equal(s.context, null);
  const topics = applyEvent(s, event(), 0);
  assert.equal(topics.find(([t]) => t === "context")[1].total, 23000);
  assert.equal(s.context.type, undefined);
  assert.equal(s.context.parts.length, 4);
  applyEvent(s, { type: "history", items: [], chat: "c1" }, 0);
  assert.equal(s.context.total, 23000); // the same chat: it stays
  const again = applyEvent(s, { type: "history", items: [], chat: "c2" }, 0);
  assert.equal(s.context, null);
  assert.ok(again.some(([t]) => t === "context"));
});

test("a context event without numbers is ignored", () => {
  const s = initialState();
  applyEvent(s, event(), 0);
  applyEvent(s, { type: "context", total: "lots", parts: "no" }, 0);
  assert.equal(s.context.total, 23000);
});
