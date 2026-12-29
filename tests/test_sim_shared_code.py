"""The modules FreeCAD's own Python imports next to fc_job.py must use the standard library only."""

import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
SHARED = [
    "jarvis/__init__.py",
    "jarvis/cad/__init__.py",
    "jarvis/cad/geometry.py",
    "jarvis/sim/__init__.py",
    "jarvis/sim/pick.py",
    "jarvis/sim/fc_pure.py",
]


def imported_modules(tree):
    """Every module an import statement names, full dotted names, function bodies included. `from a import b`
    names `a`, and `a.b` too when that is a module in the source tree."""
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            names.append(base)
            for a in node.names:
                sub = f"{base}.{a.name}"
                if node.level == 0 and ((SRC / (sub.replace(".", "/") + ".py")).exists()
                                        or (SRC / sub.replace(".", "/") / "__init__.py").exists()):
                    names.append(sub)
    return names


def test_code_fc_job_imports_uses_only_the_standard_library_and_each_other():
    for rel in SHARED:
        tree = ast.parse((SRC / rel).read_text(encoding="utf-8"))
        for name in imported_modules(tree):
            top = name.split(".")[0]
            assert top in sys.stdlib_module_names or name.replace(".", "/") + ".py" in SHARED \
                or name.replace(".", "/") + "/__init__.py" in SHARED, f"{rel} imports {name}"


def test_the_sim_package_init_is_empty():
    assert (SRC / "jarvis/sim/__init__.py").read_text(encoding="utf-8").strip() == ""


def test_the_checker_itself_catches_a_foreign_import():
    names = imported_modules(ast.parse("import numpy\nfrom jarvis.cad import solidworks\n"))
    assert "numpy" in names and "jarvis.cad.solidworks" in names
