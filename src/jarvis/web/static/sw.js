// Jarvis service worker: it only shows reminders pushed from the PC. It caches nothing.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) { data = {}; }
  const title = typeof data.title === "string" && data.title ? data.title : "Jarvis";
  const body = typeof data.body === "string" ? data.body : "";
  event.waitUntil(self.registration.showNotification(title, {
    body,
    icon: "/static/icon.svg",
    badge: "/static/icon.svg",
    // no fixed tag here: each reminder is its own notification (a shared tag would replace the one before it)
  }));
});

// The browser replaced or dropped the subscription (the push service rotated it): subscribe again with the PC's
// key and tell the PC, or reminders stop reaching this device without a sign. Same-origin fetches: the PC's
// origin check sees the page's own origin.
function keyBytes(b64) {
  const raw = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function postJson(path, body) {
  const res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
}

self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil((async () => {
    try {
      const { key } = await (await fetch("/api/push/key")).json();
      const sub = await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
      await postJson("/api/push/subscribe", sub.toJSON());
      const old = event.oldSubscription;
      if (old && old.endpoint !== sub.endpoint) await postJson("/api/push/unsubscribe", { endpoint: old.endpoint }).catch(() => {});
    } catch (e) { /* the page's switch re-sends the subscription the next time it is opened */ }
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
    for (const w of windows) {
      if ("focus" in w) return w.focus();
    }
    return self.clients.openWindow("/");
  }));
});
