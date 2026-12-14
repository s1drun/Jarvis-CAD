// Reminders on this device: Web Push (today's code, moved here from the old app.js, behaviour and wording unchanged).
// Not part of the Settings draft: the switch applies at once, on this device only.
// As today, a failure to send the subscription again on load is ignored: the next load tries again.
import { post } from "./api.js";

let pushSwitch = null;
let pushNoteEl = null;
const pushCan = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function pushNote(text) { pushNoteEl.textContent = text; }

function keyBytes(b64) {
  const raw = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function pushShow() {
  if (!pushCan) {
    pushSwitch.disabled = true;
    pushSwitch.checked = false;
    pushNote(/iPhone|iPad|iPod/.test(navigator.userAgent)
      ? "Add Jarvis to your home screen to get reminders here"
      : "This browser can't show reminders from Jarvis");
    return;
  }
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  const on = !!sub && Notification.permission === "granted";
  pushSwitch.checked = on;
  // The PC may have lost it (or the browser rotated it): send the current one again, so it always has it.
  if (on) post("/api/push/subscribe", sub.toJSON()).catch(() => {});
  pushNote(Notification.permission === "denied" ? "Notifications are blocked for Jarvis in this browser's settings"
    : on ? "Reminders will reach this device" : "");
}

async function pushOn() {
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Notifications are blocked for Jarvis in this browser's settings");
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  const reg = await navigator.serviceWorker.ready;
  const old = await reg.pushManager.getSubscription();
  if (old) await old.unsubscribe(); // made with another key, maybe: start clean
  const { key } = await (await fetch("/api/push/key")).json();
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  try {
    await post("/api/push/subscribe", sub.toJSON());
  } catch (err) {
    await sub.unsubscribe();
    throw err;
  }
}

async function pushOff() {
  const reg = await navigator.serviceWorker.getRegistration("/");
  const sub = reg ? await reg.pushManager.getSubscription() : null;
  if (!sub) return;
  await post("/api/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {});
  await sub.unsubscribe();
}

async function onChange() {
  const want = pushSwitch.checked;
  pushSwitch.disabled = true;
  try {
    await (want ? pushOn() : pushOff());
  } catch (err) {
    pushNote(err.message || "That didn't work");
    pushSwitch.checked = !want;
    pushSwitch.disabled = !pushCan;
    return;
  }
  pushSwitch.disabled = !pushCan;
  await pushShow();
}

export function startPush(switchEl, noteEl) {
  pushSwitch = switchEl;
  pushNoteEl = noteEl;
  pushSwitch.addEventListener("change", onChange);
  pushShow().catch(() => {});
}
