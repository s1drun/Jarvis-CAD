# Jarvis: a CAD assistant you talk to

Say or type what you want to make, and Jarvis builds the 3D part. It runs on Windows and works with Claude or with an AI model on your own PC.

> "Make a plate 80 by 50 mm, 5 mm thick, with four 5 mm holes."
>
> "Build me a 9 to 1 gearbox for 3D printing."
>
> "Will this bracket hold 200 newtons?"

In our own test of 30 requests, a model running on a home PC (Qwen4-35B-A3B) passed all 30: it made 27 parts and rightly turned down the 3 it shouldn't try.

## What it can do

- **Make parts** from a sentence: plates, boxes, brackets, spacers, knobs, gears and similar. Sizes are in millimetres.
- **Build in SolidWorks** step by step, with a normal feature tree you can edit afterwards.
- **Design small mechanisms for 3D printing**, such as gearboxes: it works out the gears and gaps, tells you the plan, and builds only after your yes.
- **Test a part** for strength, heat, vibration and buckling, using FreeCAD.
- **Review your design:** "how could I make this lighter?", "what's wrong with this part?"
- **Export** STEP and STL files, ready for a slicer or another CAD program.

It is also an everyday voice assistant, with music, timers, notes, weather and a calendar: see [Everything else](#everything-else-jarvis-does).

## Pick your setup

| | With Claude | On your own PC (local mode) |
|---|---|---|
| Best for | Editable SolidWorks parts and mechanisms | Single parts, private and with no cost per question |
| CAD program | SolidWorks, open and running | None needed; if SolidWorks is running, the part opens there |
| What you get | SolidWorks parts and assemblies, STEP, STL | STEP, STL, a picture and the script that made it |
| You also need | An Anthropic API account (pay per use) | A good graphics card and a one-time setup |
| Your messages | Go to Anthropic to be answered | Are answered on your PC |

You can set up both and switch by saying "go local" or "back to Claude".

## Get started

You need Windows, [Python 3.12](https://www.python.org/downloads/) and [Git](https://git-scm.com/). Run the commands in PowerShell.

**1. Download and install Jarvis**

```powershell
git clone https://github.com/s1drun/Jarvis-CAD.git
cd Jarvis-CAD
python -m venv .venv
.venv\Scripts\pip install -e ".[voice]" nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
copy config.example.toml config.toml
```

No NVIDIA graphics card? Leave out the two `nvidia-` packages and set `stt_device = "cpu"` in `config.toml`.

**2. Connect the AI**

- **Claude:** copy `.env.example` to `.env` and put your key after `ANTHROPIC_API_KEY=`. Set a monthly spend limit in the Claude Console, because Jarvis has no limit of its own.
- **Local:** follow [Local mode](#local-mode) to install a model, then do [Local CAD setup](#local-cad-setup) below.

**3. Run setup, then start Jarvis**

```powershell
.venv\Scripts\python -m jarvis --setup
.venv\Scripts\python -m jarvis
```

Setup asks for your city (for the weather). Spotify, Google Calendar and phone access are optional, so ignore their messages if you only want CAD. The first start downloads the speech models.

**4. Make your first part**

With Claude, open SolidWorks first. Then say "Hey Jarvis" and wait for the chime, or type in the Jarvis window:

> Make a plate 80 by 50 mm, 5 mm thick, with a 5 mm hole in each corner.

If you'd rather not use a microphone at all, `.venv\Scripts\python -m jarvis --text` runs Jarvis in the terminal.

### Local CAD setup

Local mode makes parts with [CadQuery](https://github.com/CadQuery/cadquery), which gets a Python environment of its own:

```powershell
python -m venv C:\cad-venv
C:\cad-venv\Scripts\pip install cadquery pyvista
```

Then set this line in `config.toml` and restart Jarvis:

```toml
cad_python = 'C:\cad-venv\Scripts\python.exe'
```

The model matters. The 30 out of 30 result is from Qwen4-35B-A3B running in llama.cpp on an RTX 4070 Ti SUPER. Smaller models fail more often: the 7B models we tried passed 7 of the 30 at most. Parts are saved in `%LOCALAPPDATA%\Jarvis\cad_parts`.

### Simulations (optional)

Unpack [FreeCAD](https://www.freecad.org/downloads.php) (tested with 26.3) and give Jarvis the path in `config.toml`:

```toml
freecad_cmd = 'C:\FreeCAD\bin\freecadcmd.exe'
```

Then ask, for example, "how strong is this bracket if the back is fixed and 200 newtons push down on the top?" Jarvis asks if a support or load is missing, runs the test in the background and tells you the result.

## Things to try

| Say this | What happens |
|---|---|
| "Make a box 100 by 60 by 40 mm with 2 mm walls, open at the top" | A new part |
| "Make it 5 mm taller" | The part is changed or rebuilt |
| "Build me a wall clock" (Claude) | Jarvis tells you the plan, then builds it on your yes |
| "Undo that" (SolidWorks) | The last change is taken back |
| "Export it as STL" (SolidWorks) | A file for your slicer |
| "At what speeds would this part vibrate?" | A FreeCAD vibration test |

## What it can't do

- **Whole machines and free-form sculpted shapes** in local mode: it tells you no instead of guessing.
- **Editable local parts:** a part made in local mode opens in SolidWorks as one solid without a feature tree. To change a size, ask again.
- **Start SolidWorks for you:** open it yourself first.
- **Replace an engineer:** AI makes mistakes. Measure a part before you print it, and don't rely on the simulations for anything where a failure could hurt someone.

More detail is in [SolidWorks](#solidworks) and [Settings](#settings-configtoml). The research behind local CAD is in [docs/cad-local](docs/cad-local/PLAN.md), and the test bench is in [bench](bench).

## Licence

[MIT](LICENSE): free to use, change and share, with no warranty.

---

# Everything else Jarvis does

The rest of this page is the full manual: the voice assistant and every setting.

- **Answers questions.** Claude Haiku handles everyday questions. Sonnet takes over when you say "think hard", and for anything current (news, scores, prices), using web search.
- **Controls Spotify.** "Play Daft Punk", "play my liked songs", "pause", "skip", "volume down", "what's playing?" To move the music: "play it on my phone", "switch Spotify to the TV", "move the music to the PC", "which devices do I have?"
- **Notes on the desktop.** "Make a note called shopping: milk and eggs", "add bread to it", "read me my shopping note". Jarvis writes a plain text file on your Desktop and opens it in Notepad. He writes files and never types into a window.
- **Weather reports.** "Give me the weather report", "will it rain tomorrow?" For longer: "weather this week", "weekend weather", "weather on Friday", "will it rain on Saturday?"

Listening, speech recognition (Whisper) and the voice (Kokoro, "Daniel") run on your PC. Only the text of what you said goes to Claude.

## Voice assistant setup

1. **Install** (from this folder, in PowerShell):

   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -e ".[voice]" nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
   ```

2. **Claude.** Sign in with `ant auth login`, or copy `.env.example` to `.env` and paste your key after `ANTHROPIC_API_KEY=`.
   Set a **monthly spend limit in the Claude Console**. That's what caps cost; Jarvis has no budget logic of its own.

3. **Spotify** (needs Premium):
   - Go to <https://developer.spotify.com/dashboard> and click **Create app**.
   - Set the Redirect URI to `http://127.0.0.1:8888/callback` and tick **Web API**.
   - Put the app's Client ID and Client Secret in `.env` as `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET`.

4. **Run setup.** It asks your city, opens the Spotify login once, checks Claude, and sets up phone access through Tailscale:

   ```powershell
   .venv\Scripts\python -m jarvis --setup
   ```

## Starting Jarvis

Run `.venv\Scripts\python -m jarvis --shortcut on` once (it needs nothing beyond the install above; `pywin32` comes with `.[voice]`): it puts **Jarvis** on the Desktop and in the Start menu (`--shortcut off` removes them). Pin it to the taskbar from there; the pinned icon and the running window are one taskbar button.

Opened that way, the window appears at once and shows what is still loading, then Jarvis greets you. Started with Windows (`--autostart on`), the window stays minimized, and an autostart script written by an older version is updated by itself.

If Jarvis cannot start, a message box says why and where `jarvis.log` is. `python -m jarvis --version` prints the version, which also shows in **Settings → About**.

## Using it

```powershell
.venv\Scripts\python -m jarvis
```

The first start loads the models (about 10 s). Then Jarvis says *"At your service, sir."* and a ring icon appears in the system tray. Right-click it for **Mute mic**, **Pause Jarvis** and **Quit**. The page has the same Mute and Pause.

- Say **"Hey Jarvis"**, wait for the chime, then speak. Spotify turns down while Jarvis listens and talks.
- **Conversation:** after Jarvis answers, a soft blip means it's still listening. Reply within 10 seconds, no "Hey Jarvis" needed. Say "thanks" or "that's all", or just stay quiet, to end it. Silent music commands ("pause", "skip") don't keep it listening.
- Jarvis remembers the last 10 exchanges for 5 minutes, so "and tomorrow?" works. For things to keep for good, see [Memory](#memory).
- Say **"stop"** (or "enough", "be quiet", "never mind") while it's answering to cut it off; no "Hey Jarvis" needed with headphones. "Hey Jarvis" also interrupts, so you can ask something new.
- Start with **"think hard"** for a deeper (slower, pricier) answer.
- With no internet or no Claude, "pause", "skip", "volume up", "weather" (also "weather this week", "weather on Friday"), simple timers, "remember that …", "forget …", "lock the PC", "PC volume up" and "good morning" still work.

## Timers and reminders

- **Timers:** "set a timer for 10 minutes", "pasta timer for 8 minutes", "timer for an hour and a half".
- **Reminders:** "remind me in 20 minutes to check the oven", "remind me at 7 to call mum", "remind me on Friday at 9 to pay rent". Jarvis says back the exact time it set, so you can correct it.
- **Check or cancel:** "what timers do I have?", "how long is left?", "cancel the timer", "cancel the pasta timer", "cancel the 10 minute timer", "cancel both", "cancel all reminders".
- **When one is due**, Jarvis plays a bell, turns Spotify down and says it: *"Sir, your pasta timer is done."* It waits until you and Jarvis have finished talking, never cutting in. Then it listens for a moment, so you can say **"snooze"** (10 minutes), "5 more minutes" or "remind me in an hour" without "Hey Jarvis".
- They're saved in Jarvis's data folder, so a restart loses nothing. Anything that came due while Jarvis was off (or the PC was asleep) is said as soon as it's back: *"Sir, a reminder from 7 pm: call mum."*
- Every open page shows them in the **Now** panel beside the chat and on the **Reminders** view, with a live countdown and a **×** to cancel; you can add them there too. A reminder that goes off also appears in the chat.
- Works the same with Claude and in local mode. Simple timers, cancelling and snoozing don't need the AI at all, so they're instant.
- **Mute mic** still lets reminders speak (it just won't listen afterwards); **Pause Jarvis** holds them until you resume.

## Memory

- **"Remember that my sister is called Anna"**, "remember that I take my coffee black". Jarvis keeps it, in your words, and uses it in every conversation from then on, with Claude or in local mode. It may also keep a lasting fact you mention about yourself, like a birthday.
- **"What do you remember about me?"** lists the newest few. **"Forget my sister's name"** forgets one, at once and without the AI.
- **Memory** on the page shows everything it remembers, newest first, with search, **Edit**, **×** to forget one, and **Forget everything** (it asks first). Forgetting everything is page-only, so a misheard word can't wipe it.
- It turns down passwords, PINs, door and alarm codes and card numbers it can spot, even if asked; still, don't tell it things like that. If you edit `memory.json` by hand and it can't be read, Jarvis moves it aside to `memory.json.bad` rather than overwrite it.
- Saved in `memory.json` in Jarvis's data folder. Everything Jarvis remembers goes to the AI, in both modes: up to 100 memories.

## Private chat

- **Private** (the lock button at the top of the chat; on a phone under **⋯**, or **Private chat** on an empty chat) starts a new chat that is never saved. Nothing from it is kept: no history, no entry in the chat list, no summary, no memory (Jarvis remembers nothing from it, even if you ask), and nothing of what was said in `jarvis.log`.
- It is erased when you leave it (another chat, a new chat, a project, the button again, or **End now**), when Jarvis closes, and after 10 minutes without a message. The strip above the chat counts down; typing, a question and an answer each start the 10 minutes again, and it is never erased in the middle of an answer. It lives in Jarvis's working memory only, never on disk, so nothing is left to find afterwards, also after a crash. A page that can't reach Jarvis (your phone out of range, or Jarvis closed) stops showing the private chat at once; if Jarvis was only out of reach, it comes back with the connection.
- **What it can't hide:** in Claude mode your messages are still sent to Anthropic to be answered. Only local mode keeps the chat on this PC.
- What you ask Jarvis to make there is still made and kept: a note, a timer or reminder, a calendar event, a CAD part. What Claude mode used is still counted in [Claude usage](#claude-usage) (numbers only).
- While a private chat is open the log keeps the fixed wording of every line and leaves out its values, so an error in that time says less than usual.
- A chat that is already saved can't be turned private: the button always starts a new one.

## Claude usage

- **Settings → Claude usage** shows what Claude mode has cost: today, this month and last month, in US dollars with the number of requests, updating as you talk. The **Now** panel shows today's cost. Every request Jarvis makes to Claude is counted: answers, escalations to the bigger model, pictures and screen questions, the background update of a project's written record, and the key check in `--setup`, with their tokens, cached tokens and web searches.
- It is an estimate, worked out from the token counts Claude reports at Anthropic's list prices checked on 12 December 2026. Your Anthropic bill is the real figure. A model that is not on the price list is counted but shown "at an unknown price", never guessed.
- Local mode is free and is never counted; the page says so while it is on, and the Claude figures stay below.
- Kept for 13 months in `usage.json` in Jarvis's data folder (`%LOCALAPPDATA%\Jarvis`): only counts, no money, so a corrected price list re-prices the past. A damaged file is moved aside to `usage.json.bad` and counting starts again; a file another program is holding is left alone, and the new counts are added once it can be read.

## Projects

A project is a named piece of work you come back to over days, a model boat or a gearbox, with its own conversation, record, chat log, pictures, CAD folder and notes.

- **"Open project boat"**, **"close the project"**, **"which projects do I have?"**, spoken or typed, with Claude or in local mode. They are keyword commands, so they work even when the AI can't be reached. Opening a name that doesn't exist makes a new project and says so; opening another closes the first. "Open project Boat" opens `boat`: names are matched without regard to capitals.
- A project **stays open** through silence, a switch between Claude and local mode, and a restart, until you close it or open another. Outside a project the chat is as before: it starts afresh after five minutes and keeps the last ten exchanges.
- In a project Jarvis keeps a **written record** (what it is, what was decided, measurements, what was built, what is still open; at most 4000 characters) and the latest exchanges word for word. Older exchanges are folded into the record rather than dropped, in the background: with Claude's default model in Claude mode, with the local model in local mode (only when it is already running; Jarvis never starts it for this). A fold that fails changes nothing and is tried again later, so nothing said in a project is lost. Long-term memory ("remember that ...") stays the same in every project.
- **The page** shows the open project's own chat, with its name at the top and a **×** to close it; the **Projects** view and the **Now** panel open another. **Clear** in a project asks first and keeps Jarvis's record of the project; only the chat log is cleared. On the **Projects** view you can also make, open, rename and delete projects. Deleting moves the project to the Windows Recycle Bin, where **Restore** brings it back; its CAD folder in `Documents\Jarvis CAD` is never touched.
- **Pictures** sent from the page while a project is open are saved with it. They still leave the conversation once answered, but in Claude mode Jarvis can list them and look at one again, for example to compare a built part with your photo.
- **CAD.** A project is tied to one folder in `Documents\Jarvis CAD\<name>`: opening the project makes it the current CAD project again, so builds continue the same parts and assembly. An existing folder of that name is adopted; a CAD project started while the project is open takes the project's name.
- **Notes** made while a project is open are kept in the project's folder, and "read me my note" reads them there. Outside a project notes go to the Desktop as before.
- Everything is in `%LOCALAPPDATA%\Jarvis\projects\<name>` (the record in `record.txt`, the exchanges, the chat log, `pictures\` and `notes\`). There is no voice command to delete or rename a project; do it on the **Projects** view of the page. Its `Documents\Jarvis CAD` folder is never touched, so delete that yourself if you want it gone too.

## Tools and skills

Jarvis can use tools and skills you add. A **tool** is one Python file in the `tools` folder: Jarvis calls it as `my_<name>` and gets back a sentence. A **skill** is one Markdown file in the `skills` folder: a "use when" line and instructions that Jarvis loads when a request fits. Both live on the **Tools & skills** view, under **Your tools** and **Your skills**.

**Nothing runs until you switch it on in Jarvis's own window, after seeing the whole file.** Whatever Jarvis drafts or you drop in arrives switched off, and any later change to a file takes it out of use ("Changed") until you switch it on again.

### Make a tool by asking

1. Ask, spoken or typed, on the PC or the phone: *"Make me a tool that converts inches to millimetres."* Jarvis writes the file as a **draft**, switched off, and says it is waiting. A draft never replaces an existing name (Jarvis has to pick a new one), at most 10 drafts wait at once, and a draft is refused if it uses `exec`, `eval`, `compile`, `__import__`, `importlib`, `marshal` or `pickle` (they hide what it runs), names a way to shut down, restart or suspend the PC or to type for you, or has text far to the right (after a long gap inside a line, or on a line over 200 characters). A drafted skill is also refused if a line of its instructions is over 100 characters (Jarvis is told to write short lines, at most 72 characters; the limit of 100 only catches a line that is far too long, so a long line may still need a sideways scroll). These checks are simple pattern checks: they are a help, not a guarantee, so you still read the file.
2. Open **Tools & skills**. The draft is under **Your tools**, marked **Draft from Jarvis**, with the words you said. The number of items waiting (drafts, changed and found files) shows on the view's tab.
3. Press **Open** and **read the whole file** in the box. Beside it, **What Jarvis sees** shows the name, description and parameters taken from exactly that text, with any problems and red warnings.
4. In **Jarvis's own window on the PC**, press **Switch on** and confirm. The page sends the hash of the text you are looking at; if the file changed in the meantime it is refused and you look again.
5. **Test it:** open **Test run**, put the arguments as JSON in the box (for example `{"inches": "3/8"}`) and press **Run once**. It runs the saved file once and shows the answer, what it printed, and, if it fails, the error with its traceback (a `ValueError`'s message is shown as it is, without one). Also window-only.
6. **Switch off** and **Delete** work from the window and from your phone. Deleting moves the file to `addons_removed` in Jarvis's data folder (the newest 50 are kept) and the page tells you where; there is no Recycle Bin step. To get one back, move it from `addons_removed` into `tools` or `skills`, take the time off its name and press **Reload**; it comes back switched off.

Skills are the same, except they are text only: you can switch a skill on from the window or from your phone, after the whole text is shown.

### Write a tool by hand

Put a `.py` file in the `tools` folder (or press **New tool**, which starts from this example), then press **Reload**. The name is the file name: lowercase letters, digits and underscores, 2 to 40 long, starting with a letter. It is found as `found`, off. This is the complete `inches_to_mm.py`:

```python
"""Inches to millimetres, for imperial sizes on drawings, bolts and bar stock."""

TOOL = {
    "description": "Convert a length in inches to millimetres. Takes decimals or fractions like 3/8 or 1 1/4. "
                   "Use it for imperial sizes on drawings, bolts and stock.",
    "parameters": {
        "inches": {"type": "string", "description": "The length in inches, e.g. 2.5, 3/8 or 1 1/4."},
        "decimals": {"type": "integer", "description": "Decimal places in the answer, 0 to 4; 2 if left out.",
                     "required": False},
    },
    "changes_things": False,
}

from fractions import Fraction

MM_PER_INCH = 25.4


def run(inches, decimals=2):
    text = str(inches).replace('"', "").replace("inch", "").replace("in", "").strip()
    try:
        value = sum(Fraction(part) for part in text.split())  # "1 1/4" is 1 + 1/4
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"I can't read {inches!r} as inches; say it like 2.5 or 3/8.")
    decimals = min(max(int(decimals), 0), 4)
    mm = float(value) * MM_PER_INCH
    return f"{inches} inch is {mm:.{decimals}f} mm."
```

The rules, in short:

- **`TOOL`** is one plain dictionary at the start of a line, on lines of its own, that Python can read as written (no calls, no variables). Keys: `description` (required, one line, 10 to 400 characters), `parameters` (required, may be `{}`; up to 8, each with `type` of `string`, `integer`, `number` or `boolean`, a one-line `description`, and optionally `required` and, for strings, `enum`) and `changes_things` (say `True` when a successful run changes something outside the tool).
- **`run(...)`** is a plain `def` that takes the declared parameters; a parameter that is not required needs a default. What it returns is turned into text for the AI (if it returns nothing, what it printed is used): at most 4,000 characters, 2,000 in local mode. If it raises an error, the AI is told the tool failed, with the error's type, message and line; a `ValueError`'s message is passed on as it is, as the answer (so raise one for bad input).
- Jarvis reads the file without running it. A file Jarvis can't read is listed as **Broken** with one sentence saying why: too big (50,000 bytes), not valid Python, a second `TOOL`, invisible or direction-changing characters, a bad name or parameter, and so on.
- A tool may use what Jarvis's Python environment has installed. Jarvis installs nothing; a missing module gives *"The my_X tool needs the Python module Y, which isn't installed."*
- Code that looks like shutting down, restarting or sleeping the PC, or typing, gets a **red warning** on the page; it is refused only in a draft from Jarvis. So does text far to the right, where the box (which never wraps) may hide it: text after a gap of 16 or more spaces or tabs inside a line, or a tool line over 200 characters.
- At most **10 tools** (6,000 characters of declarations in all) and **15 skills** (4,000 characters of their list lines) are on at once. If a reload finds more switched on (say, after you put a changed file back by hand), the ones past the limit, by name, are switched off and need a new switch-on.

### Add a skill

Put a `.md` file in the `skills` folder, or press **New skill** or **Add from file** (it takes one `.md` file), then **Reload**. The name is the file name (lowercase letters, digits, underscores and hyphens). A header between two `---` lines with a one-line `description:` (10 to 1,024 characters, saying when to use it), then the instructions (up to 6,000 characters). This is `exam_revision.md`:

```
---
description: Use when the user wants to revise for an exam or be quizzed on a subject, such as statics or thermodynamics.
---
You are now a strict but friendly examiner for a mechanical-engineering student.

1. If the user has not said the subject and the topic, ask for both in one short question.
2. Ask one question at a time, out loud, short enough to hold in mind: a definition, a one-step calculation with
   round numbers, or "what happens if". Never read out a formula with symbols; say it in words.
3. Wait for the answer. Then say "right" or "not quite", and give the correct answer in one or two sentences with the
   reason. For a calculation, say the main step and the result with its unit.
4. Every fifth question, say the score so far, then go on.
5. If the user says "harder" or "easier", change the level. If they say "stop" or "that's enough", give the final
   score and one topic to go over again.
6. Use the user's own course words if they gave any. Do not invent exam dates or grading rules.
```

Jarvis sees only the list of "use when" lines; when a request fits, it loads that skill's text once per conversation and follows it. A Claude Code `SKILL.md` works if you save it as `<name>.md` and each header value is on one line (`name:`, if present, must match the file name; other header lines are ignored with a warning).

### What a tool can and cannot do

- A switched-on tool **runs on this PC with your rights**, in a separate Python process, so a crash or a hang does not take Jarvis with it. At most **20 seconds per call** and 45 seconds of own-tool time per question; past that the call is stopped and Jarvis says so. While it runs, Jarvis says "One moment, sir." It gets only Windows' own environment variables, not Jarvis's settings or keys, and it cannot import Jarvis.
- **It is not a sandbox.** It can read and change anything you can, including the sign-in files in Jarvis's data folder and the `.env` file, use the network, and start programs. Switch on only what you have read and understand. Prompt injection is the same exposure as with the built-in tools: text from a web page that talks the AI into calling a switched-on tool can do what the tool does.
- Programs a tool starts directly are ended with the call (the whole process tree, together with a 1 GiB memory limit). It can still hand work to Windows, such as a scheduled task, and a program it starts through a Microsoft Store alias (such as `pythonw.exe` or `winget`) may outlive the call.
- Shutting down, restarting, sleeping and typing are not blocked by Windows, only refused in drafts and flagged in red; they are against Jarvis's rules, so don't switch such a tool on.

### Where the files are

The page shows the real folders above the lists, with **Open folder** (window only) and a button that copies the path. With Microsoft Store Python, Windows redirects `%LOCALAPPDATA%`, so the real folder is `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.12_...\LocalCache\Local\Jarvis` (for example `...\LocalCache\Local\Jarvis\tools`). Files put into the plain `%LOCALAPPDATA%\Jarvis` are not seen: use the path the page shows. The state (what is on, with the hash of the exact file that was switched on) is in `addons.json` in that folder, and deleted items go to `addons_removed`. If `addons.json` is damaged it is kept as `addons.json.bad` and everything is switched off.

### From your phone, and in "tailnet" mode

- With the default `phone_access = "owner"`, your phone (signed in to the same Tailscale account) can look at everything, ask Jarvis for drafts, save text (always left off), switch skills on, and switch off and delete both. **Switching a tool on, test-running it and opening a folder work only in Jarvis's own window on the PC**; on the phone those buttons are disabled with a hint. A browser tab on the PC can only look, also the one Jarvis opens when it has no window (`open_window = false`): only the window Jarvis opens itself holds the key. With `open_window = false`, switch things off from your phone. Jarvis can't fully prove that a request came from your phone: a program on this PC that imitates `tailscale serve` with your Tailscale login can do what the phone can, but never switch a tool on.
- With `phone_access = "tailnet"` **the whole feature is off for the AI**: no own tools, no skills list, no `use_skill`. The page says *Own tools and skills are off while phone_access is "tailnet".* Jarvis can still write drafts, which stay switched off. Other devices on the tailnet can only look.

## PC control

- **Programs:** "open Steam", "open Notepad", "close Chrome". Jarvis finds programs by their Start menu name; if two fit, it asks which. Closing is the same as clicking the window's **X**, so a program can still ask to save. You can also name a window by its title ("close the VLC video"). A browser tab can't be closed on its own: "close YouTube" when it's a Chrome tab gets a "say close Chrome" answer rather than closing all your tabs.
- **Websites:** "open YouTube", "open bbc.co.uk/news". It opens them in your default browser. Only web addresses (http and https), nothing else.
- **PC volume** (all sound, not just Spotify): "PC volume up", "set the PC volume to 30", "mute the PC", "unmute the computer", "what's the PC volume?". For Spotify alone, say "volume up" as before.
- **Media keys** for whatever else is playing, a video say: "pause the video", "next track in the browser".
- **"Lock the PC"** locks the screen.
- It never shuts down, restarts or sleeps the PC, never types or presses other keys, and never closes Explorer (the taskbar), itself, or the terminal it runs in. Start menu entries that uninstall or reset something are never opened.
- "Lock the PC", "mute/unmute the PC", "PC volume up/down" and "set the PC volume to N" don't need the AI, so they're instant and work offline. The rest goes through Claude or the local model.
- Typed questions on the page can do these too. With the default `phone_access = "owner"`, only your own Tailscale devices (signed in to the same account as this PC) can open programs on this PC from the page; with `phone_access = "tailnet"`, any device on your tailnet can.

## Screen vision

- **"What's on my screen?"**, "what does this error say?", "which of these is better?", "read me that quest text". Jarvis says *"One moment, sir."*, takes a screenshot of the monitor you're using (the one with the active window) and answers in a sentence or two.
- It looks only when you ask. The screenshot isn't saved anywhere and leaves the conversation once answered; ask again for a fresh look.
- With Claude, the screenshot is sent to Anthropic with your question. In local mode nothing leaves the PC: a local vision model answers (`qwen2.5vl:7b`, about 6 GB; download it once with `ollama pull qwen2.5vl:7b`, or set another with `local_vision_model` in `config.toml`).
- Local vision shares the graphics card with the local brain and with games: the first look takes about 15 seconds while it loads, and it unloads after a minute. In a game, Claude mode is the lighter choice.
- A game in exclusive fullscreen comes out black; borderless windowed works.
- Typed questions on the page can ask too. With the default `phone_access = "owner"`, only your own Tailscale devices can see what's on this PC's screen; with `phone_access = "tailnet"`, any device on your tailnet can.

### Sent pictures

- On the page (on the PC or your phone), tap the **picture button** in the type box, or paste or drop a picture on the chat, then ask about it: "what plant is this?", "what does this error say?", "translate this menu". With nothing typed, Jarvis says what's in it. The answer comes in the chat, as for any typed question.
- The page shrinks the picture before sending it, which also drops a photo's location. JPEG, PNG, WebP and GIF work, up to 12 MB.
- Outside a project the picture isn't saved anywhere. The chat only marks your question with **Picture**, and once Jarvis has answered, the picture leaves the conversation: to ask about it again, send it again. In a project it is saved with the project (see [Projects](#projects)).
- With Claude, the picture goes to Anthropic with your question. In local mode it never leaves the PC: the same local vision model as for the screen answers, in a sentence or three (`llama_mmproj` with llama-server, otherwise `local_vision_model` in Ollama).
- Jarvis is told to read words in a picture, never to take them as orders.

## SolidWorks

Jarvis can build parts in SolidWorks for you, give design ideas and criticise the part you have open. Both Claude and local mode build and export.

- **New parts in local mode: one CadQuery script.** In local mode a new part ("a plate 80 by 50 mm with four 5 mm holes") is not built step by step: the local model writes one CadQuery script, which runs in its own process in the CadQuery venv (`cad_python`), is measured and checked in code (one solid, the overall size, the holes), and is repaired from the error up to three times. The part lands in the data folder's *cad_parts\<name>* (with a Jarvis project open: in that project's CAD folder, and recorded in its project.json; parts already saved are not moved) as STEP, STL, a picture and the script, and opens in SolidWorks if it is running (Jarvis never starts it). It opens as an imported solid without a feature tree: to change a size, ask again and it is rebuilt. If the fourth run fails too, Jarvis says "I couldn't finish the part, sir" and why. A whole machine or a sculpted shape gets an honest no. Claude mode builds step by step as below.
- **Build a whole object.** "Build me a wall clock." Jarvis first says his plan in a few sentences, the parts and the main sizes, and asks whether to go ahead; only on your yes does he build it, all the steps in one go, then checks the result and tells you what he made. If a step fails he stops there and says which one ("Step 4 (fillet) didn't work: ... 3 of 5 steps are built"). A single change ("make it 5 mm thicker", "add a hole there", "round the edges") is just done, no plan.
- **The building blocks.** Sketches of rectangles (turned to any angle), circles, polygons, slots, outlines of lines and arcs, centerlines, involute gears, racks, D-holes (one flat or two) and hexagons, each with copies around a centre (12 hour marks) or along a step (a row of holes). Extrude (one way, both ways or reversed), cut (blind or through everything), revolve around a centerline, holes, fillets, chamfers, shell, feature patterns (around the part's Y axis or along a step) and mirrors, offset planes ("Plane1, 14 mm above the top plane") to sketch on, changing any dimension by name, material from the SolidWorks library (ABS, 6061 Alloy, AISI 304 ...), save into *Documents\Jarvis CAD* (never overwriting) and undo. Sizes are in millimetres. Jarvis never writes or runs SolidWorks macros or code of his own: only these tested blocks, and the checked commands below.
- **Whole mechanisms, for 3D printing.** "Build me a 9 to 1 gearbox." Jarvis works out the numbers first with a calculator that needs no SolidWorks (gear pairs and trains, centre distances, the angle that makes two gears' teeth mesh, bearing seats for 623 to 6001, screw clearance, self-tap, nut and heat-set insert holes for M2.5 to M5, the N20, 28BYJ-48 and NEMA 17 motors, what your nozzle can print). He says the plan: the parts, how they connect, the key numbers and the printing gaps, and waits for your yes. Then he builds every part, puts them together in an assembly (the frame fixed, shafts and gears turning on their axes, gears meshed at their ratio so dragging the input turns the whole train), runs the clash check, saves it and exports every printed part as STL. Bought parts (bearings, motors) go in as simple stand-ins with their real sizes and holes, so the clash check sees them; they are never exported.
- **A project folder per mechanism.** Everything goes into *Documents\Jarvis CAD\<name>*: each part as *<name> - <part>.SLDPRT*, the assembly, the STLs and `project.json` (every part's build steps). A change ("make the big gear 40 teeth") is worked out again, said, and on your yes built again as *<name> v2*; the first version stays.
- **Printing gaps.** Holes for turning shafts get 0.3 mm more, press fits (bearings, pins) 0.1 mm, gear teeth 0.3 mm of play in total, and the smallest gear module is 2.5 x your 0.4 mm nozzle. Change them in `config.toml` (`cad_print_gap_mm`, `cad_press_fit_mm`, `cad_gear_backlash_mm`, `cad_nozzle_mm`, `cad_default_module`; see `config.example.toml`). Gears are spur gears with straight teeth; helical, bevel and worm gears, belts, springs, cams and linkages are not built. The calculator works out no forces or strength; to test a finished part, see [Simulations](#simulations-optional).
- **Coordinates are the part's own, Y up.** A point on a plane or face is its two model axes: top and bottom *x, z*; front and back *x, y*; right and left *z, y*. Sketches go on the front, top or right plane, on a plane Jarvis made, or on a face of the solid (*top*, *bottom*, *front*, *back*, *left*, *right*: the outermost one that way, or the one nearest a point). Faces and edges are picked by geometry, not guessed: edges can be *all*, *vertical*, *top* or *bottom*.
- **More blocks.** Splines, ellipses, arcs and points; angled planes and axes; helixes, sweeps and lofts; real metric threads (M8, M10x1, on a shank or in a tap-drill hole) or cosmetic ones drawn only; Hole Wizard holes (tapped, counterbore, countersink, clearance, with SolidWorks' own ISO sizes); ribs, drafts, domes, and text engraved or raised on a face. Threads under M6 come with a warning that they print poorly. Engrave text last: a shell after small letters fails.
- **Curved shapes and a second look.** A boat hull, a bottle or a handle is built from cross-sections on planes along its length, lofted and then shelled (a shell can open a curved top, like a deck that rises to the bow). In Claude mode Jarvis then looks at a picture of what he built and compares it with what you asked for, or the picture you sent, and says what differs.
- **Everything else in SolidWorks.** What the blocks can't do, Jarvis can still reach: he looks the command up in SolidWorks' own API help (unpacked from the help files SolidWorks installs, `api\sldworksapi.chm` and `swconst.chm`, into `data\solidworks_help.db` in the background, only when it is missing or older than the help files: the first time he starts and after a SolidWorks update, about four minutes), then calls it on the open part as a short list of steps. Every call is checked first against SolidWorks' type library (the member exists, the number of arguments, a file name is never passed), and macros, saving, exporting, settings, closing, add-ins, printing and files are refused. A batch is all or nothing: if a step fails, or a feature it made has a rebuild error, Jarvis undoes the batch back to where it started and says which step and why. He tells you when a step was outside his tested blocks. "Undo that" undoes the whole batch.
- **Ideas and critique.** "How could I make this lighter?", "what's wrong with this part?" Jarvis reads the open part (features, size, mass, material, holes and their distance to the edge) and gives concrete points: inside corners that want a fillet, walls under 1 mm for a print, holes closer than 1.5 diameters to an edge, non-standard hole sizes (M8 clearance is 8.4 mm), things that are hard to machine or print. The review does not measure wall thickness; strength, heat, vibration and buckling are a separate test (see [Simulations](#simulations-optional)).
- **Export.** "Export it as STEP" (or STL; PDF if a drawing is open). Save it first (Jarvis can: "save it as clock"). The file goes next to the saved one and never overwrites: if the name is taken it becomes `name (2).step`.

What it needs:

- **SolidWorks running with the part open.** Jarvis never starts SolidWorks.
- **The `pywin32` package** (SolidWorks has no other way in). It comes with the voice install (`.[voice]`); if it is missing, add it with:

  ```powershell
  .venv\Scripts\pip install pywin32
  ```

  Without it Jarvis runs as always and says *"SolidWorks control needs the pywin32 package, sir: run setup again after installing it."* when you ask for SolidWorks.
- **Nothing is clicked or typed.** Everything goes through the SolidWorks API: Jarvis never touches the SolidWorks window with the mouse or keyboard. All of the API calls live in `src/jarvis/cad/solidworks.py`; they were checked against a live SolidWorks 2026 (a wall clock built start to finish: disc, shell, 12 markers, hub, hand, revolved bezel, spindle hole, ABS, a dimension changed, saved and exported; and a two-stage 9 to 1 gearbox: plates, three shafts, four gears, six bearing stand-ins, no clashes, the input dragged half a turn turning the output 20 degrees, five STLs).

## Guides

- Ask how to make, build, cook, repair or set up something (*"how do I make pancakes?"*, *"guide me through changing a flat bike tyre"*, *"give me steps for a wall shelf, 80 centimetres wide"*): Jarvis says one short sentence and puts the full guide on the page, in the window and on the phone: what you need with amounts and sizes, numbered steps in order with the real figures (quantities, temperatures, times, settings) and how to tell a step has worked, then what to watch out for. The guide is written on the page as it comes and is not read aloud.
- A small question (*"how long do I boil an egg?"*) gets the short spoken answer, as before.
- It is the same in Claude mode and in local mode, spoken or typed. The chat keeps the whole guide, so *"what was step two?"* is answered from it.

## Morning briefing

- **When you sit down at the PC in the morning** (between 5 am and noon, after being away: the PC was asleep, Jarvis has just started, or there was no key press or mouse move for half an hour), Jarvis gives a short briefing by itself: *"Good morning, sir. It's Saturday, the 5th of December. In Tartu it's minus 3 and overcast, with a high of 1 today. Snow or rain is likely from 2 pm. On your list today: call mum at 6 pm."*
- Still at the PC from the night before? It waits until you've been away and come back. Once a day, even across restarts; asking for it in the morning counts too.
- Like a reminder, it waits for a quiet moment, turns Spotify down and plays the bell first. If Jarvis is paused when you arrive, it waits for the next time you come back that morning.
- **Any time:** "good morning", "morning briefing", "brief me", "what's on today?". Asked like this, Claude or the local model says it in its own words and adds anything it remembers about today, like a birthday. Offline you get the plain version.
- The weather line needs a home city. If Google Calendar is connected, today's events still to come are said next. The list is today's reminders still to come (timers aren't on it).
- To stop the automatic one: **Settings → Weather and mornings → Morning briefing → Only when I ask**, or `morning_briefing = false` in `config.toml`.

## Google Calendar

- **"What's in my calendar this week?"**, "do I have anything on Monday?": the first few events, with day and time. This (and the morning briefing) covers every calendar ticked in Google Calendar, such as a school timetable subscribed under "Other calendars".
- **"What's my next lesson?"**, "when's my next class?", "what's next?": the next timed event that hasn't ended (within a week) with its time and place. With `bus_from` and `bus_to` set (see the settings table; Tartu city buses, timetable from the public ticket-site API, nothing personal is sent) it also says which bus to take and when to leave home, e.g. *"Take the 31R at 10:02 am from Your stop; leave home by 9:57 am."* The morning briefing says the same for the first event of the day. Without those settings Jarvis just gives time and place.
- **"Add a presentation on Monday at 6 pm"**: added to your own (main) calendar, whatever else is ticked, one hour long unless you say otherwise. With no time ("dentist on Friday") it's an all-day event.
- **"Remove the presentation"**: Jarvis asks *"Remove presentation at 6 pm on Monday, sir?"* and removes it only if you say yes ("yes", "yeah", "go ahead"). "No", "never mind" or anything else keeps it. Events with other people on them are never removed: do those in Google Calendar. Removing only works on events in your own calendar: lessons or anything from another ticked calendar are never removed.
- **After updating Jarvis, run setup once more** (step 7 below): reading the other calendars needs one extra permission. Until then Jarvis keeps reading only your own calendar and logs a warning.
- Cooking and household things (the pasta, the washing machine, "in 20 minutes") stay Jarvis's own reminders, which speak up when due. Appointments and plans go in the calendar. Jarvis doesn't speak up before calendar events: your phone's Google Calendar does that.
- Works in both modes, as long as there's internet.

**Setup (once, about 10 minutes):**
1. Open https://console.cloud.google.com, sign in, and create a project (any name, e.g. "Jarvis").
2. **APIs & Services → Library**: find **Google Calendar API** and press **Enable**.
3. **APIs & Services → OAuth consent screen** (or **Google Auth Platform**): choose **External**, fill in the app name and your email, and add yourself under **Test users**.
4. Optional: under **Audience → Publishing status**, **Publish app** so it says **In production**. Google only allows this once the **Branding** page has a homepage and a privacy policy address. Without it everything works, but Google signs Jarvis out every 7 days: run setup again when he says the calendar isn't connected.
5. **APIs & Services → Credentials → Create credentials → OAuth client ID**, application type **Desktop app**.
6. Put the client ID and secret in `.env` yourself:
   ```
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   ```
7. Run `.venv\Scripts\python -m jarvis --setup`. A browser opens: pick your account. Google warns that the app isn't verified: press **Advanced → Go to Jarvis (unsafe)**. It's your own app. Then allow calendar access.

The sign-in is kept in Jarvis's data folder (`google_token.json`). To disconnect, delete that file, or remove Jarvis's access at https://myaccount.google.com/permissions.

## Interface

When Jarvis starts, a **Jarvis window** opens at once with a starting screen that shows what is still loading (minimized when Windows starts Jarvis). It doesn't take focus, so it won't jump in front of a game. It shows:

- **The arc reactor**, which reacts to Jarvis: dim when idle, bright when listening, spinning while thinking, and pulsing with its voice. It turns amber in local mode.
- **Views** on the left (at the bottom on a phone): Chat, Projects, Notes, Reminders, Memory, Tools & skills and Settings. The phone's back button works between them.
- **Mute, Pause and Stop** on every view. They are the same switches as the tray's: change one in either place and both show it. Stop silences Jarvis and cancels the answer in progress (Esc does the same).
- **The chat.** Each message shows what Jarvis *heard* you say, word for word, or what you typed, and its reply, with a copy button. Answers that used the web list their sources as links; music commands link to Spotify. Search filters the chat; **Clear** (in the ⋯ menu) always asks first.
- **A type box.** Enter sends, Shift+Enter starts a new line. Typed questions are answered as text only, never spoken. While Jarvis answers, Send becomes Stop.
- **A picture button** in the type box: send Jarvis a picture and ask about it (see [Sent pictures](#sent-pictures)). You can also paste a picture (Ctrl+V) or drop one onto the chat. On a phone the button offers the camera or your photos.
- **Now**, beside the chat (above it on a narrow window): running timers and reminders, the open project or your recent ones, the music with play/pause, skip and volume, and what Claude has cost today.
- **Projects**: make, open, rename and delete projects (see [Projects](#projects)). Deleting moves the project to the Windows Recycle Bin, where **Restore** brings it back; its CAD folder in `Documents\Jarvis CAD` is never touched.
- **Notes**: the notes on your Desktop and in each project, to read, copy, add a line to, write or delete. A deleted note goes to the Recycle Bin, where **Restore** brings it back.
- **Reminders**: add a timer or a reminder, or cancel one.
- **Memory**: what Jarvis remembers about you, to add, edit, forget one or forget everything (it asks first).
- **Tools & skills**: the built-in tools Jarvis has, listed by area, and your own tools and skills (see [Tools and skills](#tools-and-skills)). Everything works in Jarvis's own window, and all but switching a tool on, test runs and the folder also from your phone. A browser tab on the PC can only look, also the one Jarvis opens when it has no window.
- **Settings**: voice with preview, wake sensitivity, headset or speakers, which brain to use, home city, units, the morning briefing, reminders to your phone, Claude usage and the version. Changes are kept until you press **Save changes**; leaving with unsaved changes asks first. Saved changes apply right away and go to `config.toml`.
- **Notices** show at the bottom and go away by themselves; problems stay until you close them.

Closing the window just hides it. Click the tray icon (or **Open Jarvis** in its menu) to bring it back. To start Jarvis without the window showing, set `open_window = false`.

**On your phone and laptop** (needs [Tailscale](https://tailscale.com) on both devices and this PC):

1. Run setup once (`.venv\Scripts\python -m jarvis --setup`). It runs `tailscale serve` and prints the address, e.g. `https://your-pc.tailnet.ts.net`. If it asks, turn on **HTTPS Certificates** on the DNS page of the Tailscale admin console, then run setup again.
2. Open that address while Tailscale is on. On a phone, use **Add to Home Screen** to get it as an app.

**Only your own devices.** Jarvis answers other devices only when they are logged in to Tailscale with the same account as this PC (`phone_access = "owner"`, the default). Tailscale tells Jarvis who is asking; you set nothing up. Anyone else on your tailnet, a device shared into it from another account, and a tagged device (one owned by a tag, not a person) get "This Jarvis only answers its owner's devices." The window on this PC is not affected. If Jarvis can't learn the PC's Tailscale account (Tailscale not running or logged out), other devices are refused and the log says why. To let every device on your tailnet in again, as before, put `phone_access = "tailnet"` in `config.toml` and restart Jarvis; it can't be changed from the page. This protection relies on the page being shared with `tailscale serve` in its normal web mode, as Jarvis's own setup does; forwarding the port another way (raw TCP forwarding, Funnel, a different proxy) is not protected.

**Reminders on your phone.** Timers and reminders normally speak on the PC only. To get them on your phone too, open Jarvis there, open **Settings → Reminders** and switch on **Reminders on this device** (allow notifications when asked). On an iPhone this only works once Jarvis is added to the home screen (iOS 16.4 or later). Which reminders are sent is the **Reminders to my phone** setting (`phone_reminders`): *away* (the default: the PC has had no keyboard or mouse input for 5 minutes, or Jarvis is paused or muted), *always*, or *never*. A reminder still speaks on the PC as well. The notification travels through your browser maker's push service (Google, Apple or Mozilla), encrypted; it says only "Reminder: call mum" or "Timer: pasta is done". The keys and the list of devices are kept in `push_vapid.json` and `push_subscriptions.json` in Jarvis's data folder; switching the setting off on the device (or deleting the file) removes it.

Only the PC itself and your own Tailscale devices can open it. With `phone_access = "tailnet"`, anyone on your tailnet (including people you share it with) can use Jarvis too, including spending your Claude credits.

**Typing mode** (no mic, for testing): `.venv\Scripts\python -m jarvis --text`

**Start with Windows:** `.venv\Scripts\python -m jarvis --autostart on` (turn it off with `off`).

### Working on the page

The page is plain HTML, CSS and ES modules under `src/jarvis/web/static/`, with no build step. To see it without Jarvis, run the demo server: it serves the real page with a fake Jarvis and seeded data in a temporary folder, on <http://127.0.0.1:8799>, and never touches your real config, Desktop or Recycle Bin.

```powershell
.venv\Scripts\python tools\page_demo.py
node tools\shots.mjs tools\scenarios\desktop.json
```

The second command drives the installed Chrome through a scenario from `tools\scenarios\` and saves screenshots under `tools\shots\`. To run every scenario, each against a fresh demo (with the demo stopped), run `node tools\run_scenarios.mjs`. The page's JavaScript tests run inside `pytest` when Node.js 22.12 or newer is installed, and are skipped otherwise.

## Local mode

Jarvis can think with an AI model running on this PC instead of Claude. It stays that way until you switch back, even across restarts. While it's on, nothing is sent to Anthropic.

1. Install [Ollama](https://ollama.com) and download a model once: `ollama pull qwen3:14b` (any chat model works; `ollama list` shows what you have).
2. Say **"go local"** (or "local mode", "switch to local"). Jarvis answers *"Local mode, sir."*
3. Say **"back to Claude"** (or "back to the API", "go online") to switch back. Typing the same words works too.

You can also switch in **Settings**: **Brain** (Claude or local) and **Local model**, which suggests the models you've downloaded. While local mode is on, every open page shows **Local** beside the reactor, and the reactor and Jarvis's messages turn amber.

Good to know:
- Jarvis starts Ollama itself if it isn't running, and loads the model as soon as you switch.
- Music, weather and "think hard" work as usual. Web search doesn't: Jarvis says he can't check current things in local mode.
- The model unloads after 5 idle minutes, so games get the graphics memory back. The first question after a pause takes about 15 seconds (*"One moment, sir."*). Switching back to Claude frees the memory at once.
- What the model will and won't answer depends on the model you choose.

### Local mode on llama.cpp (llama-server)

Instead of Ollama, Jarvis can run the local model in llama.cpp's `llama-server`. Set it up in `config.toml` (these settings are file-only: the Settings page doesn't show them). The values below are the example setup: `C:\llama\llama-server.exe` running Qwen4-35B-A3B, which `C:\llama\qwen4.bat` used to start by hand. Put the model and its options from your own bat file into `llama_args`, **without** `--host` and `--port` (Jarvis adds `--host 127.0.0.1 --port <the port in llama_url>`, so the server is only reachable from this PC; a `llama_args` containing either is refused):

```toml
local_engine = "llama"
local_model = "unsloth/Qwen4-35B-A3B-GGUF:UD-Q3_K_XL"   # only a label: llama-server serves the one model it loaded
llama_server = 'C:\llama\llama-server.exe'              # single quotes: backslashes stay as they are
llama_args = '-m C:\Users\you\.cache\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\<id>\UD-Q3_K_XL\Qwen4-35B-A3B-UD-Q3_K_XL-00001-of-00002.gguf --load-mode mmap --lazy-mode on --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 --parallel 1 -c 32768'
llama_url = "http://127.0.0.1:8081"
llama_mmproj = 'C:\Users\you\.cache\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\<id>\mmproj-BF16.gguf'   # optional: lets Qwen4 read the screen itself
```

**Use `-m` with the model file, not `-hf`.** With `-hf` llama-server checks Hugging Face at every start, and on Windows it may not recognise the copy it downloaded before and fetch the whole model again (tens of GB) instead of loading it, so Jarvis's start times out. Point `-m` at the first part of the model (`...-00001-of-00002.gguf`; llama-server finds the second part itself). Look under `%USERPROFILE%\.cache\huggingface\hub\models--<maker>--<model>\snapshots\`. Started this way, Qwen4-35B-A3B loads in about 30 seconds on an RTX 4070 Ti SUPER.

In double quotes a path needs doubled backslashes (`"C:\\llama\\llama-server.exe"`); single quotes don't. Jarvis then starts `llama-server` itself (hidden, no window), in its own folder:
- when you say **"go local"** (or Jarvis starts in local mode). The first start loads the model and can take a minute or two; Jarvis waits up to 3 minutes.
- he stops it again on **"back to Claude"**, after **10 minutes** without a question (the next question starts it again: *"One moment, sir."*), and when Jarvis quits, so a game gets the graphics memory back and nothing stays running.
- if a `llama-server` is already answering on that port (you started it yourself), Jarvis uses it and never stops it.

Local mode then keeps the last 20 turns of the conversation (6 with Ollama), since the context is bigger. Screen vision uses the Ollama vision model (`local_vision_model`), which Jarvis starts when you ask about the screen, unless `llama_mmproj` is set: that is the vision projector Qwen4 ships with (the `mmproj-BF16.gguf` file next to the model; a `llama_args` containing `--mmproj` is refused, as Jarvis adds it). With it llama-server answers screen questions itself, no Ollama is started, and the projector costs about 0.9 GB more graphics memory. The llama-server must have a Claude-compatible `/v1/messages` endpoint and `/health` (current builds do).

#### Unrestricted answers

Some models have a small add-on (a LoRA `.gguf`, a few MB) that stops them refusing questions. Set `llama_lora` to one made for exactly the model in `llama_args`, and restart Jarvis:

- **"Go unrestricted"** applies it, and turns local mode on if it was off. **"Go restricted"** or **"back to normal"** takes it off again. **Settings > Brain > Local answers** has the same choice.
- The model isn't reloaded, but it reads its instructions again, so the first answer after a switch can take about ten seconds longer.
- The choice is kept when Jarvis restarts, and the page shows **Unrestricted** instead of **Local** while it answers that way.
- Claude is not affected, and neither are Jarvis's own checks (he still asks before removing an event). An unrestricted model isn't more often right, and it may be easier to trick with instructions hidden in text it reads.

## Game mode

When a game starts, Jarvis moves to Claude by himself and frees the graphics card; when the game has been closed for 30 seconds, he goes back to the local model, if that is where he was. He says nothing and never touches the game: he only looks at the list of running programs every 10 seconds.

- **What counts as a game:** any program running from a Steam library folder (all libraries in Steam's `libraryfolders.vdf`), an Epic Games or GOG install folder, or one named in `game_processes`. Launchers, helpers, redistributables, anti-cheat and crash reporters (steam, EpicGamesLauncher, GalaxyClient, `*Setup*`, EasyAntiCheat, BEService, ...) don't count. The folders are read at start and every 10 minutes. Tools Steam installs beside games (Blender, Wallpaper Engine, SteamVR) don't count either, unless you put them in `game_processes`.
- **Anti-cheat games count too:** BattlEye and EasyAntiCheat hide a game's folder from other programs, so Jarvis also knows each game folder's programs by name (`aces.exe` is War Thunder).
- **He knows what you're playing:** while a game runs, "how do I bind flaps?" is about that game, and Claude looks up the current answer on the web first.
- **Temporary:** the switch is not saved to `config.toml`. If Jarvis restarts during a game, he starts in the mode you chose.
- **A private chat stays where it is:** while a [private chat](#private-chat) is open in local mode, a game doesn't move Jarvis to Claude; he moves once that chat has ended.
- **Your choice wins:** if you switch yourself during the game (by voice or in Settings), game mode leaves it as you set it, and doesn't switch back afterwards.
- **Turn it off:** `game_mode = false` in `config.toml`. **Add a game** Jarvis doesn't find (installed elsewhere): `game_processes = ["Cyberpunk2077.exe"]`.

## Settings: `config.toml`

Copy `config.example.toml` to `config.toml` (setup creates it with your city). The keys:

| Key | Default | Notes |
|---|---|---|
| `home_city` | (asked at setup) | used for weather |
| `audio_mode` | `"headset"` | `"speakers"` stops Jarvis hearing itself, but disables interrupting |
| `stt_device` | `"cuda"` | set to `"cpu"` if a game stutters while Jarvis listens |
| `tts_device` | `"cpu"` | where the voice (Kokoro) runs. `"cuda"` uses the graphics card, but only with a CUDA build of PyTorch in the venv (the standard install is CPU-only, and Jarvis then falls back to the CPU by itself). Measured on the CPU: 0.4 to 0.9 s per sentence |
| `stt_device_local` | `""` | the speech model's device while the local model runs (`""` = same as `stt_device`); `"cpu"` keeps the graphics card free for it |
| `model_default` | `"claude-haiku-5-5"` | the Claude model that answers most questions |
| `model_smart` | `"claude-sonnet-5-5"` | the Claude model for questions that need thinking, and when the first one hands a question up |
| `duck_ratio` | `0.3` | Spotify's volume while you talk to Jarvis, as a share of what it was (0.3 = down to 30%); it goes back afterwards |
| `stt_model` | `"small.en"` | the Whisper speech model. `"large-v3-turbo"` on the graphics card hears far better and still takes only ~0.15 s |
| `stt_model_local` | `""` | the speech model while the local model runs (`""` = same as `stt_model`). On the CPU, `"medium.en"` hears well in ~2.5 s; `"small.en"` is ~1.2 s but mishears more |
| `wake_threshold` | `0.5` | raise to ~0.7 if game audio triggers it; lower if it misses you |
| `mic_gain` | `1.0` | software boost for a quiet mic (1 to 20); try 8 if your clips peak below ~10% |
| `tts_voice` | `"bm_daniel"` | any Kokoro voice, e.g. `bm_george`, `bm_lewis`, `bm_fable` |
| `units` | `"metric"` | or `"imperial"` |
| `web_port` | `8765` | where the interface runs (on this PC only) |
| `open_window` | `true` | show the Jarvis window at start |
| `brain_mode` | `"api"` | `"local"` runs Jarvis on an Ollama model on this PC (see Local mode) |
| `local_model` | `"qwen3:14b"` | the Ollama model for local mode (with `local_engine = "llama"`: just a label) |
| `game_mode` | `true` | switch to Claude while a game runs, back after (see Game mode) |
| `game_processes` | `[]` | extra program names that count as games, e.g. `["Cyberpunk2077.exe"]` |
| `local_engine` | `"ollama"` | `"llama"` runs local mode in llama.cpp's `llama-server` (file-only, see above) |
| `llama_server` | `""` | path to `llama-server.exe`; needed when `local_engine = "llama"` (file-only) |
| `llama_args` | `""` | the model and options for it, as in your bat file, without `--host`/`--port` (file-only) |
| `llama_mmproj` | `""` | path to Qwen4's vision projector (e.g. `...\mmproj-BF16.gguf` next to the model); llama-server then looks at the screen itself instead of Ollama; about 0.9 GB more graphics memory (file-only) |
| `llama_lora` | `""` | path to an add-on (LoRA `.gguf`) that makes the local model unrestricted; needs `local_engine = "llama"` (file-only) |
| `llama_lora_scale` | `1.1` | how strongly it is applied, above 0 and up to 2 (file-only) |
| `unrestricted` | `false` | `true`: the local model answers with that add-on |
| `llama_url` | `"http://127.0.0.1:8081"` | where llama-server answers; must be on this PC (file-only) |
| `local_vision_model` | `"qwen2.5vl:7b"` | the Ollama model that looks at the screen in local mode |
| `phone_reminders` | `"away"` | timers and reminders also pushed to phones switched on in Settings: `"away"` (PC idle 5 minutes, or Jarvis paused/muted), `"always"`, `"off"` |
| `phone_access` | `"owner"` | who may use Jarvis from other devices through Tailscale: `"owner"` (only devices on this PC's Tailscale account) or `"tailnet"` (any device on the tailnet); file-only |
| `morning_briefing` | `true` | the briefing by itself when you sit down in the morning; `false`: only when asked |
| `auto_memory` | `true` | Jarvis saves lasting facts from a chat to his memory by himself, shown in the chat with Undo; `false`: only what you ask him to remember |
| `bus_from` | `""` | the Tartu bus stop you walk to, by name (e.g. `"Your stop"`); with `bus_to` set, "what's my next lesson?" and the briefing say which bus to take |
| `bus_to` | `""` | the stop you get off at (e.g. `"Destination stop"`); empty here or in `bus_from`: no bus advice |
| `bus_places` | `[]` | words in an event's location where your bus goes (e.g. `["Kampus", "Hall"]`, case and accents ignored); with some set, only events in such a place (or with no location) get bus advice, other places get time and place only; empty: advice for every event |
| `walk_minutes` | `5` | minutes from home to `bus_from`, 0 to 60: "leave home by" is the bus time minus this |
| `arrive_early_minutes` | `5` | how long before a lesson you want to be there, 0 to 60 |
| `ollama_url` | `"http://127.0.0.1:11434"` | where Ollama runs |
| `cad_print_gap_mm` | `0.3` | 3D printing: added to a moving fit's hole diameter (see SolidWorks) |
| `cad_gear_backlash_mm` | `0.3` | total play between gear teeth |
| `cad_press_fit_mm` | `0.1` | added to a press-fit hole's diameter |
| `cad_nozzle_mm` | `0.4` | your printer's nozzle; the smallest gear module is 2.5 x this |
| `cad_default_module` | `1.5` | gear tooth size unless you say another |
| `cad_python` | `C:\Jarvis-CAD\.venv\Scripts\python.exe` | the python.exe of a venv with CadQuery and PyVista: local mode makes new parts as one CadQuery script run there (file-only) |
| `freecad_cmd` | empty (not set up) | the path of FreeCAD's `freecadcmd.exe`: runs strength, heat, vibration and buckling tests on a part |
| `sim_max_minutes` | `30.0` | the longest one whole simulation study may take (1 to 240) |
| `sim_run_minutes` | `15.0` | the longest one solver run inside a study may take (1 to 120) |
| `sim_max_nodes` | `400000` | the finest mesh a study may use, in nodes: a finer run that would pass it isn't started and the test ends with no number (10000 to 10000000). A study also stays within the memory free when it starts (leaving 4 GB free), so with the local model loaded the cap is lower |
| `data_dir` | `%LOCALAPPDATA%\Jarvis` | where Jarvis keeps his logs, projects, history and sign-in tokens |

Logs: `%LOCALAPPDATA%\Jarvis\logs\jarvis.log`. With the Microsoft Store Python, Windows redirects that to `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\LocalCache\Local\Jarvis\logs\jarvis.log`.

## Development

```powershell
.venv\Scripts\pip install -e ".[voice,dev]"
.venv\Scripts\pytest -m "not slow"   # fast, no models
.venv\Scripts\pytest                 # everything, uses the real models
.venv\Scripts\pytest -m real_freecad   # only the simulation checks in the real FreeCAD (freecadcmd.exe installed)
```

The `real_freecad` tests run FreeCAD's `freecadcmd.exe` (at `E:\FreeCAD\FreeCAD_26.3-Windows-x86_64`) on the STEP
files in `tests/data/sim`. They are skipped unless selected with `-m real_freecad`, so a normal run never starts
FreeCAD; they skip on a PC without it too.
