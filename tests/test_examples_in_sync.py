"""The example files must describe what the code really reads: every setting, every environment variable."""

import ast
import re
import tomllib
from dataclasses import MISSING, fields
from pathlib import Path

import pytest

from jarvis.config import Config

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "jarvis"

# Windows' own variables: Jarvis reads them, the user never sets them in .env.
SYSTEM_VARIABLES = {"LOCALAPPDATA", "APPDATA", "WINDIR", "PATH", "USERPROFILE", "TEMP", "TMP", "HOMEDRIVE",
                    "HOMEPATH", "PROGRAMFILES", "PROGRAMDATA", "SYSTEMROOT", "COMPUTERNAME", "USERNAME"}

# Fields whose line in config.example.toml shows an example, not the default, and why.
EXAMPLE_DIFFERS = {
    "home_city": "the default is None, which TOML cannot write; the example shows a city",
    "data_dir": "the default is computed from %LOCALAPPDATA%",
    "local_engine": "the commented line shows how to switch it on",
    "llama_server": "an example path",
    "llama_args": "an example command line",
    "llama_mmproj": "an example path",
    "llama_lora": "an example path",
    "bus_from": "an example stop name",
    "bus_to": "an example stop name",
    "bus_places": "an example place word",
    "freecad_cmd": "the default is empty (not set up); the example shows a path",
}


def _default(f):
    if f.default is not MISSING:
        return f.default
    return f.default_factory()


def _example_line(name: str) -> str | None:
    """The line of config.example.toml that sets `name` (live, or commented out with '# '), else None."""
    text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    match = re.search(rf"^(?:# )?{re.escape(name)} =.*$", text, re.MULTILINE)
    return match.group(0) if match else None


@pytest.mark.parametrize("name", [f.name for f in fields(Config)])
def test_every_config_field_is_in_the_example(name):
    assert _example_line(name), f"config.example.toml has no `{name} =` line (live or commented out)"


@pytest.mark.parametrize("f", [f for f in fields(Config) if f.name not in EXAMPLE_DIFFERS], ids=lambda f: f.name)
def test_the_example_shows_the_default(f):
    line = _example_line(f.name)
    assert line, f"config.example.toml has no `{f.name} =` line"
    value = tomllib.loads(line.removeprefix("# "))[f.name]  # a trailing "# comment" is fine TOML
    default = _default(f)
    assert value == default and type(value) is type(default), f"{f.name}: example says {value!r}, code says {default!r}"


@pytest.mark.parametrize("name", sorted(EXAMPLE_DIFFERS))
def test_the_examples_that_differ_still_parse_and_load(name, tmp_path):
    from jarvis.config import _config_from  # what load_config runs on the parsed file
    line = _example_line(name)
    assert line, f"config.example.toml has no `{name} =` line"
    value = tomllib.loads(line.removeprefix("# "))[name]
    if name not in ("home_city", "data_dir"):  # None and a Path: the example is plain text
        assert isinstance(value, type(_default(next(f for f in fields(Config) if f.name == name))))
    data = {name: value}
    if name == "llama_server":
        data["local_engine"] = "llama"  # validated together with local_engine
    if name == "local_engine" and value == "llama":
        data["llama_server"] = str(tmp_path / "llama-server.exe")
    if name == "data_dir":
        data[name] = str(tmp_path / "Jarvis")  # the example path itself must not be touched
    # the real validation (Config.__post_init__) must accept what the commented example shows
    config = _config_from(data)
    assert getattr(config, name) is not None


def test_the_example_loads_as_a_whole(tmp_path):
    from jarvis.config import load_config
    (tmp_path / "config.toml").write_text((ROOT / "config.example.toml").read_text(encoding="utf-8"),
                                          encoding="utf-8")
    assert load_config(tmp_path / "config.toml").units == "metric"


def _string_constants(tree: ast.Module) -> dict[str, str]:
    """Module-level `NAME = "text"` assignments: a key written as NAME can be resolved to its text."""
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found[target.id] = node.value.value
    return found


def _os_names(tree: ast.Module) -> tuple[set[str], set[str], set[str]]:
    """The names this file gives `os`, `os.environ` and `os.getenv` (import os as o; from os import environ, getenv)."""
    modules, environs, getenvs = set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "os"}
        elif isinstance(node, ast.ImportFrom) and node.module == "os" and not node.level:
            for a in node.names:
                if a.name == "environ":
                    environs.add(a.asname or a.name)
                elif a.name == "getenv":
                    getenvs.add(a.asname or a.name)
    return modules, environs, getenvs


def _env_scan(tree: ast.Module) -> tuple[set[str], list[tuple[int, str]]]:
    """(the variable names the file reads, [(line, why) for each read whose key is neither a string literal nor a
    module-level string constant]). Reads: os.environ[K], os.environ.get/pop/setdefault(K), os.getenv(K), "K" in
    os.environ, under any alias of os, environ or getenv."""
    modules, environs, getenvs = _os_names(tree)
    constants = _string_constants(tree)

    def is_environ(node):
        return (isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name)
                and node.value.id in modules) or (isinstance(node, ast.Name) and node.id in environs)

    def is_getenv(node):
        return (isinstance(node, ast.Attribute) and node.attr == "getenv" and isinstance(node.value, ast.Name)
                and node.value.id in modules) or (isinstance(node, ast.Name) and node.id in getenvs)

    found, problems = set(), []
    for node in ast.walk(tree):
        key = None
        if isinstance(node, ast.Subscript) and is_environ(node.value):
            key = node.slice
        elif isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute) and is_environ(func.value) and func.attr in ("get", "pop", "setdefault")) \
                    or is_getenv(func):
                if not node.args:
                    problems.append((node.lineno, "an environment read with no key"))
                    continue
                key = node.args[0]
        elif isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)) \
                and is_environ(node.comparators[0]):
            key = node.left
        if key is None:
            continue
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            found.add(key.value)
        elif isinstance(key, ast.Name) and key.id in constants:
            found.add(constants[key.id])
        else:
            problems.append((node.lineno, f"environment key `{ast.unparse(key)}` is not a string literal or a "
                                          f"module-level string constant"))
    return found, problems


def _scan_source() -> tuple[set[str], list[str]]:
    names, problems = set(), []
    for path in sorted(SRC.rglob("*.py")):
        found, bad = _env_scan(ast.parse(path.read_text(encoding="utf-8")))
        names |= found
        problems += [f"{path.relative_to(ROOT).as_posix()}:{line}: {why}" for line, why in bad]
    return names, problems


@pytest.mark.parametrize("source, expected", [
    ('import os\nos.environ["A"]', {"A"}),
    ('import os\nos.environ.get("B", "x")', {"B"}),
    ('import os\nos.getenv("C")', {"C"}),
    ('import os\nK = "D"\nos.environ.get(K)', {"D"}),
    ('import os as o\no.getenv("F")', {"F"}),
    ('import os as o\no.environ["F2"]', {"F2"}),
    ('import os\nif "G" in os.environ: pass', {"G"}),
    ('import os\nif "G2" not in os.environ: pass', {"G2"}),
    ('from os import environ, getenv\nenviron["H"]\ngetenv("I")\nenviron.get("J")\n"K" in environ', {"H", "I", "J", "K"}),
    ('from os import environ as e, getenv as g\ne["L"]\ng("M")', {"L", "M"}),
    ('import os\nos.environ.pop("N", None)\nos.environ.setdefault("O", "1")', {"N", "O"}),
])
def test_the_scan_understands_every_form(source, expected):
    found, problems = _env_scan(ast.parse(source))
    assert found == expected and not problems


@pytest.mark.parametrize("source", [
    'import os\nos.environ.get(key)',
    'import os\nos.getenv(f"X_{name}")',
    'import os\nos.environ[prefix + "A"]',
    'import os as o\no.getenv(name)',
    'import os\nif name in os.environ: pass',
    'from os import getenv\ngetenv(name)',
    'import os\nK = 5\nos.getenv(K)',
])
def test_the_scan_complains_about_a_key_it_cannot_read(source):
    found, problems = _env_scan(ast.parse(source))
    assert len(problems) == 1, source
    assert problems[0][0] >= 2  # the line number is reported


def test_tool_env_is_the_system_variables():
    from jarvis.addons.runner import TOOL_ENV
    assert set(TOOL_ENV) == SYSTEM_VARIABLES


def test_the_scan_finds_the_variables_the_code_is_known_to_read():
    names, _ = _scan_source()
    assert {"SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
            "LOCALAPPDATA"} <= names


def test_the_scan_understands_every_environment_read_in_the_code():
    _, problems = _scan_source()
    assert not problems, "environment reads the scan cannot read (use a string literal or a module constant):\n" + \
        "\n".join(problems)


def test_every_variable_the_code_reads_is_in_env_example():
    names, _ = _scan_source()
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = set(re.findall(r"^(?:# )?([A-Z][A-Z0-9_]*)=", example, re.MULTILINE))
    missing = sorted(names - SYSTEM_VARIABLES - listed)
    assert not missing, f".env.example does not list {missing}"


def test_worktrees_are_ignored_by_git():
    lines = [line.strip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert ".worktrees/" in lines
    assert "config.toml" in lines  # config.toml is personal (city, paths): it is not kept in git


# Config fields that are deliberately not a row in the manual's settings table (none today).
NOT_IN_README_TABLE: dict[str, str] = {}


def _readme_table_keys() -> set[str]:
    text = (ROOT / "docs" / "manual.md").read_text(encoding="utf-8")
    section = text[text.index("## Settings: `config.toml`"):]
    return set(re.findall(r"^\| `([a-z_0-9]+)` \|", section, re.MULTILINE))


@pytest.mark.parametrize("name", [f.name for f in fields(Config)])
def test_every_config_field_has_a_row_in_the_readme_table(name):
    if name in NOT_IN_README_TABLE:
        pytest.skip(NOT_IN_README_TABLE[name])
    assert name in _readme_table_keys(), f"the manual's settings table has no row for `{name}`"


def test_every_row_in_the_readme_table_is_a_real_setting():
    unknown = _readme_table_keys() - {f.name for f in fields(Config)}
    assert not unknown, f"the README table lists settings Config does not have: {sorted(unknown)}"

