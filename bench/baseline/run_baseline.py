"""Measure Jarvis-CAD's local route on this PC: memory, speed and pass rate, alone and with everything running.

See bench/baseline/README.md. Starts and stops only the programs it starts itself. Writes to bench/out/baseline-<time>.
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import hashlib
import itertools
import json
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH, ROOT = HERE.parent, HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src")]

import memlog  # noqa: E402
from jarvis.sim import freecad, memory  # noqa: E402
from jarvis.sim.fc_pure import JobSpec, write_job  # noqa: E402

PORT = 8091
# The README's settings for Muse; {load} is --load-mode's value.
SERVER_ARGS = ("--load-mode {load} -ngl 99 -fa on -ctk q8_0 -ctv q8_0 --temp 1.0 --top-p 0.95 --top-k 64 --min-p 0.0 "
               "--parallel 1 -c 131072")
# The same bar at four mesh sizes (mm: nodes). The first three were measured on 2026-12-29; "very large" is worked out
# from their growth (nodes grow as 1/mm^2.32) and stays under Jarvis's own 400,000 limit. A size is run only when
# Jarvis's own rule says the free memory allows it, and counted as "no room" otherwise.
SIZES = {"small": (2.0, 37_684), "medium": (1.2, 172_241), "large": (1.0, 262_857), "very large": (0.85, 383_000)}
STEEL = {"name": "steel", "e_mpa": 210000.0, "nu": 0.3, "density_kg_m3": 7850.0, "alpha_per_k": 12e-6,
         "k_w_mk": 50.0, "cp_j_kgk": 470.0}
BEND_MM = 0.762  # beam theory for the bar: F L^3 / 3 E I


def powershell(command: str) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


def machine(server: Path, model: Path) -> dict:
    """What this PC is, with nothing personal in it (no user, PC or folder names)."""
    ram = json.loads(powershell("@(Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,ConfiguredClockSpeed,"
                                "SMBIOSMemoryType) | ConvertTo-Json -Compress") or "[]")
    ram = ram if isinstance(ram, list) else [ram]
    version = subprocess.run([str(server), "--version"], capture_output=True, text=True)
    build = re.search(r"build (\d+)", version.stdout + version.stderr)
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                         capture_output=True, text=True).stdout.strip()
    return {"processor": powershell("(Get-CimInstance Win32_Processor).Name"),
            "windows": powershell("$o=Get-CimInstance Win32_OperatingSystem; $o.Caption + ' ' + $o.Version"),
            "ram": [{"gb": r["Capacity"] / 2 ** 30, "mt_s": r["ConfiguredClockSpeed"],
                     "type": {26: "DDR4", 34: "DDR5"}.get(r["SMBIOSMemoryType"], r["SMBIOSMemoryType"])} for r in ram],
            "graphics": gpu, "llama_cpp_build": build.group(1) if build else None,
            "model_file": model.name, "model_bytes": model.stat().st_size}


def healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def server_args(load: str, cache_mb: int | None = None) -> str:
    return SERVER_ARGS.format(load=load) + (f" --cache-ram {cache_mb}" if cache_mb is not None else "")


class Server:
    def __init__(self, exe: Path, model: Path, settings: str, log: Path):
        self.args = settings.split()
        self.cmd = [str(exe), "-m", str(model), *self.args, "--host", "127.0.0.1", "--port", str(PORT)]
        self.log, self.load_s = log, None

    def __enter__(self) -> "Server":
        if any(name == "llama-server.exe" for _, name in memlog.processes()):
            raise SystemExit("A llama-server is already running (Jarvis in local mode?). Close it first.")
        t0 = time.monotonic()
        self._log = open(self.log, "wb")
        self.proc = subprocess.Popen(self.cmd, stdout=self._log, stderr=self._log, creationflags=0x08000000)
        while not healthy(f"http://127.0.0.1:{PORT}"):
            if self.proc.poll() is not None or time.monotonic() - t0 > 300:
                self.__exit__()
                raise SystemExit(f"The AI model didn't start; see {self.log}")
            time.sleep(1)
        self.load_s = time.monotonic() - t0
        return self

    def __exit__(self, *exc) -> None:
        self.proc.kill()
        self.proc.wait(20)
        self._log.close()


def token_speeds(log: Path) -> list[float]:
    """Tokens a second for each reply, from llama-server's own timing lines (the prompt lines left out)."""
    text = log.read_text(encoding="utf-8", errors="replace")
    return [float(x) for x in re.findall(r"\|\s+eval time =.*?([\d.]+) tokens per second", text)]


def simulate(job_dir: Path, cmd: Path, size: str, affinity: int, stop: threading.Event | None = None) -> dict:
    mesh_mm, nodes = SIZES[size]
    free = memory.free_ram_gb()
    room = memory.node_cap(free)
    out = {"size": size, "free_before_gb": round(free, 2), "node_cap": room}
    if room < nodes:
        return {**out, "status": "no room"}
    job_dir.mkdir(parents=True)
    shutil.copyfile(ROOT / "tests" / "data" / "sim" / "beam_200x20x10.step", job_dir / "part.step")

    def face(name: str) -> dict:
        return {"face": name, "near": None, "hole_d": None}

    load = {**face("right"), "force_n": 100.0, "direction": "down", "pressure_mpa": None, "temp_c": None, "heat_w": None}
    write_job(job_dir, JobSpec(analysis="static", step="part.step", frame="sw", material=STEEL, supports=[face("left")],
                               loads=[load], film=None, free_hold=False, mesh_mm=mesh_mm, picture=None, gap_face=None,
                               part_name="beam", probes=[], body=None))

    def popen(*a, **k):
        p = subprocess.Popen(*a, **k)
        if affinity:  # its solver inherits this
            ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(int(p._handle)), ctypes.c_size_t(affinity))
        return p

    t0 = time.monotonic()
    r = freecad.run_job(job_dir, cmd=cmd, timeout_s=900, stop=stop, popen=popen)
    out["seconds"] = round(time.monotonic() - t0, 1)
    if not r.get("ok"):
        return {**out, "status": r.get("error") or "failed"}
    right = abs(r["max_disp_mm"] - BEND_MM) <= 0.05 * BEND_MM
    return {**out, "status": "ok" if right else "wrong answer", "nodes": r["nodes"], "bend_mm": r["max_disp_mm"]}


class SimLoop:
    """The sizes one after another, over and over, until the requests are done."""

    _folder_no = itertools.count(1)  # shared by all seeds: a folder name is never used twice

    def __init__(self, folder: Path, cmd: Path, affinity: int, results: list, phase: str):
        self.folder, self.cmd, self.affinity, self.results, self.phase = folder, cmd, affinity, results, phase
        self.stop = threading.Event()

    def _run(self) -> None:
        n = 0
        while not self.stop.is_set():
            size = list(SIZES)[n % len(SIZES)]
            n += 1
            try:
                r = simulate(self.folder / f"{self.phase}-{next(self._folder_no):03d}", self.cmd, size, self.affinity, self.stop)
            except Exception as e:  # noqa: BLE001 - one broken test must not end the night
                r = {"size": size, "status": f"error: {type(e).__name__}"}
            if r["status"] != "stopped":
                self.results.append({"phase": self.phase, **r})
            self.stop.wait(5)

    def __enter__(self) -> "SimLoop":
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop.set()
        self._thread.join(60)


def bench(out: Path, phase: str, seed: int, ids: list[str], requests: Path) -> dict:
    folder = out / f"{phase}-seed{seed}"
    # as the 2026-12-20 night run: medium effort, thinking capped at 8192 tokens as in Jarvis
    cmd = [sys.executable, str(BENCH / "run_bench.py"), "--url", f"http://127.0.0.1:{PORT}", "--label", "model",
           "--style", "full", "--requests", str(requests), "--max-tokens", "12288", "--think-budget", "8192",
           "--reasoning-effort", "medium", "--seed", str(seed), "--no-render", "--out", str(folder), "--only", *ids]
    folder.mkdir()
    with open(folder / "bench.log", "w", encoding="utf-8") as log:
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True, creationflags=0x08000000)
    data = json.loads(next(folder.glob("*/results.json")).read_text(encoding="utf-8"))
    times = [r["seconds"] for r in data["results"]]
    return {"phase": phase, "seed": seed, "passed": data["summary"]["passed"], "of": data["summary"]["n"],
            "failed": [r["id"] for r in data["results"] if not r["passed"]],
            "median_s": round(statistics.median(times), 1), "slowest_s": round(max(times), 1),
            "total_min": round(sum(times) / 60, 1)}


def report(d: dict) -> str:
    m = d["machine"]
    lines = [f"# Baseline: {sum(r['gb'] for r in m['ram']):.0f} GB of RAM", "",
             f"Started {d['started']}. {'Finished.' if d.get('finished') else 'NOT FINISHED.'}"
             + (" A short trial, not a result." if d["trial"] else ""), "",
             f"- Processor: {m['processor']}", f"- RAM: " + ", ".join(f"{r['gb']:.0f} GB {r['type']} at {r['mt_s']} MT/s"
                                                                     for r in m["ram"]),
             f"- Graphics: {m['graphics']}", f"- System: {m['windows']}",
             f"- Model: {m['model_file']}, llama.cpp build {m['llama_cpp_build']}",
             f"- Settings: `{d['server_args']}`", f"- CAD program in the 'everything' phase: {d['cad'] or 'none'}", "",
             "## Memory", "",
             "| Phase | Least RAM free (GB) | Usual RAM free (GB) | Most graphics memory (MB) | Model's RAM (GB) | "
             "CAD program (GB) | Simulation (GB) |", "|---|---|---|---|---|---|---|"]
    for name, p in d["memory"].items():
        cad = max(p.get("max_solidworks_ws_gb", 0), p.get("max_freecad_window_ws_gb", 0))
        lines.append(f"| {name} | {p['min_ram_free_gb']:.1f} | {p['median_ram_free_gb']:.1f} | "
                     f"{p.get('max_vram_used_mb', '?')} | {p.get('max_llama_ws_gb', 0):.1f} | {cad:.1f} | "
                     f"{p.get('max_simulation_ws_gb', 0):.1f} |")
    lines += ["", "## Making parts", "", "| Phase | Seed | Passed | Typical time (s) | Slowest (s) | Failed |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {b['phase']} | {b['seed']} | {b['passed']} of {b['of']} | {b['median_s']} | {b['slowest_s']} | "
              f"{', '.join(b['failed']) or 'none'} |" for b in d["bench"]]
    lines += ["", "Model speed, tokens a second (median): "
              + (", ".join(f"{k}: {v}" for k, v in d["tokens_per_s"].items()) or "not measured"),
              "", "## Simulations", "", "| Phase | Size | Finished right | No room in RAM | Other | Typical time (s) |",
              "|---|---|---|---|---|---|"]
    for phase in dict.fromkeys(s["phase"] for s in d["simulations"]):
        for size in SIZES:
            runs = [s for s in d["simulations"] if (s["phase"], s["size"]) == (phase, size)]
            ok = [s["seconds"] for s in runs if s["status"] == "ok"]
            none = sum(s["status"] == "no room" for s in runs)
            if runs:
                lines.append(f"| {phase} | {size} | {len(ok)} of {len(runs)} | {none} | {len(runs) - len(ok) - none} | "
                             f"{statistics.median(ok) if ok else '-'} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--server", type=Path, required=True, help="llama-server.exe")
    ap.add_argument("--model", type=Path, required=True, help="the model's .gguf file")
    ap.add_argument("--freecad", type=Path, required=True, help="freecadcmd.exe")
    ap.add_argument("--cad", choices=["solidworks", "freecad", "none"], default="solidworks",
                    help="solidworks: open it yourself first, with a part; freecad: its window is opened for you")
    ap.add_argument("--holdout", type=Path, default=BENCH / "full_eval_holdout.json", help="the list of request ids")
    ap.add_argument("--only", nargs="*", help="only these ids: a trial")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    ap.add_argument("--load-mode", default="none", choices=["none", "mmap"])
    ap.add_argument("--cache-ram", type=int, help="limit in MB for llama.cpp's cache of earlier prompts (its default: 8192)")
    ap.add_argument("--everything-only", action="store_true", help="leave out the two 'alone' phases")
    ap.add_argument("--sim-affinity", type=lambda s: int(s, 0), default=0,
                    help="processors for the simulation as a bit mask, e.g. 0xFFFF; keep it the same in every run")
    args = ap.parse_args(argv)
    for p in (args.server, args.model, args.freecad, args.holdout):
        if not p.exists():
            ap.error(f"not found: {p}")
    if args.cad == "solidworks" and not any(n == "sldworks.exe" for _, n in memlog.processes()):
        ap.error("SolidWorks isn't running: open it with a part first, or use --cad freecad")
    hold = json.loads(args.holdout.read_text(encoding="utf-8"))
    ids = [i for i in hold["ids"] if not args.only or i in args.only]
    requests = args.holdout.parent / hold["requests"]
    out = BENCH / "out" / f"baseline-{dt.datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # the PC stays awake while this runs
    d = {"started": f"{dt.datetime.now():%Y-%m-%d %H:%M}", "finished": False, "trial": bool(args.only),
         "machine": machine(args.server, args.model), "server_args": server_args(args.load_mode, args.cache_ram),
         "sim_affinity": hex(args.sim_affinity), "cad": args.cad if args.cad != "none" else None,
         "load_s": {}, "bench": [], "simulations": [], "tokens_per_s": {}, "memory": {}}

    def save() -> None:
        d["memory"] = memlog.summarise(log.rows)
        (out / "baseline.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
        (out / "BASELINE.md").write_text(report(d), encoding="utf-8")

    cad = None
    print(f"baseline -> {out}", flush=True)
    with memlog.Logger(out / "memory.csv") as log:
        try:
            log.phase = "before"
            time.sleep(10 if args.only else 60)
            log.phase = "simulation alone"
            for size in [] if args.everything_only else ["small", "medium"] if args.only else [*SIZES, *SIZES]:
                r = simulate(out / "sim" / f"alone-{len(d['simulations'])}", args.freecad, size, args.sim_affinity)
                d["simulations"].append({"phase": log.phase, **r})
                print(log.phase, r, flush=True)
            for phase, busy in (("model alone", False), ("everything", True)):
                if args.everything_only and not busy:
                    continue
                log.phase = f"starting the model ({phase})"
                server_log = out / f"server-{phase.split()[0]}.log"
                with Server(args.server, args.model, d["server_args"], server_log) as server:
                    d["load_s"][phase] = round(server.load_s, 1)
                    if busy and args.cad == "freecad":
                        cad = subprocess.Popen([str(args.freecad.with_name("freecad.exe")),
                                                str(ROOT / "tests" / "data" / "sim" / "bracket_L.step")])
                        time.sleep(20)
                    log.phase = phase
                    for seed in args.seeds:
                        if busy:
                            with SimLoop(out / "sim", args.freecad, args.sim_affinity, d["simulations"], phase):
                                b = bench(out, phase.split()[0], seed, ids, requests)
                        else:
                            b = bench(out, phase.split()[0], seed, ids, requests)
                        d["bench"].append({**b, "phase": phase})
                        print(phase, b, flush=True)
                        save()
                speeds = token_speeds(server_log)
                if speeds:
                    d["tokens_per_s"][phase] = round(statistics.median(speeds), 1)
            d["finished"] = True
        finally:
            if cad is not None and cad.poll() is None:
                cad.kill()
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            save()
    print(f"done: {out / 'BASELINE.md'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
