"""What a start-up must not load before the window is up: the speech models' libraries and the Claude client
(about 1.5 s of imports). They are loaded in the "starting" thread, behind the window."""

import json
import subprocess
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")
HEAVY = ["torch", "faster_whisper", "kokoro", "openwakeword", "anthropic", "jarvis.brain"]


def loaded_after(statement: str) -> dict[str, bool]:
    code = (f"import sys, json; {statement}; "
            f"print(json.dumps({{m: m in sys.modules for m in {HEAVY!r}}}))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                         env={**__import__("os").environ, "PYTHONPATH": SRC})
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_importing_the_command_line_loads_no_models_and_no_claude_client():
    assert [m for m, on in loaded_after("import jarvis.__main__").items() if on] == []


def test_importing_the_voice_app_loads_no_models_and_no_claude_client():
    assert [m for m, on in loaded_after(
        "import jarvis.__main__, jarvis.assistant, jarvis.web.server, jarvis.web.service, jarvis.web.window, "
        "jarvis.tray, jarvis.audio.mic, jarvis.audio.stt, jarvis.audio.tts, jarvis.audio.wake").items() if on] == []


def test_the_name_anthropic_is_still_there_for_whoever_patches_it():
    out = subprocess.run([sys.executable, "-c", "import jarvis.__main__ as m; print(m.anthropic.Anthropic.__name__)"],
                         capture_output=True, text=True, timeout=120,
                         env={**__import__("os").environ, "PYTHONPATH": SRC})
    assert out.stdout.strip() == "Anthropic", out.stderr
