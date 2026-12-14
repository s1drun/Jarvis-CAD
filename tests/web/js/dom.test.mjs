// busy() in a small stand-in DOM (no browser): only what dom.js touches.
import test from "node:test";
import assert from "node:assert/strict";

class FakeEvent {
  constructor(type) {
    this.type = type;
    this.defaultPrevented = false;
    this.stopped = false;
  }
  preventDefault() { this.defaultPrevented = true; }
  stopImmediatePropagation() { this.stopped = true; }
}

class FakeButton {
  constructor() {
    this.tagName = "BUTTON";
    this.attributes = new Map();
    this.listeners = [];
    this.disabled = false;
  }
  setAttribute(k, v) { this.attributes.set(k, String(v)); }
  getAttribute(k) { return this.attributes.has(k) ? this.attributes.get(k) : null; }
  hasAttribute(k) { return this.attributes.has(k); }
  removeAttribute(k) { this.attributes.delete(k); }
  addEventListener(type, fn, options) {
    const capture = options === true || !!(options && options.capture);
    this.listeners.push({ type, fn, capture });
  }
  removeEventListener(type, fn, options) {
    const capture = options === true || !!(options && options.capture);
    this.listeners = this.listeners.filter((l) => !(l.type === type && l.fn === fn && l.capture === capture));
  }
  focus() { globalThis.document.activeElement = this; }
  blur() { if (globalThis.document.activeElement === this) globalThis.document.activeElement = globalThis.document.body; }
  // As in a browser: capture listeners on the target run first, and a disabled button gets no click at all.
  click() {
    const event = new FakeEvent("click");
    if (this.disabled) return event;
    const ordered = [...this.listeners.filter((l) => l.capture), ...this.listeners.filter((l) => !l.capture)];
    for (const l of ordered) {
      if (l.type !== "click") continue;
      l.fn(event);
      if (event.stopped) break;
    }
    return event;
  }
}

globalThis.document = { body: { tagName: "BODY" }, activeElement: null };
globalThis.document.activeElement = globalThis.document.body;

const { busy } = await import("../../../src/jarvis/web/static/js/dom.js");

function later() {
  let release;
  const promise = new Promise((resolve) => { release = resolve; });
  return { promise, release };
}

test("a focused button keeps its focus while busy: it is not disabled, but marked and its clicks are swallowed", async () => {
  const button = new FakeButton();
  let clicks = 0;
  button.addEventListener("click", () => { clicks += 1; });
  button.focus();
  const gate = later();
  const running = busy(button, () => gate.promise);
  assert.equal(button.disabled, false, "disabling the focused button would drop focus to the body");
  assert.equal(document.activeElement, button);
  assert.equal(button.getAttribute("aria-disabled"), "true");
  assert.equal(button.getAttribute("aria-busy"), "true");
  const event = button.click();
  assert.equal(clicks, 0, "a click while busy must not run the action again");
  assert.equal(event.defaultPrevented, true, "a submit button's click must not submit the form");
  gate.release("done");
  assert.equal(await running, "done");
  assert.equal(button.getAttribute("aria-disabled"), null);
  assert.equal(button.getAttribute("aria-busy"), null);
  assert.equal(document.activeElement, button);
  button.click();
  assert.equal(clicks, 1, "after the work the button works again");
});

test("a button that is not focused is simply disabled while busy, and enabled again after", async () => {
  const button = new FakeButton();
  document.activeElement = document.body;
  const gate = later();
  const running = busy(button, () => gate.promise);
  assert.equal(button.disabled, true);
  assert.equal(button.getAttribute("aria-busy"), "true");
  gate.release(1);
  await running;
  assert.equal(button.disabled, false);
  assert.equal(button.getAttribute("aria-busy"), null);
});

test("a button that was already disabled stays disabled", async () => {
  const button = new FakeButton();
  button.disabled = true;
  document.activeElement = document.body;
  await busy(button, async () => {});
  assert.equal(button.disabled, true);
});

test("an aria-disabled the button had before is kept", async () => {
  const button = new FakeButton();
  button.setAttribute("aria-disabled", "true");
  button.focus();
  await busy(button, async () => {});
  assert.equal(button.getAttribute("aria-disabled"), "true");
});

test("when the work fails the button is restored and the error goes to the caller", async () => {
  const button = new FakeButton();
  let clicks = 0;
  button.addEventListener("click", () => { clicks += 1; });
  button.focus();
  await assert.rejects(busy(button, async () => { throw new Error("refused"); }), /refused/);
  assert.equal(button.getAttribute("aria-disabled"), null);
  assert.equal(button.getAttribute("aria-busy"), null);
  button.click();
  assert.equal(clicks, 1);
});
