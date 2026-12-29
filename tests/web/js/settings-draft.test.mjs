import test from "node:test";
import assert from "node:assert/strict";
import {
  FIELDS, LABELS, afterSave, changes, createDraft, discard, dirtyLabels, edit, fromServer, normalise, serverUpdate,
  unsavedText,
} from "../../../src/jarvis/web/static/js/views/settings-draft.js";

const SERVER = {
  tts_voice: "bm_daniel", wake_threshold: 0.5, home_city: "Tallinn", units: "metric", audio_mode: "headset",
  brain_mode: "api", local_model: "qwen3:14b", unrestricted: false, morning_briefing: true, phone_reminders: "away", auto_memory: true,
  voices: ["bm_daniel", "bf_emma"], local_models: ["qwen3:14b"], version: "2026.12.13",
};

test("FIELDS are the eleven editable settings and each has a label", () => {
  assert.deepEqual(FIELDS, ["tts_voice", "wake_threshold", "home_city", "units", "audio_mode", "brain_mode",
    "local_model", "unrestricted", "morning_briefing", "phone_reminders", "auto_memory"]);
  for (const key of FIELDS) assert.equal(typeof LABELS[key], "string", key);
});

test("fromServer keeps only the fields, normalised", () => {
  const s = fromServer({ ...SERVER, home_city: "  Tartu ", local_model: " llama3 ", wake_threshold: "0.65",
    morning_briefing: "false", brain_mode: undefined, phone_reminders: undefined });
  assert.deepEqual(Object.keys(s), FIELDS);
  assert.equal(s.home_city, "Tartu");
  assert.equal(s.local_model, "llama3");
  assert.equal(s.wake_threshold, 0.65);
  assert.equal(s.morning_briefing, false);
  assert.equal(s.brain_mode, "api");
  assert.equal(s.phone_reminders, "away");
  assert.equal(s.tts_voice, "bm_daniel");
  assert.equal("voices" in s, false);
});

test("normalise turns a control's value into the server's type", () => {
  assert.equal(normalise("wake_threshold", "0.6"), 0.6);
  assert.equal(normalise("morning_briefing", "true"), true);
  assert.equal(normalise("morning_briefing", true), true);
  assert.equal(normalise("morning_briefing", "false"), false);
  assert.equal(normalise("home_city", " Tartu  "), "Tartu");
  assert.equal(normalise("units", "imperial"), "imperial");
  assert.equal(normalise("brain_mode", ""), "api");
  assert.equal(normalise("phone_reminders", null), "away");
});

test("auto_memory is a known key and reads true or false", () => {
  assert.ok(FIELDS.includes("auto_memory"));
  assert.equal(normalise("auto_memory", "false"), false);
  assert.equal(normalise("auto_memory", "true"), true);
  assert.equal(normalise("auto_memory", false), false);
  assert.equal(fromServer({ ...SERVER, auto_memory: false }).auto_memory, false);
  assert.equal(fromServer({ ...SERVER, auto_memory: undefined }).auto_memory, true); // an older server: on, as by default
  const d = createDraft(SERVER);
  edit(d, "auto_memory", "false");
  assert.deepEqual([...d.dirty], ["auto_memory"]);
  assert.deepEqual(changes(d), { auto_memory: false });
});

test("unrestricted reads true or false, and is off for an older server", () => {
  assert.equal(normalise("unrestricted", "true"), true);
  assert.equal(normalise("unrestricted", "false"), false);
  assert.equal(normalise("unrestricted", undefined), false);
  const d = createDraft(SERVER);
  edit(d, "unrestricted", "true");
  assert.deepEqual(changes(d), { unrestricted: true });
});

test("createDraft starts clean with the server's values", () => {
  const d = createDraft(SERVER);
  assert.deepEqual(d.values, d.saved);
  assert.notEqual(d.values, d.saved); // a copy, not the same object
  assert.equal(d.dirty.size, 0);
});

test("edit makes a field dirty, and editing it back makes it clean again", () => {
  const d = createDraft(SERVER);
  edit(d, "wake_threshold", "0.6");
  assert.equal(d.values.wake_threshold, 0.6);
  assert.deepEqual([...d.dirty], ["wake_threshold"]);
  edit(d, "wake_threshold", "0.5");
  assert.equal(d.dirty.size, 0);
  edit(d, "home_city", "Tallinn ");
  assert.equal(d.dirty.size, 0, "only whitespace: the same city");
  edit(d, "morning_briefing", "false");
  assert.deepEqual([...d.dirty], ["morning_briefing"]);
});

test("serverUpdate follows a clean field and keeps a dirty one", () => {
  const d = createDraft(SERVER);
  edit(d, "wake_threshold", "0.7");
  const refill = serverUpdate(d, { ...SERVER, home_city: "Tartu", wake_threshold: 0.55 });
  assert.equal(d.values.home_city, "Tartu");
  assert.equal(d.saved.home_city, "Tartu");
  assert.ok(refill.includes("home_city"));
  assert.equal(d.values.wake_threshold, 0.7, "the edit is kept");
  assert.equal(d.saved.wake_threshold, 0.55);
  assert.ok(!refill.includes("wake_threshold"), "a dirty control is not touched");
  assert.deepEqual([...d.dirty], ["wake_threshold"]);
});

test("serverUpdate makes a dirty field clean when the server now holds the same value", () => {
  const d = createDraft(SERVER);
  edit(d, "audio_mode", "speakers");
  const refill = serverUpdate(d, { ...SERVER, audio_mode: "speakers" });
  assert.equal(d.dirty.size, 0);
  assert.equal(d.values.audio_mode, "speakers");
  assert.ok(!refill.includes("audio_mode"), "it already shows that value");
});

test("serverUpdate refills only the clean fields that changed", () => {
  const d = createDraft(SERVER);
  assert.deepEqual(serverUpdate(d, SERVER), []);
});

test("changes lists the dirty keys with their values, in field order", () => {
  const d = createDraft(SERVER);
  assert.deepEqual(changes(d), {});
  edit(d, "audio_mode", "speakers");
  edit(d, "wake_threshold", "0.6");
  assert.deepEqual(changes(d), { wake_threshold: 0.6, audio_mode: "speakers" });
  assert.deepEqual(Object.keys(changes(d)), ["wake_threshold", "audio_mode"]);
});

test("afterSave cleans the sent fields and takes the server's answer", () => {
  const d = createDraft(SERVER);
  edit(d, "home_city", "Tartu");
  const sent = changes(d);
  const refill = afterSave(d, sent, { ...SERVER, home_city: "Tartu" });
  assert.equal(d.dirty.size, 0);
  assert.equal(d.saved.home_city, "Tartu");
  assert.ok(refill.includes("home_city"));
});

test("afterSave keeps a field that was edited again while the request was out", () => {
  const d = createDraft(SERVER);
  edit(d, "wake_threshold", "0.6");
  edit(d, "audio_mode", "speakers");
  const sent = changes(d);
  edit(d, "wake_threshold", "0.8"); // typed on while Save was out
  const refill = afterSave(d, sent, { ...SERVER, wake_threshold: 0.6, audio_mode: "speakers" });
  assert.equal(d.values.wake_threshold, 0.8);
  assert.equal(d.saved.wake_threshold, 0.6);
  assert.deepEqual([...d.dirty], ["wake_threshold"]);
  assert.ok(!refill.includes("wake_threshold"));
  assert.ok(refill.includes("audio_mode"));
});

test("afterSave: a field edited meanwhile back to the saved value is clean", () => {
  const d = createDraft(SERVER);
  edit(d, "units", "imperial");
  const sent = changes(d);
  edit(d, "units", "metric");
  edit(d, "units", "imperial"); // the same value as sent again: it was saved
  afterSave(d, sent, { ...SERVER, units: "imperial" });
  assert.equal(d.dirty.size, 0);
});

test("afterSave also follows other clean fields the answer changed", () => {
  const d = createDraft(SERVER);
  edit(d, "units", "imperial");
  const refill = afterSave(d, changes(d), { ...SERVER, units: "imperial", home_city: "Tartu" });
  assert.equal(d.values.home_city, "Tartu");
  assert.ok(refill.includes("home_city"));
});

test("afterSave without an answer keeps what was sent as saved", () => {
  const d = createDraft(SERVER);
  edit(d, "units", "imperial");
  afterSave(d, changes(d), null);
  assert.equal(d.saved.units, "imperial");
  assert.equal(d.dirty.size, 0);
});

test("discard puts the saved values back and refills every control", () => {
  const d = createDraft(SERVER);
  edit(d, "units", "imperial");
  edit(d, "home_city", "Tartu");
  const refill = discard(d);
  assert.deepEqual(d.values, d.saved);
  assert.equal(d.dirty.size, 0);
  assert.deepEqual(refill, FIELDS);
});

test("unsavedText counts and names the changes", () => {
  const d = createDraft(SERVER);
  assert.equal(unsavedText(d), "");
  edit(d, "tts_voice", "bf_emma");
  assert.equal(unsavedText(d), "1 unsaved change: voice");
  edit(d, "audio_mode", "speakers");
  edit(d, "wake_threshold", "0.6");
  assert.equal(unsavedText(d), "3 unsaved changes: voice, wake sensitivity, audio");
  edit(d, "tts_voice", "bm_daniel");
  assert.equal(unsavedText(d), "2 unsaved changes: wake sensitivity, audio");
  assert.deepEqual(dirtyLabels(d), ["wake sensitivity", "audio"]);
});
