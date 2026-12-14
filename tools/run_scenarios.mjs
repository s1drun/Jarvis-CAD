// run_scenarios.mjs - run browser scenarios, each against a fresh demo server. Node 24, built-ins only.
// Usage:  node tools/run_scenarios.mjs [--python <python.exe>] [--port 8799] [name ...]
//   name      a scenario in tools/scenarios/ (with or without .json); default: every one there, in name order
//   --python  the Python that runs tools/page_demo.py (default: .venv\Scripts\python.exe in the current folder,
//             else "python")
//   --port    the demo's port (default 8799; 8765 and 9931 are refused, as the demo and shots.mjs refuse them)
// Each scenario gets its own demo (notes.json and projects.json delete things), started from this checkout with a
// new temporary data folder, and stopped by its process id when the scenario ends (the folder is then removed). Each scenario's output goes to tools/shots/<name>.log; one
// line per scenario says PASS or FAIL with shots.mjs's last line. Exit 0 only if every scenario passed.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SCENARIOS = join(HERE, "scenarios");
const SHOTS = join(HERE, "shots");
const REFUSED_PORTS = { 8765: "the real Jarvis", 9931: "reserved" };
const READY_TIMEOUT_MS = 60000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function quit(message) {
  console.error(message);
  process.exit(2);
}

function parseArgs(argv) {
  const venv = resolve(".venv/Scripts/python.exe");
  const out = { python: existsSync(venv) ? venv : "python", port: 8799, names: [] };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--python" || argv[i] === "--port") {
      if (i + 1 >= argv.length) quit(`${argv[i]} needs a value.`);
      out[argv[i].slice(2)] = argv[++i];
    } else if (argv[i].startsWith("--")) {
      quit(`Unknown option ${argv[i]}. Usage: node tools/run_scenarios.mjs [--python <python.exe>] [--port 8799] [name ...]`);
    } else {
      out.names.push(argv[i].replace(/\.json$/, ""));
    }
  }
  out.port = Number(out.port);
  if (!Number.isInteger(out.port) || out.port < 1024 || out.port > 65535) quit("--port must be a number from 1024 to 65535.");
  if (REFUSED_PORTS[out.port]) quit(`Port ${out.port} is ${REFUSED_PORTS[out.port]}: never used here. Use 8799.`);
  return out;
}

async function listening(port) {
  try {
    await fetch(`http://127.0.0.1:${port}/`, { signal: AbortSignal.timeout(1000) });
    return true;
  } catch {
    return false;
  }
}

function stop(child) {
  if (child && child.pid && child.exitCode === null) {
    spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
  }
}

// Start a demo and resolve once it prints READY; reject if it ends or takes too long.
function startDemo(python, port, data) {
  const child = spawn(python, [join(HERE, "page_demo.py"), "--port", String(port), "--data", data],
    { stdio: ["ignore", "pipe", "pipe"] });
  let said = "";
  const ready = new Promise((res, rej) => {
    const timer = setTimeout(() => rej(new Error(`the demo did not say READY in ${READY_TIMEOUT_MS / 1000} s:\n${said}`)), READY_TIMEOUT_MS);
    const read = (chunk) => {
      said += chunk;
      if (/^READY /m.test(said)) {
        clearTimeout(timer);
        res();
      }
    };
    child.stdout.on("data", read);
    child.stderr.on("data", read);
    child.on("error", (e) => { clearTimeout(timer); rej(e); });
    child.on("exit", (code) => { clearTimeout(timer); rej(new Error(`the demo ended (code ${code}):\n${said}`)); });
  });
  return { child, ready };
}

function runShots(file, port) {
  return new Promise((res) => {
    const child = spawn(process.execPath, [join(HERE, "shots.mjs"), file, "--base", `http://127.0.0.1:${port}`],
      { stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    child.stdout.on("data", (c) => { out += c; });
    child.stderr.on("data", (c) => { out += c; });
    child.on("exit", (code) => res({ code, out }));
  });
}

const ARGS = parseArgs(process.argv.slice(2));
const all = readdirSync(SCENARIOS).filter((f) => f.endsWith(".json")).map((f) => f.slice(0, -5)).sort();
const names = ARGS.names.length ? ARGS.names : all;
for (const name of names) if (!all.includes(name)) quit(`There is no scenario ${name} in ${SCENARIOS}.`);
if (await listening(ARGS.port)) quit(`Something already listens on 127.0.0.1:${ARGS.port}: stop it, or pick another --port.`);
mkdirSync(SHOTS, { recursive: true });

let failures = 0;
let demo = null;
process.on("exit", () => stop(demo && demo.child));
for (const name of names) {
  const data = mkdtempSync(join(tmpdir(), "jarvis_page_demo_run_"));
  demo = startDemo(ARGS.python, ARGS.port, data);
  let result;
  try {
    await demo.ready;
    result = await runShots(join(SCENARIOS, `${name}.json`), ARGS.port);
  } catch (e) {
    result = { code: 2, out: String(e.message || e) };
  } finally {
    stop(demo.child);
    for (let i = 0; i < 50 && await listening(ARGS.port); i++) await sleep(100); // the port is free for the next demo
    for (let i = 0; i < 10; i++) {
      try { rmSync(data, { recursive: true, force: true }); break; } catch { await sleep(300); }
    }
  }
  writeFileSync(join(SHOTS, `${name}.log`), result.out);
  const last = result.out.trim().split(/\r?\n/).at(-1) || "";
  if (result.code !== 0) failures += 1;
  console.log(`${result.code === 0 ? "PASS" : "FAIL"} ${name} (exit ${result.code}): ${last}`);
}
console.log(`${names.length - failures} of ${names.length} scenarios passed.`);
process.exit(failures ? 1 : 0);
