import test from "node:test";
import assert from "node:assert/strict";
import {
  TOUCH_EVERY_MS, askBody, idleLabel, keepsDraft, leftLabel, privateFrom, secondsLeft, shouldTouch, whereLine,
} from "../../../src/jarvis/web/static/js/private-rules.js";
import { applyEvent, initialState } from "../../../src/jarvis/web/static/js/store.js";

const NOW = 1_800_000_000_000;
const topicNames = (topics) => topics.map(([t]) => t);
const CHAT = "20261229-120000-abcd";

test("the time left counts down on the page's own clock and never below zero", () => {
  const p = privateFrom(true, CHAT, 600, NOW, 600);
  assert.equal(secondsLeft(p, NOW), 600);
  assert.equal(secondsLeft(p, NOW + 19_000), 581);
  assert.equal(secondsLeft(p, NOW + 700_000), 0);
  assert.equal(secondsLeft(p, NOW - 5_000), 600); // a clock that stepped back never adds time
  assert.equal(secondsLeft(privateFrom(false, null, null, NOW, 600), NOW), null);
  assert.equal(secondsLeft(privateFrom(true, CHAT, undefined, NOW, 600), NOW), null); // not told yet
  assert.equal(secondsLeft(null, NOW), null);
});

test("the count-down's label", () => {
  assert.equal(leftLabel(600), "10:00");
  assert.equal(leftLabel(599.2), "10:00");
  assert.equal(leftLabel(581), "9:41");
  assert.equal(leftLabel(59.1), "1:00");
  assert.equal(leftLabel(9), "0:09");
  assert.equal(leftLabel(0), "0:00");
  assert.equal(leftLabel(-3), "0:00");
  assert.equal(leftLabel(null), "");
});

test("the idle time in words", () => {
  assert.equal(idleLabel(600), "10 minutes");
  assert.equal(idleLabel(60), "1 minute");
  assert.equal(idleLabel(90), "90 seconds");
  assert.equal(idleLabel(null), "10 minutes"); // until Jarvis has said
});

test("a question written in a private chat names it; one in an ordinary chat does not", () => {
  assert.deepEqual(askBody("hi", null, { id: CHAT, private: true }), { text: "hi", private: CHAT });
  assert.deepEqual(askBody("hi", "data:image/jpeg;base64,AA", { id: CHAT, private: true }),
    { text: "hi", picture: "data:image/jpeg;base64,AA", private: CHAT });
  assert.deepEqual(askBody("hi", null, { id: CHAT, private: false }), { text: "hi" });
  assert.deepEqual(askBody("hi", null, { id: null, private: true }), { text: "hi" });
  assert.deepEqual(askBody("hi", null, null), { text: "hi" });
});

test("typing says 'still here' only in a private chat, and at most every 20 seconds", () => {
  const chat = { id: CHAT, private: true };
  assert.equal(shouldTouch(chat, 0, NOW), true);
  assert.equal(shouldTouch(chat, NOW, NOW + TOUCH_EVERY_MS - 1), false);
  assert.equal(shouldTouch(chat, NOW, NOW + TOUCH_EVERY_MS), true);
  assert.equal(shouldTouch({ id: CHAT, private: false }, 0, NOW), false);
  assert.equal(shouldTouch(null, 0, NOW), false);
});

test("the opening screen says where the chat goes, in both modes", () => {
  assert.match(whereLine("api"), /sent to Anthropic/);
  assert.match(whereLine("api"), /Only local mode keeps the chat on this PC/);
  assert.match(whereLine("local"), /answered on this PC/);
  assert.match(whereLine("local"), /In Claude mode, messages are sent to Anthropic/);
  assert.equal(whereLine(undefined), whereLine("api")); // not known yet: the careful sentence
});

test("store: a private chat's history marks the chat private and starts the count-down", () => {
  const s = initialState();
  assert.equal(s.chat.private, false);
  assert.deepEqual(s.private, { on: false, chat: null, left: null, at: 0, idle: null });
  const topics = applyEvent(s, { type: "history", items: [], chat: CHAT, private: true, private_left: 500 }, NOW);
  assert.deepEqual(topicNames(topics), ["history", "private"]);
  assert.equal(s.chat.private, true);
  assert.deepEqual(s.private, { on: true, chat: CHAT, left: 500, at: NOW, idle: null });
});

test("store: an ordinary history says nothing about private, until a private chat was open", () => {
  const s = initialState();
  let topics = applyEvent(s, { type: "history", items: [], chat: "c1" }, NOW);
  assert.deepEqual(topicNames(topics), ["history"]);
  assert.equal(s.chat.private, false);
  applyEvent(s, { type: "history", items: [], chat: CHAT, private: true, private_left: 600 }, NOW);
  topics = applyEvent(s, { type: "history", items: [], chat: "c2" }, NOW + 1000);
  assert.deepEqual(topicNames(topics), ["history", "private"]); // the private chat is gone: the page hears it
  assert.equal(s.chat.private, false);
  assert.equal(s.private.on, false);
  assert.equal(s.private.left, null);
});

test("store: activity starts the count-down again, and the end says why", () => {
  const s = initialState();
  applyEvent(s, { type: "history", items: [], chat: CHAT, private: true, private_left: 600 }, NOW);
  let topics = applyEvent(s, { type: "private", on: true, chat: CHAT, left: 600, idle: 600 }, NOW + 90_000);
  assert.deepEqual(topicNames(topics), ["private"]);
  assert.deepEqual(s.private, { on: true, chat: CHAT, left: 600, at: NOW + 90_000, idle: 600 });
  applyEvent(s, { type: "history", items: [], chat: "c2" }, NOW + 700_000);
  topics = applyEvent(s, { type: "private", on: false, chat: null, left: null, idle: 600, ended: "expired" },
    NOW + 700_001);
  assert.equal(s.private.on, false);
  assert.equal(s.private.ended, "expired");
  assert.equal(s.private.idle, 600);
});

test("store: a private event for a chat that is not on show never turns the page private", () => {
  const s = initialState();
  applyEvent(s, { type: "history", items: [], chat: "c1" }, NOW);
  applyEvent(s, { type: "private", on: true, chat: CHAT, left: 600, idle: 600 }, NOW);
  assert.equal(s.private.on, false);
  assert.equal(s.chat.private, false);
});

test("a failed send is not put back when it was written for a private chat that is gone", () => {
  const here = { id: CHAT, private: true };
  assert.equal(keepsDraft(undefined, { id: "c1", private: false }, 500), true); // an ordinary question: as before
  assert.equal(keepsDraft(CHAT, here, undefined), true); // the network failed, the private chat is still on show
  assert.equal(keepsDraft(CHAT, here, 409), false); // Jarvis says that chat has ended
  assert.equal(keepsDraft(CHAT, { id: "c2", private: false }, undefined), false); // another chat is on show by now
  assert.equal(keepsDraft(CHAT, { id: "20261229-130000-ffff", private: true }, undefined), false); // another private one
});

test("store: when Jarvis can't be reached, the page stops showing a private chat; an ordinary one stays", () => {
  const s = initialState();
  const line = { id: "u1", role: "user", text: "private words", source: "typed", time: 1 };
  applyEvent(s, { type: "history", items: [line], chat: CHAT, private: true, private_left: 300 }, NOW);
  const topics = applyEvent(s, { type: "closed" }, NOW + 1000);
  assert.ok(topicNames(topics).includes("history") && topicNames(topics).includes("private"));
  assert.equal(s.chat.order.length, 0);
  assert.equal(s.chat.items.size, 0);
  assert.equal(s.chat.private, true); // still that chat, if Jarvis is only out of reach
  assert.equal(s.private.offline, true);
  assert.equal(secondsLeft(s.private, NOW + 2000), null); // no count-down the page cannot vouch for
  // back in reach, the chat still there: the history brings it back
  applyEvent(s, { type: "history", items: [line], chat: CHAT, private: true, private_left: 290 }, NOW + 9000);
  assert.equal(s.chat.order.length, 1);
  assert.equal(s.private.offline, undefined);
  // an ordinary chat is left as it is
  const t = initialState();
  applyEvent(t, { type: "history", items: [line], chat: "c1" }, NOW);
  const quiet = applyEvent(t, { type: "closed" }, NOW + 1000);
  assert.equal(t.chat.order.length, 1);
  assert.ok(!topicNames(quiet).includes("history"));
});
