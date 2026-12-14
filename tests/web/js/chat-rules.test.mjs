// The chat's decisions, run for real (the page tests only find their names in the source).
import test from "node:test";
import assert from "node:assert/strict";
import {
  buildAction, leftUnanswered, nextRetry, restoreAfterFailure, scrollEnd, sendMode,
} from "../../../src/jarvis/web/static/js/chat-rules.js";
import { RETRY_MAX_MS, RETRY_START_MS } from "../../../src/jarvis/web/static/js/connection.js";
import { initialState } from "../../../src/jarvis/web/static/js/store.js";

const ready = (state) => ({ ...initialState(), phase: "ready", state });

test("sendMode: Stop only while Jarvis thinks or speaks and nothing is typed or attached", () => {
  assert.equal(sendMode(ready("thinking"), "", false), "stop");
  assert.equal(sendMode(ready("speaking"), "   ", false), "stop");
  assert.equal(sendMode(ready("thinking"), "a next question", false), "send");
  assert.equal(sendMode(ready("speaking"), "", true), "send");
  assert.equal(sendMode(ready("idle"), "", false), "send");
  assert.equal(sendMode({ ...ready("thinking"), phase: "offline" }, "", false), "send");
});

test("restoreAfterFailure: text and picture come back, never over new ones", () => {
  assert.deepEqual(restoreAfterFailure("", null, "hi", "data:pic"), { text: "hi", picture: "data:pic" });
  assert.deepEqual(restoreAfterFailure("typed since", null, "hi", null), { text: null, picture: null });
  assert.deepEqual(restoreAfterFailure("", "data:new", "hi", "data:pic"), { text: "hi", picture: null });
});

test("nextRetry: 1, 2, 4, 8, then 10 seconds", () => {
  const waits = [RETRY_START_MS];
  while (waits.length < 6) waits.push(nextRetry(waits[waits.length - 1], RETRY_MAX_MS));
  assert.deepEqual(waits, [1000, 2000, 4000, 8000, 10000, 10000]);
});

test("buildAction: remember the first build, reload on a new one, only offer it while input is held", () => {
  let asked = 0;
  const holding = (answer) => () => { asked += 1; return answer; };
  assert.deepEqual(buildAction(null, "b1", holding(false)), { first: "b1", act: "keep" });
  assert.deepEqual(buildAction("b1", "b1", holding(true)), { first: "b1", act: "keep" });
  assert.deepEqual(buildAction("b1", undefined, holding(true)), { first: "b1", act: "keep" });
  assert.equal(asked, 0, "asked about held input when no reload was due");
  assert.deepEqual(buildAction("b1", "b2", holding(false)), { first: "b1", act: "reload" });
  assert.deepEqual(buildAction("b1", "b2", holding(true)), { first: "b1", act: "stale" });
});

test("scrollEnd: the bottom, or the top of an empty chat", () => {
  assert.equal(scrollEnd(0, 399), 0);
  assert.equal(scrollEnd(3, 399), 399);
});

test("leftUnanswered: only while the stopped question is still the last item", () => {
  assert.equal(leftUnanswered(["u1", "j1", "u2"], "u2"), true);
  assert.equal(leftUnanswered(["u1", "j1", "u2", "j2"], "u2"), false);
  assert.equal(leftUnanswered([], "u2"), false);
  assert.equal(leftUnanswered(["u1"], null), false);
});
