// The window token: proof that this page is Jarvis's own window on the PC (spec 12.1). Jarvis opens its window at
// #pc=<token>; the page reads it once at load, before the router starts, keeps it in memory and in this tab's
// sessionStorage (so the window's own reload keeps it; other tabs and the phone never get it), and replaces the
// address with the chat. api.js sends it as X-Jarvis-PC on every /api/ request. takePcToken is pure.

const KEY = "jarvisPc";
const FROM_HASH = /^#pc=([A-Za-z0-9_-]+)$/;
const TOKEN = /^[A-Za-z0-9_-]+$/;

let token = null;

// { token, fromHash } from the address's hash and what this tab stored before (pure).
export function takePcToken(hash, stored) {
  const match = typeof hash === "string" ? FROM_HASH.exec(hash) : null;
  if (match) return { token: match[1], fromHash: true };
  return { token: typeof stored === "string" && TOKEN.test(stored) ? stored : null, fromHash: false };
}

export function startPc() {
  let stored = null;
  try {
    stored = sessionStorage.getItem(KEY);
  } catch {
    stored = null; // a browser that refuses storage: the token lives in memory only
  }
  const found = takePcToken(location.hash, stored);
  token = found.token;
  if (!found.fromHash) return;
  try {
    sessionStorage.setItem(KEY, found.token);
  } catch {
    // kept in memory only
  }
  history.replaceState(null, "", "#/chat"); // the token never stays in the address
}

export function pcToken() {
  return token;
}
