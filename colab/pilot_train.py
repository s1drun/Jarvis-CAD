# Generated from pilot_train.ipynb (code cells in order). Review copy; run the notebook in Colab.

# %% [code cell 1]
# ===== CELL 1: settings + WATCHDOG (must run first) =====
import os, sys, time, threading, json, traceback, shutil, subprocess, gc, re

MAX_MINUTES = 50          # hard wall-clock limit for the whole run; then the GPU is released

# ---- WATCHDOG: started before anything else, wall-clock based, daemon thread ----
if "_TC_T0" not in globals():          # re-running this cell never extends the deadline
    _TC_T0 = time.time()
DEADLINE = _TC_T0 + MAX_MINUTES * 60


def minutes_left():
    return (DEADLINE - time.time()) / 60.0


def elapsed_min():
    return (time.time() - _TC_T0) / 60.0


def release_gpu(reason):
    """Unassign this Colab runtime (GPU released, units stop). Never raises."""
    print(f"RELEASING GPU ({reason}) at {elapsed_min():.1f} min", flush=True)
    try:
        from google.colab import runtime
        runtime.unassign()
        return True
    except Exception as e:
        print("google.colab runtime.unassign() failed:", repr(e)[:300], flush=True)
    try:   # same call runtime.unassign() makes, done directly
        import urllib.request
        addr = os.environ.get("TBE_RUNTIME_ADDR")
        if addr:
            req = urllib.request.Request(f"http://{addr}/unassign", method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                print("direct unassign request, HTTP status", r.status, flush=True)
                return r.status == 200
        print("TBE_RUNTIME_ADDR not set; cannot unassign directly", flush=True)
    except Exception as e:
        print("direct unassign failed:", repr(e)[:300], flush=True)
    return False


def _watchdog_loop():
    fired = False
    while True:
        try:
            if time.time() >= DEADLINE:
                if not fired:
                    fired = True
                    print("\nWATCHDOG: time limit reached", flush=True)
                    try:
                        print_report(note=f"WATCHDOG fired after {MAX_MINUTES} min; steps still running were cut off.")
                    except Exception as e:
                        print("report failed:", repr(e)[:200], flush=True)
                release_gpu("watchdog")
                time.sleep(60)      # still alive a minute later? try again
                continue
        except Exception as e:
            try:
                print("WATCHDOG error (it keeps running):", repr(e)[:200], flush=True)
            except Exception:
                pass
        time.sleep(10)


if globals().get("_TC_WATCHDOG") is None or not _TC_WATCHDOG.is_alive():
    _TC_WATCHDOG = threading.Thread(target=_watchdog_loop, name="pilot-watchdog", daemon=True)
    _TC_WATCHDOG.start()
print(f"WATCHDOG armed: GPU is released at {MAX_MINUTES} min (now {elapsed_min():.1f} min in).", flush=True)

# ---- settings ----
LORA_RANK = 16
LORA_ALPHA = 16
EPOCHS = 2
LEARNING_RATE = 1e-4
BATCH_SIZE = 1
GRAD_ACCUM = 4
MAX_SEQ_CAP = 12288       # longer examples are dropped (the count is reported)
MAX_SEQ_LEN = MAX_SEQ_CAP  # given to the model loader
# LoRA on the full-attention projections only (10 of the 40 layers); Gated DeltaNet, experts, engram stay frozen
TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj"]

# tried in order; gb = download size, min_minutes = time that must be left to try it
CANDIDATES = [
    # pre-quantized: routed experts NF4, engram FP8, rest BF16 (official Unsloth bnb-4bit build)
    {"id": "unsloth/Qwen4-35B-A3B-unsloth-bnb-4bit", "kind": "bnb4", "gb": 45.4, "min_minutes": 20},
    # the user's own GGUF (UD-Q3_K_XL); Unsloth trains a LoRA on it directly
    {"id": "unsloth/Qwen4-35B-A3B-GGUF", "kind": "gguf", "gb": 30.9, "min_minutes": 999,
     "files": ["UD-Q3_K_XL/Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf",
               "UD-Q3_K_XL/Qwen4-35B-A3B-UD-Q3_K_XL-00002-of-00002.gguf"]},
    # full BF16, quantized to NF4 while loading; only if disk and time allow
    {"id": "unsloth/Qwen4-35B-A3B", "kind": "bf16", "gb": 113.7, "min_minutes": 999},
]

LLAMA_CPP_COMMIT = "a97b37999e9d181ca1c90c409a567cef14620993"   # the user's llama-server build
BASE_CONFIG_REPOS = ["unsloth/Qwen4-35B-A3B", "Qwen/Qwen4-35B-A3B"]  # only config.json is fetched
# the exact GGUF the user runs (revision of his local copy); only its header is read, by HTTP range request
USER_GGUF_REPO = "unsloth/Qwen4-35B-A3B-GGUF"
USER_GGUF_REVISION = "85a51187d937d87d799be9a10fa30732ee31432c"
USER_GGUF_FILE = "UD-Q3_K_XL/Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf"

TRAIN_RESERVE_MIN = 10    # stop training early when fewer minutes than this are left (save, convert, download)
UNASSIGN_AT_END = True

WORK = "/content/pilot"
os.makedirs(WORK, exist_ok=True)
os.environ["HF_HOME"] = "/content/hf_home"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"   # never send a token
os.environ.pop("HF_TOKEN", None)
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"
os.environ["HF_XET_HIGH_PERFORMANCE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["CUDA_VISIBLE_DEVICES"] = "0"            # offload_layers streams layers on one GPU
os.environ["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"

# ---- helpers ----
STEPS = [("A", "GPU / disk / RAM info"), ("B", "Install packages"), ("C", "Load model in 4-bit"),
         ("D", "Prepare data (chat template, loss mask)"), ("E", "LoRA training"), ("F", "Save adapter"),
         ("G", "Convert to GGUF LoRA (llama.cpp) + tensor check"), ("H", "Offer the GGUF for download")]
if "RESULTS" not in globals():
    RESULTS = {"steps": {}, "info": {"downloaded_gb": 0.0}}


class StepFailed(Exception):
    pass


def sh(cmd, timeout_s=600, tail=40):
    """Run a shell command; returns (returncode, last lines of output). Never raises."""
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout_s)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, "\n".join(out.strip().splitlines()[-tail:])
    except subprocess.TimeoutExpired as e:
        return -9, f"TIMEOUT after {timeout_s}s: {cmd[:120]}"
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}"


def dir_size_gb(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return round(total / 1e9, 4)


def free_gb(path="/content"):
    return round(shutil.disk_usage(path).free / 1e9, 1)


def run_step(key, fn, needs=(), min_minutes=1.0):
    """Run one step. Records PASS / FAIL / SKIPPED in RESULTS; never raises."""
    title = dict(STEPS)[key]
    print(f"\n===== STEP {key}: {title} =====  ({elapsed_min():.1f} min in, {minutes_left():.1f} min left)", flush=True)
    rec = {"status": "RUNNING", "title": title, "data": {}, "reason": ""}
    RESULTS["steps"][key] = rec
    for dep in needs:
        if RESULTS["steps"].get(dep, {}).get("status") != "PASS":
            rec["status"], rec["reason"] = "SKIPPED", f"step {dep} did not pass"
            print(f"STEP {key} SKIPPED: {rec['reason']}", flush=True)
            return
    if minutes_left() < min_minutes:
        rec["status"], rec["reason"] = "SKIPPED", f"only {minutes_left():.1f} min left, needs {min_minutes}"
        print(f"STEP {key} SKIPPED: {rec['reason']}", flush=True)
        return
    t0 = time.time()
    try:
        fn(rec["data"])
        rec["status"] = "PASS"
        print(f"STEP {key} PASSED", flush=True)
    except (Exception, SystemExit) as e:
        rec["status"] = "FAIL"
        rec["reason"] = f"{type(e).__name__}: {e}"[:600]
        if not isinstance(e, StepFailed):
            print("".join(traceback.format_exc().splitlines(True)[-15:]), flush=True)
        print(f"STEP {key} FAILED: {rec['reason']}", flush=True)
    finally:
        rec["minutes"] = round((time.time() - t0) / 60, 2)


def _short(v, n=300):
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[:n] + "..."


def print_report(note=None):
    L = ["", "=== PILOT REPORT ==="]
    if note:
        L.append(f"NOTE: {note}")
    info = RESULTS["info"]
    L.append(f"elapsed {elapsed_min():.1f} min of {MAX_MINUTES}; GPU: {info.get('gpu', '?')}")
    first_bad = None
    for key, title in STEPS:
        rec = RESULTS["steps"].get(key)
        if rec is None:
            L.append(f"[{key}] NOT RUN  {title}")
            first_bad = first_bad or (key, "the cell never ran")
            continue
        status = rec["status"]
        if status == "RUNNING":
            status = "FAIL"
            rec_reason = "time limit reached while this step was running"
        else:
            rec_reason = rec.get("reason", "")
        L.append(f"[{key}] {status:7s} {title}  ({rec.get('minutes', '?')} min){'  -> ' + rec_reason if rec_reason else ''}")
        for k, v in rec["data"].items():
            L.append(f"      {k}: {_short(v)}")
        if status != "PASS" and first_bad is None:
            first_bad = (key, rec_reason or status)
    L.append(f"model downloads: {round(info.get('downloaded_gb', 0.0), 1)} GB")
    d = RESULTS["steps"].get("D", {}).get("data", {})
    e = RESULTS["steps"].get("E", {}).get("data", {})
    g = RESULTS["steps"].get("G", {}).get("data", {})
    h = RESULTS["steps"].get("H", {}).get("data", {})
    L.append(f"TRAINING: examples {d.get('examples_used', '?')} of {d.get('examples_in', '?')} "
             f"(dropped: {d.get('dropped_too_long', '?')} over {MAX_SEQ_CAP} tokens, {d.get('dropped_mask', '?')} bad mask), "
             f"epochs {EPOCHS}, optimizer steps {e.get('optimizer_steps', '?')}, train minutes {e.get('train_minutes', '?')}, "
             f"loss first {e.get('loss_first', '?')} -> last {e.get('loss_last', '?')}"
             + (f", {e['stopped_early']}" if e.get("stopped_early") else ""))
    if h.get("sha256"):
        L.append(f"GGUF: {h.get('file')}  {h.get('bytes')} bytes  sha256 {h.get('sha256')}")
    if first_bad is None:
        L.append(f"VERDICT: pilot adapter ready (check against the user's GGUF: {g.get('user_gguf_check', 'not run')})")
    else:
        L.append(f"VERDICT: blocked at step {first_bad[0]} because {first_bad[1]}")
    L.append("=== END OF REPORT ===")
    print("\n".join(L), flush=True)


print("Settings loaded. Candidates:", [c["id"] for c in CANDIDATES], flush=True)

# %% [code cell 2]
# ===== CELL 2: DATA (written by colab/make_pilot_notebook.py from bench/pilot_data.jsonl; do not edit) =====
PILOT_DATA_B64 = ""  # 193016 characters in the notebook; left out here
print(f"pilot data: {len(PILOT_DATA_B64)} base64 characters", flush=True)

# %% [code cell 3]
# ===== CELL 3: STEP A - GPU / disk / RAM info =====
def step_a(d):
    rc, out = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader", 60)
    if rc != 0 or not out.strip():
        raise StepFailed("no GPU visible (nvidia-smi failed); choose an A100 GPU runtime")
    d["gpu"] = out.strip()
    RESULTS["info"]["gpu"] = d["gpu"]
    if "A100" not in d["gpu"]:
        d["warning"] = "this is not an A100; time and memory will differ"
    du = shutil.disk_usage("/content")
    d["disk_total_gb"] = round(du.total / 1e9, 1)
    d["disk_free_gb"] = round(du.free / 1e9, 1)
    try:
        import psutil
        vm = psutil.virtual_memory()
        d["ram_total_gb"], d["ram_available_gb"] = round(vm.total / 1e9, 1), round(vm.available / 1e9, 1)
    except Exception:
        with open("/proc/meminfo") as f:
            d["ram_total_gb"] = round(int(f.readline().split()[1]) / 1e6, 1)
    d["cpus"] = os.cpu_count()
    d["python"] = sys.version.split()[0]
    # torch is read in a subprocess so it is not imported in this kernel before the installs
    rc, out = sh(f"{sys.executable} -c \"import torch;print(torch.__version__, torch.version.cuda)\"", 120)
    d["preinstalled_torch"] = out.strip().splitlines()[-1] if out.strip() else f"rc={rc}"
    biggest = max(c["gb"] for c in CANDIDATES[:2])
    if d["disk_free_gb"] < biggest + 15:
        d["warning_disk"] = f"only {d['disk_free_gb']} GB free; the 4-bit candidates need ~{biggest + 15} GB"


run_step("A", step_a)

# %% [code cell 4]
# ===== CELL 4: STEP B - install packages (pinned; same set as Unsloth's own Qwen4 Colab notebooks) =====
PIP = f"{sys.executable} -m pip install -q"
INSTALLS = [
    f'{PIP} sentencepiece protobuf "datasets==4.8.5" "huggingface_hub>=0.34.0" hf_transfer==0.1.9 tiktoken==0.14.0 "gguf==0.19.0"',
    f"{PIP} --no-deps unsloth==2026.12.11 unsloth_zoo==2026.12.9 bitsandbytes==0.51.0 accelerate==1.16.0 peft==0.22.0 trl==1.15.0",
    f"{PIP} transformers==5.27.0",
    f"{PIP} --no-deps torchao==0.18.0",
]
IMPORT_CHECK = (f"{sys.executable} -c \"import unsloth, transformers, peft, trl, bitsandbytes, accelerate, datasets; "
                "print('IMPORT_OK', unsloth.__version__, transformers.__version__, peft.__version__, trl.__version__)\"")


def _import_check_with_fixes(d, label):
    """Import unsloth in a subprocess; pip-install modules it reports missing (up to 6 rounds)."""
    fixed = []
    for _ in range(6):
        rc, out = sh(IMPORT_CHECK, 900, tail=25)
        if rc == 0 and "IMPORT_OK" in out:
            d[f"import_{label}"] = out.splitlines()[-1]
            if fixed:
                d[f"installed_missing_{label}"] = fixed
            return True
        m = re.search(r"No module named '([A-Za-z0-9_\.]+)'", out)
        if not m:
            d[f"import_error_{label}"] = out[-800:]
            return False
        mod = m.group(1).split(".")[0]
        pkg = {"yaml": "pyyaml", "cv2": "opencv-python-headless", "PIL": "pillow"}.get(mod, mod.replace("_", "-"))
        fixed.append(pkg)
        sh(f"{PIP} {pkg}", 600)
    d[f"import_error_{label}"] = "still failing after installing " + ", ".join(fixed)
    return False


def step_b(d):
    t0 = time.time()
    for cmd in INSTALLS:
        rc, out = sh(cmd, 1200)
        if rc != 0:
            raise StepFailed(f"pip failed ({cmd.split('install -q')[-1].strip()[:80]}): {out[-500:]}")
    rc, out = sh("unsloth install-kernels", 900, tail=5)
    d["unsloth_install_kernels"] = "ok" if rc == 0 else f"rc={rc} (not fatal): {out[-200:]}"
    d["pip_minutes"] = round((time.time() - t0) / 60, 1)
    if not _import_check_with_fixes(d, "pinned"):
        # the official Unsloth notebooks install unsloth from GitHub main; try that once
        d["fallback"] = "unsloth + unsloth_zoo from GitHub main"
        sh(f'{PIP} --no-deps --force-reinstall "unsloth @ git+https://github.com/unslothai/unsloth" '
           f'"unsloth_zoo @ git+https://github.com/unslothai/unsloth-zoo"', 1200)
        if not _import_check_with_fixes(d, "git_main"):
            raise StepFailed("unsloth does not import: " + _short(d.get("import_error_git_main", ""), 400))
    rc, out = sh(f"{sys.executable} -m pip list --format=freeze", 120, tail=100000)
    want = ("torch", "triton", "transformers", "unsloth", "unsloth_zoo", "unsloth-zoo", "peft", "trl", "bitsandbytes",
            "accelerate", "datasets", "huggingface-hub", "huggingface_hub", "torchao", "xformers", "gguf")
    d["versions"] = {l.split("==")[0]: l.split("==")[1] for l in out.splitlines()
                     if "==" in l and l.split("==")[0].lower() in want}
    RESULTS["info"]["versions"] = d["versions"]
    rc, out = sh(f"{sys.executable} -m pip check", 120, tail=8)
    d["pip_check"] = "ok" if rc == 0 else out[-400:]


run_step("B", step_b, needs=("A",), min_minutes=10)

# %% [code cell 5]
# ===== CELL 5: STEP C - load the model in 4-bit (candidates in order) =====
MODEL = TOKENIZER = LOADED = None


def _hf_no_colab_secret():
    # huggingface_hub may look up an HF_TOKEN Colab secret; mark that lookup as done so no token is ever read
    try:
        import huggingface_hub.utils._auth as _a
        _a._IS_GOOGLE_COLAB_CHECKED = True
        _a._GOOGLE_COLAB_SECRET = None
    except Exception:
        pass


def _drop_repo_cache(repo_id):
    from huggingface_hub import constants
    shutil.rmtree(os.path.join(constants.HF_HUB_CACHE, "models--" + repo_id.replace("/", "--")), ignore_errors=True)


def step_c(d):
    global MODEL, TOKENIZER, LOADED
    import unsloth                      # must be imported before transformers
    from unsloth import FastLanguageModel
    import torch
    from huggingface_hub import HfApi, hf_hub_download, snapshot_download
    _hf_no_colab_secret()
    attempts = []
    d["attempts"] = attempts
    for cand in CANDIDATES:
        a = {"id": cand["id"], "kind": cand["kind"]}
        attempts.append(a)
        need = round(cand["gb"] * 1.05 + 12, 1)
        if free_gb() < need:
            a["result"] = f"skipped: {free_gb()} GB free, needs ~{need} GB"
            print(cand["id"], a["result"], flush=True)
            continue
        if minutes_left() < cand["min_minutes"]:
            a["result"] = f"skipped: {minutes_left():.0f} min left, needs {cand['min_minutes']}"
            print(cand["id"], a["result"], flush=True)
            continue
        try:
            info = HfApi().model_info(cand["id"], token=False)
            if getattr(info, "gated", False):
                a["result"] = "skipped: repo is gated (needs a token)"
                print(cand["id"], a["result"], flush=True)
                continue
        except Exception as e:
            a["result"] = f"skipped: repo not reachable: {type(e).__name__}: {str(e)[:150]}"
            print(cand["id"], a["result"], flush=True)
            continue
        used0 = shutil.disk_usage("/content").used
        t0 = time.time()
        try:
            print(f"downloading {cand['id']} (~{cand['gb']} GB) ...", flush=True)
            if cand["kind"] == "gguf":
                for f in cand["files"]:
                    hf_hub_download(cand["id"], f, token=False)
            else:
                snapshot_download(cand["id"], token=False)
            a["download_min"] = round((time.time() - t0) / 60, 1)
            a["downloaded_gb"] = round((shutil.disk_usage("/content").used - used0) / 1e9, 1)
            RESULTS["info"]["downloaded_gb"] += max(a["downloaded_gb"], 0)
            print(f"downloaded {a['downloaded_gb']} GB in {a['download_min']} min; loading ...", flush=True)
            torch.cuda.reset_peak_memory_stats()
            kw = dict(model_name=cand["id"], max_seq_length=MAX_SEQ_LEN, offload_layers="auto")
            if cand["kind"] == "gguf":
                kw.update(gguf_file=cand["files"][0], gguf_packed=True)
            else:
                kw.update(load_in_4bit=True)
            t1 = time.time()
            try:
                model, tok = FastLanguageModel.from_pretrained(**kw)
            except TypeError as e:
                if "offload_layers" not in str(e):
                    raise
                a["note"] = "this Unsloth has no offload_layers; loaded without it"
                kw.pop("offload_layers")
                model, tok = FastLanguageModel.from_pretrained(**kw)
            a["load_min"] = round((time.time() - t1) / 60, 1)
            a["weights_on_gpu_gb"] = round(torch.cuda.memory_allocated() / 1e9, 2)
            a["peak_vram_gb"] = round(torch.cuda.max_memory_allocated() / 1e9, 2)
            a["peak_vram_reserved_gb"] = round(torch.cuda.max_memory_reserved() / 1e9, 2)
            try:
                import psutil
                a["host_ram_used_gb"] = round(psutil.Process().memory_info().rss / 1e9, 1)
            except Exception:
                pass
            a["result"] = "loaded"
            MODEL, TOKENIZER, LOADED = model, tok, cand
            d.update(chosen=cand["id"], kind=cand["kind"], load_min=a["load_min"], download_min=a["download_min"],
                     downloaded_gb=a["downloaded_gb"], weights_on_gpu_gb=a["weights_on_gpu_gb"],
                     peak_vram_gb=a["peak_vram_gb"], tokenizer_class=type(tok).__name__,
                     model_class=type(model).__name__)
            print(f"loaded {cand['id']}: {a}", flush=True)
            return
        except Exception as e:
            a["result"] = f"failed: {type(e).__name__}: {str(e)[:300]}"
            print("".join(traceback.format_exc().splitlines(True)[-12:]), flush=True)
            print(f"candidate {cand['id']} failed; freeing memory and its download", flush=True)
            model = tok = None
            MODEL = TOKENIZER = None
            gc.collect()
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
            _drop_repo_cache(cand["id"])
    raise StepFailed("no candidate loaded: " + " | ".join(f"{a['id']}: {a.get('result')}" for a in attempts))


run_step("C", step_c, needs=("B",), min_minutes=20)

# %% [code cell 6]
# ===== CELL 6: STEP D - prepare data: render with the GGUF's chat template, tokenize, loss on the reply only =====
# The prompt is rendered with add_generation_prompt=True, exactly as llama-server renders it at inference
# ("...<|im_start|>assistant\n<think>"). The full example (with the assistant turn: reasoning_content + content)
# must start with exactly those tokens; the loss goes only on what follows: reasoning, </think>, answer, <|im_end|>.
import base64, gzip, hashlib, statistics

PILOT = None
ROWS = []          # {"id", "input_ids", "labels"} ready for training
CHAT_TEMPLATE = None


def _render(msgs, gen):
    """Text of msgs under the GGUF's own chat template (the one llama-server uses)."""
    try:
        from transformers.utils.chat_template_utils import render_jinja_template
        out = render_jinja_template([msgs], chat_template=CHAT_TEMPLATE, add_generation_prompt=gen)
        text = out[0] if isinstance(out, tuple) else out
        return text[0] if isinstance(text, list) else text
    except ImportError:
        return TOKENIZER.apply_chat_template(msgs, chat_template=CHAT_TEMPLATE, tokenize=False,
                                             add_generation_prompt=gen)


def _text_tok():
    return getattr(TOKENIZER, "tokenizer", TOKENIZER)     # a processor wraps the text tokenizer


def _encode(text):
    ids = _text_tok()(text, add_special_tokens=False)["input_ids"]
    if ids and isinstance(ids[0], list):
        ids = ids[0]
    return [int(i) for i in ids]


def step_d(d):
    global PILOT, ROWS, CHAT_TEMPLATE
    PILOT = json.loads(gzip.decompress(base64.b64decode(PILOT_DATA_B64)).decode("utf-8"))
    CHAT_TEMPLATE = PILOT["chat_template"]
    d["data_built"] = PILOT.get("built")
    d["examples_in"] = len(PILOT["rows"])
    if hashlib.sha256(CHAT_TEMPLATE.encode("utf-8")).hexdigest() != PILOT["chat_template_sha256"]:
        raise StepFailed("embedded chat template does not match its sha256")
    own = getattr(TOKENIZER, "chat_template", None) or getattr(_text_tok(), "chat_template", None)
    d["tokenizer_template_same_as_gguf"] = (own == CHAT_TEMPLATE) if isinstance(own, str) else f"n/a ({type(own).__name__})"
    holdout = set(PILOT.get("holdout", []))
    if any(r["id"] in holdout for r in PILOT["rows"]):
        raise StepFailed("a holdout request is in the training data")
    tk = _text_tok()
    specials = {}
    for s in ("<|im_start|>", "<|im_end|>", "<think>", "</think>"):
        specials[s] = _encode(s)
    d["special_token_ids"] = specials
    if any(len(v) != 1 for v in specials.values()):
        raise StepFailed(f"a control token does not encode to one id: {specials}")

    rows, lens, resp_lens, too_long, bad_mask, bad_render = [], [], [], [], [], []
    for r in PILOT["rows"]:
        msgs = r["messages"]
        a = msgs[-1]
        prompt_text = _render(msgs[:-1], True)
        full_text = _render(msgs, False)
        # the representation llama-server's template gives a finished assistant turn
        expected = prompt_text + a["reasoning_content"].strip() + "</think>" + a["content"].strip() + "<|im_end|>\n"
        if full_text != expected:
            bad_render.append(r["id"])
            continue
        p_ids, f_ids = _encode(prompt_text), _encode(full_text)
        if f_ids[:len(p_ids)] != p_ids or len(f_ids) <= len(p_ids):
            bad_mask.append(r["id"])
            continue
        if len(f_ids) > MAX_SEQ_CAP:
            too_long.append((r["id"], len(f_ids)))
            continue
        labels = [-100] * len(p_ids) + f_ids[len(p_ids):]
        rows.append({"id": r["id"], "input_ids": f_ids, "labels": labels})
        lens.append(len(f_ids))
        resp_lens.append(len(f_ids) - len(p_ids))
    if rows:
        r0 = PILOT["rows"][0]
        d["sample_prompt_tail"] = repr(_render(r0["messages"][:-1], True)[-120:])
        first = [i for i in rows[0]["labels"] if i != -100]
        d["sample_trained_head"] = repr(tk.decode(first[:40]))
        d["sample_trained_tail"] = repr(tk.decode(first[-12:]))
    d["dropped_bad_render"] = len(bad_render)
    if bad_render:
        d["bad_render_ids"] = bad_render[:10]
    d["dropped_mask"] = len(bad_mask)
    if bad_mask:
        d["bad_mask_ids"] = bad_mask[:10]
    d["dropped_too_long"] = len(too_long)
    if too_long:
        d["too_long"] = too_long[:10]
    d["examples_used"] = len(rows)
    if not rows:
        raise StepFailed("no usable training example")
    d["tokens_max"], d["tokens_median"], d["tokens_total"] = max(lens), int(statistics.median(lens)), sum(lens)
    d["trained_tokens_median"], d["trained_tokens_max"] = int(statistics.median(resp_lens)), max(resp_lens)
    if bad_render and len(bad_render) > len(PILOT["rows"]) // 10:
        raise StepFailed(f"{len(bad_render)} examples render differently from llama-server's template")
    ROWS = rows


run_step("D", step_d, needs=("C",), min_minutes=TRAIN_RESERVE_MIN + 3)

# %% [code cell 7]
# ===== CELL 7: STEP E - attach LoRA and train (2 epochs, lr 1e-4, rank 16, batch 1 x grad accumulation 4) =====
PEFT_MODEL = None


def _collate(features, pad_id=0):
    import torch
    n = max(len(f["input_ids"]) for f in features)
    ids = torch.full((len(features), n), pad_id, dtype=torch.long)
    lab = torch.full((len(features), n), -100, dtype=torch.long)
    att = torch.zeros((len(features), n), dtype=torch.long)
    for i, f in enumerate(features):
        k = len(f["input_ids"])
        ids[i, :k] = torch.tensor(f["input_ids"])
        lab[i, :k] = torch.tensor(f["labels"])
        att[i, :k] = 1
    return {"input_ids": ids, "labels": lab, "attention_mask": att}


def step_e(d):
    global PEFT_MODEL
    from unsloth import FastLanguageModel
    import torch
    from datasets import Dataset
    from trl import SFTTrainer, SFTConfig
    from transformers import TrainerCallback, Trainer, TrainingArguments

    ds = Dataset.from_list([{"input_ids": r["input_ids"], "labels": r["labels"]} for r in ROWS])
    max_len = max(len(r["input_ids"]) for r in ROWS)
    pad_id = getattr(_text_tok(), "pad_token_id", None)
    pad_id = pad_id if pad_id is not None else _encode("<|im_end|>")[0]
    collate = lambda feats: _collate(feats, pad_id)

    model = FastLanguageModel.get_peft_model(
        MODEL, r=LORA_RANK, target_modules=TARGET_MODULES, lora_alpha=LORA_ALPHA, lora_dropout=0,
        bias="none", use_gradient_checkpointing="unsloth", random_state=3407)
    PEFT_MODEL = model
    lora_names = [n for n, p in model.named_parameters() if p.requires_grad]
    d["trainable_params"] = sum(p.numel() for p in model.parameters() if p.requires_grad)
    d["trainable_tensors"] = len(lora_names)
    d["lora_layers"] = sorted({int(m.group(1)) for n in lora_names for m in [re.search(r"layers\.(\d+)\.", n)] if m})
    odd = [n for n in lora_names if not any(t in n for t in TARGET_MODULES)]
    if odd:
        d["unexpected_trainable"] = odd[:5]

    step_times = []

    class _Timer(TrainerCallback):
        def on_step_begin(self, args, state, control, **kw):
            self.t = time.time()

        def on_step_end(self, args, state, control, **kw):
            step_times.append(time.time() - self.t)
            if state.global_step % 5 == 0 or state.global_step == 1:
                last = [h["loss"] for h in state.log_history if "loss" in h][-1:]
                print(f"  step {state.global_step}/{state.max_steps}: {step_times[-1]:.1f} s, "
                      f"loss {last[0] if last else '?'}  ({minutes_left():.1f} min left)", flush=True)
            if minutes_left() < TRAIN_RESERVE_MIN:
                d["stopped_early"] = f"stopped after optimizer step {state.global_step}: time reserve reached"
                control.should_training_stop = True

    common = dict(output_dir=f"{WORK}/outputs", per_device_train_batch_size=BATCH_SIZE,
                  gradient_accumulation_steps=GRAD_ACCUM, num_train_epochs=EPOCHS, warmup_steps=3,
                  learning_rate=LEARNING_RATE, optim="adamw_8bit", weight_decay=0.0, lr_scheduler_type="linear",
                  logging_steps=1, seed=3407, report_to="none", save_strategy="no", remove_unused_columns=False)

    def _check_batch(trainer):
        """The batch the trainer feeds the model must still carry our labels, prompt masked."""
        b = next(iter(trainer.get_train_dataloader()))
        if "labels" not in b:
            return "no labels in the batch"
        ids, lab = b["input_ids"][0].tolist(), b["labels"][0].tolist()
        n = sum(1 for i in b["attention_mask"][0].tolist() if i) if "attention_mask" in b else len(ids)
        match = [r for r in ROWS if r["input_ids"] == ids[:n]]
        if not match:
            return "batch input_ids are not one of the prepared examples"
        if lab[:n] != match[0]["labels"]:
            return "batch labels differ from the prepared mask"
        return None

    trainer, problems = None, []
    try:
        kw = dict(common, max_length=max_len, packing=False, dataset_kwargs={"skip_prepare_dataset": True})
        try:
            cfg = SFTConfig(**kw)
        except TypeError:
            kw.pop("dataset_kwargs")
            cfg = SFTConfig(**kw)
        trainer = SFTTrainer(model=model, processing_class=TOKENIZER, train_dataset=ds, args=cfg,
                             data_collator=collate, callbacks=[_Timer()])
        p = _check_batch(trainer)
        if p:
            problems.append(f"SFTTrainer: {p}")
            trainer = None
    except Exception as e:
        problems.append(f"SFTTrainer: {type(e).__name__}: {str(e)[:200]}")
        trainer = None
    if trainer is None:      # plain transformers Trainer with the same collator
        trainer = Trainer(model=model, args=TrainingArguments(**common), train_dataset=ds,
                          data_collator=collate, callbacks=[_Timer()])
        p = _check_batch(trainer)
        if p:
            raise StepFailed(f"loss mask lost in the trainer: {p}; earlier: {problems}")
    d["trainer"] = type(trainer).__name__
    if problems:
        d["trainer_notes"] = problems
    d["loss_mask_check"] = "PASS: the trainer's batch carries the prepared labels (prompt masked)"

    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    trainer.train()
    d["train_minutes"] = round((time.time() - t0) / 60, 2)
    d["optimizer_steps"] = trainer.state.global_step
    losses = [round(h["loss"], 4) for h in trainer.state.log_history if "loss" in h]
    d["losses"] = losses
    if losses:
        d["loss_first"] = losses[0]
        d["loss_last"] = losses[-1]
        half = max(1, len(losses) // EPOCHS)
        d["loss_mean_per_epoch"] = [round(sum(losses[i:i + half]) / len(losses[i:i + half]), 4)
                                    for i in range(0, len(losses), half)]
    if step_times:
        later = step_times[1:] or step_times
        d["mean_optimizer_step_s"] = round(sum(later) / len(later), 2)
    d["peak_vram_train_gb"] = round(torch.cuda.max_memory_allocated() / 1e9, 2)
    if not losses:
        raise StepFailed("training ran but logged no loss")
    if any(l != l for l in losses):
        raise StepFailed("NaN loss values")


run_step("E", step_e, needs=("D",), min_minutes=TRAIN_RESERVE_MIN + 2)

# %% [code cell 8]
# ===== CELL 8: STEP F - save the adapter =====
ADAPTER_DIR = f"{WORK}/adapter"


def step_f(d):
    from safetensors import safe_open
    shutil.rmtree(ADAPTER_DIR, ignore_errors=True)
    PEFT_MODEL.save_pretrained(ADAPTER_DIR)
    try:
        TOKENIZER.save_pretrained(ADAPTER_DIR)
    except Exception as e:
        d["tokenizer_save"] = f"failed (not needed for conversion): {type(e).__name__}"
    d["files"] = {f: round(os.path.getsize(os.path.join(ADAPTER_DIR, f)) / 1e6, 2) for f in sorted(os.listdir(ADAPTER_DIR))}
    d["adapter_dir_mb"] = round(dir_size_gb(ADAPTER_DIR) * 1000, 1)
    st = os.path.join(ADAPTER_DIR, "adapter_model.safetensors")
    if not os.path.exists(st):
        raise StepFailed("adapter_model.safetensors was not written; files: " + ", ".join(d["files"]))
    d["adapter_mb"] = round(os.path.getsize(st) / 1e6, 2)
    with open(os.path.join(ADAPTER_DIR, "adapter_config.json")) as f:
        cfg = json.load(f)
    d["adapter_config"] = {k: cfg.get(k) for k in ("r", "lora_alpha", "target_modules", "base_model_name_or_path", "peft_type")}
    with safe_open(st, "pt") as f:
        keys = list(f.keys())
    d["tensor_count"] = len(keys)
    d["lora_A"] = sum(".lora_A." in k for k in keys)
    d["lora_B"] = sum(".lora_B." in k for k in keys)
    other = [k for k in keys if ".lora_A." not in k and ".lora_B." not in k]
    if other:
        d["non_lora_tensors"] = other[:5]
    d["key_sample"] = keys[:2]
    if d["lora_A"] == 0 or d["lora_A"] != d["lora_B"]:
        raise StepFailed(f"bad adapter: {d['lora_A']} lora_A vs {d['lora_B']} lora_B tensors")


run_step("F", step_f, needs=("E",), min_minutes=2)

# %% [code cell 9]
# ===== CELL 9: STEP G - llama.cpp convert_lora_to_gguf.py, then check the GGUF adapter =====
import struct
LCPP = f"{WORK}/llama.cpp"
BASE_CFG = f"{WORK}/base_cfg"
GGUF_OUT = f"{WORK}/cad-think-short-pilot-lora-f16.gguf"


class _NeedMore(Exception):
    pass


def parse_gguf_header(buf):
    """(kv, tensors) from the first bytes of a GGUF file; kv keeps scalars and strings,
    tensors maps name -> dims in ggml order. Raises _NeedMore when buf is too short."""
    pos = 0

    def take(n):
        nonlocal pos
        if pos + n > len(buf):
            raise _NeedMore()
        b = buf[pos:pos + n]
        pos += n
        return b

    def u32():
        return struct.unpack("<I", take(4))[0]

    def u64():
        return struct.unpack("<Q", take(8))[0]

    def gstr():
        return take(u64()).decode("utf-8", "replace")

    fmts = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}

    def value(t):
        if t in fmts:
            f = fmts[t]
            return struct.unpack(f, take(struct.calcsize(f)))[0]
        if t == 8:
            return gstr()
        if t == 9:
            et, n = u32(), u64()
            if et in fmts:
                take(struct.calcsize(fmts[et]) * n)
            else:
                for _ in range(n):
                    value(et)
            return f"<array of {n}>"
        raise ValueError(f"unknown GGUF value type {t}")

    if take(4) != b"GGUF":
        raise ValueError("not a GGUF file")
    kv = {"_version": u32()}
    n_tensors, n_kv = u64(), u64()
    for _ in range(n_kv):
        k = gstr()
        kv[k] = value(u32())
    tensors = {}
    for _ in range(n_tensors):
        name = gstr()
        dims = [u64() for _ in range(u32())]
        u32()
        u64()
        tensors[name] = dims
    return kv, tensors


def _read_local_header(path):
    size = 1 << 20
    while True:
        with open(path, "rb") as f:
            buf = f.read(size)
        try:
            return parse_gguf_header(buf)
        except _NeedMore:
            if len(buf) < size:
                raise ValueError("truncated GGUF file")
            size *= 2


def _read_remote_header(url):
    import requests
    size = 32 << 20
    while size <= (512 << 20):
        r = requests.get(url, headers={"Range": f"bytes=0-{size - 1}"}, timeout=300)
        r.raise_for_status()
        try:
            return parse_gguf_header(r.content)
        except _NeedMore:
            size *= 2
    raise ValueError("GGUF header larger than 512 MB?")


def _check_adapter_gguf(path, d):
    kv, tens = _read_local_header(path)
    d["gguf_mb"] = round(os.path.getsize(path) / 1e6, 2)
    d["gguf_arch"] = kv.get("general.architecture")
    d["gguf_type"] = kv.get("general.type")
    d["gguf_adapter_type"] = kv.get("adapter.type")
    d["gguf_lora_alpha"] = kv.get("adapter.lora.alpha")
    la = sorted(n for n in tens if n.endswith(".lora_a"))
    lb = sorted(n for n in tens if n.endswith(".lora_b"))
    d["gguf_lora_a"], d["gguf_lora_b"] = len(la), len(lb)
    d["gguf_tensor_sample"] = la[:4]
    if not la or len(la) != len(lb):
        raise StepFailed(f"GGUF adapter has {len(la)} lora_a and {len(lb)} lora_b tensors")
    # same test llama.cpp runs when it loads an adapter: names exist in the model, A/B shapes fit
    try:
        url = f"https://huggingface.co/{USER_GGUF_REPO}/resolve/{USER_GGUF_REVISION}/{USER_GGUF_FILE}"
        bkv, btens = _read_remote_header(url)
    except Exception as e:
        d["user_gguf_check"] = f"not run (could not read the user's GGUF header: {type(e).__name__}: {str(e)[:150]})"
        return
    problems = []
    if bkv.get("general.architecture") != d["gguf_arch"]:
        problems.append(f"architecture {d['gguf_arch']} vs model {bkv.get('general.architecture')}")
    for a in la:
        base = a[: -len(".lora_a")]
        b = base + ".lora_b"
        if base not in btens:
            problems.append(f"{base} not in the model")
            continue
        if b not in tens:
            problems.append(f"{base}: lora_b missing")
            continue
        ma, mb, mm = tens[a], tens[b], btens[base]
        if len(mm) < 2 or len(ma) < 2 or len(mb) < 2:
            problems.append(f"{base}: unexpected dims model {mm}, lora_a {ma}, lora_b {mb}")
        elif mm[0] != ma[0] or mm[1] != mb[1] or ma[1] != mb[0]:
            problems.append(f"{base}: model {mm}, lora_a {ma}, lora_b {mb}")
    if problems:
        d["user_gguf_problems"] = problems[:8]
        raise StepFailed(f"adapter does not fit the user's GGUF: {len(problems)} problems, e.g. {problems[0]}")
    d["user_gguf_check"] = f"PASS: all {len(la)} adapter tensors match names and shapes in {USER_GGUF_FILE.split('/')[-1]}"


def step_g(d):
    from huggingface_hub import hf_hub_download
    # 1) llama.cpp at the user's commit, else master
    shutil.rmtree(LCPP, ignore_errors=True)
    rc, out = sh(f"git init -q {LCPP} && git -C {LCPP} remote add origin https://github.com/ggml-org/llama.cpp && "
                 f"git -C {LCPP} fetch -q --depth 1 origin {LLAMA_CPP_COMMIT} && git -C {LCPP} checkout -q FETCH_HEAD", 900)
    if rc == 0:
        d["llama_cpp"] = f"commit {LLAMA_CPP_COMMIT[:9]} (the user's build)"
    else:
        d["llama_cpp_commit_error"] = out[-200:]
        shutil.rmtree(LCPP, ignore_errors=True)
        rc, out = sh(f"git clone -q --depth 1 https://github.com/ggml-org/llama.cpp {LCPP}", 900)
        if rc != 0:
            raise StepFailed("could not clone llama.cpp: " + out[-300:])
        d["llama_cpp"] = "master (the user's commit could not be fetched)"
    rc, out = sh(f"git -C {LCPP} rev-parse HEAD", 60)
    d["llama_cpp_head"] = out.strip()[:12]
    # 2) base model config only (no weights): convert_lora_to_gguf.py needs it via --base
    os.makedirs(BASE_CFG, exist_ok=True)
    for repo in BASE_CONFIG_REPOS:
        try:
            shutil.copy(hf_hub_download(repo, "config.json", token=False), os.path.join(BASE_CFG, "config.json"))
            d["base_config_from"] = repo
            break
        except Exception as e:
            d[f"base_config_error_{repo}"] = f"{type(e).__name__}: {str(e)[:120]}"
    if "base_config_from" not in d:
        raise StepFailed("could not fetch the base model config.json")
    convert = f"{LCPP}/convert_lora_to_gguf.py {ADAPTER_DIR} --base {BASE_CFG} --outfile {GGUF_OUT} --outtype f16"
    # 3a) run it in the notebook's Python (it already has torch, transformers, safetensors, numpy)
    t0 = time.time()
    rc, out = sh(f"{sys.executable} {convert}", 1200, tail=30)
    d["convert_main_env"] = "ok" if rc == 0 else f"rc={rc}: {out[-600:]}"
    # 3b) if that failed: a separate venv with llama.cpp's own convert requirements
    #     (they pin transformers 4.57 and CPU torch, which would break Unsloth in the main env)
    if rc != 0 and minutes_left() > 8:
        venv = f"{WORK}/convert_venv"
        req = f"{LCPP}/requirements/requirements-convert_lora_to_gguf.txt"
        rc_v, out_v = sh(f"{sys.executable} -m venv {venv} || ({sys.executable} -m pip install -q virtualenv && "
                         f"{sys.executable} -m virtualenv -q {venv})", 600)
        rc_r, out_r = sh(f"{venv}/bin/python -m pip install -q -r {req}", 1500) if rc_v == 0 else (rc_v, out_v)
        d["convert_venv_install"] = "ok" if rc_r == 0 else f"rc={rc_r}: {out_r[-300:]}"
        if rc_r == 0:
            rc, out = sh(f"{venv}/bin/python {convert}", 1200, tail=30)
            d["convert_venv"] = "ok" if rc == 0 else f"rc={rc}: {out[-600:]}"
    d["convert_minutes"] = round((time.time() - t0) / 60, 1)
    if rc == 0 and os.path.exists(GGUF_OUT):
        d["converted_by"] = "llama.cpp convert_lora_to_gguf.py"
        _check_adapter_gguf(GGUF_OUT, d)
        return
    raise StepFailed("convert_lora_to_gguf.py failed; see convert_main_env / convert_venv above")


run_step("G", step_g, needs=("F",), min_minutes=3)

# %% [code cell 10]
# ===== CELL 10: STEP H - offer the GGUF adapter for download (sha256 and size printed) =====
def step_h(d):
    import hashlib
    h = hashlib.sha256()
    with open(GGUF_OUT, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    d["file"] = os.path.basename(GGUF_OUT)
    d["bytes"] = os.path.getsize(GGUF_OUT)
    d["sha256"] = h.hexdigest()
    print(f"GGUF {d['file']}: {d['bytes']} bytes, sha256 {d['sha256']}", flush=True)
    from google.colab import files
    files.download(GGUF_OUT)        # the browser saves it to the Downloads folder
    d["download"] = "offered to the browser (check the Downloads folder; compare the sha256)"


run_step("H", step_h, needs=("G",), min_minutes=0.5)

# %% [code cell 11]
# ===== CELL 11: FINAL REPORT, then release the GPU =====
try:
    print_report()
except Exception as e:
    print("report failed:", repr(e)[:300], flush=True)
    print(json.dumps(RESULTS, default=str)[:20000], flush=True)
if UNASSIGN_AT_END:
    print("\nReleasing the GPU in 20 s (time for the download to start). The outputs above stay in this tab.", flush=True)
    time.sleep(20)
    release_gpu("final cell")
