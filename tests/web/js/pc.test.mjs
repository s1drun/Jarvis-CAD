import test from "node:test";
import assert from "node:assert/strict";
import { pcToken, startPc, takePcToken } from "../../../src/jarvis/web/static/js/pc.js";

test("a #pc= hash gives the token", () => {
  assert.deepEqual(takePcToken("#pc=abc_-1", null), { token: "abc_-1", fromHash: true });
});

test("the hash wins over a stored token", () => {
  assert.deepEqual(takePcToken("#pc=abc", "old"), { token: "abc", fromHash: true });
});

test("without a #pc= hash the stored token is kept", () => {
  assert.deepEqual(takePcToken("#/chat", "old"), { token: "old", fromHash: false });
  assert.deepEqual(takePcToken("", "old"), { token: "old", fromHash: false });
});

test("anything that is not exactly #pc=<token> gives no token", () => {
  for (const hash of ["#pc=a b", "#pc=", "#/pc=abc", "#pc=abc/x", "#pc=ab.c", " #pc=abc", "#PC=abc"]) {
    assert.deepEqual(takePcToken(hash, null), { token: null, fromHash: false }, hash);
  }
  assert.deepEqual(takePcToken(undefined, undefined), { token: null, fromHash: false });
});

test("a stored token that is not a token is not used", () => {
  assert.deepEqual(takePcToken("#/chat", "a b"), { token: null, fromHash: false });
  assert.deepEqual(takePcToken("#/chat", ""), { token: null, fromHash: false });
});

function browser(hash, stored) {
  const calls = [];
  const items = new Map(stored === null ? [] : [["jarvisPc", stored]]);
  globalThis.location = { hash };
  globalThis.sessionStorage = {
    getItem: (k) => (items.has(k) ? items.get(k) : null),
    setItem: (k, v) => { items.set(k, String(v)); calls.push(["set", k, v]); },
  };
  globalThis.history = { replaceState: (...args) => calls.push(["replace", ...args]) };
  return { calls, items };
}

test("startPc keeps a token from the hash, stores it for this tab and replaces the hash with the chat", () => {
  const { calls, items } = browser("#pc=tok_1", null);
  startPc();
  assert.equal(pcToken(), "tok_1");
  assert.equal(items.get("jarvisPc"), "tok_1");
  assert.deepEqual(calls.at(-1), ["replace", null, "", "#/chat"]);
});

test("startPc after a reload of the window takes the stored token and leaves the hash alone", () => {
  const { calls } = browser("#/tools", "tok_2");
  startPc();
  assert.equal(pcToken(), "tok_2");
  assert.deepEqual(calls, []);
});

test("startPc in a browser tab or on the phone has no token", () => {
  const { calls } = browser("#/tools", null);
  startPc();
  assert.equal(pcToken(), null);
  assert.deepEqual(calls, []);
});

test("startPc copes with a browser that refuses sessionStorage", () => {
  globalThis.location = { hash: "#pc=tok_3" };
  globalThis.sessionStorage = {
    getItem: () => { throw new Error("denied"); },
    setItem: () => { throw new Error("denied"); },
  };
  const calls = [];
  globalThis.history = { replaceState: (...args) => calls.push(args) };
  startPc();
  assert.equal(pcToken(), "tok_3");
  assert.deepEqual(calls, [[null, "", "#/chat"]]);
});
