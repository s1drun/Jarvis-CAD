// The router's hash handling, with a stand-in location, history and window (no browser): which route wins when
// the shown view's canLeave() is still being answered, and what a route carries for focus.
import test from "node:test";
import assert from "node:assert/strict";

let onHash = null;
globalThis.location = { hash: "#/settings" };
// A stand-in history: entries of { hash, state }, Back and Forward move along them (and fire no hashchange here).
const entries = [{ hash: "#/settings", state: null }];
let at = 0;
globalThis.history = {
  get state() { return entries[at].state; },
  replaceState(state, _t, hash) { entries[at] = { hash, state }; location.hash = hash; },
  back() { if (at > 0) location.hash = entries[--at].hash; },
  forward() { if (at < entries.length - 1) location.hash = entries[++at].hash; },
};
globalThis.window = { addEventListener(name, fn) { if (name === "hashchange") onHash = fn; } };
globalThis.document = { body: { dataset: {} }, getElementById: () => null };

const { register } = await import("../../../src/jarvis/web/static/js/views.js");
const { go, guardRoutes, startRouter } = await import("../../../src/jarvis/web/static/js/router.js");
const { on } = await import("../../../src/jarvis/web/static/js/store.js");

// Settings answers canLeave() only when the test says so.
let answer = null;
register("settings", { title: "Settings", canLeave: () => new Promise((resolve) => { answer = resolve; }) });
for (const name of ["chat", "notes"]) register(name, { title: name });

const routes = [];
on("route", (_s, route) => routes.push(route));
startRouter();

async function hashTo(hash) {
  entries.splice(at + 1, entries.length, { hash, state: null }); // a new entry, as a link or a typed hash makes
  at += 1;
  location.hash = hash;
  return onHash(); // the browser's hashchange
}

async function back() {
  history.back();
  return onHash();
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test("a hash change back to the shown view cancels a canLeave() still being answered", async () => {
  routes.length = 0;
  const away = hashTo("#/notes"); // Settings asks
  await settle();
  await hashTo("#/settings");     // the phone's back button, before the answer
  answer(true);                   // the owner then says "leave"
  await away;
  assert.deepEqual(routes, [], "the earlier move to Notes still happened");
  assert.equal(location.hash, "#/settings");
});

test("a refused move carries no focus request into a later route", async () => {
  routes.length = 0;
  go("chat", null, { focus: "question" }); // "/" from Settings
  const refused = onHash();
  await settle();
  answer(false); // the owner stays
  await refused;
  assert.deepEqual(routes, []);
  assert.equal(location.hash, "#/settings");

  const later = hashTo("#/chat"); // minutes later, a rail click
  await settle();
  answer(true);
  await later;
  assert.equal(routes.length, 1);
  assert.equal(routes[0].view, "chat");
  assert.equal(routes[0].focus, "heading");
});

test("a route asked for with a focus carries it", async () => {
  routes.length = 0;
  go("notes", null, { focus: "question" });
  await onHash();
  assert.deepEqual(routes, [{ view: "notes", arg: null, focus: "question" }]);
});

test("with a dialog open, Back closes the dialog, the view stays and the history is whole", async () => {
  await hashTo("#/chat");
  await hashTo("#/notes"); // chat, then notes: notes is on show
  routes.length = 0;
  let closed = 0;
  guardRoutes(() => { closed += 1; return true; }); // a dialog is open
  await back(); // the browser's Back: to chat's entry
  assert.equal(closed, 1);
  assert.deepEqual(routes, [], "the view behind the dialog changed");
  assert.equal(location.hash, "#/notes", "went forward again to the shown entry");
  await onHash(); // that move's own hashchange: the shown route, nothing happens
  guardRoutes(() => false); // the dialog is closed: the next Back goes to chat, not to a copy of notes
  await back();
  assert.deepEqual(routes.map((r) => r.view), ["chat"]);
});

test("with a dialog open, a link to another view is held back by going back to the shown entry", async () => {
  routes.length = 0;
  guardRoutes(() => true);
  await hashTo("#/settings");
  assert.equal(location.hash, "#/chat");
  assert.deepEqual(routes, []);
  guardRoutes(() => false);
});
