# Plan: the local model makes 3D parts on its own

Written 2026-12-14. A plan, nothing is built yet. The research behind it is in RESEARCH.md.

## The goal

You say what you want, from the phone or across the room. Jarvis, in local mode, makes the part without you at
the PC: it opens SolidWorks if it has to, builds the part, checks it, saves it, and sends you a picture when it is
done. It tells you plainly if it could not.

## Why it fails today

- The local model drives SolidWorks one small step at a time (plane, sketch line, extrude...). One request is
  30 to 40 round trips, and a 35B-A3B model loses track over a run that long (the research found the same
  warning about this model class).
- Measured in a 2026 benchmark: when models build through a list of commands instead of writing code, the share
  of broken results goes from 13 % to 67 % for the same model.
- It works out on its own every coordinate of every sketch. That is the hardest part for a small model, and
  nothing checks the sizes.
- Nothing stops it from saying "building it now" without building, or from asking you to open SolidWorks.

## What the research says (sources in RESEARCH.md)

- Writing one CadQuery script and repairing it from the error message is the approach every paper uses. With
  retrieval of examples and up to 3 repair rounds, a large model reached 99-100 % working parts (CADSmith, 2026).
- Simple parts (boxes, plates with holes, brackets, stands) are where models do well. Loft, sweep and shell
  (hulls, organic shapes) are where even GPT-5- and Claude-class models fail 70-90 % of the time. No local model
  has been shown to do those shapes freely.
- A script can run and still have the wrong size. Sizes must be checked in code (the bounding box against the
  numbers you said), not by eye. The picture check helps only on complex shapes and is right only about 2/3 of the
  time.
- Fine-tuned 3-7B models exist for CadQuery (one has a ready GGUF, about 5 GB), but they are trained on simple
  sketch-and-extrude parts. They are a backup, not the base.

## The design: three routes, picked by what you ask for

The local model does what it is good at (understand the request, pick numbers, write short code) and never the
part it is bad at (40 steps in a row, free-form organic shapes).

**Route 1: part families (the most common things you ask for).** A tested library of parametric parts, written and
checked once by me: box with lid, enclosure, plate with holes, bracket (L, U), stand (phone, tablet, laptop),
spacer or bushing, gear (Jarvis already has gear and fastener maths), shelf bracket, hook, cable clip, knob,
handle, and boat hull (a loft from a few numbers: length, beam, depth, bow shape, transom). The model's only job is
to pick the family and fill in a short list of numbers. Choosing a tool and filling its fields is what this model
already does well (108 of 108 in Jarvis's own tool-choice test). Expected result: right almost every time,
because the geometry code is fixed and tested.

**Route 2: one script for everything else.** For a part no family covers, the model writes one CadQuery script. It
gets in its prompt:
- a short cheat sheet of the CadQuery calls that work;
- about 10 worked examples;
- a list of common errors and their fixes.

The script runs in a separate process with a time limit. If it fails, the model sees the error and repairs it,
3 times at most. Then the code checks the result:
- it is one valid solid, not empty;
- its size matches the numbers in the request;
- its holes are where they were asked for.

Then the vision model looks at one picture, once. Loft, sweep and shell are only used through tested helper
functions (for example "hull from these sections"), never written freely.

**Route 3: an honest "no".** If a request needs what neither route can do reliably (a whole mechanism with moving
parts, a free-form organic shape), Jarvis says so and offers the closest family or a simpler version, instead of
trying for 20 minutes. Optionally, you can allow it to hand only that one part to Claude for a few cents.

## Hands-off: what changes around the build

1. Jarvis starts SolidWorks itself if it isn't running, and opens the finished part (STEP file) there. If
   SolidWorks can't be started, it still saves the STEP and STL files.
2. It never asks you to open anything, and never says it built something it didn't (the reply is written from
   what actually happened, not from what the model said).
3. When done: a phone notification with a picture of the part, its size, and where it's saved (STEP for
   SolidWorks, STL for printing). The part goes into the open project's folder if there is one.
4. Progress stays quiet. If you ask "is it done?", the answer comes from the job's real state.

**Trade-off you should know:** a part made this way opens in SolidWorks as an imported solid, without the
SolidWorks feature tree. You can still measure it, print it, cut it and edit faces. But you can't change
"Extrude1" afterwards, because there is no Extrude1. To change a size, you ask Jarvis and it rebuilds the part in
seconds. Today's route (the SolidWorks feature tree) stays available in Claude mode.

## Model

- Keep Qwen4-35B-A3B. The research found no evidence that a "coder" model of the same size does better at this,
  and swapping models before measuring is guessing.
- If Route 2 misses its target, try two backups on the same test set and keep the best:
  - Qwen2.5-Coder-14B, about 9 GB, loaded only for CAD jobs;
  - the CadQuery fine-tune (Qwen2.5-Coder-7B, GGUF about 5 GB). Its licence is non-commercial, which is fine for
    personal use.

## Proof before building it in: measured, with targets

A fixed test set of 30 requests, written before any code:
- 10 family parts ("a box 100 by 60 by 40 with a lid", "an L bracket for a 20 mm shelf");
- 12 free-form simple parts ("a plate 80 by 50 with four 5 mm holes 8 mm from the corners", "a cable clip for a
  6 mm cable");
- 5 harder ones (a hull, a funnel, a handle with a curve);
- 3 that should get an honest "no".

Each one is scored by code (valid solid, size right, holes right) and by a picture you or I look at.

**Targets to call it working:**
- Route 1 at least 28 of 30 runs right (each family part tried 3 times);
- Route 2 at least 10 of 12 right in size and shape;
- every Route 3 request answered honestly;
- no request takes longer than 3 minutes.

If Route 2 misses, the backup models are tried. If it still misses, Route 2's share shrinks and more families are
added. Nothing is called done until the numbers say so.

## Order of work (after the usage reset on 17 December)

1. **Proof (1 evening):** install CadQuery and PyVista (your OK needed: two packages, about 300-500 MB).
   Write the test set, run Route 2 with the local model alone (no Jarvis changes), and show you the numbers and
   pictures. This tells us how good the local model is at this before anything is built in.
2. **Families:** build and test the part families, including the hull.
3. **Route 2 in Jarvis:** script, repair loop, size checks, picture check.
4. **Hands-off:** open SolidWorks itself, open the result, phone notification with picture, honest status.
5. **Final test:** the 30 requests through real Jarvis in local mode, by voice, with you away from the PC. Then
   it's yours to judge.

## What it will not do (said plainly)

- Free-form sculpted or organic shapes from a one-line request, reliably, with a local model. Nobody has shown
  this, not even with the biggest models. Hulls work through the hull family, not freely.
- Whole moving mechanisms in local mode. Those stay in Claude mode.
- Editable SolidWorks feature trees from local mode (see the trade-off above).
