// The WebSocket to Jarvis: reconnecting with back-off, the phases, the build check and the usage fetch.
// The page never sends on the socket; every action is an HTTP POST.
import { get } from "./api.js";
import { dispatch, dispatchFirst, emit, setPhase } from "./store.js";
import { buildAction, nextRetry } from "./chat-rules.js";

export const RETRY_START_MS = 1000;
export const RETRY_MAX_MS = 10000;

let socket = null;
let retry = RETRY_START_MS;
let timer = null;
let firstBuild = null;
const checks = [];

// check() returns true while it holds something typed that a reload would lose.
export function holdsInput(check) {
  checks.push(check);
}

// Whether anything on the page holds unsaved input (also asked before the page is closed).
export function holdingInput() {
  return checks.some((check) => {
    try {
      return check() === true;
    } catch (err) {
      console.error(err);
      return true; // when in doubt, nothing is thrown away
    }
  });
}

function checkBuild(answer) {
  const { first, act } = buildAction(firstBuild, answer && answer.build, holdingInput);
  firstBuild = first;
  if (act === "stale") emit("stale"); // the shell offers a reload instead
  else if (act === "reload") location.reload();
}

function afterFirstMessage() {
  // Background refreshes: a later connect tries again, so a failure is not worth a notice.
  get("/api/build").then(checkBuild).catch(() => {});
  get("/api/usage").then((answer) => dispatch({ type: "usage", ...answer })).catch(() => {});
}

export function connect() {
  if (socket && socket.readyState <= WebSocket.OPEN) return;
  clearTimeout(timer);
  timer = null;
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  socket = ws;
  let first = true;
  ws.onopen = () => {
    retry = RETRY_START_MS;
  };
  ws.onmessage = (message) => {
    try {
      const event = JSON.parse(message.data);
      if (first) {
        first = false;
        dispatchFirst(event);
        afterFirstMessage();
      } else {
        dispatch(event);
      }
    } catch (err) {
      console.error(err);
    }
  };
  ws.onclose = (event) => {
    if (socket === ws) socket = null;
    dispatch({ type: "closed" });
    setPhase("offline");
    if (event && event.code === 1008) emit("refused"); // the guard refused this device
    clearTimeout(timer);
    timer = setTimeout(connect, retry);
    retry = nextRetry(retry, RETRY_MAX_MS);
  };
}

export function retryNow() {
  retry = RETRY_START_MS;
  connect();
}
