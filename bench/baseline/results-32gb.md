# Results with 32 GB of RAM, 2026-12-29 and 30

One full run on one PC, and a repeat of its last phase with a smaller prompt cache, made as `README.md` here describes. The AI model ran on the graphics card; SolidWorks was open
with one small part the whole time, also in the "model alone" phase, and was not worked in.

- PC: Intel i7-12700KF, 2 x 16 GB DDR5-6000, RTX 4070 Ti SUPER 16 GB (driver 621.40), Windows 11 Pro
- Model: Muse-Glimmer-1.5-30B-UD-Q3_K_XL, llama.cpp build 13559, `--load-mode none`, 128K context, `--cache-ram` left
  at its default of 8 GB
- Simulations on the big cores (`--sim-affinity 0xFFFF`), seeds 1 and 2

| | Model alone | Everything together |
|---|---|---|
| Parts right, seed 1 / seed 2 | 65 / 68 of 70 | 68 / 68 of 70 |
| Typical time for a part, seed 1 / seed 2 | 29 / 26 s | 30 / 30 s |
| Slowest part | 726 s | 823 s |
| Model speed, tokens a second (median) | 41.4 | 40.2 |
| Usual / least free RAM | 15.0 / 14.0 GB | 13.8 / 6.3 GB |
| Most RAM used by the model | 7.5 GB | 7.6 GB |
| Most graphics memory used, of 16.0 GB | 15.3 GB | 15.4 GB |

The difference in parts right is chance, not a gain from running more at once.

| Simulation (nodes) | Typical time alone | Typical time with everything | Started with everything |
|---|---|---|---|
| small (38,000) | 8.5 s | 8.0 s | 72 of 72 |
| medium (172,000) | 60 s | 61 s | 71 of 71 |
| large (263,000) | 93 s | 96 s | 17 of 70, the rest had no room |
| very large (about 383,000) | no room | no room | 0 of 70 |

Every simulation that started gave the right answer (within 5% of beam theory).

## What limits it

The large simulation fitted 17 times in a row, for about the first 53 minutes, and then never again. In that time the
model's RAM grew from about 1.5 GB to 6.4 GB, and it ended near 7.5 GB: llama.cpp keeps earlier prompts in RAM, up to
8 GB by default. So this shortage came from a setting, not from the amount of RAM.

## The same with a 1 GB prompt cache

"Everything together" again on 2026-12-30, with `--cache-ram 1024` as the only changed setting:

| | Default (8 GB) | `--cache-ram 1024` |
|---|---|---|
| Most RAM used by the model | 7.6 GB | 2.6 GB |
| Usual / least free RAM | 13.8 / 6.3 GB | 15.1 / 7.5 GB |
| Large simulation started | 17 of 70 | 45 of 45 |
| Very large simulation started | 0 of 70 | 0 of 45 |
| Parts right, seed 1 / seed 2 | 68 / 68 of 70 | 68 / 68 of 70 |
| Typical time for a part, seed 1 / seed 2 | 30 / 30 s | 30 / 29 s |
| Model speed, tokens a second (median) | 40.2 | 40.8 |

There were fewer rounds because each one now included a large simulation, which takes about 96 s. All 138 simulations
that started gave the right answer.

The setting was also tried once in Jarvis itself: two parts and a strength test in one conversation all worked, and the
model used at most 2.1 GB of RAM.

What this doesn't show: every request here is a new conversation, so the cache could not help much. Going back and forth
between long chats may be slower with a small cache; that has not been measured.

## What 32 GB didn't fit

The very large simulation missed by little even without the model (room for about 377,000 nodes). It was chosen to be out
of reach with 32 GB.

## A fault in this run

A bug in the script stopped 64 small and medium simulations from starting at the beginning of seed 2 (they are "Other"
in the raw report). For about 11 of that seed's 69 minutes no simulation ran beside the model. The table above leaves
those rounds out, with the 64 large and very large checks made in them, all "no room". The script is fixed and has a
test for it.
