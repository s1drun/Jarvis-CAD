// What the context meter and its breakdown say: pure formatting of a `context` event (no DOM).
import { plural } from "./format.js";

const UNITS = { memories: ["fact", "facts"], tools: ["tool", "tools"], chat: ["exchange", "exchanges"] };

// 23000 -> "23K", 9500 -> "9.5K", 850 -> "850".
export function tokenLabel(n) {
  const v = Number.isFinite(n) && n > 0 ? n : 0;
  if (v < 1000) return String(Math.round(v));
  const k = v / 1000;
  return k < 10 ? `${Math.round(k * 10) / 10}K` : `${Math.round(k)}K`;
}

// "23K / 80K" ("~23K / 80K" while estimated; just "23K" where there is no limit).
export function figuresText(ctx) {
  if (!ctx) return "";
  const total = `${ctx.estimated ? "~" : ""}${tokenLabel(ctx.total)}`;
  return ctx.limit ? `${total} / ${tokenLabel(ctx.limit)}` : total;
}

export function meterText(ctx) {
  return ctx ? `Context ${figuresText(ctx)}` : "";
}

// "12 facts", "31 tools", "1 exchange"; nothing for a part that has no count.
export function partDetail(part) {
  const unit = UNITS[part.key];
  if (!unit || !Number.isFinite(part.count)) return "";
  return plural(part.count, unit[0], unit[1]);
}

// One row per part (its share of the total as a bar), then the total.
export function bars(ctx) {
  const total = ctx.total > 0 ? ctx.total : 0;
  const share = (tokens) => (total ? Math.max(0, Math.min(1, tokens / total)) : 0);
  const rows = ctx.parts.map((p) => ({ key: p.key, label: p.label, detail: partDetail(p), value: tokenLabel(p.tokens),
    share: share(p.tokens) }));
  rows.push({ key: "total", label: "Total", detail: ctx.estimated ? "estimated" : "", value: tokenLabel(ctx.total),
    share: total ? 1 : 0 });
  return rows;
}

export function noteText(ctx) {
  const line = ctx.limit ? `Older messages are summarised at ${tokenLabel(ctx.limit)}.`
    : "Ollama keeps only its latest turns, so there is no limit line.";
  return ctx.estimated ? `${line} These numbers are estimated until Jarvis answers.` : line;
}

// How full the limit is (0 to 1); null when there is none.
export function usedShare(ctx) {
  return ctx.limit > 0 ? Math.max(0, Math.min(1, ctx.total / ctx.limit)) : null;
}
