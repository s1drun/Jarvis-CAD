// The shell's key rules, with plain objects for elements (no browser).
import test from "node:test";
import assert from "node:assert/strict";

const { modeName, slashIgnored } = await import("../../../src/jarvis/web/static/js/shell.js");

const el = (tagName, extra = {}) => ({ nodeType: 1, tagName, isContentEditable: false, ...extra });

test("the mode chip says Unrestricted only while the local model is answering that way", () => {
  assert.equal(modeName({ brain_mode: "api", unrestricted: true, unrestricted_ready: true }), "Claude");
  assert.equal(modeName({ brain_mode: "local", unrestricted: false, unrestricted_ready: true }), "Local");
  assert.equal(modeName({ brain_mode: "local", unrestricted: true, unrestricted_ready: false }), "Local");
  assert.equal(modeName({ brain_mode: "local", unrestricted: true, unrestricted_ready: true }), "Unrestricted");
  assert.equal(modeName(null), "Claude");
});

test('"/" is ignored in every input, whatever its type', () => {
  for (const type of ["text", "search", "number", "checkbox", "radio", "range", "color", "file", "date"]) {
    assert.equal(slashIgnored(el("INPUT", { type })), true, type);
  }
});

test('"/" is ignored in a textarea, a select and editable text', () => {
  assert.equal(slashIgnored(el("TEXTAREA")), true);
  assert.equal(slashIgnored(el("SELECT")), true);
  assert.equal(slashIgnored(el("DIV", { isContentEditable: true })), true);
});

test('"/" works on buttons, links and the page itself', () => {
  assert.equal(slashIgnored(el("BUTTON")), false);
  assert.equal(slashIgnored(el("A")), false);
  assert.equal(slashIgnored(el("BODY")), false);
  assert.equal(slashIgnored(null), false);
});
