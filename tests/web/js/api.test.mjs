import test from "node:test";
import assert from "node:assert/strict";
import { GENERIC, NETWORK, NOT_OWNER, REFUSED, get, messageFor, post } from "../../../src/jarvis/web/static/js/api.js";
import { startPc } from "../../../src/jarvis/web/static/js/pc.js";

test("the sentences", () => {
  assert.equal(NETWORK, "Jarvis can't be reached right now.");
  assert.equal(GENERIC, "That didn't work. Please try again.");
  assert.equal(NOT_OWNER, "This Jarvis only answers its owner's devices.");
  assert.equal(REFUSED, "Jarvis refused that: open the page from Jarvis's own address and try again.");
});

test("a 400 with a sentence shows it", () => {
  const text = '{"error": "Which project, sir?"}';
  assert.equal(messageFor(400, JSON.parse(text), text), "Which project, sir?");
});

test("a 409 with a sentence shows it", () => {
  const data = { error: "Jarvis is in the middle of an answer, sir; try again when he's done." };
  assert.equal(messageFor(409, data, JSON.stringify(data)), data.error);
});

test("a 503 with a detail shows it", () => {
  const data = { detail: "Reminders to the phone aren't set up on this PC." };
  assert.equal(messageFor(503, data, JSON.stringify(data)), data.detail);
});

test("a 404 detail is not a sentence for the owner", () => {
  assert.equal(messageFor(404, { detail: "Not Found" }, '{"detail":"Not Found"}'), GENERIC);
});

test("a 500 without JSON is the generic sentence", () => {
  assert.equal(messageFor(500, null, "Internal Server Error"), GENERIC);
});

test("a 403 is the guard's refusal", () => {
  assert.equal(messageFor(403, null, NOT_OWNER), NOT_OWNER);
  assert.equal(messageFor(403, null, `${NOT_OWNER}\n`), NOT_OWNER);
  assert.equal(messageFor(403, null, "Forbidden origin"), REFUSED);
  assert.equal(messageFor(403, null, "Forbidden host"), REFUSED);
});

test("a 403 the server explains with a sentence shows that sentence", () => {
  const pcOnly = "That can only be done in Jarvis's own window on the PC, sir, not through the phone link or a browser.";
  assert.equal(messageFor(403, { error: pcOnly }, JSON.stringify({ error: pcOnly })), pcOnly);
});

// --- the window token on every /api/ request (the order matters: the module keeps the token) ----------

function stubFetch() {
  const seen = [];
  globalThis.fetch = async (path, init) => {
    seen.push({ path, init });
    return { ok: true, status: 200, text: async () => "{}" };
  };
  return seen;
}

const headerOf = (init) => (init && init.headers ? init.headers["X-Jarvis-PC"] : undefined);

test("without a token no X-Jarvis-PC header is sent", async () => {
  const seen = stubFetch();
  await get("/api/addons");
  await post("/api/addons/reload");
  assert.equal(headerOf(seen[0].init), undefined);
  assert.equal(headerOf(seen[1].init), undefined);
  assert.equal(seen[1].init.headers["content-type"], "application/json");
});

test("with the window's token every /api/ request carries it, and nothing else does", async () => {
  globalThis.location = { hash: "#pc=tok_9" };
  globalThis.sessionStorage = { getItem: () => null, setItem: () => {} };
  globalThis.history = { replaceState: () => {} };
  startPc();
  const seen = stubFetch();
  await get("/api/addons");
  await post("/api/pc/addons/open", { kind: "tools" });
  await get("/static/x.json");
  assert.equal(headerOf(seen[0].init), "tok_9");
  assert.equal(headerOf(seen[1].init), "tok_9");
  assert.equal(seen[1].init.headers["content-type"], "application/json");
  assert.equal(seen[1].init.body, JSON.stringify({ kind: "tools" }));
  assert.equal(headerOf(seen[2].init), undefined);
});

test("a failed answer keeps its status, so a page can tell a 409 from other refusals", async () => {
  const sentence = "x changed since it was shown, sir. Have another look first.";
  globalThis.fetch = async () => ({ ok: false, status: 409, text: async () => JSON.stringify({ error: sentence }) });
  await assert.rejects(post("/api/addons/tools/x/save", {}), (err) => err.message === sentence && err.status === 409);
  globalThis.fetch = async () => { throw new TypeError("offline"); };
  await assert.rejects(get("/api/addons"), (err) => err.message === NETWORK && err.status === undefined);
});
