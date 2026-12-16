# Night of 2026-12-17: which local model writes CadQuery best

Bench: the 30 requests in `bench/requests.json`, one script per request, up to 3 repair rounds, sizes and holes
checked in code. Full table: `COMPARE.md`. Pictures: `contact_sheet.png` in each run's folder (green = pass).

## Results

| model | prompt | all /30 | simple /12 (target 10) | honest no /3 (target 3) | first try | slowest | over 3 min |
|---|---|---|---|---|---|---|---|
| **Qwen4-35B-A3B** (Jarvis's model), thinking on, run 1 | full | **30** | 12 | 3 | 25 | 395 s | 2 (F04 191 s, H03 395 s) |
| same, run 2 | full | **30** | 12 | 3 | 28 | 249 s | 1 (H03) |
| Qwen4-35B-A3B, thinking off, run 1 | full | 26 | 12 | 3 | 22 | 124 s | 0 |
| same, run 2 | full | 27 | 12 | 3 | 20 | 138 s | 0 |
| yuvit Qwen2.5-Coder-7B CadQuery tune | full | 7 | 3 | 3 | 7 | 17 s | 0 |
| same | its own (model card) | 5 | 4 | 0 | 5 | 154 s | 0 |
| CAD-Coder 7B (Q8_0) | its own (repo's) | 0 | 0 | 0 | 0 | 14 s | 0 |
| same | full | 0 | 0 | 0 | 0 | 0 s | 0 |

All targets from PLAN.md are met by Qwen4 with thinking on, except the 3-minute limit: the drawer handle (H03)
took 4-7 minutes in both runs (3 repair rounds the first time), and the phone stand once took 191 s.
Thinking off is 2-3 times faster and never went over 3 minutes, but it misses 3-4 parts (U bracket, cable clip,
phone stand or drawer handle).

By eye the 30 passing parts look like what was asked for (contact sheets). The checks are loose on the harder
parts (hull, funnel, vase), so "pass" there means right size, one solid and hollow where asked, not a pretty shape.

## The two 7B CAD models

- **yuvit 7B**: with its own prompt about one script in four does not run, most of the rest have wrong sizes or missing holes, and
  with the full prompt it says "can't" to 10 buildable parts. It is trained on short template phrasings; plain
  requests like these are outside it.
- **CAD-Coder**: with its own prompt it thinks, then writes a script on the first turn, but every one was wrong
  (for example one 10 mm hole instead of four 5 mm ones). In any other prompt, and in repair rounds, it writes
  "```" and stops: the model itself puts 98.5 % on end-of-turn after the code fence (checked token by token;
  the chat template and the GGUF are fine). It only works as its own single-turn tool, on Text2CAD-style
  descriptions in normalised units, which is not how Jarvis talks.

## Recommendation

1. **Keep Qwen4-35B-A3B and build Route 2 (one script, repair rounds, size checks) into Jarvis with this
   prompt.** It met the targets twice in a row; the 7B CAD fine-tunes are far behind (0-7 of 30).
2. **Don't spend the Colab units on a 7B or 14B fine-tune now.** Nothing here suggests a small tuned model would
   reach what the current model already does, and the two that exist score 0 and 7.
3. The open problems are **speed** (thinking time on the few hard parts) and **a harder test**: this set is
   small, and some worked examples in the prompt are close to the test parts (a flange, a tray, a bracket, a
   lamp shade, a loft). Next step: 50-100 new requests phrased the way you speak, none close to the examples.
4. If a fine-tune is still wanted later, the best data comes from this bench itself: Qwen4's scripts that pass
   the checks. The sensible target is then a LoRA on Qwen4-35B-A3B itself, to make it think shorter, or
   distilling into Qwen2.5-Coder-14B only if Jarvis needs the GPU memory back. Check first that the training
   tools support Qwen4's MoE layout.

## How the night ran

00:29-01:15 all three models, 01:16-01:37 Qwen4 again to see how stable the result is. Each model ran on its own
llama-server on port 8091, started and stopped by `bench/night_run.ps1`; Jarvis's server was not running and was
not touched. The GPU was free again at the end.
