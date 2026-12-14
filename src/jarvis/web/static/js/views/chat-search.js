// Pure: the chat search's query, its match ranges, which rows match and the count line. No DOM here.

export function cleanQuery(q) {
  return String(q ?? "").trim().replace(/\s+/g, " ");
}

// [[start, end], ...] of the matches of `q` in `text`: case-insensitive, never overlapping, left to right.
// Lower-casing can change a string's length (a few rare letters); then the ranges would drift, so only the
// original case is matched.
export function matchRanges(text, q) {
  const query = cleanQuery(q);
  const source = String(text ?? "");
  if (!query || !source) return [];
  let hay = source.toLocaleLowerCase(), needle = query.toLocaleLowerCase();
  if (hay.length !== source.length || needle.length !== query.length) {
    hay = source;
    needle = query;
  }
  const out = [];
  let from = 0;
  for (;;) {
    const at = hay.indexOf(needle, from);
    if (at < 0) break;
    out.push([at, at + needle.length]);
    from = at + needle.length;
  }
  return out;
}

// The ids of the rows ({id, text}) whose text matches, in order; every id for an empty query.
export function filterIds(rows, q) {
  const list = Array.isArray(rows) ? rows : [];
  const query = cleanQuery(q);
  if (!query) return list.map((row) => row.id);
  return list.filter((row) => matchRanges(row.text, query).length > 0).map((row) => row.id);
}

// "2 of 10 messages", "1 of 1 message"; "" when not searching (shown is null or undefined).
export function searchMeta(shown, total) {
  if (shown === null || shown === undefined) return "";
  const n = Number(total) || 0;
  return `${Number(shown).toLocaleString("en-US")} of ${n.toLocaleString("en-US")} ${n === 1 ? "message" : "messages"}`;
}
