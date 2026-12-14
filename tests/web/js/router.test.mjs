import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_VIEW, VIEWS, hashFor, parseHash } from "../../../src/jarvis/web/static/js/router.js";

const CHAT = { view: "chat", arg: null, known: false };

test("the views, in rail order", () => {
  assert.deepEqual(VIEWS, ["chat", "projects", "notes", "reminders", "memory", "tools", "settings"]);
  assert.equal(DEFAULT_VIEW, "chat");
});

test("every view parses", () => {
  for (const view of VIEWS) assert.deepEqual(parseHash(`#/${view}`), { view, arg: null, known: true });
});

test("an argument is decoded", () => {
  assert.deepEqual(parseHash("#/notes/boat%20two"), { view: "notes", arg: "boat two", known: true });
  assert.deepEqual(parseHash("#/settings/usage"), { view: "settings", arg: "usage", known: true });
});

test("a trailing slash gives no argument", () => {
  assert.deepEqual(parseHash("#/notes/"), { view: "notes", arg: null, known: true });
});

test("anything else is the chat, unknown", () => {
  for (const hash of ["", "#", "#/", "#/nope", "#chat", "chat", "#pc=abc123", "#/notes/%E0%A4%A", undefined, null]) {
    assert.deepEqual(parseHash(hash), CHAT, String(hash));
  }
});

test("hashFor", () => {
  assert.equal(hashFor("projects"), "#/projects");
  assert.equal(hashFor("projects", null), "#/projects");
  assert.equal(hashFor("notes", "boat"), "#/notes/boat");
});

test("hashFor round-trips awkward names", () => {
  for (const name of ["boat two", "a#b", "x/y", "100% done", "õun ja äär"]) {
    assert.deepEqual(parseHash(hashFor("notes", name)), { view: "notes", arg: name, known: true });
  }
});
