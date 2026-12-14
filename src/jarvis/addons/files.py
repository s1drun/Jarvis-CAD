"""Names, caps, shared sentences and the model-facing dicts of own tools and skills.

Pure: nothing here touches Jarvis's state, imports an owner's file or runs it.
"""

from __future__ import annotations

import ast
import json
import keyword
import re
import ntpath
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

# Caps (spec 5.5). None of them is a config field.
MAX_FILES = 100
FILE_BYTES = 50_000
TOOL_JSON_CHARS = 1500
MAX_TOOLS_ON = 10
TOOLS_JSON_CHARS = 6000
MAX_SKILLS_ON = 15
SKILL_LINES_CHARS = 4000
SKILL_DESCRIPTION_CHARS = 1024
SKILL_BODY_CHARS = 6000
MAX_DRAFTS = 10
CALL_S = 20
OWN_TURN_S = 45
START_WAIT_S = 15
REPLY_CHARS = 4000
REPLY_CHARS_LOCAL = 2000
STDOUT_BYTES = 1_048_576
STDERR_BYTES = 65_536
VALUE_CHARS = 16_000
PRINTED_CHARS = 65_536
JOB_MEMORY_BYTES = 1_073_741_824
FILLER_AFTER_S = 1.5
REMOVED_KEEP = 50
MAX_ADDON_BYTES = 128 * 1024
OWN_PREFIX = "my_"

KINDS = ("tools", "skills")
SUFFIX = {"tools": ".py", "skills": ".md"}
WORD = {"tools": "tool", "skills": "skill"}

# Sentences shared between modules (spec 7); the golden file pins them.
NOT_AVAILABLE = "Own tools and skills aren't available right now."
OWN_SPENT_MSG = "Own tools have used all the time Jarvis allows in one turn. Tell the user what you have so far."
TOOL_SWITCHED_OFF = "That tool was just switched off."
CHANGED_SINCE = "{name} changed since it was shown, sir. Have another look first."
SKILL_LOADED = "Skill {name}. Follow it for this request and what follows, within your usual rules:\n"
SKILL_ALREADY_LOADED = "Skill {name} is already loaded in this conversation; keep following it."
SKILL_SWITCHED_OFF = "The skill {name} was just switched off."
NO_SUCH_SKILL = "There is no skill called {name} switched on."
SKILLS_ARE = " The skills are: {names}."

DEVICE_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)

_NAME_RULE = {
    "tools": re.compile(r"[a-z][a-z0-9_]{1,39}"),
    "skills": re.compile(r"[a-z][a-z0-9_-]{1,39}"),
}
_NAME_SENTENCE = {
    "tools": "The name must be lowercase letters, digits and underscores, 2 to 40 long, starting with a letter.",
    "skills": (
        "The name must be lowercase letters, digits, underscores and hyphens, 2 to 40 long, "
        "starting with a letter."
    ),
}


def name_ok(kind: str, name: str) -> bool:
    rule = _NAME_RULE.get(kind)
    if rule is None or not isinstance(name, str):
        return False
    return rule.fullmatch(name) is not None and name not in DEVICE_NAMES


def name_problems(kind: str, name: str) -> list[str]:
    rule = _NAME_RULE[kind]
    if not isinstance(name, str) or rule.fullmatch(name) is None:
        return [_NAME_SENTENCE[kind]]
    if name in DEVICE_NAMES:
        return [f"{name} is a name Windows keeps for itself; pick another."]
    return []


def skill_key(name: str) -> str:
    return name.lower().replace("-", "_").replace(" ", "_")


def read_capped(path: Path, opener=open) -> bytes | None:
    """The file's bytes, at most FILE_BYTES + 1 of them; None when it is bigger (it is then never read)."""
    if Path(path).stat().st_size > FILE_BYTES:
        return None
    handle = opener(path, "rb")
    try:
        return handle.read(FILE_BYTES + 1)
    finally:
        close = getattr(handle, "close", None)
        if close is not None:
            close()


def _invisible(char: str) -> bool:
    """A character the owner could not see in the file: format, control, line-breaking, variation or filler."""
    category = unicodedata.category(char)
    return (
        category in ("Cf", "Cs")
        or char in "\u2028\u2029\x85\x00"
        or 0xFE00 <= ord(char) <= 0xFE0F
        or 0xE0100 <= ord(char) <= 0xE01EF
        or char in "\u034f\u115f\u1160\u3164\uffa0\u2800"
        or (category == "Cc" and char not in "\t\n\r")
    )


def decode(data: bytes | None) -> tuple[str | None, list[str]]:
    """Text of a file (BOM removed), or (None, [first problem])."""
    if data is None or len(data) > FILE_BYTES:
        return None, ["The file is over 50,000 bytes."]
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, ["The file isn't UTF-8 text."]
    line = 1
    for index, char in enumerate(text):
        bad = (
            _invisible(char)
            or (char == "\r" and text[index + 1 : index + 2] != "\n")
        )
        if bad:
            return None, [
                f"Line {line} has an invisible or line-breaking character (U+{ord(char):04X}); remove it."
            ]
        if char == "\n":
            line += 1
    return text, []


FAR_GAP = 16  # columns of blank between two pieces of text on one line
FAR_LINE_CHARS = 200  # tools only: skills are prose, and a paragraph on one line is normal there
SKILL_DRAFT_LINE_CHARS = 100  # a skill Jarvis drafts: no line of its instructions is longer (the box never wraps)
TAB_COLUMNS = 4  # the page's code box: tab-size 4
_PIECES = re.compile(r"\s+|\S+")  # any blank (tabs, no-break and ideographic spaces too) or a run of text


def _columns(char: str, column: int) -> int:
    """The column after `char` drawn at `column` in the box: a tab goes to the next stop, a wide character takes
    two, a combining mark none."""
    if char == "\t":
        return column + TAB_COLUMNS - column % TAB_COLUMNS
    if unicodedata.combining(char):
        return column
    return column + (2 if unicodedata.east_asian_width(char) in ("W", "F") else 1)


def _gaps(line: str) -> list[int]:
    """The widths, in columns of the box, of the blanks inside `line` that have text before and after them."""
    gaps, column, seen_text, blank_from = [], 0, False, None
    for piece in _PIECES.findall(line):
        start = column
        for char in piece:
            column = _columns(char, column)
        if piece[0].isspace():
            blank_from = start if seen_text else None
        else:
            if blank_from is not None:
                gaps.append(start - blank_from)
            seen_text, blank_from = True, None
    return gaps


def far_right_lines(text: str, *, long_lines: bool, added: bool = False) -> list[int]:
    """Line numbers whose text the code box (it never wraps) may hide to the right: a blank of FAR_GAP or more
    columns (any kind of blank; a tab goes to the next stop, a wide character takes two) with text before and after
    it, or, with `long_lines`, a line over FAR_LINE_CHARS characters. With `added` (drafts), the blanks of two
    columns or more inside one line are added up, so a gap can't be split into smaller ones."""
    found = []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        gaps = _gaps(line)
        far = (max(gaps, default=0) >= FAR_GAP
               or (added and sum(gap for gap in gaps if gap >= 2) >= FAR_GAP)
               or (long_lines and len(line) > FAR_LINE_CHARS))
        if far:
            found.append(number)
    return found


def lines_phrase(lines: Sequence[int]) -> str:
    """"line 7", "lines 7 and 16", or past six "lines 1, 2, 3, 4, 5, 6 and 3 more"."""
    if len(lines) == 1:
        return f"line {lines[0]}"
    if len(lines) > 6:
        return "lines " + ", ".join(str(n) for n in lines[:6]) + f" and {len(lines) - 6} more"
    return "lines " + ", ".join(str(n) for n in lines[:-1]) + f" and {lines[-1]}"


def far_right_warning(phrase: str, *, tool: bool) -> str:
    """The red warning for the lines in `phrase` (from lines_phrase)."""
    one = phrase.startswith("line ")
    how = " or past 200 characters" if tool else ""
    return (f"Text far to the right: {phrase} go{'es' if one else ''} on after a long gap{how}. "
            f"Scroll right and read all of {'it' if one else 'each'}.")


def display_text(data: bytes) -> str:
    """What the page shows for bytes `decode` refuses: UTF-8 with � for what isn't, and each character `decode`
    refuses as ⟨U+XXXX⟩. Only for showing; it is never saved or run."""
    text = data.decode("utf-8-sig", "replace")
    out: list[str] = []
    for index, char in enumerate(text):
        if _invisible(char) or (char == "\r" and text[index + 1 : index + 2] != "\n"):
            out.append(f"⟨U+{ord(char):04X}⟩")
        else:
            out.append(char)
    return "".join(out)


@dataclass(frozen=True)
class Param:
    name: str
    type: str
    description: str
    required: bool
    enum: tuple[str, ...] | None


def tool_dict(name: str, description: str, params: Sequence[Param]) -> dict:
    """One own tool as the model sees it (spec 9.1). Never strict."""
    properties: dict[str, dict] = {}
    for param in params:
        prop: dict = {"type": param.type, "description": param.description}
        if param.enum is not None:
            prop["enum"] = list(param.enum)
        properties[param.name] = prop
    return {
        "name": OWN_PREFIX + name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": [p.name for p in params if p.required],
            "additionalProperties": False,
        },
    }


def decl_chars(decl: dict) -> int:
    return len(json.dumps(decl, ensure_ascii=False))


def skill_line(name: str, description: str) -> str:
    return "\n- " + name + ": " + description


USE_SKILL: dict = {
    "name": "use_skill",
    "description": (
        "Load one of the user's skills, listed under Skills in the system prompt, and get its instructions. "
        "Call it before you answer a request that fits a skill, unless it is already loaded in this conversation."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "The skill's name, exactly as listed."}},
        "required": ["name"],
        "additionalProperties": False,
    },
}

TOOL_TEMPLATE = '''"""Inches to millimetres, for imperial sizes on drawings, bolts and bar stock."""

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
'''

SKILL_TEMPLATE = """---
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
"""


# ---------------------------------------------------------------------------------------------------------------
# Reading a skill file (spec 5.4 and 6). Pure: no disk.

_HEADER_LINE = re.compile(r"([A-Za-z][A-Za-z0-9_-]*):(.*)")
_SKILL_FRAME = "The file must start with a line ---, then description: ..., then a line ---."
_SKILL_DESCRIPTION_PROBLEM = "The description must be one line of 10 to 1,024 characters."


@dataclass(frozen=True)
class SkillInfo:
    name: str
    key: str
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    description: str | None
    body: str | None
    text: str | None


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_skill(name: str, data: bytes | None) -> SkillInfo:
    """Read one skill file's bytes. Collects every problem; description and body only when there are none."""
    key = skill_key(name) if isinstance(name, str) else ""
    problems: list[str] = list(name_problems("skills", name))
    warnings: list[str] = []
    text, bad = decode(data)
    if text is None:
        problems.extend(bad)
        return SkillInfo(name, key, tuple(problems), (), None, None, None)

    lines = text.replace("\r\n", "\n").split("\n")
    description: str | None = None
    body: str | None = None
    close = None
    if lines and lines[0] == "---":
        for index in range(1, len(lines)):
            if lines[index] == "---":
                close = index
                break
    if close is None:
        problems.append(_SKILL_FRAME)
    else:
        declared_name: str | None = None
        for index in range(1, close):
            match = _HEADER_LINE.fullmatch(lines[index])
            if match is None:
                problems.append(
                    f'Header line {index + 1} isn\'t "key: value" on one line; Jarvis reads no YAML blocks.'
                )
                continue
            header_key = match.group(1)
            value = _unquote(match.group(2))
            if header_key == "description":
                description = value
            elif header_key == "name":
                declared_name = value
            else:
                warnings.append(f"Ignored header line: {header_key}")
        if description is None:
            problems.append("The description is missing.")
        elif not 10 <= len(description) <= SKILL_DESCRIPTION_CHARS:
            problems.append(_SKILL_DESCRIPTION_PROBLEM)
        if declared_name and skill_key(declared_name) != key:
            problems.append(f"name says {declared_name} but the file is {name}.")

        rest = lines[close + 1 :]
        while rest and not rest[0].strip():
            rest.pop(0)
        while rest and not rest[-1].strip():
            rest.pop()
        body = "\n".join(rest)
        if not body:
            problems.append("There are no instructions after the second ---.")
        elif len(body) > SKILL_BODY_CHARS:
            problems.append(f"The instructions are {len(body):,} characters; at most 6,000.")

    far = far_right_lines(text, long_lines=False)
    if far:
        warnings.append(far_right_warning(lines_phrase(far), tool=False))
    if problems:
        description = body = None
    return SkillInfo(name, key, tuple(problems), tuple(warnings), description, body, text)


# ---------------------------------------------------------------------------------------------------------------
# Reading a tool file (spec 5.3 and 6). Pure: nothing in the file is imported or run.

_DESCRIPTION_PROBLEM = "The description must be one line of 10 to 400 characters."
_PARAMETERS_PROBLEM = "parameters must be a dict of at most 8 parameters."
_ENUM_PROBLEM = "enum is only for strings: 1 to 20 texts of at most 60 characters"
_PARAM_NAME = re.compile(r"[a-z][a-z0-9_]{0,29}")
_PARAM_TYPES = ("string", "integer", "number", "boolean")
_TOOL_KEYS = ("description", "parameters", "changes_things")
_PARAM_KEYS = ("type", "description", "required", "enum")
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.ListComp, ast.SetComp,
           ast.DictComp, ast.GeneratorExp)


HOUSE_NAMES = frozenset(
    name.lower()
    for name in (
        "ExitWindowsEx",
        "InitiateSystemShutdown",
        "InitiateSystemShutdownEx",
        "InitiateShutdown",
        "SetSuspendState",
        "SendInput",
        "keybd_event",
        "mouse_event",
        "SendKeys",
    )
)
HOUSE_IMPORTS = frozenset({"pyautogui", "pynput", "keyboard", "mouse"})
HOUSE_STRINGS = frozenset({"shutdown", "shutdown.exe", "logoff", "logoff.exe", "psshutdown"})
HOUSE_PATTERN = re.compile(
    r"shutdown(?:\.exe)?\s+[/-][srhlpf]\b|rundll32(?:\.exe)?\s+powrprof|\bpowrprof\b|Stop-Computer|Restart-Computer", re.I
)
HIDDEN_CALLS = frozenset({"exec", "eval", "compile", "__import__"})
_HIDDEN_QUALIFIED = HIDDEN_CALLS - {"compile"}  # builtins.exec, from builtins import eval; re.compile stays fine
HIDDEN_IMPORTS = frozenset({"importlib", "marshal", "pickle"})


@dataclass(frozen=True)
class Hit:
    kind: str  # "house", "hidden" or "far_right" (word: "line 7" or "lines 7 and 16"; line: the first)
    word: str
    line: int

    def text(self) -> str:
        if self.kind == "far_right":
            return far_right_warning(self.word, tool=True)
        if self.kind == "house":
            return (
                "House rule: this looks like it could shut down, restart or sleep the PC, or type for the user "
                f"({self.word} on line {self.line})."
            )
        return f"Hidden code: {self.word} on line {self.line} runs code you can't read here."


@dataclass(frozen=True)
class ToolInfo:
    name: str
    problems: tuple[str, ...]
    hits: tuple[Hit, ...]
    description: str | None
    params: tuple[Param, ...]
    changes_things: bool
    decl: dict | None
    text: str | None

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(hit.text() for hit in self.hits)


def _bindings(tree: ast.Module, name: str) -> list[ast.AST]:
    """Module-scope statements or names that bind `name`: assignment forms, def, class, import, for, with, except."""
    found: list[ast.AST] = []
    stack: list[ast.AST] = list(reversed(tree.body))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == name:
                found.append(node)
            continue  # the body is another scope
        if isinstance(node, _SCOPES):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if bound == name:
                    found.append(node)
        elif isinstance(node, ast.ExceptHandler) and node.name == name:
            found.append(node)
        elif isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Store):
            found.append(node)
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return found


def _one_line(value: object, low: int, high: int) -> bool:
    return (
        isinstance(value, str)
        and low <= len(value) <= high
        and "\n" not in value
        and "\r" not in value
        and not any(_invisible(char) for char in value)
    )


def _shown(key: object) -> str:
    """A key or name as it is repeated in a problem sentence: plain when it is plain, else short escaped ASCII."""
    if isinstance(key, str) and len(key) <= 60 and all("!" <= char <= "~" for char in key):
        return key
    return ascii(key)[:60]


def _read_param(name: object, spec: object) -> tuple[Param | None, str | None]:
    """One declared parameter, or the sentence of what is wrong with it."""
    if not isinstance(name, str) or _PARAM_NAME.fullmatch(name) is None:
        return None, (
            f"Parameter {_shown(name)}: the name must be lowercase letters, digits and underscores, up to 30 long, "
            "starting with a letter."
        )
    if keyword.iskeyword(name):
        return None, f"Parameter {name}: {name} is a Python word and can't be a parameter."
    if not isinstance(spec, dict) or any(key not in _PARAM_KEYS for key in spec):
        return None, f"Parameter {name}: only type, description, required and enum are allowed."
    if spec.get("type") not in _PARAM_TYPES:
        return None, f"Parameter {name}: type must be string, integer, number or boolean."
    if not _one_line(spec.get("description"), 1, 200):
        return None, f"Parameter {name}: the description must be one line of 1 to 200 characters."
    required = spec.get("required", True)
    if not isinstance(required, bool):
        return None, f"Parameter {name}: required must be True or False."
    enum = None
    if "enum" in spec:
        values = spec["enum"]
        if (
            spec["type"] != "string"
            or not isinstance(values, (list, tuple))
            or not 1 <= len(values) <= 20
            or any(not _one_line(v, 0, 60) for v in values)
        ):
            return None, f"Parameter {name}: {_ENUM_PROBLEM}."
        enum = tuple(values)
    return Param(name, spec["type"], spec["description"], required, enum), None


def _check_run(fn: ast.FunctionDef, params: dict[str, bool | None]) -> list[str]:
    """Problems between `def run(...)` and the declared parameters (name -> required, None when unreadable)."""
    out: list[str] = []
    args = fn.args
    positional = list(args.posonlyargs) + list(args.args)
    first_default = len(positional) - len(args.defaults)
    has_default: dict[str, bool] = {}
    for index, arg in enumerate(positional):
        has_default[arg.arg] = index >= first_default
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        has_default[arg.arg] = default is not None
    posonly = {arg.arg for arg in args.posonlyargs}
    if args.vararg is not None:
        out.append(f"run() can't take *{args.vararg.arg}; give each parameter a name.")
    for pname, required in params.items():
        if pname not in has_default:
            out.append(f"run() has no parameter {_shown(pname)}.")
            continue
        if pname in posonly:
            out.append(f"run()'s {_shown(pname)} can't be positional-only.")
        if required is False and not has_default[pname]:
            out.append(f"run()'s {_shown(pname)} needs a default, because it isn't required.")
    for pname, default in has_default.items():
        if pname not in params and not default:
            out.append(f"run() has a parameter {pname} that isn't in parameters and has no default.")
    return out


def _walk_hits(tree: ast.Module) -> tuple[Hit, ...]:
    """House-rule and hidden-code hits in line order. One iterative walk over the whole module."""
    found: list[tuple[int, int, Hit]] = []

    def add(node: ast.AST, kind: str, word: str) -> None:
        line = getattr(node, "lineno", 1)
        found.append((line, getattr(node, "col_offset", 0), Hit(kind, word, line)))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in HIDDEN_CALLS:
                add(node, "hidden", node.func.id)
            if node.func.id.lower() in HOUSE_NAMES:
                add(node, "house", node.func.id)
        elif isinstance(node, ast.Attribute):
            if node.attr in _HIDDEN_QUALIFIED:
                add(node, "hidden", node.attr)
            if node.attr.lower() in HOUSE_NAMES:
                add(node, "house", node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = (
                [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            )
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name in _HIDDEN_QUALIFIED:
                        add(node, "hidden", alias.name)
                    if alias.name.lower() in HOUSE_NAMES:
                        add(node, "house", alias.name)
            for module in modules:
                top = module.split(".")[0]
                if top in HIDDEN_IMPORTS:
                    add(node, "hidden", top)
                if top in HOUSE_IMPORTS:
                    add(node, "house", top)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            base = ntpath.basename(node.value)
            if base.lower() in HOUSE_STRINGS:
                add(node, "house", base)
            elif node.value.lower() in HOUSE_NAMES:
                add(node, "house", node.value)
            else:
                match = HOUSE_PATTERN.search(node.value)
                if match is not None:
                    add(node, "house", match.group(0))
    found.sort(key=lambda item: (item[0], item[1]))
    return tuple(hit for _, _, hit in found)


def _analyse_tool(name: str, text: str) -> tuple[list[str], str | None, tuple[Param, ...], bool, tuple[Hit, ...]]:
    """Everything that is wrong with the text, the description, the parameters and changes_things."""
    problems: list[str] = []
    try:
        tree = ast.parse(text)
        compile(tree, f"<{name}>.py", "exec", dont_inherit=True)
    except SyntaxError as exc:
        return [f"Line {exc.lineno or 1}: {exc.msg}."], None, (), False, ()

    description: str | None = None
    params: tuple[Param, ...] = ()
    changes_things = False

    tool_binds = _bindings(tree, "TOOL")
    node: ast.Assign | None = None
    if not tool_binds:
        problems.append("TOOL is missing: add TOOL = {...} at the top.")
    elif len(tool_binds) > 1:
        problems.append("TOOL is set more than once.")
    else:
        top = [
            stmt
            for stmt in tree.body
            if isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == "TOOL"
        ]
        if len(top) != 1:
            problems.append("TOOL must be written as TOOL = {...}.")
        else:
            node = top[0]

    value: dict | None = None
    if node is not None:
        start = node.lineno
        end = node.end_lineno or start
        alone = node.col_offset == 0
        for stmt in tree.body:
            if stmt is node:
                continue
            first = min([stmt.lineno] + [d.lineno for d in getattr(stmt, "decorator_list", [])])
            if first <= end and (stmt.end_lineno or stmt.lineno) >= start:
                alone = False
        if not alone:
            problems.append("TOOL must start at the beginning of a line and be on lines of its own.")
        else:
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                problems.append("TOOL must be written out as plain values (no names, calls or f-strings).")
            else:
                if not isinstance(value, dict):
                    value = None
                    problems.append("TOOL must be written as TOOL = {...}.")

    declared: dict[str, bool | None] = {}
    if value is not None:
        for key in value:
            if key not in _TOOL_KEYS:
                problems.append(
                    f"TOOL has an unknown key {_shown(key)}; the keys are description, parameters and changes_things."
                )
        if _one_line(value.get("description"), 10, 400):
            description = value["description"]
        else:
            problems.append(_DESCRIPTION_PROBLEM)
        raw = value.get("parameters")
        if not isinstance(raw, dict) or len(raw) > 8:
            problems.append(_PARAMETERS_PROBLEM)
        else:
            read: list[Param] = []
            bad = False
            for pname, spec in raw.items():
                param, why = _read_param(pname, spec)
                if why is not None:
                    problems.append(why)
                    bad = True
                    if isinstance(pname, str):
                        declared[pname] = None
                else:
                    read.append(param)
                    declared[param.name] = param.required
            if not bad:
                params = tuple(read)
        if "changes_things" in value:
            if isinstance(value["changes_things"], bool):
                changes_things = value["changes_things"]
            else:
                problems.append("changes_things must be True or False.")

    run_binds = _bindings(tree, "run")
    defs = [stmt for stmt in tree.body if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name == "run"]
    if len(run_binds) > 1:
        problems.append("run is set more than once.")
    elif not defs:
        problems.append("There is no def run(...) at the top level.")
    elif isinstance(defs[0], ast.AsyncFunctionDef):
        problems.append("run must be a plain def, not async.")
    elif value is not None:
        problems.extend(_check_run(defs[0], declared))
    return problems, description, params, changes_things, _walk_hits(tree)


def parse_tool(name: str, data: bytes | None) -> ToolInfo:
    """Read one tool file's bytes. `decl` is set only when there is no problem at all."""
    problems: list[str] = list(name_problems("tools", name))
    text, bad = decode(data)
    if text is None:
        return ToolInfo(name, tuple(problems + bad), (), None, (), False, None, None)
    far = far_right_lines(text, long_lines=True)
    far_hits = (Hit("far_right", lines_phrase(far), far[0]),) if far else ()
    try:
        found, description, params, changes_things, hits = _analyse_tool(name, text)
    except (Exception, RecursionError, MemoryError):
        return ToolInfo(name, tuple(problems + ["The file can't be read as Python."]), far_hits, None, (), False, None,
                        text)
    hits = tuple(sorted(hits + far_hits, key=lambda hit: hit.line))  # stable: at one line, the far one comes last
    problems.extend(found)
    decl = None
    if not problems:
        decl = tool_dict(name, description, params)
        size = decl_chars(decl)
        if size > TOOL_JSON_CHARS:
            problems.append(f"As sent to the AI it is {size:,} characters; at most 1,500.")
            decl = None
    return ToolInfo(name, tuple(problems), hits, description, params, changes_things, decl, text)
