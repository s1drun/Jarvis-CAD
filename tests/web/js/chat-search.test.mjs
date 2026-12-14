import test from "node:test";
import assert from "node:assert/strict";
import { cleanQuery, filterIds, matchRanges, searchMeta } from "../../../src/jarvis/web/static/js/views/chat-search.js";

test("cleanQuery trims and collapses inner whitespace", () => {
  assert.equal(cleanQuery("  pasta   timer \n"), "pasta timer");
  assert.equal(cleanQuery("\t "), "");
  assert.equal(cleanQuery(null), "");
  assert.equal(cleanQuery(undefined), "");
});

test("matchRanges finds every match, case-insensitive", () => {
  assert.deepEqual(matchRanges("Timer set. A second timer? TIMER!", "timer"), [[0, 5], [20, 25], [27, 32]]);
  assert.deepEqual(matchRanges("Pasta timer", "  TIMER "), [[6, 11]]);
});

test("matchRanges handles Estonian letters", () => {
  assert.deepEqual(matchRanges("Õhtul söön ÕUNA ja jäätist", "õ"), [[0, 1], [11, 12]]);
  assert.deepEqual(matchRanges("Tänä ÄRA unusta", "ä"), [[1, 2], [3, 4], [5, 6]]);
  assert.deepEqual(matchRanges("köök ja Öö", "ö"), [[1, 2], [2, 3], [8, 9], [9, 10]]);
  assert.deepEqual(matchRanges("Üks ülikool", "ü"), [[0, 1], [4, 5]]);
});

test("matchRanges never overlaps", () => {
  assert.deepEqual(matchRanges("aaaa", "aa"), [[0, 2], [2, 4]]);
  assert.deepEqual(matchRanges("aaa", "aa"), [[0, 2]]);
});

test("matchRanges gives nothing for an empty query or no match", () => {
  assert.deepEqual(matchRanges("anything", ""), []);
  assert.deepEqual(matchRanges("anything", "   "), []);
  assert.deepEqual(matchRanges("anything", "zebra"), []);
  assert.deepEqual(matchRanges("", "a"), []);
});

test("matchRanges matches the original case when lower-casing changes the length", () => {
  // "İ" lower-cases to two code units, so the ranges would drift: only the exact case matches then.
  assert.deepEqual(matchRanges("İstanbul and istanbul", "istanbul"), [[13, 21]]);
});

test("filterIds keeps the matching rows in order, all of them for an empty query", () => {
  const rows = [
    { id: "a", text: "Set a pasta timer" },
    { id: "b", text: "Always a pleasure" },
    { id: "c", text: "The TIMER is done" },
  ];
  assert.deepEqual(filterIds(rows, "timer"), ["a", "c"]);
  assert.deepEqual(filterIds(rows, ""), ["a", "b", "c"]);
  assert.deepEqual(filterIds(rows, "   "), ["a", "b", "c"]);
  assert.deepEqual(filterIds(rows, "zebra"), []);
  assert.deepEqual(filterIds([], "x"), []);
});

test("searchMeta says how many messages match", () => {
  assert.equal(searchMeta(2, 10), "2 of 10 messages");
  assert.equal(searchMeta(1, 1), "1 of 1 message");
  assert.equal(searchMeta(0, 1204), "0 of 1,204 messages");
  assert.equal(searchMeta(null, 10), "");
  assert.equal(searchMeta(undefined, 10), "");
});
