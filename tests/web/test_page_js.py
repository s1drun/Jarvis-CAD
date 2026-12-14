"""The page's JavaScript is actually run: every file must parse, and the pure modules pass their Node tests.

No network, no port, no browser. Skipped with a clear reason when Node.js 22.12 or newer is not installed.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from jarvis.web import server

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(server.__file__).parent / "static"
JS_TESTS = Path(__file__).parent / "js"
NODE = shutil.which("node")


def node_version() -> tuple[int, int]:
    """(major, minor) of the installed Node.js, or (0, 0) when it cannot be read."""
    if NODE is None:
        return (0, 0)
    try:
        out = subprocess.run([NODE, "--version"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return (0, 0)
    match = re.match(r"v(\d+)\.(\d+)", out.strip())
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


pytestmark = pytest.mark.skipif(NODE is None or node_version() < (22, 12),
                                reason="Node.js 22.12 or newer is not installed: the page's JavaScript was not run")


def _js_files() -> list[Path]:
    files = sorted(STATIC.rglob("*.js")) + sorted(JS_TESTS.glob("*.mjs"))
    shots = ROOT / "tools" / "shots.mjs"
    if shots.exists():  # the screenshot tool, when the dev tools are in this checkout
        files.append(shots)
    return files


@pytest.mark.parametrize("path", _js_files(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_js_file_parses(path):
    done = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=30, cwd=ROOT)
    assert done.returncode == 0, done.stderr


def test_the_page_logic_passes_its_node_tests():
    tests = sorted(str(p.relative_to(ROOT).as_posix()) for p in JS_TESTS.glob("*.test.mjs"))
    assert tests, "no Node tests found"
    done = subprocess.run([NODE, "--test", *tests], capture_output=True, text=True, timeout=120, cwd=ROOT,
                          encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stdout + done.stderr
