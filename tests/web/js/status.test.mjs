import test from "node:test";
import assert from "node:assert/strict";
import { PHASE_STATUS, STATUS, statusText } from "../../../src/jarvis/web/static/js/reactor.js";

const FREE = { muted: false, paused: false, known: true };

test("the words", () => {
  assert.deepEqual(STATUS, {
    idle: "Standing by", listening: "Listening…", thinking: "Thinking…", speaking: "Speaking",
    offline: "Offline — reconnecting",
  });
  assert.deepEqual(PHASE_STATUS, { connecting: "Connecting…", starting: "Starting…" });
});

test("connecting and starting say so, whatever the state", () => {
  assert.deepEqual(statusText("connecting", "offline", FREE), { word: "Connecting…", sub: "" });
  assert.deepEqual(statusText("starting", "idle", FREE), { word: "Starting…", sub: "" });
  assert.deepEqual(statusText("starting", "idle", { ...FREE, paused: true }), { word: "Starting…", sub: "" });
});

test("each state when ready", () => {
  assert.deepEqual(statusText("ready", "idle", FREE), { word: "Standing by", sub: "Say “Hey Jarvis”." });
  assert.deepEqual(statusText("ready", "listening", FREE), { word: "Listening…", sub: "" });
  assert.deepEqual(statusText("ready", "thinking", FREE), { word: "Thinking…", sub: "Press Stop to cancel." });
  assert.deepEqual(statusText("ready", "speaking", FREE), { word: "Speaking", sub: "Say “stop”, or press Stop." });
  assert.deepEqual(statusText("ready", "mystery", FREE), { word: "mystery", sub: "" });
});

test("offline", () => {
  assert.deepEqual(statusText("offline", "offline", FREE), { word: "Offline — reconnecting", sub: "Jarvis can't be reached." });
});

test("paused and muted", () => {
  assert.deepEqual(statusText("ready", "idle", { ...FREE, paused: true }),
    { word: "Paused", sub: "Jarvis isn't listening. Press Resume." });
  assert.deepEqual(statusText("ready", "idle", { ...FREE, muted: true }),
    { word: "Standing by", sub: "The microphone is muted." });
  assert.deepEqual(statusText("ready", "idle", { muted: true, paused: true, known: true }),
    { word: "Paused", sub: "Jarvis isn't listening. Press Resume." });
});

test("offline wins over paused", () => {
  assert.deepEqual(statusText("offline", "offline", { muted: true, paused: true, known: false }),
    { word: "Offline — reconnecting", sub: "Jarvis can't be reached." });
});
