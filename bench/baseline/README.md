# The RAM baseline

This measures how Jarvis-CAD's local route runs on one PC: memory, speed and pass rate, first with the AI model alone
and then with the model, a CAD program and simulations running together. Run it once with the RAM the PC has, change
only the RAM, and run it again the same way.

## What it does

| Phase | What runs |
|---|---|
| before | Nothing from Jarvis: what Windows and open programs use |
| simulation alone | The simulations below, without the AI model |
| model alone | The 70 requests, once per seed |
| everything | The same 70 requests, with the CAD program open and the simulations repeating beside them |

- **The requests** are the 70 in `full_eval_holdout.json`, checked by measuring each part, as in the other tests here.
- **The simulations** bend one steel bar at four mesh sizes: small (38,000 nodes), medium (172,000), large (263,000) and
  very large (about 383,000, worked out, not yet measured). Each answer is compared with beam theory. By Jarvis's rule
  the very large one needs about 22 GB of free RAM, so it was chosen to be out of reach with 32 GB. For this simple
  bar the finer meshes give almost the same answer: they show what fits, not that every part needs them.
- **No room in RAM:** a simulation starts only when Jarvis's own rule says the free RAM allows it, so the PC is never
  pushed into running out. A simulation that doesn't fit is counted, and that count is a result: it is what more RAM
  should change.
- **Memory** is logged every second to `memory.csv`.

## Not in the repository yet

You can't repeat this from a fresh download today. The list of the 70 requests (`full_eval_holdout.json` and the
requests file it names) isn't here yet, nor are two options of `run_bench.py` that this script uses (`--think-budget`
and `--reasoning-effort`).

## Before a run

1. Restart the PC. Close browsers, games and Jarvis, and stop Windows Update for the night.
2. Open SolidWorks with the same part each time and leave it alone. Without SolidWorks, use `--cad freecad`: the script
   opens the FreeCAD window itself.
3. Run this from the repository's folder, with your own paths:

```powershell
.venv\Scripts\python bench\baseline\run_baseline.py --server C:\llama\llama-server.exe --model C:\models\Muse-Glimmer-1.5-30B-UD-Q3_K_XL.gguf --freecad C:\FreeCAD\bin\freecadcmd.exe
```

On a processor with big and small cores, Windows may put the simulations on the small ones only. `--sim-affinity`
picks the cores: `0xFFFF` is the first 16 logical processors, the big cores of an i7-12700KF.

`--cache-ram 1024` limits llama.cpp's cache of earlier prompts to 1 GB. `--everything-only` leaves out the two "alone"
phases, for repeating only the last one with another setting.

The results are in `bench\out\baseline-<time>\BASELINE.md`, with every number in `baseline.json`. Add `--only` and a
few request ids for a short trial; its report says that it is one.

## Comparing two runs fairly

- Keep the same model file, llama.cpp build, settings, CAD program, part, seeds and `--sim-affinity`. The report lists
  them.
- Note the RAM's speed as well as its size: both can change with a new kit.
- **Report `--load-mode mmap` separately.** It is llama.cpp's usual setting. On the first PC it kept about 14 GB of the
  model in RAM although the graphics card held all of it, and simulations had no room. `--load-mode none`, used here,
  brought that down to about 1.5 GB just after the start. Comparing a new kit against the wasteful setting would make extra RAM look more
  useful than it is.
- **Keep `--cache-ram` the same, and report the default separately.** llama.cpp keeps earlier prompts in RAM, up to 8 GB
  by default. With the default the model grew from about 1.5 GB to 7.6 GB and the large simulation stopped fitting after
  about 53 minutes; with `--cache-ram 1024` it always fitted (`results-32gb.md`). Comparing a new kit against the default
  only would make extra RAM look more useful than it is.
- The AI's answers vary from run to run, so a difference of a few requests out of 70 means nothing by itself.
- These settings are not the ones of the 2026-12-20 test (32K context there, 128K here, and another llama.cpp build), so
  the pass rates need not match exactly.
