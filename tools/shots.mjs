// shots.mjs - drive headless Chrome through the DevTools Protocol and take screenshots. Node 24, built-ins only.
// Usage:  node tools/shots.mjs <scenario.json> [--base <url>] [--out <folder>]
//   --base  where relative "goto" and "fetch" addresses point (default http://127.0.0.1:8799, the demo server)
//   --out   where relative "shot" names go (default: the "shots" folder beside this file; it is in .gitignore)
// Scenario: { "steps": [ ... ] } with steps such as
//   {"size":[1280,800],"mobile":false,"scale":1}  {"goto":"/#/notes"}  {"wait":ms}  {"waitFor":css,"timeout":5000}
//   {"click":css}  {"type":css,"text":"hi"}  {"key":"Enter"}  {"eval":"js expression"}  {"fetch":"/demo/ready"}
//   {"assert":"js expression","text":"what it checks"}  {"shot":"name.png","full":false}
// "assert" fails the step when the expression (awaited, so it may be async) is not truthy.
// A refusal the scenario causes on purpose is declared, so the run still ends clean:
//   {"expect_fail":"/api/reminders/timer","status":400}  a step: the next failed request whose address contains this
//                                                        (with that status, if given) is expected; put it before
//                                                        the step that causes it. One that never comes is reported.
//   "allow": ["/api/memories/add"]                       at the top of the scenario: every failure of these is expected
// Prints one JSON line per step, then {"console_errors","exceptions","failed_requests","expected_failures",
// "unmet_expect_fail"}.
// Exit 0 only if every step worked and nothing unexpected was collected; 1 if a step failed or a console error, an
// exception, an unexpected failed request or an unmet expect_fail was collected; 2 if it could not start.
import { spawn, spawnSync } from "node:child_process";
import { readFileSync, existsSync, mkdtempSync, rmSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname, isAbsolute, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** Which failed requests a scenario expects: `allow` (substrings, any number of times) and armed one-shot steps. */
export function makeExpectations(allow = []) {
  const armed = [];
  return {
    arm(part, status) { armed.push({ part, status: status ?? null }); },
    /** True when a failure of `url` (an HTTP `status`, or null for a network error) was expected; it is used up. */
    take(url, status) {
      const i = armed.findIndex((a) => url.includes(a.part) && (a.status === null || a.status === status));
      if (i >= 0) { armed.splice(i, 1); return true; }
      return allow.some((part) => url.includes(part));
    },
    unmet() { return armed.map((a) => (a.status === null ? a.part : `${a.status} ${a.part}`)); },
  };
}

/** The exit code: 1 when a step failed or anything unexpected was collected, else 0. */
export function exitCode(report, stepFailed) {
  const dirty = ["console_errors", "exceptions", "failed_requests", "unmet_expect_fail"]
    .some((key) => (report[key] || []).length > 0);
  return stepFailed || dirty ? 1 : 0;
}

const REFUSED_PORTS = { 8765: "the real Jarvis", 9931: "reserved" };
const DEFAULT_BASE = "http://127.0.0.1:8799";

function quit(message) {
  console.error(message);
  process.exit(2);
}

function chromePath() {
  const roots = [process.env["ProgramFiles"], process.env["ProgramFiles(x86)"], process.env["LOCALAPPDATA"],
    "C:/Program Files", "C:/Program Files (x86)"].filter(Boolean);
  for (const root of roots) {
    const found = join(root, "Google/Chrome/Application/chrome.exe");
    if (existsSync(found)) return found;
  }
  return null;
}

function parseArgs(argv) {
  const out = { scenario: null, base: DEFAULT_BASE, out: join(dirname(fileURLToPath(import.meta.url)), "shots") };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--base" || argv[i] === "--out") {
      if (i + 1 >= argv.length) quit(`${argv[i]} needs a value.`);
      out[argv[i].slice(2)] = argv[++i];
    } else if (argv[i].startsWith("--")) {
      quit(`Unknown option ${argv[i]}. Usage: node tools/shots.mjs <scenario.json> [--base <url>] [--out <folder>]`);
    } else if (out.scenario === null) {
      out.scenario = argv[i];
    } else {
      quit(`Unexpected argument ${argv[i]}. Usage: node tools/shots.mjs <scenario.json> [--base <url>] [--out <folder>]`);
    }
  }
  if (!out.scenario) quit("Usage: node tools/shots.mjs <scenario.json> [--base <url>] [--out <folder>]");
  let url;
  try { url = new URL(out.base); } catch { quit(`--base ${out.base} is not an address (try ${DEFAULT_BASE}).`); }
  const port = Number(url.port || (url.protocol === "https:" ? 443 : 80));
  if (REFUSED_PORTS[port]) quit(`Port ${port} is ${REFUSED_PORTS[port]}: shots.mjs never uses it. Use the demo server (${DEFAULT_BASE}).`);
  out.base = url.origin;
  return out;
}

let ARGS, CHROME, scenario, profile, expected;  // set by main(): importing this file runs nothing
const joinBase = (u) => new URL(u, ARGS.base + "/").href;
const shotPath = (p) => (isAbsolute(p) ? p : resolve(ARGS.out, p));
const PHONE_UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let chrome = null, ws = null, nextId = 1, failed = false;
const pending = new Map();
const report = { console_errors: [], exceptions: [], failed_requests: [], expected_failures: [], unmet_expect_fail: [] };
const reqUrls = new Map();

function cleanup() {
  try { ws?.close(); } catch {}
  if (chrome?.pid) spawnSync("taskkill", ["/PID", String(chrome.pid), "/T", "/F"], { stdio: "ignore" });
  for (let i = 0; i < 10 && profile; i++) {
    try { rmSync(profile, { recursive: true, force: true }); break; } catch { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 300); }
  }
}

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}

function onMessage(ev) {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id);
    m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result);
    return;
  }
  const p = m.params || {};
  if (m.method === "Runtime.consoleAPICalled" && p.type === "error")
    report.console_errors.push(p.args.map((a) => a.value ?? a.description ?? "").join(" "));
  else if (m.method === "Runtime.exceptionThrown")
    report.exceptions.push(p.exceptionDetails?.exception?.description || p.exceptionDetails?.text || "exception");
  else if (m.method === "Network.requestWillBeSent") reqUrls.set(p.requestId, p.request.url);
  else if (m.method === "Network.responseReceived" && p.response.status >= 400)
    failedRequest(p.response.url, p.response.status, `${p.response.status} ${p.response.url}`);
  else if (m.method === "Network.loadingFailed" && !p.canceled) {
    const url = reqUrls.get(p.requestId) || String(p.requestId);
    failedRequest(url, null, `failed ${url}: ${p.errorText}`);
  }
}

function failedRequest(url, status, line) {
  (expected.take(url, status) ? report.expected_failures : report.failed_requests).push(line);
}

async function evalJs(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}

const VISIBLE = `(sel)=>{for(const e of document.querySelectorAll(sel)){const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  if(r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&s.opacity!=='0')return e;}return null;}`;

async function centre(sel) {
  const r = await evalJs(`(()=>{const e=(${VISIBLE})(${JSON.stringify(sel)}); if(!e) return null;
    e.scrollIntoView({block:'center',inline:'center'}); const b=e.getBoundingClientRect(); return {x:b.x+b.width/2,y:b.y+b.height/2};})()`);
  if (!r) throw new Error("no visible element for " + sel);
  return r;
}

const KEYS = { Enter: [13, "\r"], Escape: [27], Tab: [9], Backspace: [8], ArrowDown: [40], ArrowUp: [38], ArrowLeft: [37], ArrowRight: [39], " ": [32, " "] };

async function step(s) {
  if (s.size) {
    const [w, h] = s.size;
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: s.scale || 1, mobile: !!s.mobile });
    await send("Emulation.setTouchEmulationEnabled", { enabled: !!s.mobile });
    await send("Emulation.setUserAgentOverride", { userAgent: s.mobile ? PHONE_UA : "" });
    return `${w}x${h} mobile=${!!s.mobile} scale=${s.scale || 1}`;
  }
  if ("goto" in s) {
    const loaded = new Promise((res) => { const h = (ev) => { if (JSON.parse(ev.data).method === "Page.loadEventFired") { ws.removeEventListener("message", h); res(); } }; ws.addEventListener("message", h); });
    const url = joinBase(s.goto);
    const nav = await send("Page.navigate", { url });
    if (nav.errorText) throw new Error(nav.errorText);
    if (!nav.loaderId) return url; // same-document (hash only) navigation: no load event will come
    await Promise.race([loaded, sleep(15000)]);
    return url;
  }
  if ("wait" in s) { await sleep(s.wait); return `${s.wait}ms`; }
  if ("waitFor" in s) {
    const end = Date.now() + (s.timeout || 5000);
    while (Date.now() < end) {
      if (await evalJs(`!!(${VISIBLE})(${JSON.stringify(s.waitFor)})`)) return s.waitFor;
      await sleep(100);
    }
    throw new Error("timeout waiting for visible " + s.waitFor);
  }
  if ("click" in s) {
    const { x, y } = await centre(s.click);
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
    await send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
    return `${s.click} at ${Math.round(x)},${Math.round(y)}`;
  }
  if ("type" in s) {
    await evalJs(`(${VISIBLE})(${JSON.stringify(s.type)}).focus()`);
    await send("Input.insertText", { text: s.text });
    return `${s.type} <- ${s.text}`;
  }
  if ("key" in s) {
    const [code, text] = KEYS[s.key] || [s.key.length === 1 ? s.key.toUpperCase().charCodeAt(0) : 0, s.key.length === 1 ? s.key : undefined];
    const base = { key: s.key, code: s.key, windowsVirtualKeyCode: code, nativeVirtualKeyCode: code };
    await send("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", ...base, text });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...base });
    return s.key;
  }
  if ("expect_fail" in s) { expected.arm(s.expect_fail, s.status); return `expecting a failed ${s.status || "request"} for ${s.expect_fail}`; }
  if ("eval" in s) return await evalJs(s.eval);
  if ("assert" in s) {
    const value = await evalJs(s.assert);
    if (!value) throw new Error(`assert failed: ${s.text || s.assert}`);
    return s.text || "ok";
  }
  if ("fetch" in s) { const r = await fetch(joinBase(s.fetch)); const t = (await r.text()).slice(0, 200); if (!r.ok) throw new Error(`HTTP ${r.status} ${t}`); return t; }
  if ("shot" in s) {
    const p = { format: "png", captureBeyondViewport: !!s.full };
    if (s.full) {
      const m = await send("Page.getLayoutMetrics");
      const c = m.cssContentSize || m.contentSize;
      p.clip = { x: 0, y: 0, width: c.width, height: c.height, scale: 1 };
    }
    const r = await send("Page.captureScreenshot", p);
    const file = shotPath(s.shot);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, Buffer.from(r.data, "base64"));
    return file;
  }
  throw new Error("unknown step " + JSON.stringify(s));
}

async function main() {
ARGS = parseArgs(process.argv.slice(2));
CHROME = chromePath();
if (!CHROME) quit("Chrome was not found in Program Files, Program Files (x86) or %LOCALAPPDATA%: install Google Chrome to take screenshots.");
try { scenario = JSON.parse(readFileSync(ARGS.scenario, "utf8")); } catch (e) { quit(`Cannot read the scenario ${ARGS.scenario}: ${e.message}`); }
if (scenario.allow !== undefined && !(Array.isArray(scenario.allow) && scenario.allow.every((a) => typeof a === "string")))
  quit(`"allow" in ${ARGS.scenario} must be a list of address parts.`);
expected = makeExpectations(scenario.allow || []);
profile = mkdtempSync(join(tmpdir(), "shots-chrome-"));
process.on("exit", cleanup);
try {
  chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
    "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
  const portFile = join(profile, "DevToolsActivePort");
  for (let i = 0; i < 100 && !existsSync(portFile); i++) await sleep(100);
  if (!existsSync(portFile)) throw new Error("Chrome did not start (no DevToolsActivePort)");
  const port = readFileSync(portFile, "utf8").split(/\r?\n/)[0].trim();
  let target = null;
  for (let i = 0; i < 50 && !target; i++) {
    try { target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page"); } catch {}
    if (!target) await sleep(100);
  }
  if (!target) throw new Error("no page target");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error("websocket failed")); });
  ws.addEventListener("message", onMessage);
  for (const d of ["Page", "Runtime", "Network"]) await send(d + ".enable");
  for (const [i, s] of (scenario.steps || []).entries()) {
    try {
      const out = await step(s);
      console.log(JSON.stringify({ step: i, ok: true, ...s, result: out }));
    } catch (e) {
      failed = true;
      console.log(JSON.stringify({ step: i, ok: false, ...s, err: String(e.message || e) }));
    }
  }
} catch (e) {
  failed = true;
  console.log(JSON.stringify({ ok: false, err: String(e.message || e) }));
}
await sleep(300);  // a response to the last step may still be on its way
report.unmet_expect_fail = expected.unmet();
console.log(JSON.stringify(report));
cleanup();
process.exit(exitCode(report, failed));
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
