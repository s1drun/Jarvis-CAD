"""Every third-party package the code imports must be declared in pyproject.toml (core or the voice extra)."""

import ast
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "jarvis"

# Import name -> the distribution (pyproject name) that provides it, where the two differ.
DISTRIBUTION = {
    "google": "google-auth",
    "dotenv": "python-dotenv",
    "PIL": "Pillow",
    "yaml": "PyYAML",
    "win32com": "pywin32",
    "pythoncom": "pywin32",
    "pywintypes": "pywin32",
    "win32api": "pywin32",
    "win32con": "pywin32",
    "win32gui": "pywin32",
    "win32process": "pywin32",
    "webview": "pywebview",
    "faster_whisper": "faster-whisper",
    "openwakeword": "openwakeword",
    "py_vapid": "py-vapid",
    "silero_vad": "silero-vad",
}

FREECAD_ONLY = "only in jarvis/sim/fc_job.py, which runs in FreeCAD's own Python (freecad_cmd)"

# Imported on purpose without being declared: the code guards each one as optional, with a fallback.
OPTIONAL_IMPORTS = {
    "torch": "silero-vad installs it; the code only borrows it and falls back when it is missing",
    "clr": "pythonnet, only tried in window.py; the window falls back without it",
    "Microsoft": ".NET assembly reached through clr in window.py (not a Python package)",
    "cadquery": "only in jarvis/cad/script_child.py, which runs in the separate CadQuery venv (cad_python)",
    "OCP": "CadQuery's OpenCascade bindings, in the same child in the CadQuery venv",
    "pyvista": "draws the part's picture in the same child in the CadQuery venv",
    "FreeCAD": FREECAD_ONLY,
    "Part": FREECAD_ONLY,
    "ObjectsFem": FREECAD_ONLY,
    "femtools": FREECAD_ONLY + ": the CalculiX run (ccxtools)",
    "feminout": FREECAD_ONLY + ": reading CalculiX's .frd results",
    "matplotlib": FREECAD_ONLY + ": its own matplotlib draws the result picture",
}


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _declared() -> set[str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    requirements = data["dependencies"] + data["optional-dependencies"]["voice"]
    return {_normal(re.split(r"[ ;<>=!~\[]", r, 1)[0]) for r in requirements}


def _imports(tree: ast.AST) -> set[str]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_the_scan_reads_imports_in_functions_and_from_forms():
    tree = ast.parse("import a.b\nfrom c.d import e\nfrom . import f\ndef g():\n    import h as i\n")
    assert _imports(tree) == {"a", "c", "h"}


def test_every_third_party_import_is_declared_in_pyproject():
    declared = _declared()
    problems = []
    for path in sorted(SRC.rglob("*.py")):
        for name in sorted(_imports(ast.parse(path.read_text(encoding="utf-8")))):
            if name == "jarvis" or name in sys.stdlib_module_names or name in OPTIONAL_IMPORTS:
                continue
            if _normal(DISTRIBUTION.get(name, name)) not in declared:
                problems.append(f"{path.relative_to(ROOT).as_posix()} imports {name} "
                                f"(package {DISTRIBUTION.get(name, name)}), which pyproject.toml does not declare")
    assert not problems, "\n".join(problems)


def test_the_optional_imports_are_still_imported_somewhere():
    seen = set()
    for path in SRC.rglob("*.py"):
        seen |= _imports(ast.parse(path.read_text(encoding="utf-8")))
    stale = sorted(set(OPTIONAL_IMPORTS) - seen)
    assert not stale, f"OPTIONAL_IMPORTS lists {stale}, which no module imports any more: remove them"
