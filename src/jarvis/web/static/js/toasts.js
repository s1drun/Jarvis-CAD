// Short notices over the view. Successes leave by themselves; errors stay until dismissed and are announced at once.
// The toasts themselves are not a live region: each sentence is read once, through #alerts (errors, assertive) or
// #notice-live (the rest, polite). While a dialog is open all of #notices lives inside it (placeNotices, called by
// dialogs.js), because a modal dialog makes the rest of the page inert and covers it with its backdrop.
import { $, h, icon } from "./dom.js";

export const TOAST_MS = 5000;
export const MAX_TOASTS = 3;

const timers = new WeakMap();

function leaveLater(el) {
  clearTimeout(timers.get(el));
  timers.set(el, setTimeout(() => el.remove(), TOAST_MS));
}

function announce(text, kind) {
  const region = $(kind === "error" ? "alerts" : "notice-live");
  if (!region) return;
  region.textContent = "";
  setTimeout(() => { region.textContent = text; }, 50); // emptied first, so the same sentence is read again
}

// Moves the toasts and the live regions into `host` (the dialog on top) or back to <body> (no dialog open).
export function placeNotices(host) {
  const notices = $("notices");
  const to = host && host.isConnected && host.open ? host : document.body;
  if (notices && notices.parentNode !== to) to.append(notices);
}

export function toast(text, { kind = "ok" } = {}) {
  const box = $("toasts");
  if (!box) return null;
  const sentence = String(text);
  const last = box.lastElementChild;
  if (last && last.dataset.text === sentence && last.dataset.kind === kind) {
    if (kind === "ok") leaveLater(last);
    announce(sentence, kind);
    last.classList.remove("again");
    void last.offsetWidth; // restart the arrival
    last.classList.add("again");
    return last;
  }
  const dismiss = h("button", { type: "button", class: "icon-btn", "aria-label": "Dismiss", title: "Dismiss" }, icon("x"));
  const el = h("div", { class: `toast toast-${kind}` }, icon(kind === "error" ? "alert" : "check"),
    h("span", { class: "toast-text", text: sentence }), dismiss);
  el.dataset.text = sentence;
  el.dataset.kind = kind;
  dismiss.addEventListener("click", () => {
    clearTimeout(timers.get(el));
    el.remove();
  });
  box.append(el);
  while (box.children.length > MAX_TOASTS) {
    const oldest = box.firstElementChild;
    clearTimeout(timers.get(oldest));
    oldest.remove();
  }
  announce(sentence, kind);
  if (kind !== "error") leaveLater(el);
  return el;
}
