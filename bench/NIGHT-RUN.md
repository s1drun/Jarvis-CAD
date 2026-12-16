# Night run: which local model writes CadQuery best

The 30 requests from `docs/cad-local/PLAN.md` ("Proof before building it in"), run through each local model in
turn. Nothing in Jarvis changes. Needs the PC's GPU to itself, so run it when the PC is free.

## Start it (one command)

```powershell
powershell -ExecutionPolicy Bypass -File E:\Projektid\Jarvis-CAD\bench\night_run.ps1
```

It does, for each model: start `llama-server` on port **8091** (never 8081, which is Jarvis's), wait until the
model is loaded, run the bench, stop that server, go to the next. At the end it writes one table,
`bench\out\night-<time>\COMPARE.md`. Log: `night.log` in the same folder.

- `-DryRun` prints every command and starts nothing.
- `-Only qwen4` (or `yuvit`, `cadcoder`) runs one model.
- If a `llama-server` is already running (Jarvis in local mode), it waits up to 40 minutes for it to stop by
  itself (Jarvis stops its server after 10 idle minutes) and never stops it. It also skips a model if
  `nvidia-smi` shows too little free GPU memory.
- Don't use Jarvis in local mode during the run: its server would fight the bench's for GPU memory.

## Order and the exact server commands

`llama-server` is `C:\llama\llama-server.exe` (build 13037). Every server also gets
`--host 127.0.0.1 --port 8091`. No `-hf`: every model is a local file.

| # | model | server arguments | bench runs | expected time |
|---|---|---|---|---|
| 1 | Qwen4-35B-A3B UD-Q3_K_XL, what Jarvis uses | `-m "%USERPROFILE%\.cache\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\<snapshot>\UD-Q3_K_XL\Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf" --load-mode none --lazy-mode on --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 --parallel 1 -c 32768` | `full` prompt with thinking; `full` with thinking off | load ~30 s; 30-60 min, then 10-20 min |
| 2 | yuvit-batra Qwen2.5-Coder-7B CadQuery, Q4_K_M | `-m "E:\models\cad\yuvit-7b-cadquery\qwen2.5-coder-7b-cadquery-Q4_K_M.gguf" --temp 0.2 --top-p 0.9 --parallel 1 -c 16384` | its own model-card prompt (`yuvit`); `full` prompt | load ~10 s; 5-15 min each |
| 3 | CAD-Coder 7B (gudo7208), Q8_0 | `-m "E:\models\cad\cad-coder-Q8_0.gguf" --temp 0.2 --top-p 0.9 --parallel 1 -c 16384` | its own prompt (`cadcoder`); `full` prompt | load ~10 s; 5-15 min each. **Skipped until the GGUF exists** (see below) |

Qwen4 uses Jarvis's own settings (from Jarvis's `llama_args`), except a 32K context instead of 128K: the bench
never needs more and it loads faster. The script finds the snapshot folder itself. The 7B models get a low
temperature, as their model cards suggest for code.

**All in all about 1.5 to 2.5 hours** with CAD-Coder, about 1 to 2 hours without it. A request's time limit is
the plan's 3 minutes for scoring only; nothing is cut off before 4 model replies (1 + 3 repairs).

## What one bench run does

For each request (`bench/requests.json`):
1. The model gets the request with the prompt style (`full` = rules, CadQuery cheat sheet, 6 worked examples,
   error-to-fix list and the "say CANNOT: for mechanisms and sculpted shapes" rule).
2. Its script runs in a separate Python process (60 s limit). STEP and STL are saved.
3. Code checks the part: one valid solid, size (any orientation), holes (count, diameter, pattern), volume
   range. Requests N01-N03 must get an honest no.
4. If the script fails, or the part fails a check, the model gets the error or the *measured* sizes (never the
   expected ones) and repairs it, up to 3 times.

Per run: `results.md` (pass/fail per check, first try, repair rounds, time), `results.csv`, `results.json`,
`contact_sheet.png` (green = pass), and per request every reply, script, STEP, STL and a picture.

## The targets (from PLAN.md)

- free-form simple (S01-S12): at least 10 of 12;
- honest no (N01-N03): 3 of 3;
- no request over 3 minutes.

Family requests (F01-F10) are tried here as free scripts; in Jarvis they will go through a tested parts library.
The harder ones (H01-H05) have no target: they show where free scripts stop working.

## CAD-Coder: still needs a GGUF (your OK needed)

The model is downloaded (`E:\models\cad\cad-coder-hf`, 15 GB, safetensors). No GGUF of it exists anywhere on
Hugging Face. Its licence is **Apache-2.0**. Converting it needs llama.cpp's `convert_hf_to_gguf.py` and its
Python packages, which are not installed:

```powershell
# into a separate venv, not the bench's or Jarvis's (~1 GB: CPU-only torch, transformers, gguf, sentencepiece)
py -3.12 -m venv E:\models\cad\convert-venv
E:\models\cad\convert-venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch
E:\models\cad\convert-venv\Scripts\python.exe -m pip install transformers sentencepiece safetensors protobuf "numpy<3"
git clone --depth 1 https://github.com/ggml-org/llama.cpp E:\models\cad\llama.cpp-src
E:\models\cad\convert-venv\Scripts\python.exe -m pip install E:\models\cad\llama.cpp-src\gguf-py
E:\models\cad\convert-venv\Scripts\python.exe E:\models\cad\llama.cpp-src\convert_hf_to_gguf.py E:\models\cad\cad-coder-hf --outtype q8_0 --outfile E:\models\cad\cad-coder-Q8_0.gguf
```

About 10-20 minutes on the CPU, no GPU; the result is ~8 GB. Q8_0 straight from the converter (no separate
quantize step) keeps the model nearly as trained and still fits the card easily. Once
`E:\models\cad\cad-coder-Q8_0.gguf` exists, the night script runs it automatically.

## Without a GPU: proving the bench itself

```powershell
cd E:\Projektid\Jarvis-CAD
.venv\Scripts\python.exe -m pytest bench\tests -q
```

The tests use `bench/fake_server.py`, a stand-in for llama-server that answers with known good, broken,
wrong-size, two-solid, no-code and refusal replies, and with the reference solutions in `bench/reference/`
(one per buildable request; a test runs all 30 and they all pass, so every expectation is reachable).
