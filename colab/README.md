# Colab tool check: can Qwen4-35B-A3B be LoRA-trained and used in llama.cpp?

`tool_check.ipynb` answers one question cheaply: can we train a LoRA adapter on Qwen4-35B-A3B
in Colab and turn it into a GGUF LoRA adapter that the local llama-server (build a97b37999) can load?
`tool_check.py` contains the same code for review. It is generated from the notebook, so edit the notebook.

## What it does

The run takes about 45 to 60 minutes and never more than 80.

| Step | What |
|---|---|
| Cell 1 | Settings and a **watchdog**. After `MAX_MINUTES` (80) it prints `WATCHDOG: time limit reached`, prints the report, and calls `runtime.unassign()` so the GPU is released and compute units stop. |
| A | GPU, disk and RAM info |
| B | pip installs, pinned to the same set Unsloth's own Qwen4 Colab notebooks use |
| C | Loads the model in 4-bit. It tries the candidates in order: `unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit` (45.4 GB), then the UD-Q3_K_XL GGUF (30.9 GB, the same quant as the local model), then the full BF16 model (113.7 GB). BF16 is only tried if disk and time allow. A failed candidate's download is deleted before the next one is tried. |
| D | LoRA rank 16 on `q_proj/k_proj/v_proj/o_proj` (the attention layers only), 20 steps on 8 CadQuery chat examples. It also times one 1500-token sequence for the estimate. |
| E | Saves the PEFT adapter |
| F | Clones llama.cpp at commit a97b37999 and runs `convert_lora_to_gguf.py --base <config.json only>`. It then reads the header of the local GGUF (exact revision, by HTTP range request, about 16 MB) and checks that every adapter tensor exists there with the right shape. This is the same test llama.cpp runs when it loads `--lora`. |
| Final | Prints the report and releases the GPU |

It uses no Google Drive and no Hugging Face token, uploads nothing and buys nothing.
A failed step prints `STEP x FAILED: reason` and the run goes on to the report.

## How to start it

1. Open the notebook in Colab: File > Upload notebook.
2. Runtime > Change runtime type > **L4 GPU**.
3. Runtime > **Run all**. Leave the browser tab open and keep the PC awake. Cell output only reaches the tab while it is connected.

## How to read the result in the morning

Scroll to the last cell and find the block:

```
=== TOOL CHECK REPORT ===
[A] PASS ...   [B] PASS ...   [C] PASS ...   [D] PASS ...   [E] PASS ...   [F] PASS ...
VERDICT: training path works (...)              or   VERDICT: blocked at step X because ...
ESTIMATE real run (...): L4 ~N h, A100-80GB ~M h or less
=== END OF REPORT ===
```

* The **VERDICT** line is the answer.
* Under each step are its numbers: load time, peak VRAM, loss values, step times, adapter and GGUF sizes, and the tensor check.
* `user_gguf_check: PASS` means the adapter's tensor names and shapes fit the GGUF you run locally.
* `model downloads` is how much was downloaded.
* If the watchdog fired, `WATCHDOG: time limit reached` and the report appear in the output of the cell that was running at the time.

After the run, Colab shows the runtime as disconnected. That is expected: the GPU was released on purpose.
