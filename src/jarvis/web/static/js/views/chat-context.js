// The context meter in the chat's top bar ("Context 23K / 80K") and what it opens: the breakdown "What Jarvis is
// holding" as a popover under the meter (desktop) or a sheet (phone). Texts and numbers come from context-rules.js;
// everything is built with h() and text.
import { $, h } from "../dom.js";
import { openSheet } from "../dialogs.js";
import { bars, figuresText, meterText, noteText, usedShare } from "../context-rules.js";
import { on, state } from "../store.js";

const TITLE = "What Jarvis is holding";
const PHONE = "(max-width: 719px)";
const NEAR = 0.8; // the meter turns amber from here

let button = null;
let fill = null;
let figures = null;
let panel = null;   // the breakdown's content, shared by the popover and the sheet
let popover = null; // { el, cleanup } while the desktop popover is open
let sheet = null;   // the phone's open sheet

function paintBreakdown() {
  const ctx = state.context;
  if (!panel || !ctx) return;
  const rows = bars(ctx).map((r) => h("div", { class: `ctx-row${r.key === "total" ? " total" : ""}`, "data-part": r.key },
    h("div", { class: "ctx-line" },
      h("span", { class: "ctx-name", text: r.label }),
      r.detail ? h("span", { class: "ctx-detail", text: r.detail }) : null,
      h("span", { class: "ctx-val", text: r.value })),
    h("div", { class: "ctx-bar", "aria-hidden": "true" }, h("span", { class: "ctx-bar-fill", "data-share": String(r.share) }))));
  panel.replaceChildren(...rows, h("p", { class: "ctx-note", text: noteText(ctx) }));
  for (const bar of panel.querySelectorAll(".ctx-bar-fill")) bar.style.width = `${(Number(bar.dataset.share) * 100).toFixed(1)}%`;
}

function paintMeter() {
  const ctx = state.context;
  button.hidden = !ctx;
  if (!ctx) {
    close();
    return;
  }
  const text = meterText(ctx);
  figures.textContent = figuresText(ctx);
  button.setAttribute("aria-label", `${text}. ${TITLE}`);
  button.title = text;
  const share = usedShare(ctx);
  fill.style.width = share === null ? "0%" : `${(share * 100).toFixed(1)}%`;
  button.classList.toggle("near", share !== null && share >= NEAR);
  button.classList.toggle("no-limit", share === null);
  paintBreakdown();
}

function closePopover(focus) {
  if (!popover) return;
  const { el, cleanup } = popover;
  popover = null;
  cleanup();
  el.remove();
  button.setAttribute("aria-expanded", "false");
  if (focus) button.focus();
}

function close() {
  closePopover(false);
  if (sheet) sheet.close();
}

function placePopover(el) {
  const r = button.getBoundingClientRect();
  const left = Math.min(Math.max(8, r.right - el.offsetWidth), Math.max(8, window.innerWidth - el.offsetWidth - 8));
  el.style.top = `${Math.round(r.bottom + 6)}px`;
  el.style.left = `${Math.round(left)}px`;
}

function openPopover() {
  const el = h("div", { class: "dlg-chat ctx-pop", role: "dialog", "aria-label": TITLE, tabindex: "-1" },
    h("h3", { class: "ctx-title", text: TITLE }), panel);
  $("menus").append(el);
  placePopover(el);
  button.setAttribute("aria-expanded", "true");
  const onKey = (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    closePopover(true);
  };
  const onPointer = (e) => {
    if (!el.contains(e.target) && !button.contains(e.target)) closePopover(false);
  };
  const onResize = () => closePopover(false);
  el.addEventListener("keydown", onKey);
  document.addEventListener("pointerdown", onPointer, true);
  window.addEventListener("resize", onResize);
  popover = { el, cleanup: () => {
    document.removeEventListener("pointerdown", onPointer, true);
    window.removeEventListener("resize", onResize);
  } };
  el.focus();
}

function openContext() {
  if (!state.context) return;
  if (popover) return closePopover(true);
  if (sheet) return;
  if (window.matchMedia(PHONE).matches) {
    paintBreakdown();
    sheet = openSheet({ title: TITLE, cls: "dlg-chat ctx-sheet", body: panel });
    button.setAttribute("aria-expanded", "true");
    sheet.dialog.addEventListener("close", () => {
      sheet = null;
      button.setAttribute("aria-expanded", "false");
    });
    return;
  }
  paintBreakdown();
  openPopover();
}

// The meter button, for the chat header's actions. Hidden until the open chat has figures.
export function mountContext() {
  fill = h("span", { class: "cm-fill" });
  figures = h("span", { class: "cm-figures" });
  button = h("button", { type: "button", class: "ctx-meter", hidden: true, "aria-haspopup": "dialog",
    "aria-expanded": "false" },
  h("span", { class: "cm-word", text: "Context" }), " ", figures, h("span", { class: "cm-track", "aria-hidden": "true" }, fill));
  panel = h("div", { class: "ctx-panel" });
  button.addEventListener("click", openContext);
  on("context", paintMeter);
  on("route", close);
  paintMeter();
  return button;
}
