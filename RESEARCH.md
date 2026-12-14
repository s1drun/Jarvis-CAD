# Research: a local model turning short requests into CAD parts

Gathered 2026-12-14 (about 30 searches and page reads). [S] = measured in the source, [I] = inference.

## Benchmarks and papers

**Text2CAD-Bench** (arXiv 2605.18430, May 2026), https://arxiv.org/html/2605.18430v1
- Text to CadQuery 2.4, up to 3 retries with the error fed back; 600 prompts in 4 tiers (L1 simple to L4 real-world).
- Execution success, L1 / L2 / L3: GPT-5.2 88.9 / 80 / 32 %; Claude-4.5-Sonnet 79.7 / 56 / 30 %;
  DeepSeek-V3.2 86.7 / 77.7 / 31 %; GLM-4.7 86 / 74 / 17 %; Qwen3-max 78.6 / 66.6 / 8 %. [S]
- Sweep, loft and shell cause most L3 failures. [S]
- A CadQuery script beat command sequences: DeepSeek's invalid rate went from 13 % to 67 % with commands. [S]
- Running and being geometrically right are separate: some systems run reliably and are wrong. [S]

**CADCodeVerify / CADPrompt** (ICLR 2025, arXiv 2410.05340), https://arxiv.org/html/2410.05340v2
- 200 prompts. Renders the result and lets a vision model ask and answer check questions, then repairs. [S]
- Compile rate before / after: GPT-4 96.0 / 96.5 %; CodeLlama 67 / 73.5 %. Geometry improved only modestly. [S]
- A second refinement round did not help (and hurt CodeLlama). The vision model's answers were right only
  65-68 % of the time. 48 % of failures were structural configuration errors. [S]

**CADSmith** (arXiv 2603.26512, CMU, Mar 2026), https://arxiv.org/html/2603.26512
- CadQuery with Claude Sonnet writing and Claude Opus judging; no fine-tuning. Keyword retrieval over 155 API
  entries, 28 worked examples and 25 error-to-fix patterns. Up to 3 retries on execution errors, up to 5 rounds
  on geometry (bounding box, volume, validity, vision judge). [S]
- Executed / median volumetric IoU: zero-shot 95 % / 0.81; with retry and retrieval 99 % / 0.956; with vision too
  100 % / 0.963. 88 of 100 right on the first pass. Vision mattered mainly on the complex tier. [S]

**Text-to-CadQuery** (arXiv 2505.06507), https://arxiv.org/html/2505.06507v1
- 170k text-to-CadQuery pairs; fine-tuned models 124M-7B. Invalid rate: Qwen2.5-3B 6.5 %, Mistral-7B LoRA
  1.3 %. Qwen2.5-3B median volumetric IoU 0.987. [S]

**CAD-Coder** (arXiv 2505.19713), https://arxiv.org/html/2505.19713v3
- Qwen2.5-7B, SFT then reinforcement learning with a Chamfer-distance reward: 1.45 % invalid, against 47 % for
  prompted Claude-3.7 on that benchmark. Repo gudo7208/CAD-Coder; no GGUF found. [S]

**CADmium** (arXiv 2507.09792): JSON sequences, not code; Qwen2.5-Coder 1.5-14B LoRA; invalid 11.9 % (1.5B) to
3.3 % (14B). Apache-2.0 / MIT, https://huggingface.co/collections/chandar-lab/cadmium [S]

**CADGenBench** (Hugging Face), https://github.com/huggingface/cadgenbench: build123d and CadQuery, drawing as
input; open models weak there; the build123d-mcp tooling raised validity from 88 % to 100 % (self-reported). [S]

## Open fine-tuned models

- yuvit-batra/qwen2.5-coder-7b-cadquery-gguf: Qwen2.5-Coder-7B LoRA, 12.5k pairs, CC-BY-NC-SA-4.0. Runs 80 % vs
  28 % for the base model (n=25); bounding box right only 45 %. Q4_K_M about 4.7 GB. [S]
- gudo7208/CAD-Coder (7B, about 15 GB bf16, convertible). [S/I]
- All train on sketch-and-extrude parts; hulls and organic shapes are outside them. [I]

## General coding models for 16 GB VRAM

- The 35B-A3B MoE class is the usual 16 GB pick (LiveCodeBench v6 about 80, SWE-bench Verified about 73, vendor
  numbers). Warning in the same source: it "can get lost on long multi-step agent runs". [S]
- Qwen2.5-Coder-14B: about 9 GB at Q4. Devstral Small 2: 24B dense, about 14 GB at Q4. [S]
- No measured evidence that a coder model of the same size beats the current model at CAD. [I]

## build123d vs CadQuery

- CadQuery has all the research data and results; build123d works well with frontier models given tools. [S]
- Install: `pip install cadquery` or `pip install build123d` (both pull cadquery-ocp); Python 3.12 is the safe
  choice. PNG without a window: PyVista/VTK offscreen. [S]
- STEP export: `cq.exporters.export(...)` / `export_step(...)` (not checked against docs). [I]

## Patterns that work in practice

- One script, run in a subprocess with a time limit, error fed back, 3 rounds at most. [S]
- Checks in code: valid solid, one body, volume, bounding box; a vision check once on complex shapes. [S]
- A cheat sheet of working calls, worked examples and an error-to-fix list in the prompt. [S]
- Known gap: parts can pass every check and still have small gaps between pieces. [S]

## Where small models break

- Fine-tuned 3-7B models reach 90-99 % valid solids on simple parts. [S]
- Loft, sweep and shell: even frontier models fail 68-92 % at L3. Single parts only, no assemblies. [S]
- No published success rate for untuned local models on organic shapes. [S]
