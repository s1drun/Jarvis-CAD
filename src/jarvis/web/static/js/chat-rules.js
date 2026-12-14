// The chat's small decisions as pure functions (no document, no socket, no timers), so Node can test them.
// chat-composer.js, chat.js and connection.js call these; what they do with the answer stays in those files.
import { canStop } from "./store.js";

// The composer's round button: Stop while Jarvis thinks or speaks and nothing is typed or attached, else Send.
export function sendMode(s, text, hasPicture) {
  return canStop(s) && String(text ?? "").trim() === "" && !hasPicture ? "stop" : "send";
}

// A failed send puts the text and the picture back, but never over something typed or attached since.
export function restoreAfterFailure(boxNow, pictureNow, text, picture) {
  return { text: boxNow ? null : text, picture: !pictureNow && picture ? picture : null };
}

// The wait before the next reconnect: doubled each time (1, 2, 4, 8 s), never above `max` (10 s).
export function nextRetry(ms, max) {
  return Math.min(ms * 2, max);
}

// A build answer: the first one is remembered; a different one later reloads the page, or only offers a reload
// ("stale") while something typed would be lost. `holding` is asked only then.
export function buildAction(first, build, holding) {
  if (typeof build !== "string" || !build) return { first, act: "keep" };
  if (first === null) return { first: build, act: "keep" };
  if (build === first) return { first, act: "keep" };
  return { first, act: holding() ? "stale" : "reload" };
}

// Where "the end" of the conversation is: its bottom, or its top while it is empty (the greeting reads from there).
export function scrollEnd(rowCount, scrollHeight) {
  return rowCount === 0 ? 0 : scrollHeight;
}

// After a Stop, once Jarvis is quiet: whether the question `asked` is still the last item, with no reply under it.
export function leftUnanswered(order, asked) {
  return asked !== null && asked !== undefined && order.length > 0 && order[order.length - 1] === asked;
}
