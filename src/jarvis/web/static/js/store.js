// The page's state, the pure reducer and the event bus. `applyEvent` changes only the state it is given.
import { privateFrom } from "./private-rules.js";

export function initialState() {
  return {
    phase: "connecting",
    startup: { loading: null, error: null },
    state: "offline",
    controls: { muted: false, paused: false, known: false },
    chat: { project: null, id: null, title: "", more: false, private: false, items: new Map(), order: [] },
    // the private chat, when the open chat is one: how long is left before it is erased (see private-rules.js)
    private: { on: false, chat: null, left: null, at: 0, idle: null },
    chats: { open: null, items: [], known: false },
    reminders: { items: [], offset: 0 },
    memories: [],
    projects: { open: null, items: [], known: false },
    settings: null,
    usage: { lines: [], note: "" },
    context: null, // the open chat's last request, by part: what Jarvis is holding (see context-rules.js)
    track: null,
    notes: { stamp: 0 },
    addons: { version: 0, waiting: 0, tools: [], skills: [], notice: null, feature_off: null, known: false },
  };
}

export function phaseForFirst(event) {
  return event && event.type === "startup" && !event.ready && !event.error ? "starting" : "ready";
}

const clamp = (v) => Math.max(0, Math.min(1, Number(v) || 0));
const withoutType = (event) => {
  const copy = { ...event };
  delete copy.type;
  return copy;
};

function setPhaseIn(state, phase, topics) {
  if (state.phase !== phase) {
    state.phase = phase;
    topics.push(["phase", phase]);
  }
}

export function applyFirst(state, event) {
  const topics = [];
  if (!(event && event.type === "startup" && event.error)) state.startup.error = null;
  state.phase = phaseForFirst(event);
  topics.push(["phase", state.phase], ["startup", state.startup]);
  return topics;
}

export function applyEvent(state, event, nowMs) {
  const topics = [];
  switch (event && event.type) {
    case "startup": {
      let phase;
      if (event.error) {
        state.startup.error = event.error;
        phase = "ready"; // a failed model still leaves the page usable
      } else if (event.ready) {
        state.startup.loading = null;
        state.startup.error = null;
        phase = "ready";
      } else {
        if (typeof event.loading === "string") state.startup.loading = event.loading;
        phase = "starting";
      }
      topics.push(["startup", state.startup]);
      setPhaseIn(state, phase, topics);
      break;
    }
    case "state":
      state.state = event.state;
      topics.push(["state", state.state]);
      if (state.state !== "speaking") topics.push(["level", 0]);
      break;
    case "closed":
      state.state = "offline";
      state.controls.known = false;
      topics.push(["state", state.state], ["level", 0], ["controls", state.controls]);
      if (state.chat.private) {
        // Jarvis can't be reached: it may have closed, and a private chat ends with it. The page cannot tell, so
        // it stops showing the chat now; if Jarvis is only out of reach, the next `history` brings it back.
        state.chat = { ...state.chat, more: false, items: new Map(), order: [] };
        state.private = { ...state.private, left: null, offline: true };
        topics.push(["history", { project: state.chat.project }], ["private", state.private]);
      }
      break;
    case "controls":
      state.controls = { muted: event.muted === true, paused: event.paused === true, known: true };
      topics.push(["controls", state.controls]);
      break;
    case "history": {
      const items = new Map(), order = [];
      for (const raw of Array.isArray(event.items) ? event.items : []) {
        const item = { ...raw, done: true };
        delete item.type;
        if (!items.has(item.id)) order.push(item.id);
        items.set(item.id, item);
      }
      state.chat = {
        project: event.project || null, id: typeof event.chat === "string" ? event.chat : null,
        title: typeof event.title === "string" ? event.title : "", more: event.more === true,
        private: event.private === true, items, order,
      };
      topics.push(["history", { project: state.chat.project }]);
      if (state.chat.private || state.private.on) { // a private chat opened, or the one that was open is gone
        state.private = privateFrom(state.chat.private, state.chat.id, event.private_left, nowMs, state.private.idle);
        topics.push(["private", state.private]);
      }
      if (state.context && state.context.chat !== state.chat.id) { // another chat: its figures come next
        state.context = null;
        topics.push(["context", null]);
      }
      break;
    }
    case "earlier": {
      // The chat's older lines, a whole slice ending where the page's lines begin: the new ones go in front.
      if (event.chat !== state.chat.id || !Array.isArray(event.items)) break;
      const fresh = [];
      for (const raw of event.items) {
        if (!raw || state.chat.items.has(raw.id) || fresh.some((i) => i.id === raw.id)) continue;
        const item = { ...raw, done: true };
        delete item.type;
        fresh.push(item);
      }
      for (const item of fresh) state.chat.items.set(item.id, item);
      state.chat.order = [...fresh.map((i) => i.id), ...state.chat.order];
      state.chat.more = event.more === true;
      topics.push(["earlier", { added: fresh.length }]);
      break;
    }
    case "private": {
      // The private chat's time started again (a question, an answer, typing), or it ended ("ended": why).
      const on_ = event.on === true && event.chat === state.chat.id && state.chat.private;
      state.private = privateFrom(on_, event.chat, event.left, nowMs, event.idle);
      if (!on_ && typeof event.ended === "string") state.private.ended = event.ended;
      topics.push(["private", state.private]);
      break;
    }
    case "chats":
      state.chats = { open: event.open || null, items: Array.isArray(event.items) ? event.items : [], known: true };
      topics.push(["chats", state.chats]);
      break;
    case "note": {
      // A line of Jarvis's own in the chat ("Remembered: ..."): added once, then replaced in place by id.
      const item = withoutType(event);
      const isNew = !state.chat.items.has(item.id);
      if (isNew) state.chat.order.push(item.id);
      state.chat.items.set(item.id, item);
      topics.push(["message", { item, isNew, finished: false }]);
      break;
    }
    case "user":
    case "reply": {
      const item = withoutType(event);
      const prev = state.chat.items.get(item.id);
      const isNew = !prev;
      if (isNew) state.chat.order.push(item.id);
      state.chat.items.set(item.id, item);
      const finished = item.role !== "user" && item.done !== false && (isNew || prev.done === false);
      topics.push(["message", { item, isNew, finished }]);
      break;
    }
    case "reminders":
      state.reminders.items = Array.isArray(event.items) ? event.items : [];
      if (typeof event.now === "number") state.reminders.offset = event.now * 1000 - nowMs;
      topics.push(["reminders", state.reminders]);
      break;
    case "memories":
      state.memories = Array.isArray(event.items) ? event.items : [];
      topics.push(["memories", state.memories]);
      break;
    case "projects":
      state.projects = { open: event.open || null, items: Array.isArray(event.items) ? event.items : [], known: true };
      topics.push(["projects", state.projects]);
      break;
    case "settings":
      state.settings = withoutType(event);
      topics.push(["settings", state.settings]);
      break;
    case "context":
      if (Number.isFinite(event.total) && Array.isArray(event.parts)) {
        state.context = { ...withoutType(event), chat: typeof event.chat === "string" ? event.chat : null };
        topics.push(["context", state.context]);
      }
      break;
    case "usage":
      if (Array.isArray(event.lines)) state.usage.lines = event.lines;
      if (typeof event.note === "string") state.usage.note = event.note;
      topics.push(["usage", state.usage]);
      break;
    case "nowplaying":
      state.track = event.track || null;
      topics.push(["track", state.track]);
      break;
    case "notes":
      state.notes.stamp += 1;
      topics.push(["notes", state.notes]);
      break;
    case "addons": {
      const count = (v) => (Number.isInteger(v) && v > 0 ? v : 0);
      const text = (v) => (typeof v === "string" && v ? v : null);
      state.addons = {
        version: count(event.version), waiting: count(event.waiting),
        tools: Array.isArray(event.tools) ? event.tools : [], skills: Array.isArray(event.skills) ? event.skills : [],
        notice: text(event.notice), feature_off: text(event.feature_off), known: true,
      };
      topics.push(["addons", state.addons]);
      break;
    }
    case "level":
      if (state.state === "speaking") topics.push(["level", clamp(event.level)]);
      break;
    default:
      break;
  }
  return topics;
}

export function canStop(s) {
  return s.phase === "ready" && (s.state === "thinking" || s.state === "speaking");
}

// --- the live state and the bus --------------------------------------------------------------------

export const state = initialState();
const listeners = new Map();

export function on(topic, fn) {
  if (!listeners.has(topic)) listeners.set(topic, []);
  listeners.get(topic).push(fn);
  return () => {
    const list = listeners.get(topic) || [];
    const at = list.indexOf(fn);
    if (at >= 0) list.splice(at, 1);
  };
}

export function emit(topic, detail) {
  for (const fn of [...(listeners.get(topic) || [])]) {
    try {
      fn(state, detail);
    } catch (err) {
      console.error(err);
    }
  }
}

const emitAll = (topics) => topics.forEach(([topic, detail]) => emit(topic, detail));

export function dispatch(event) {
  emitAll(applyEvent(state, event, Date.now()));
}

export function dispatchFirst(event) {
  emitAll(applyFirst(state, event));
  dispatch(event);
}

export function setPhase(phase) {
  state.phase = phase;
  emit("phase", phase);
}
