import test from "node:test";
import assert from "node:assert/strict";
import { cutLine } from "../../../src/jarvis/web/static/js/views/notes.js";

test("cutLine: a whole note says nothing", () => {
  assert.equal(cutLine({ text: "milk", cut: false, chars: 4 }), "");
});

test("cutLine: a cut note says how much is shown, and of how much when the server counted it", () => {
  assert.equal(cutLine({ text: "x".repeat(1200), cut: true, chars: 250000 }),
    "Showing the first 1,200 of 250,000 characters. Open it in Notepad on the PC for the rest.");
});

test("cutLine: a note over 1 MiB comes with chars null: the length received, and no throw", () => {
  assert.equal(cutLine({ text: "y".repeat(5000), cut: true, chars: null }),
    "Showing the first 5,000 characters. Open it in Notepad on the PC for the rest.");
  assert.equal(cutLine({ text: "z", cut: true }), "Showing the first 1 character. Open it in Notepad on the PC for the rest.");
});
