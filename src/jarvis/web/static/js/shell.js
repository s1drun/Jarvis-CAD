// Everything in index.html that is not a view: the rail and the tab bar, the More sheet, the phone header, the
// banners, the boot panel, the mode chip, the one-second tick, the shortcuts and the phone keyboard.
import { $, h, icon } from "./dom.js";
import { NOT_OWNER } from "./api.js";
import { holdingInput, retryNow } from "./connection.js";
import { askStop, mountControls } from "./controls.js";
import { openDialog } from "./dialogs.js";
import { clock, costLine } from "./format.js";
import { go } from "./router.js";
import { canStop, emit, on, state } from "./store.js";
import { current, titleOf } from "./views.js";

const MORE_VIEWS = ["memory", "tools", "settings"];
const OFFLINE_TEXT = "Jarvis can't be reached. Trying again…";
let refused = false;

// What the mode chip says. Unrestricted only while the local model really answers that way.
export function modeName(s) {
  if (!s || s.brain_mode !== "local") return "Claude";
  return s.unrestricted === true && s.unrestricted_ready === true ? "Unrestricted" : "Local";
}
const isLocal = () => !!state.settings && state.settings.brain_mode === "local";

// --- navigation ------------------------------------------------------------------------------------

function markRoute(view) {
  for (const link of document.querySelectorAll("[data-nav]")) {
    if (link.dataset.nav === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const more = $("tab-more");
  if (MORE_VIEWS.includes(view)) more.setAttribute("aria-current", "page");
  else more.removeAttribute("aria-current");
  for (const item of document.querySelectorAll("#dlg-nav [data-sheet]")) {
    const here = item.dataset.sheet === view;
    item.classList.toggle("here", here);
    const end = item.querySelector(".s-end use");
    if (end) end.setAttribute("href", here ? "#i-check" : "#i-chev");
  }
  $("phone-title").textContent = titleOf(view);
  placeBanners(view);
  const sheet = $("dlg-nav");
  if (sheet.open) sheet.close();
}

// The banners sit under the shown view's header, as in the mockup: in Chat they cover the conversation column only.
function placeBanners(view) {
  const section = $(`view-${view}`);
  const head = section && section.querySelector(":scope > .view-head");
  const banners = $("banners");
  if (head && head.nextElementSibling !== banners) head.after(banners);
}

function startMoreSheet() {
  const sheet = $("dlg-nav");
  $("tab-more").addEventListener("click", () => {
    markRoute(current());
    openDialog(sheet);
  });
  sheet.addEventListener("click", (e) => {
    // the dim area above the sheet is the dialog itself; links and the close button close it too
    if (e.target === sheet || e.target.closest("a, [data-close]")) sheet.close();
  });
}

// --- mode, cost line, version ----------------------------------------------------------------------

function paintMode() {
  const local = isLocal();
  const model = state.settings && typeof state.settings.local_model === "string" ? state.settings.local_model : "";
  for (const chip of [$("mode-chip"), $("nav-mode")]) { // the Now panel's chip and the More sheet's
    chip.querySelector("use").setAttribute("href", local ? "#i-chip" : "#i-cloud");
    chip.querySelector(".mode-name").textContent = modeName(state.settings);
    chip.title = local ? model || "Local" : "Thinking with Claude (online)";
  }

  const flags = [state.controls.muted ? "Mic off" : null, state.controls.paused ? "Paused" : null].filter(Boolean);
  const mode = [icon(local ? "chip" : "cloud", "ic xs"), modeName(state.settings)];
  // the open project, for the short layouts where the strip (and its project chip) steps aside (app.css); before
  // the flags, which the status word and the reactor's dot also show
  if (state.projects.open) mode.push(h("span", { class: "mode-proj", text: ` · ${state.projects.open}` }));
  if (flags.length) mode.push(h("span", { class: "flag", text: " · " + flags.join(" · ") }));
  $("phone-mode").replaceChildren(...mode);

  const cost = $("nav-cost");
  cost.replaceChildren(icon(local ? "chip" : "gauge", "ic xs"), h("span", { text: costLine(state.usage, local) }));
  if (!local) cost.append(" · ", h("a", { href: "#/settings/usage", text: "Details" }));
  const version = state.settings && typeof state.settings.version === "string" ? state.settings.version : "";
  $("nav-version").textContent = version ? `Jarvis ${version}` : "";
}

// --- banners and the boot panel --------------------------------------------------------------------

function paintBanners() {
  const error = state.startup.error;
  $("startup-error").hidden = !error;
  $("startup-error-title").textContent = "Jarvis couldn't start";
  $("startup-error-text").textContent = error || "";
  $("boot-title").textContent = state.phase === "starting" ? "Starting Jarvis" : "Connecting to Jarvis…";
  $("boot-detail").textContent = state.phase === "starting" && state.startup.loading
    ? `Loading ${state.startup.loading}…` : "";
  if (state.phase === "ready") refused = false;
  $("offline-text").textContent = refused ? NOT_OWNER : OFFLINE_TEXT;
}

function startBanners() {
  $("retry").addEventListener("click", retryNow);
  $("reload").addEventListener("click", () => location.reload());
  on("stale", () => { $("update-bar").hidden = false; });
  on("refused", () => {
    refused = true;
    paintBanners();
  });
  for (const topic of ["phase", "startup"]) on(topic, paintBanners);
  paintBanners();
  window.addEventListener("online", retryNow);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && state.phase === "offline") retryNow();
  });
}

// --- the tick --------------------------------------------------------------------------------------

function tick() {
  const nowMs = Date.now();
  $("clock").textContent = clock(nowMs / 1000);
  emit("tick", nowMs);
}

// --- keys ------------------------------------------------------------------------------------------

const TEXT_INPUTS = new Set(["text", "search", "email", "url", "tel", "password", "number", "date", "time"]);

function isTextField(el) {
  if (!el || el.nodeType !== 1) return false;
  if (el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
  return el.tagName === "INPUT" && TEXT_INPUTS.has(el.type);
}

// "/" belongs to any field it is typed in: every input (a slider or a checkbox too), a textarea, a select, editable text.
export function slashIgnored(el) {
  if (!el || el.nodeType !== 1) return false;
  return el.tagName === "INPUT" || isTextField(el);
}

function focusQuestion() {
  const box = $("question");
  if (box) box.focus();
}

function onKey(e) {
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey) {
    if (slashIgnored(e.target) || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    if (current() === "chat") {
      focusQuestion();
      return;
    }
    go("chat", null, { focus: "question" }); // the route carries the wish; a refused move leaves nothing behind
    return;
  }
  if (e.key === "Escape") {
    if (e.defaultPrevented || document.querySelector("dialog[open]")) return; // a menu, a field or a dialog had it
    const field = e.target instanceof Element && e.target.closest('input[type="search"]');
    if (field) { // a search or filter field: Escape clears it (the browser or its view does) or leaves it, never Stop
      if (!field.value) field.blur();
      return;
    }
    if (canStop(state)) askStop();
  }
}

// --- the phone keyboard ----------------------------------------------------------------------------

function startKeyboard() {
  const vv = window.visualViewport;
  if (vv) { // iOS Safari ignores interactive-widget: lift the composer by the keyboard's height ourselves
    const update = () => {
      const kb = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
      document.documentElement.style.setProperty("--kb", `${Math.round(kb)}px`);
    };
    vv.addEventListener("resize", update);
    vv.addEventListener("scroll", update);
    update();
  }
  const narrow = window.matchMedia("(max-width: 719px)");
  document.addEventListener("focusin", (e) => {
    document.body.classList.toggle("kb", narrow.matches && isTextField(e.target));
  });
  document.addEventListener("focusout", () => {
    setTimeout(() => {
      if (!isTextField(document.activeElement)) document.body.classList.remove("kb");
    }, 0);
  });
}

// ---------------------------------------------------------------------------------------------------

export function startShell() {
  mountControls($("rail-controls"), "rail");
  mountControls($("phone-controls"), "compact");
  on("route", (_, route) => {
    markRoute(route.view);
    if (route.view === "chat" && route.focus === "question") focusQuestion();
  });
  startMoreSheet();
  for (const topic of ["settings", "usage", "controls", "projects"]) on(topic, paintMode);
  paintMode();
  startBanners();
  tick();
  setInterval(tick, 1000);
  document.addEventListener("keydown", onKey);
  startKeyboard();
  window.addEventListener("beforeunload", (e) => {
    if (!holdingInput()) return;
    e.preventDefault(); // the browser's own question; something typed would be lost
    e.returnValue = "";
  });
}
