// Hash routes: #/<view> and #/<view>/<arg>, so the phone's back button works and a view can be linked.
// parseHash and hashFor are pure; startRouter and go touch the browser. The only module that reads or writes the hash.
import { emit } from "./store.js";
import { mayLeave, showView } from "./views.js";

export const VIEWS = ["chat", "projects", "notes", "reminders", "memory", "tools", "settings"];
export const DEFAULT_VIEW = "chat";

const unknown = () => ({ view: DEFAULT_VIEW, arg: null, known: false });

export function parseHash(hash) {
  if (typeof hash !== "string" || !hash.startsWith("#/")) return unknown();
  const rest = hash.slice(2);
  const slash = rest.indexOf("/");
  const view = slash < 0 ? rest : rest.slice(0, slash);
  if (!VIEWS.includes(view)) return unknown();
  let arg = null;
  const raw = slash < 0 ? "" : rest.slice(slash + 1);
  if (raw) {
    try {
      arg = decodeURIComponent(raw);
    } catch {
      return unknown();
    }
  }
  return { view, arg, known: true };
}

export function hashFor(view, arg = null) {
  return arg === null || arg === undefined || arg === "" ? `#/${view}` : `#/${view}/${encodeURIComponent(arg)}`;
}

let shown = null;          // { view, arg, hash } of the route on show
let nextFocus = "heading"; // what the next route does with focus (go() can ask for "none", or "question" for the Chat box)
let asking = 0;            // a newer hash change wins over a canLeave() still being answered
let dialogOpen = () => false; // dialogs.js: closes the dialog on top and answers true when there was one

// While a dialog is open the browser's Back (or any hash change) closes that dialog instead of changing the view
// behind it: the route is held back. dialogs.js hands in the closing, so this module needs no DOM of its own.
export function guardRoutes(closeTop) {
  dialogOpen = closeTop;
}

// Each history entry the page shows is stamped with when it was first shown, so a held-back move can tell a Back
// (an older entry: go forward again) from a new entry or a Forward (go back again). Survives a reload.
let lastStamp = 0;
function stampEntry() {
  const had = history.state && typeof history.state.at === "number" ? history.state.at : null;
  if (had !== null) return had;
  lastStamp = Math.max(Date.now(), lastStamp + 1);
  history.replaceState({ at: lastStamp }, "", location.hash);
  return lastStamp;
}

function holdBack() {
  const at = history.state && typeof history.state.at === "number" ? history.state.at : null;
  if (shown.at !== null && at !== null && at < shown.at) history.forward();
  else history.back(); // a new entry (a link, a typed hash) or a Forward: back to the shown one
}

function show(route, focus) {
  shown = { view: route.view, arg: route.arg, hash: hashFor(route.view, route.arg), at: stampEntry() };
  showView(route.view, route.arg, focus);
  emit("route", { view: route.view, arg: route.arg, focus });
}

async function onHashChange() {
  const route = parseHash(location.hash);
  if (!route.known) history.replaceState(null, "", hashFor(route.view));
  const focus = nextFocus;
  nextFocus = "heading";
  const mine = ++asking; // even a return to the shown view cancels a canLeave() still being answered
  if (shown && route.view === shown.view && route.arg === shown.arg) return;
  if (shown && dialogOpen()) {
    holdBack(); // its own hashchange then finds the shown route and does nothing
    return;
  }
  const ok = await mayLeave();
  if (mine !== asking) return;
  if (!ok) {
    if (shown) history.replaceState(null, "", shown.hash);
    return;
  }
  show(route, focus);
}

export function startRouter() {
  const route = parseHash(location.hash);
  if (!route.known) history.replaceState(null, "", hashFor(route.view));
  window.addEventListener("hashchange", onHashChange);
  show(route, "none"); // the first route after load never moves focus
}

export function go(view, arg = null, opts = {}) {
  const hash = hashFor(view, arg);
  if (location.hash === hash) return;
  nextFocus = opts.focus || "heading";
  location.hash = hash;
}
