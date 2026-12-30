# Jarvis-CAD

Describe a part in plain words, and an AI model running on your own PC builds the 3D model. Jarvis-CAD is free, open source and made for students.

> **You:** Make a U channel, 40 mm wide and 20 mm tall, walls 2 mm, 150 mm long.
>
> **Jarvis:** Built your U channel, sir: 40 by 150 by 20 millimetres with 2 mm walls.

You get a STEP file for CAD programs, an STL for 3D printing, a picture, and the short Python script that made the part.

**It is early.** The free local route has only been tested on one PC, with a 16 GB graphics card. Making it work on an ordinary student laptop is the main goal, and it isn't there yet.

## What it can do

- **Make single parts from a sentence:** plates, brackets, boxes, spacers, channels, holders and similar, in millimetres.
- **Check its own work:** the finished part is measured. If it doesn't match the sizes the AI took from your request, the AI gets up to three tries to fix it.
- **Say no:** it turns down things it can't make reliably, such as sculpted figures and whole machines.
- **Test a part's strength (optional):** with the free program FreeCAD.

If you have SolidWorks and pay for Claude, it can also build editable SolidWorks parts and small mechanisms: see [The other way](#the-other-way-claude-and-solidworks).

## How well it works

We give the AI model 70 written requests and measure every part it makes: overall size, holes, volume, and whether it is one solid piece. Ten of the 70 are things it should turn down.

| Model, running on our PC | Passed | Typical time per request |
|---|---|---|
| Muse Glimmer 1.5 30B, first run | 70 of 70 | 28 seconds |
| Muse Glimmer 1.5 30B, second run | 66 of 70 | 27 seconds |

Read these with care:

- The slowest request took about 7 minutes.
- We picked one of the model's settings using 14 of these same 70 requests, so the result may be slightly flattering.
- The test checks sizes. It doesn't check whether a part prints well or is strong enough.
- On an earlier, different test of 30 requests, the 7B models we tried passed 7 at most. Smaller models are the ones that fit cheaper graphics cards, so this is the hard part.
- We also tried training a model ourselves. So far none of those versions has beaten the original.

The earlier tests and the test program are in [bench](bench).

## What PC you need

| | Tested | Not tested yet |
|---|---|---|
| Graphics card | NVIDIA RTX 4070 Ti SUPER with 16 GB. The model and its working memory fill almost all of it | 8 GB and 12 GB cards, AMD and Intel cards, laptops |
| RAM | 32 GB | 16 GB |
| Free disk space | About 20 GB, of which the AI model is 14 GB | |
| System | Windows 11 | Windows 10. Mac and Linux are not supported |

**With a smaller graphics card,** we can't promise that the local route works today. Testing small models for 8 GB cards is next on our list.

## Install

This is the free route: you type, and everything runs on your PC. It takes a few commands in PowerShell. You need [Python 3.12](https://www.python.org/downloads/), [Git](https://git-scm.com/) and an up-to-date NVIDIA driver.

**1. Download Jarvis-CAD**

```powershell
git clone https://github.com/s1drun/Jarvis-CAD.git
cd Jarvis-CAD
python -m venv .venv
.venv\Scripts\pip install -e .
copy config.example.toml config.toml
```

**2. Install the CAD engine.** [CadQuery](https://github.com/CadQuery/cadquery) builds the parts, in a Python folder of its own:

```powershell
python -m venv C:\cad-venv
C:\cad-venv\Scripts\pip install cadquery pyvista
```

**3. Get the program that runs the AI model.** From the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases), download the two Windows x64 CUDA 13.5 zips: the one starting with `llama-` and the one starting with `cudart-`. Unpack both into `C:\llama`, so that `C:\llama\llama-server.exe` exists. We tested build b13559.

**4. Get the AI model.** From [unsloth/Muse-Glimmer-1.5-30B-GGUF](https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF) on Hugging Face, download `Muse-Glimmer-1.5-30B-UD-Q3_K_XL.gguf` (14 GB) into `C:\models`.

**5. Tell Jarvis where they are.** Open `config.toml` in Notepad. Change the `home_city` line to your city (it is only used for the weather) and these two lines:

```toml
brain_mode = "local"
local_model = "muse-glimmer-1.5-30b"
```

Then add these at the end:

```toml
local_engine = "llama"
llama_server = 'C:\llama\llama-server.exe'
llama_args = '''-m C:\models\Muse-Glimmer-1.5-30B-UD-Q3_K_XL.gguf --load-mode none -ngl 99 -fa on -ctk q8_0 -ctv q8_0 --temp 1.0 --top-p 0.95 --top-k 64 --min-p 0.0 --parallel 1 -c 131072 --cache-ram 1024 --chat-template-kwargs '{"reasoning_effort":"medium"}' '''
cad_python = 'C:\cad-venv\Scripts\python.exe'
game_mode = false
```

`game_mode = false` matters: without it, Jarvis switches to Claude, a paid online AI, while a game is running. Two settings save a lot of ordinary RAM. Without `--load-mode none`, the model also filled about 14 GB of it on our PC, and strength tests couldn't run beside it. Without `--cache-ram 1024`, the model started small but grew to 7.6 GB as we used it. With both, it stayed under 3 GB in a test of about two and a half hours ([the measurements](bench/baseline/results-32gb.md)). We haven't measured whether going back and forth between long chats gets slower with the small cache.

## Make your first part

Close games and other programs that use the graphics card, then start Jarvis:

```powershell
.venv\Scripts\python -m jarvis --text
```

Type:

> Make a U channel, 40 mm wide and 20 mm tall, walls 2 mm, 150 mm long.

The first answer takes longer, because the model has to load. Your files are in `%LOCALAPPDATA%\Jarvis\cad_parts\U channel` (paste the first part, up to `cad_parts`, into the File Explorer address bar). With Python from the Microsoft Store, Windows puts them [somewhere else](docs/manual.md#settings-configtoml).

Open the STL in your slicer, or the STEP in FreeCAD or another CAD program. Type `quit` to stop.

**Tips**

- Give the sizes that matter, in millimetres, and say whether they are inside or outside sizes.
- Ask for one part at a time.
- To change something, say so: "make it 5 mm taller". Jarvis writes the part again.
- Measure the part in your slicer or CAD program before you print it.

## Test a part's strength (optional)

Unpack [FreeCAD](https://www.freecad.org/downloads.php) (tested with 26.3) and add its path to `config.toml`:

```toml
freecad_cmd = 'C:\FreeCAD\bin\freecadcmd.exe'
```

Make a part, then ask about it:

> **You:** Make a flat bar 100 mm long, 20 mm wide and 5 mm thick.
>
> **You:** How strong is that bar in PLA if the left end is fixed and 20 newtons push down on the right end?
>
> **Jarvis:** Fixed at the left with 20 N down on the right face, the Flat bar moves 14 mm on the right face and peaks at 24 MPa on the top face: a safety factor of about 1.4 for printed PLA.

(Shortened: Jarvis also lists what it assumed.) The test runs in the background, so wait for the result before you type `quit`. It took about a minute here, and matched a hand calculation for this simple bar. It is an estimate, good for learning and comparing ideas. Don't rely on it where a failure could hurt someone.

## What doesn't work yet

- **Small graphics cards and laptops.** Not tested, see above.
- **Assemblies and moving parts** in local mode. It makes one solid part at a time.
- **Free-form shapes** such as faces, animals and figures.
- **Editing by hand with a feature tree.** A local part opens in CAD programs as one solid. You can edit the script that made it, or ask again.
- **A one-click installer.** You need the commands above, and we haven't yet tried them on a completely fresh PC.
- **Getting it right every time.** AI makes mistakes. Always check the sizes.

## The other way: Claude and SolidWorks

With SolidWorks open and an Anthropic API key, Claude builds parts step by step in SolidWorks. You get a normal feature tree you can edit, and you can ask for small 3D-printable mechanisms such as gearboxes. This route costs money for every request, your messages go to Anthropic, and SolidWorks needs its own licence.

To set it up, copy `.env.example` to `.env`, put your key after `ANTHROPIC_API_KEY=`, keep `brain_mode = "api"`, and set a monthly spend limit in the Claude Console. Also run `.venv\Scripts\pip install pywin32`. More is under [SolidWorks](docs/manual.md#solidworks) in the manual.

## Extras

Jarvis started as a voice assistant, and those parts are still here: talking instead of typing, music, timers, notes, weather and a calendar. CAD comes first now. The extras and every setting are in the [manual](docs/manual.md).

## Privacy

In local mode your requests are answered on your own PC. In Claude mode they go to Anthropic. The details are in the [privacy policy](docs/privacy.md).

## Help and feedback

Something broke, or a part came out wrong? [Open an issue](https://github.com/s1drun/Jarvis-CAD/issues) with what you typed, what you got, and your graphics card. Results from other PCs help a lot right now.

## Licence

[MIT](LICENSE): free to use, change and share, with no warranty. CadQuery, FreeCAD, llama.cpp and the AI models have licences of their own.
