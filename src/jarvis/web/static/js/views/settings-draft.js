// The Settings draft and its dirty rules (pure: it touches nothing of the browser, so Node runs it).
// `saved` is what the server last said; `values` is what the controls hold; a key is dirty while the two differ.
// Only the user's edits make a key dirty; the server only ever moves `saved` and the keys nobody touched.

export const FIELDS = ["tts_voice", "wake_threshold", "home_city", "units", "audio_mode", "brain_mode",
  "local_model", "unrestricted", "morning_briefing", "phone_reminders", "auto_memory"];
export const LABELS = { tts_voice: "voice", wake_threshold: "wake sensitivity", home_city: "home city",
  units: "units", audio_mode: "audio", brain_mode: "brain", local_model: "local model", unrestricted: "unrestricted answers",
  morning_briefing: "morning briefing", phone_reminders: "reminders to my phone",
  auto_memory: "remembering things automatically" };

const text = (value) => (value === null || value === undefined ? "" : String(value));

// The control's value as the server's type, so values compare with ===.
export function normalise(key, value) {
  switch (key) {
    case "wake_threshold": return Number(value);
    case "home_city":
    case "local_model": return text(value).trim();
    case "unrestricted":
    case "morning_briefing": return value === true || value === "true";
    case "brain_mode": return text(value) || "api";
    case "phone_reminders": return text(value) || "away";
    case "auto_memory": return value === undefined || value === null ? true : value === true || value === "true";
    default: return text(value);
  }
}

export function fromServer(s) {
  const src = s && typeof s === "object" ? s : {};
  return Object.fromEntries(FIELDS.map((key) => [key, normalise(key, src[key])]));
}

export function createDraft(s) {
  const saved = fromServer(s);
  return { saved, values: { ...saved }, dirty: new Set() };
}

export function edit(draft, key, value) {
  draft.values[key] = normalise(key, value);
  if (draft.values[key] !== draft.saved[key]) draft.dirty.add(key);
  else draft.dirty.delete(key);
  return draft.dirty.has(key);
}

// New saved values: clean keys follow them (returned, so their controls are refilled); dirty keys keep the user's
// value and become clean only when the server now holds the same.
function follow(draft, saved, skip = new Set()) {
  draft.saved = saved;
  const refill = [];
  for (const key of FIELDS) {
    if (skip.has(key)) continue;
    if (draft.dirty.has(key)) {
      if (draft.values[key] === saved[key]) draft.dirty.delete(key);
    } else if (draft.values[key] !== saved[key]) {
      draft.values[key] = saved[key];
      refill.push(key);
    }
  }
  return refill;
}

export function serverUpdate(draft, s) {
  return follow(draft, fromServer(s));
}

export function changes(draft) {
  return Object.fromEntries(FIELDS.filter((key) => draft.dirty.has(key)).map((key) => [key, draft.values[key]]));
}

export function afterSave(draft, sent, answer) {
  const saved = answer && typeof answer === "object" ? fromServer(answer) : { ...draft.saved, ...sent };
  const sentKeys = new Set(Object.keys(sent || {}));
  const refill = [];
  for (const key of sentKeys) {
    if (draft.values[key] === sent[key]) { // not edited again while the request was out: it is saved now
      draft.values[key] = saved[key];
      draft.dirty.delete(key);
      refill.push(key);
    } else if (draft.values[key] === saved[key]) {
      draft.dirty.delete(key);
    } else {
      draft.dirty.add(key);
    }
  }
  return [...refill, ...follow(draft, saved, sentKeys)];
}

export function discard(draft) {
  draft.values = { ...draft.saved };
  draft.dirty.clear();
  return [...FIELDS];
}

// The labels of the dirty keys, in the order the fields are shown.
export function dirtyLabels(draft) {
  return FIELDS.filter((key) => draft.dirty.has(key)).map((key) => LABELS[key]);
}

export function unsavedText(draft) {
  const labels = dirtyLabels(draft);
  if (!labels.length) return "";
  const n = labels.length;
  return `${n} unsaved change${n === 1 ? "" : "s"}: ${labels.join(", ")}`;
}
