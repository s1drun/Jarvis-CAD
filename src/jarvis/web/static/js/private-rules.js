// The private chat's small decisions as pure functions (no document, no socket, no timers), so Node can test them.
// A private chat is kept by Jarvis in memory only and erased after `idle` seconds without activity; the page shows
// how long is left, counted on the page's own clock from the moment Jarvis last said so.

export const TOUCH_EVERY_MS = 20000; // typing tells Jarvis "still here" at most this often

// What the page knows of the private chat, from a `history` or `private` event received at `nowMs`.
export function privateFrom(on, chat, left, nowMs, idle) {
  if (!on) return { on: false, chat: null, left: null, at: nowMs, idle: Number.isFinite(idle) ? idle : null };
  return {
    on: true, chat: typeof chat === "string" ? chat : null, left: Number.isFinite(left) ? Math.max(0, left) : null,
    at: nowMs, idle: Number.isFinite(idle) ? idle : null,
  };
}

// Seconds left now (never below 0); null when the chat is not private or Jarvis has not said how long.
export function secondsLeft(p, nowMs) {
  if (!p || !p.on || p.offline === true || !Number.isFinite(p.left)) return null;
  return Math.max(0, p.left - Math.max(0, nowMs - p.at) / 1000);
}

// "9:41" (minutes and seconds, the seconds rounded up so that 10 minutes starts as "10:00" and ends at "0:00").
export function leftLabel(seconds) {
  if (!Number.isFinite(seconds)) return "";
  const whole = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

// "10 minutes", "1 minute", "90 seconds": the idle time as the page words it.
export function idleLabel(idle) {
  const s = Number.isFinite(idle) && idle > 0 ? Math.round(idle) : 600;
  if (s % 60 !== 0) return `${s} seconds`;
  return s === 60 ? "1 minute" : `${s / 60} minutes`;
}

// The body of /api/ask. A question written in a private chat names it, so Jarvis refuses it once that chat has
// ended instead of answering (and saving) it in whatever chat is open by then.
export function askBody(text, picture, chat) {
  const body = picture ? { text, picture } : { text };
  if (chat && chat.private === true && typeof chat.id === "string") body.private = chat.id;
  return body;
}

// After a failed send: whether the text may go back into the box. Not when it was written for a private chat that
// Jarvis says has ended (409), or that is no longer the chat on show: put back, it would be one Enter away from
// being sent into, and saved in, an ordinary chat.
export function keepsDraft(sentIn, chat, status) {
  if (typeof sentIn !== "string") return true; // written in an ordinary chat
  if (status === 409) return false;
  return !!(chat && chat.private === true && chat.id === sentIn);
}

// Whether typing should tell Jarvis "still here" now: only in a private chat, and not more often than every 20 s.
export function shouldTouch(chat, lastTouchMs, nowMs) {
  return !!(chat && chat.private === true && typeof chat.id === "string") && nowMs - lastTouchMs >= TOUCH_EVERY_MS;
}

// Where the conversation goes, in one plain sentence for the private chat's opening screen.
export function whereLine(brainMode) {
  return brainMode === "local"
    ? "Jarvis is in local mode now, so this chat is answered on this PC. In Claude mode, messages are sent to Anthropic to be answered."
    : "Jarvis is on Claude now, so your messages are still sent to Anthropic to be answered. Only local mode keeps the chat on this PC.";
}
