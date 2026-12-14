// Everything in #now-body: the open project (or the recent ones), what is running, the player and the cost line.
// The same DOM is the Now panel at 1040 px and wider and the strip's chips below that (css/chat.css). The reactor
// card #now-card above it is the shell's. While offline the panel is marked "Last known" and nothing in it acts.
import { $, busy, h, icon, safeUrl } from "../dom.js";
import { failed, post } from "../api.js";
import { openSheet } from "../dialogs.js";
import { LOCAL_FREE, clock, costLine, countdown, dayKey, lengthLabel, plural, shortDate } from "../format.js";
import { recentProjects, runningItems } from "../lists.js";
import { on, state } from "../store.js";

const RUN_MAX = 3;
const SOON_S = 60;

let root = null;      // #now-body
let runList = null;
let runEmpty = null;
let runLink = null;
let projectSec = null;
let musicSec = null;
let musicChip = null;
let costLineEl = null;
let feed = null;      // .now-feed: the panel's sections, or the strip's chips
let runCount = 0;     // how many timers and reminders are running (the panel may show fewer)
const players = new Set(); // every player on show (the panel's, the chip's and the sheet's): kept in step by `track`
let sheet = null;

const offline = () => state.phase === "offline";
const isLocal = () => !!state.settings && state.settings.brain_mode === "local";
const nowSeconds = (nowMs = Date.now()) => (nowMs + (state.reminders.offset || 0)) / 1000;

// --- running timers and reminders ------------------------------------------------------------------

function nameOf(item) {
  if (item.text) return String(item.text);
  return item.kind === "timer" ? lengthLabel(item.seconds) : "Reminder";
}

function dayWord(due, now) {
  const key = dayKey(due);
  if (key === dayKey(now)) return "today";
  if (key === dayKey(now + 86400)) return "tomorrow";
  if (due - now < 6 * 86400) return new Date(due * 1000).toLocaleDateString(undefined, { weekday: "long" });
  return shortDate(due, now);
}

function cancel(item, button) {
  busy(button, () => post(`/api/reminders/${encodeURIComponent(item.id)}/cancel`)).catch(failed);
}

function runRow(item, now) {
  const timer = item.kind === "timer";
  const name = nameOf(item);
  const x = h("button", { type: "button", class: "icon-btn run-x", "aria-label": `Cancel ${name}`, title: `Cancel ${name}` },
    icon("x"));
  x.dataset.cancel = item.id;
  x.addEventListener("click", () => cancel(item, x));
  const sub = timer
    ? `Timer · ${lengthLabel(item.seconds).replace(/ timer$/, "")}`
    : `Reminder · ${dayWord(item.due, now)}, ${clock(item.due)}`; // the day and the time: never a countdown
  const row = h("li", { class: `run ${timer ? "timer" : "rem"}` },
    icon(timer ? "timer" : "bell"),
    h("div", { class: "run-body" },
      h("span", { class: "run-name", title: name, text: name }),
      h("span", { class: "run-sub", text: sub })),
    timer ? h("span", { class: "run-time tnum" }) : h("span", { class: "run-at tnum", text: clock(item.due) }),
    x,
    timer ? h("div", { class: "run-bar", "aria-hidden": "true" }, h("i")) : null);
  row.dataset.id = item.id;
  return row;
}

function tickRunning(nowMs) {
  if (!runList) return;
  const now = nowSeconds(nowMs);
  for (const row of runList.children) {
    const item = state.reminders.items.find((it) => it.id === row.dataset.id);
    if (!item || item.kind !== "timer") continue;
    const left = item.due - now;
    row.querySelector(".run-time").textContent = countdown(left);
    const total = Number(item.seconds) || 0;
    const done = total > 0 ? Math.max(0, Math.min(1, 1 - left / total)) : 0;
    row.querySelector(".run-bar i").style.width = `${(done * 100).toFixed(1)}%`;
    row.classList.toggle("soon", left < SOON_S);
  }
}

function showRunning() {
  const focused = document.activeElement;
  const focusId = focused && runList.contains(focused) && focused.dataset ? focused.dataset.cancel : null;
  const now = nowSeconds();
  const items = runningItems(state.reminders.items, now);
  runList.replaceChildren(...items.slice(0, RUN_MAX).map((item) => runRow(item, now)));
  runEmpty.hidden = items.length > 0;
  runCount = items.length;
  tickRunning(Date.now());
  if (focusId) {
    const again = [...runList.querySelectorAll("[data-cancel]")].find((b) => b.dataset.cancel === focusId);
    if (again) again.focus();
    else if (focused && !focused.isConnected) runLink.focus();
  }
  applyStale();
  layoutFeed();
}

// --- the project -----------------------------------------------------------------------------------

function openProject(name, button) {
  busy(button, () => post("/api/projects/open", { name })).catch(failed);
}

function closeProject(button) {
  busy(button, () => post("/api/projects/close")).catch(failed);
}

function showProject() {
  const { items, open, known } = state.projects;
  const had = !!document.activeElement && projectSec.contains(document.activeElement);
  const focusedName = had ? document.activeElement.dataset.focusKey : null;
  projectSec.hidden = !known;
  const head = (title) => {
    const all = h("a", { class: "now-link", href: "#/projects", text: "All projects" });
    all.dataset.focusKey = "all";
    return h("div", { class: "now-sec-head" }, h("h2", { class: "eyebrow", text: title }), all);
  };
  const parts = [];
  const current = open ? (items || []).find((p) => p.name === open) || { name: open } : null;
  if (current) {
    const close = h("button", { type: "button", class: "btn ghost sm pc-close", "aria-label": `Close the project ${current.name}`,
      title: `Close the project ${current.name}` }, icon("x", "ic sm"), h("span", { text: "Close" }));
    close.dataset.focusKey = "close";
    close.addEventListener("click", () => closeProject(close));
    const meta = `${plural(Number(current.messages) || 0, "message")} · ${plural(Number(current.notes) || 0, "note")} · `
      + plural(Number(current.pictures) || 0, "picture");
    parts.push(head("Project"), h("div", { class: "proj-card" }, icon("folder"),
      h("span", { class: "pc-name", text: current.name }), close, h("span", { class: "pc-meta", text: meta })));
  } else {
    const recent = recentProjects(items || [], 3);
    if (recent.length) {
      parts.push(head("Recent projects"), h("div", { class: "recent" }, recent.map((p) => {
        const b = h("button", { type: "button", class: "recent-btn", "aria-label": `Open the project ${p.name}`,
          title: `Open the project ${p.name}` }, icon("folder", "ic sm"), h("span", { text: p.name }));
        b.dataset.focusKey = `open:${p.name}`;
        b.addEventListener("click", () => openProject(p.name, b));
        return b;
      })));
    } else {
      parts.push(head("Project"), h("p", { class: "now-none", text: "No projects yet." }));
    }
  }
  projectSec.replaceChildren(...parts);
  layoutFeed();
  if (had) {
    const again = [...projectSec.querySelectorAll("[data-focus-key]")].find((b) => b.dataset.focusKey === focusedName);
    (again || projectSec.querySelector("a, button") || $("h-chat")).focus();
  }
  applyStale();
}

// --- the player ------------------------------------------------------------------------------------

function act(button, path) {
  busy(button, () => post(path)).catch(failed);
}

function cover(cls) {
  const tile = h("span", { class: `cover ${cls}` });
  const dot = h("span", { class: "sp-dot", title: "Playing on Spotify" });
  return { el: h("span", { class: "cover-wrap" }, tile, dot), tile };
}

function paintCover(tile, track) {
  const art = track ? safeUrl(track.album_art) : null;
  const had = tile.firstElementChild;
  if (art) {
    if (had && had.tagName === "IMG" && had.src === art.href) return;
    tile.replaceChildren(h("img", { src: art.href, alt: "" }));
  } else if (!had || had.tagName === "IMG") {
    tile.replaceChildren(icon("music"));
  }
}

// One player: the panel's, the sheet's (variant "sheet") and the chip's ("chip": cover, title and play/pause).
export function playerControls(variant = "panel") {
  const art = cover(variant === "sheet" ? "cover-lg" : "");
  const title = h("a", { class: "pl-title", target: "_blank", rel: "noopener noreferrer" });
  const artist = h("span", { class: "pl-artist" });
  const pp = h("button", { type: "button", class: "pp" }, icon("pause", "ic solid"));
  pp.addEventListener("click", () => act(pp, state.track && state.track.is_playing ? "/api/spotify/pause" : "/api/spotify/resume"));
  const player = { variant, update: null, el: null };

  if (variant === "chip") {
    const opener = h("button", { type: "button", class: "mc-open" }, art.el,
      h("span", { class: "mc-t" }, h("b", { class: "pl-title" }), h("small", { class: "pl-artist" })));
    opener.addEventListener("click", openPlayerSheet);
    player.el = h("div", { class: "music-chip" }, opener, pp);
    player.update = (track) => {
      paintCover(art.tile, track);
      const t = track ? String(track.title || "") : "", a = track ? String(track.artist || "") : "";
      opener.querySelector(".pl-title").textContent = t;
      opener.querySelector(".pl-artist").textContent = a;
      opener.setAttribute("aria-label", `Now playing: ${t}${a ? ` by ${a}` : ""}. Open the player`);
      paintPlay(pp, track);
    };
    return player;
  }

  const prev = h("button", { type: "button", class: "icon-btn", "aria-label": "Previous track", title: "Previous track" },
    icon("prev"));
  const next = h("button", { type: "button", class: "icon-btn", "aria-label": "Next track", title: "Next track" },
    icon("next"));
  prev.addEventListener("click", () => act(prev, "/api/spotify/previous"));
  next.addEventListener("click", () => act(next, "/api/spotify/next"));
  const volume = h("input", { type: "range", min: 0, max: 100, step: 1, "aria-label": "Volume" });
  const fill = () => volume.style.setProperty("--fill", `${volume.value}%`);
  volume.addEventListener("input", fill);
  volume.addEventListener("change", () => {
    post("/api/spotify/volume", { level: Number(volume.value) }).catch(failed);
  });
  player.el = h("div", { class: `music music-${variant}` }, art.el,
    h("div", { class: "music-t" }, title, artist),
    h("div", { class: "music-ctl" }, prev, pp, next,
      h("label", { class: "vol" }, icon("volume", "ic sm"), volume)));
  player.update = (track) => {
    paintCover(art.tile, track);
    const t = track ? String(track.title || "") : "";
    title.textContent = t;
    const url = track ? safeUrl(track.url) : null;
    if (url) title.href = url.href;
    else title.removeAttribute("href");
    artist.textContent = track ? String(track.artist || "") : "";
    paintPlay(pp, track);
    // a drag in progress wins: the slider is not moved under the owner's finger
    if (track && typeof track.volume === "number" && document.activeElement !== volume) {
      volume.value = String(track.volume);
      fill();
    }
  };
  return player;
}

function paintPlay(pp, track) {
  const playing = !!(track && track.is_playing);
  const label = playing ? "Pause the music" : "Play the music";
  pp.setAttribute("aria-label", label);
  pp.title = label;
  const use = pp.querySelector("use");
  if (use) use.setAttribute("href", playing ? "#i-pause" : "#i-play");
}

function openPlayerSheet() {
  if (sheet || !state.track) return;
  const player = playerControls("sheet");
  players.add(player);
  player.update(state.track);
  sheet = openSheet({ title: "Now playing", cls: "dlg-chat", body: player.el });
  sheet.dialog.addEventListener("close", () => {
    players.delete(player);
    sheet = null;
  }, { once: true });
  applyStale();
}

function showTrack() {
  const track = state.track;
  musicSec.hidden = !track;
  musicChip.el.hidden = !track;
  for (const player of players) if (track) player.update(track);
  if (!track && sheet) sheet.close();
  layoutFeed();
}

// --- the cost line ---------------------------------------------------------------------------------

// The panel's line is one run of text: the sentence wraps, and " · Details" follows its last word.
function costPanel(local) {
  const text = local ? LOCAL_FREE : costLine(state.usage, false);
  const words = h("span", { class: "cost-text" }, text,
    local ? null : h("span", { class: "cost-sep", "aria-hidden": "true", text: " · " }),
    local ? null : h("a", { href: "#/settings/usage", text: "Details" }));
  return [icon(local ? "chip" : "gauge", "ic sm"), words];
}

// The composer's hint row (720-1039 px) has one line: the sentence is cut, Details always shows.
function costHint(local) {
  const text = local ? LOCAL_FREE : costLine(state.usage, false);
  const parts = [icon(local ? "chip" : "gauge", "ic sm"), h("span", { class: "cost-text", text, title: text })];
  if (!local) parts.push(h("span", { class: "cost-sep", "aria-hidden": "true", text: "·" }),
    h("a", { href: "#/settings/usage", text: "Details" }));
  return parts;
}

function showCost() {
  const local = isLocal();
  costLineEl.replaceChildren(...costPanel(local));
  costLineEl.classList.toggle("is-local", local);
  // the composer's hint row carries the same line where the strip has no room for it (720-1039 px)
  for (const el of document.querySelectorAll("#view-chat [data-cost]")) el.replaceChildren(...costHint(local));
}

// --- the strip's order -----------------------------------------------------------------------------

// In the strip the music chip comes first, unless it leaves no room for the first running item's name: then the
// running items come first. Measured in the music-first order; widths do not depend on the order, so it never flips.
function orderStrip() {
  if (!feed) return;
  feed.classList.remove("timers-first");
  const first = runList.firstElementChild;
  const name = first && first.querySelector(".run-body");
  if (!name || musicChip.el.hidden || musicChip.el.offsetParent === null || name.offsetParent === null) return;
  const box = feed.getBoundingClientRect();
  const room = feed.clientWidth - parseFloat(getComputedStyle(feed).paddingRight || "0");
  const end = name.getBoundingClientRect().right - box.left + feed.scrollLeft;
  feed.classList.toggle("timers-first", end > room);
}

// --- the panel's fit ------------------------------------------------------------------------------

const panelMode = () => window.matchMedia("(min-width: 1040px)").matches;

// In the panel, when the feed is taller than its room the last running rows step back (the link counts them all),
// so the player is not cut through. What still does not fit scrolls, with a fade at the foot and a visible scrollbar.
function fitPanel() {
  const all = [...runList.children];
  for (const row of all) row.hidden = false;
  if (panelMode() && feed.offsetParent !== null) {
    for (let i = all.length - 1; i > 0 && feed.scrollHeight > feed.clientHeight + 1; i--) {
      if (all[i].contains(document.activeElement)) break; // never hide what the owner is on
      all[i].hidden = true;
    }
  }
  const shown = all.filter((row) => !row.hidden).length;
  runLink.textContent = runCount > shown ? `All reminders (${runCount})` : "All reminders";
  paintOverflow();
}

function paintOverflow() {
  const over = panelMode() && feed.scrollHeight > feed.clientHeight + 1;
  feed.classList.toggle("is-over", over);
  feed.classList.toggle("more-below", over && feed.scrollTop + feed.clientHeight < feed.scrollHeight - 2);
}

function layoutFeed() {
  if (!feed) return;
  fitPanel();
  orderStrip();
}

// --- offline: last known ---------------------------------------------------------------------------

function applyStale() {
  if (!root) return;
  const stale = offline();
  root.classList.toggle("stale", stale);
  const scopes = [root];
  if (sheet) scopes.push(sheet.dialog.querySelector(".sheet-body"));
  for (const scope of scopes) {
    if (!scope) continue;
    for (const el of scope.querySelectorAll("button, input")) {
      if (el.getAttribute("aria-busy") === "true") continue;
      el.disabled = stale;
    }
  }
}

// ---------------------------------------------------------------------------------------------------

export function mountNow() {
  root = $("now-body");
  if (!root) return;
  runList = h("ul", { class: "run-list" });
  runEmpty = h("p", { class: "now-empty", text: "No timers or reminders.", hidden: true });
  runLink = h("a", { class: "now-link", href: "#/reminders", text: "All reminders" });
  const runSec = h("section", { class: "now-sec now-run", "aria-label": "Running timers and reminders" },
    h("div", { class: "now-sec-head" }, h("h2", { class: "eyebrow", text: "Running" }), runLink), runList, runEmpty);
  projectSec = h("section", { class: "now-sec now-project", "aria-label": "Project", hidden: true });
  const panelPlayer = playerControls("panel");
  musicChip = playerControls("chip");
  players.add(panelPlayer);
  players.add(musicChip);
  musicSec = h("section", { class: "now-sec now-music", "aria-label": "Now playing", hidden: true }, panelPlayer.el);
  musicChip.el.hidden = true;
  costLineEl = h("p", { class: "cost-line" });
  feed = h("div", { class: "now-feed" }, h("span", { class: "tag strip-known", text: "Last known" }), musicChip.el, projectSec,
    runSec, musicSec);
  root.replaceChildren(
    h("p", { class: "stale-note" }, icon("wifi-off", "ic sm"), h("span", { text: "Last known, before the connection dropped." })),
    feed, costLineEl);
  new ResizeObserver(layoutFeed).observe(root); // the room, not the content: hiding a row never calls this again
  feed.addEventListener("scroll", paintOverflow, { passive: true });

  on("reminders", showRunning);
  on("tick", (_, nowMs) => tickRunning(nowMs));
  on("projects", showProject);
  on("track", showTrack);
  for (const topic of ["usage", "settings"]) on(topic, showCost);
  on("phase", () => {
    applyStale();
    layoutFeed();
  });
  showRunning();
  showProject();
  showTrack();
  showCost();
}
