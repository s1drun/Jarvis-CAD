// The arc reactors (the big one in the Now card, the mini ones in the rail and the phone header), the status word
// and sub-line, the body's state classes and the level meter. statusText is pure.
import { $, svg } from "./dom.js";
import { on, state } from "./store.js";

export const STATUS = { idle: "Standing by", listening: "Listening…", thinking: "Thinking…",
  speaking: "Speaking", offline: "Offline — reconnecting" };
export const PHASE_STATUS = { connecting: "Connecting…", starting: "Starting…" };

const SUBS = {
  idle: "Say “Hey Jarvis”.",
  listening: "",
  thinking: "Press Stop to cancel.",
  speaking: "Say “stop”, or press Stop.",
};

export function statusText(phase, st, controls) {
  const c = controls || {};
  const offline = phase === "offline" || st === "offline";
  let word;
  if (PHASE_STATUS[phase]) word = PHASE_STATUS[phase];
  else if (c.paused && !offline) word = "Paused";
  else word = STATUS[st] || String(st);
  let sub;
  if (PHASE_STATUS[phase]) sub = ""; // the boot panel says what loads
  else if (offline) sub = "Jarvis can't be reached.";
  else if (c.paused) sub = "Jarvis isn't listening. Press Resume.";
  else if (c.muted) sub = "The microphone is muted.";
  else sub = SUBS[st] ?? "";
  return { word, sub };
}

// --- drawing ---------------------------------------------------------------------------------------

function polar(r, deg) {
  const a = (deg - 90) * Math.PI / 180;
  return [r * Math.cos(a), r * Math.sin(a)];
}

function arc(r, a0, a1) {
  const [x1, y1] = polar(r, a0), [x2, y2] = polar(r, a1);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${r} ${r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

function segments(r) {
  const g = svg("g", { class: "rx-segs" });
  for (let i = 0; i < 12; i++) {
    g.append(svg("path", { d: arc(r, i * 30 + 3, i * 30 + 27), style: `animation-delay:${(i * 0.15).toFixed(2)}s` }));
  }
  return g;
}

// A 200° comet: ten 20° pieces whose tail fades from 20 % to full, and a white head (visible in a still picture).
function comet(r, head) {
  const g = svg("g", { class: "rx-comet" });
  for (let i = 0; i < 10; i++) {
    g.append(svg("path", { d: arc(r, i * 20, i * 20 + 21), opacity: (0.2 + 0.8 * (i + 1) / 10).toFixed(2) }));
  }
  const [hx, hy] = polar(r, 201);
  g.append(svg("circle", { cx: hx.toFixed(2), cy: hy.toFixed(2), r: head }));
  return g;
}

export function buildReactor(svgEl) {
  if (!svgEl) return;
  const grad = svg("radialGradient", { id: "rx-grad" },
    svg("stop", { offset: "0" }), svg("stop", { offset: ".45" }), svg("stop", { offset: "1" }));
  const ticks = svg("g", { class: "rx-ticks" });
  for (let i = 0; i < 72; i++) {
    const major = i % 6 === 0;
    const [x1, y1] = polar(84, i * 5), [x2, y2] = polar(major ? 92 : 88.5, i * 5);
    ticks.append(svg("line", { x1: x1.toFixed(2), y1: y1.toFixed(2), x2: x2.toFixed(2), y2: y2.toFixed(2),
      class: major ? "rx-tick major" : "rx-tick", "stroke-width": major ? 1.6 : 0.8 }));
  }
  const spokes = svg("g", { class: "rx-spokes" });
  for (let i = 0; i < 8; i++) {
    const a = i * 45 + 22.5;
    const pts = [polar(44, a - 6), polar(44, a + 6), polar(33, a + 4), polar(33, a - 4)]
      .map(([x, y]) => `${x.toFixed(2)} ${y.toFixed(2)}`);
    spokes.append(svg("path", { d: `M${pts[0]}L${pts[1]}L${pts[2]}L${pts[3]}Z` }));
  }
  const core = svg("g", { class: "rx-core" },
    svg("circle", { r: 30, class: "rx-core-glow" }),
    svg("circle", { r: 24, class: "rx-core-fill" }),
    svg("circle", { r: 24, class: "rx-core-ring" }));
  svgEl.replaceChildren(svg("defs", {}, grad), svg("circle", { r: 98, class: "rx-halo" }), ticks, segments(74),
    svg("circle", { r: 63, class: "rx-orbit" }), comet(63, 5.5), svg("circle", { r: 55, class: "rx-ring" }),
    svg("circle", { r: 49, class: "rx-ring2" }), spokes, svg("circle", { r: 26, class: "rx-ping" }),
    svg("circle", { r: 26, class: "rx-ping p2" }), core);
}

export function buildMiniReactor(svgEl) {
  if (!svgEl) return;
  const core = svg("g", { class: "rx-core" }, svg("circle", { r: 24, class: "rx-mcore" }),
    svg("circle", { r: 11, class: "rx-mhot" }));
  svgEl.replaceChildren(svg("circle", { r: 96, class: "rx-halo" }), segments(72), comet(55, 8),
    svg("circle", { r: 40, class: "rx-ring", "stroke-width": 6 }), core);
}

// --- following the store ---------------------------------------------------------------------------

const PHASES = ["connecting", "starting", "ready", "offline"];
let stateClass = null;
let levelTimer = null;

function setLevel(v) {
  const level = Math.max(0, Math.min(1, Number(v) || 0));
  document.documentElement.style.setProperty("--level", String(level));
  clearTimeout(levelTimer);
  if (level > 0) levelTimer = setTimeout(() => setLevel(0), 300); // fall silent when the events stop
}

function paint() {
  const body = document.body;
  for (const phase of PHASES) body.classList.toggle(`phase-${phase}`, state.phase === phase);
  const raw = String(state.state || "offline");
  const cls = /^[a-z][a-z-]*$/.test(raw) ? raw : "unknown";
  if (stateClass !== cls) {
    if (stateClass) body.classList.remove(stateClass);
    body.classList.add(cls);
    stateClass = cls;
  }
  body.classList.toggle("local", !!state.settings && state.settings.brain_mode === "local");
  body.classList.toggle("muted", state.controls.muted);
  body.classList.toggle("paused", state.controls.paused);
  const { word, sub } = statusText(state.phase, state.state, state.controls);
  const status = $("status"), phone = $("phone-status"), subLine = $("status-sub"), reactor = $("reactor");
  if (status) status.textContent = word;
  if (phone) phone.textContent = word;
  if (subLine) subLine.textContent = sub;
  if (reactor) reactor.setAttribute("aria-label", "Jarvis status: " + word);
  for (const brand of document.querySelectorAll(".rail-brand")) brand.title = "Jarvis: " + word;
}

export function startReactor() {
  // The page starts with exactly one state class: drop the ones index.html wrote, then follow the store.
  for (const cls of Object.keys(STATUS)) document.body.classList.remove(cls);
  for (const topic of ["phase", "state", "controls", "settings", "startup"]) on(topic, paint);
  on("level", (_, v) => setLevel(v));
  paint();
}
