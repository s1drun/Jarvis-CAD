// Talking to Jarvis over HTTP. Every failure becomes one plain sentence.
import { toast } from "./toasts.js";
import { pcToken } from "./pc.js";

export const NETWORK = "Jarvis can't be reached right now.";
export const GENERIC = "That didn't work. Please try again.";
export const NOT_OWNER = "This Jarvis only answers its owner's devices.";
export const REFUSED = "Jarvis refused that: open the page from Jarvis's own address and try again.";

// The sentence for a failed answer (pure).
export function messageFor(status, data, text) {
  let msg = GENERIC;
  if (data && typeof data === "object") {
    if (typeof data.error === "string") msg = data.error;  // every error the server sends is a plain sentence
    else if (status === 503 && typeof data.detail === "string") msg = data.detail;  // the push routes' HTTPException
  }
  if (status === 403 && !(data && typeof data.error === "string")) { // the guard's plain refusals; a JSON one says why
    msg = String(text || "").trim() === NOT_OWNER ? NOT_OWNER : REFUSED;
  }
  return msg;
}

async function request(path, init) {
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error(NETWORK);
  }
  if (!res.ok) {
    let text = "";
    try {
      text = await res.text();
    } catch {
      text = "";
    }
    let data = null;
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
    const err = new Error(messageFor(res.status, data, text));
    err.status = res.status; // a 409 (changed on disk) asks the page to read the item again
    throw err;
  }
  return res;
}

async function body(res) {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(GENERIC);
  }
}

// Jarvis's own window proves itself on every /api/ request with the token it was opened with (js/pc.js).
function headers(path, more = {}) {
  const token = pcToken();
  return token !== null && String(path).startsWith("/api/") ? { ...more, "X-Jarvis-PC": token } : more;
}

export async function get(path) {
  return body(await request(path, { method: "GET", headers: headers(path) }));
}

export async function post(path, payload) {
  const res = await request(path, {
    method: "POST",
    headers: headers(path, { "content-type": "application/json" }),
    body: JSON.stringify(payload || {}),
  });
  return res.status === 204 ? null : body(res);
}

export function failed(err) {
  toast(err && err.message ? err.message : GENERIC, { kind: "error" });
}
