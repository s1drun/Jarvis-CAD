import test from "node:test";
import assert from "node:assert/strict";
import {
  LOCAL_FREE, clock, costLine, countdown, dayKey, dayLabel, dueLabel, greeting, lengthLabel, plural, shortDate,
  voiceLabel, when,
} from "../../../src/jarvis/web/static/js/format.js";

const L = "en-GB";
const at = (y, m, d, h = 12, min = 0) => new Date(y, m, d, h, min).getTime() / 1000;
const NOW = at(2026, 11, 13, 14, 38); // Sunday 13 December 2026

test("clock is always 24-hour, whatever the locale", () => {
  assert.equal(clock(at(2026, 11, 13, 9, 5)), "09:05");
  assert.equal(clock(at(2026, 11, 13, 14, 38)), "14:38");
  assert.equal(clock(at(2026, 11, 13, 0, 7)), "00:07");
  assert.equal(clock(at(2026, 11, 13, 23, 59), "en-US"), "23:59"); // a locale passed by mistake changes nothing
});

test("countdown never goes below zero and rounds up", () => {
  assert.equal(countdown(0), "0:00");
  assert.equal(countdown(59.2), "1:00");
  assert.equal(countdown(-5), "0:00");
  assert.equal(countdown(3661), "1:01:01");
});

test("lengthLabel is never rounded up", () => {
  assert.equal(lengthLabel(45), "45 s timer");
  assert.equal(lengthLabel(90), "1 min 30 s timer");
  assert.equal(lengthLabel(600), "10 min timer");
  assert.equal(lengthLabel(3600), "1 h timer");
  assert.equal(lengthLabel(5400), "1 h 30 min timer");
  assert.equal(lengthLabel(7199), "1 h 59 min timer");
});

test("dueLabel: the time today, a weekday within 6 days, a date beyond; hours always two digits", () => {
  assert.equal(dueLabel(at(2026, 11, 13, 18, 0), NOW, L), "18:00");
  assert.equal(dueLabel(at(2026, 11, 16, 9, 30), NOW, L), "Wed 09:30");
  assert.equal(dueLabel(at(2026, 11, 23, 9, 30), NOW, L), "23 Dec 09:30");
});

test("when: the time is 24-hour even for a 12-hour locale", () => {
  assert.equal(when(at(2026, 11, 13, 14, 6), NOW, "en-US"), "today 14:06");
  assert.equal(when(at(2026, 11, 12, 9, 6), NOW, "en-US"), "yesterday 09:06");
});

test("when: today, yesterday, a weekday, a date, another year", () => {
  assert.equal(when(at(2026, 11, 13, 14, 6), NOW, L), "today 14:06");
  assert.equal(when(at(2026, 11, 12, 14, 6), NOW, L), "yesterday 14:06");
  assert.equal(when(at(2026, 11, 9, 8, 0), NOW, L), "Wednesday");
  assert.equal(when(at(2026, 10, 23, 8, 0), NOW, L), "23 Nov");
  assert.equal(when(at(2025, 11, 11, 8, 0), NOW, L), "11 Dec 2025");
});

test("dayLabel names today and yesterday and adds the year when it differs", () => {
  assert.equal(dayLabel(at(2026, 11, 13, 8), NOW, L), "Today · Sunday 13 December");
  assert.equal(dayLabel(at(2026, 11, 12, 8), NOW, L), "Yesterday · Saturday 12 December");
  assert.equal(dayLabel(at(2026, 11, 9, 8), NOW, L), "Wednesday 9 December");
  assert.equal(dayLabel(at(2026, 10, 23, 8), NOW, L), "Monday 23 November");
  assert.equal(dayLabel(at(2025, 11, 11, 8), NOW, L), "Thursday 11 December 2025");
});

test("shortDate adds the year only in another year", () => {
  assert.equal(shortDate(at(2026, 10, 14), NOW, L), "14 Nov");
  assert.equal(shortDate(at(2025, 10, 14), NOW, L), "14 Nov 2025");
});

test("dayKey is the local day, across midnight", () => {
  assert.equal(dayKey(at(2026, 11, 13, 23, 59)), "2026-12-13");
  assert.equal(dayKey(at(2026, 11, 14, 0, 1)), "2026-12-14");
  assert.equal(dayKey(at(2026, 0, 5, 0, 0)), "2026-01-05");
});

test("plural", () => {
  assert.equal(plural(0, "note"), "0 notes");
  assert.equal(plural(1, "note"), "1 note");
  assert.equal(plural(1204, "message"), "1,204 messages");
  assert.equal(plural(2, "reply", "replies"), "2 replies");
});

test("greeting follows the hour", () => {
  assert.equal(greeting(2), "Good evening.");
  assert.equal(greeting(5), "Good morning.");
  assert.equal(greeting(13), "Good afternoon.");
  assert.equal(greeting(19), "Good evening.");
});

test("costLine", () => {
  const usage = { lines: ["Today: about $0.01 (3 requests)", "This month: about $0.40"], note: "" };
  assert.equal(costLine(usage, false), "Claude today: about $0.01 (3 requests)");
  assert.equal(costLine(usage, true), LOCAL_FREE);
  assert.equal(LOCAL_FREE, "Local mode is free: nothing is counted.");
  assert.equal(costLine({ lines: [], note: "" }, false), "Claude today: no figures yet");
  assert.equal(costLine(null, false), "Claude today: no figures yet");
});

test("voiceLabel", () => {
  assert.equal(voiceLabel("bm_daniel"), "Daniel · British, male");
  assert.equal(voiceLabel("bf_emma"), "Emma · British, female");
  assert.equal(voiceLabel("af_heart"), "Heart · American, female");
  assert.equal(voiceLabel("zz_robot"), "zz_robot");
});
