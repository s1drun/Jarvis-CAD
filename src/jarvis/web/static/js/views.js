// The view registry: each view's header, body, count badge, and which view is shown.
import { $, h } from "./dom.js";

const defs = new Map();
let shown = null;

export function register(name, def) {
  defs.set(name, def);
}

function setCount(name, n) {
  for (const badge of document.querySelectorAll(`[data-count-for="${name}"]`)) {
    const show = n !== null && n !== undefined && n !== 0;
    badge.hidden = !show;
    badge.textContent = show ? String(n) : "";
  }
}

export function mountAll() {
  for (const [name, def] of defs) {
    const section = $(`view-${name}`);
    if (!section) continue;
    const heading = h("h1", { id: `h-${name}`, tabindex: "-1", text: def.title });
    const sub = h("p", { class: "view-sub" });
    const actions = h("div", { class: "view-actions" });
    const body = h("div", { class: "view-body" });
    section.prepend(h("header", { class: "view-head" }, heading, sub, actions), body);
    const ctx = {
      name,
      actions,
      setSummary: (text) => { sub.textContent = text || ""; },
      setCount: (n) => setCount(name, n),
      isShown: () => shown === name,
    };
    try {
      if (def.mount) def.mount(body, ctx);
    } catch (err) {
      console.error(err);
    }
  }
}

export function showView(name, arg, focus = "heading") {
  if (!defs.has(name)) return;
  if (shown && shown !== name) {
    const old = $(`view-${shown}`);
    if (old) old.hidden = true;
    try {
      const def = defs.get(shown);
      if (def.hide) def.hide();
    } catch (err) {
      console.error(err);
    }
  }
  const section = $(`view-${name}`);
  if (section) section.hidden = false;
  document.body.dataset.view = name;
  shown = name;
  try {
    const def = defs.get(name);
    if (def.show) def.show(arg);
  } catch (err) {
    console.error(err);
  }
  if (focus === "heading") {
    const heading = $(`h-${name}`);
    if (heading) heading.focus({ preventScroll: true });
  }
}

export function current() {
  return shown;
}

// The title a view registered, for the phone header and the More sheet.
export function titleOf(name) {
  const def = defs.get(name);
  return def ? def.title : "";
}

// Whether the shown view lets the page leave it (a dirty Settings draft asks first).
export async function mayLeave() {
  const def = shown ? defs.get(shown) : null;
  if (!def || !def.canLeave) return true;
  try {
    return (await def.canLeave()) !== false;
  } catch (err) {
    console.error(err);
    return true;
  }
}
