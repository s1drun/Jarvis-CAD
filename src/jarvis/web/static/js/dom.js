// Building the DOM without HTML strings: every text goes in as textContent.

const SVG_NS = "http://www.w3.org/2000/svg";
const HTML_KEYS = new Set(["inner" + "HTML", "outer" + "HTML", "srcdoc"]);
const ATTRIBUTE_KEYS = new Set(["role", "for", "tabindex"]);

function addChildren(el, children) {
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (Array.isArray(child)) addChildren(el, child);
    else if (typeof child === "string" || typeof child === "number") el.append(document.createTextNode(String(child)));
    else el.append(child);
  }
}

function setAttr(el, key, value) {
  if (value === false || value === null || value === undefined) return;
  el.setAttribute(key, value === true ? "" : String(value));
}

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (HTML_KEYS.has(key)) throw new Error("h: no HTML strings");
    if (key === "class") el.className = value ?? "";
    else if (key === "text") el.textContent = value ?? "";
    else if (key === "on") for (const [name, fn] of Object.entries(value || {})) el.addEventListener(name, fn);
    else if (key.includes("-") || ATTRIBUTE_KEYS.has(key)) setAttr(el, key, value);
    else el[key] = value;
  }
  addChildren(el, children);
  return el;
}

export function svg(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (HTML_KEYS.has(key)) throw new Error("h: no HTML strings");
    setAttr(el, key, value);
  }
  addChildren(el, children);
  return el;
}

export function icon(name, cls = "ic") {
  return svg("svg", { class: cls, "aria-hidden": "true", focusable: "false" }, svg("use", { href: `#i-${name}` }));
}

export const $ = (id) => document.getElementById(id);

export function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u : null;
  } catch {
    return null;
  }
}

// A click on a busy button that keeps its focus does nothing (and submits no form).
function swallow(event) {
  event.preventDefault();
  event.stopImmediatePropagation();
}

// While `work` runs, `button` cannot be pressed again. A disabled button loses its focus to the page body, so a
// focused one is not disabled: it is marked aria-disabled and its clicks are swallowed, and the focus stays on it.
// One that is not focused is disabled, so code that reads `disabled` sees it.
export async function busy(button, work) {
  const focused = document.activeElement === button;
  const was = button.disabled;
  const ariaWas = button.getAttribute("aria-disabled");
  if (focused) {
    button.setAttribute("aria-disabled", "true");
    button.addEventListener("click", swallow, true);
  } else {
    button.disabled = true;
  }
  button.setAttribute("aria-busy", "true");
  try {
    return await work();
  } finally {
    if (focused) {
      button.removeEventListener("click", swallow, true);
      if (ariaWas === null) button.removeAttribute("aria-disabled");
      else button.setAttribute("aria-disabled", ariaWas);
    } else {
      button.disabled = was;
    }
    button.removeAttribute("aria-busy");
  }
}
