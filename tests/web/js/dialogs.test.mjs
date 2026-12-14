// formDialog's controls, built in a small stand-in DOM (no browser): only what dialogs.js touches.
import test from "node:test";
import assert from "node:assert/strict";

class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = new Map();
    this.listeners = {};
    this.value = "";
    this.disabled = false;
    this.isConnected = true;
  }
  // As in a browser: maxLength is a WebIDL long, so undefined becomes 0 and is written to the attribute.
  get maxLength() {
    return this.attributes.has("maxlength") ? Number(this.attributes.get("maxlength")) : -1;
  }
  set maxLength(v) {
    const n = Math.trunc(Number(v)) || 0;
    if (n < 0) throw new Error("IndexSizeError");
    this.attributes.set("maxlength", String(n));
  }
  setAttribute(k, v) { this.attributes.set(k, String(v)); }
  getAttribute(k) { return this.attributes.has(k) ? this.attributes.get(k) : null; }
  removeAttribute(k) { this.attributes.delete(k); }
  append(...nodes) { this.children.push(...nodes); }
  remove() {}
  focus() {}
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  removeEventListener() {}
  showModal() { this.open = true; }
  getBoundingClientRect() { return { left: 100, top: 100, right: 300, bottom: 300 }; }
  close() {
    this.open = false;
    for (const fn of this.listeners.close || []) fn();
  }
}

const dialogs = new FakeElement("div");
globalThis.document = {
  body: new FakeElement("body"),
  activeElement: null,
  createElement: (tag) => new FakeElement(tag),
  createElementNS: (_ns, tag) => new FakeElement(tag),
  createTextNode: (text) => ({ text }),
  getElementById: (id) => (id === "dialogs" ? dialogs : null),
  querySelectorAll: () => [],
};

const { formDialog } = await import("../../../src/jarvis/web/static/js/dialogs.js");

function find(el, tag) {
  if (el && el.tagName === tag) return el;
  for (const child of (el && el.children) || []) {
    const found = find(child, tag);
    if (found) return found;
  }
  return null;
}

function openTextarea(field) {
  dialogs.children.length = 0;
  formDialog({ title: "Note", submit: "Save", fields: [field], onSubmit: async () => true });
  const dialog = dialogs.children.at(-1);
  const textarea = find(dialog, "TEXTAREA");
  dialog.close();
  return textarea;
}

test("a textarea without a limit has no maxlength, so it can be typed into", () => {
  const textarea = openTextarea({ name: "body", label: "Text", kind: "textarea" });
  assert.ok(textarea, "no textarea was built");
  assert.equal(textarea.getAttribute("maxlength"), null);
});

test("a textarea with a limit keeps it", () => {
  const textarea = openTextarea({ name: "body", label: "Text", kind: "textarea", max: 200 });
  assert.equal(textarea.getAttribute("maxlength"), "200");
});

// --- a submit in flight: closing waits for its answer ----------------------------------------------------

function openSlowForm() {
  dialogs.children.length = 0;
  let answer = null;
  const result = formDialog({
    title: "Rename", submit: "Rename", fields: [{ name: "name", label: "Name", kind: "text", value: "boat" }],
    onSubmit: () => new Promise((resolve) => { answer = resolve; }),
  });
  const dialog = dialogs.children.at(-1);
  for (const fn of find(dialog, "FORM").listeners.submit) fn({ preventDefault() {} });
  return { dialog, result, answer: (v) => answer(v) };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test("Escape while the submit is in flight does not close the dialog; the result still arrives", async () => {
  const { dialog, result, answer } = openSlowForm();
  const escape = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
  for (const fn of dialog.listeners.cancel || []) fn(escape);
  if (!escape.defaultPrevented) dialog.close(); // what the browser does with an Escape nobody stopped
  assert.equal(dialog.open, true, "Escape closed the dialog during the submit");
  answer("renamed");
  assert.equal(await result, "renamed");
});

test("a backdrop click while the submit is in flight does not close the dialog", async () => {
  const { dialog, result, answer } = openSlowForm();
  for (const fn of dialog.listeners.click || []) fn({ target: dialog, clientX: 10, clientY: 10 });
  assert.equal(dialog.open, true);
  answer("renamed");
  assert.equal(await result, "renamed");
});

test("a dialog closed anyway during the submit resolves with the submit's answer", async () => {
  const { dialog, result, answer } = openSlowForm();
  dialog.close(); // the browser may close it on a second Escape regardless
  await tick();
  answer("renamed");
  assert.equal(await result, "renamed");
});
