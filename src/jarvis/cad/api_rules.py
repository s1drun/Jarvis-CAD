"""The pure rules behind the cad_api gate: which SolidWorks API members are refused, which parameters look like
file paths, how a spoken value becomes a value the API takes, and how to suggest names for a misspelt one.
Nothing here touches SolidWorks, COM or the file system -- only strings, numbers and lists."""

from __future__ import annotations

import difflib
import fnmatch
import math
import re
from typing import Any

from jarvis.cad.geometry import CadError

# API members the gatekeeper never calls: macros, saving, exporting, user settings, closing the session, add-ins,
# printing, running commands, and anything that reads or writes a file.
DENIED: tuple[str, ...] = ("*macro*", "save*", "saveas*", "export*", "*userpreference*", "*systemsetting*",
                           "close*", "quit*", "exit*", "*addin*", "print*", "runcommand", "sendmsgtouser*",
                           "*tofile*", "*fromfile*", "loadfile*", "opendoc*", "import*", "*url*", "*progid*",
                           "runscript*", "*vbscript*", "*jscript*", "*dll*", "*pdm*", "*vault*")
# SolidWorks itself and what only it hands out: documents, windows, commands, the modeler. An object of one of these
# is refused whatever the member (final review: an untyped object could be the application).
DENIED_INTERFACES: tuple[str, ...] = ("ISldWorks", "IFrame", "IModeler", "ICommandManager", "IEnvironment",
                                      "IMathUtility")
# Parameter names that carry a file name or a folder: the caller has to say where the file is.
PATH_PARAM: tuple[str, ...] = ("*filename*", "*path*", "*folder*", "*directory*")
# Members that add geometry, and the read-only ones that merely look at it.
CREATING: tuple[str, ...] = ("insert*", "create*", "featurecut*", "featureextrusion*", "featurerevolve*", "*feature*")
NOT_CREATING: tuple[str, ...] = ("select*", "get*")

_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_MM = re.compile(rf"^({_NUMBER})\s*mm$", re.IGNORECASE)  # "25mm", "25 mm", "-2.5 mm"
_ANGLE = re.compile(rf"^({_NUMBER})\s*(?:deg|degree|degrees|°)$", re.IGNORECASE)
_CONSTANT = re.compile(r"^sw[A-Z]\w*$")  # a SolidWorks enumeration name
_DRIVE = re.compile(r"^[A-Za-z]:")  # "C:", "d:/"
_EXTENSION = re.compile(r"\.\w{1,5}$")  # the ".step" of "a/b.step"


def denied_name(member: str) -> str | None:
    """The DENIED pattern that refuses this API member's name, or None when the gatekeeper may call it."""
    low = str(member).lower()
    for pattern in DENIED:
        if fnmatch.fnmatchcase(low, pattern):
            return pattern
    return None


def path_param(param_names: list[str]) -> str | None:
    """The first PATH_PARAM pattern that any parameter name matches (patterns in order, names within one), else None."""
    lowered = [str(p).lower() for p in param_names]
    for pattern in PATH_PARAM:
        for name in lowered:
            if fnmatch.fnmatchcase(name, pattern):
                return pattern
    return None


def looks_like_path(s: str) -> bool:
    """True when a string is a file path and not a feature or face name: a drive, a share, a backslash, or a
    slash with a short extension at the end."""
    if not isinstance(s, str):
        return False
    if _DRIVE.match(s) or s.startswith(("//", "\\\\")):
        return True
    if "\\" in s:
        return True
    return "/" in s and _EXTENSION.search(s) is not None


def to_api_value(value: Any, constants: dict[str, int]) -> Any:
    """One spoken value as the API takes it: lengths in mm become metres, angle strings become radians,
    sw... names become their constants, lists and tuples become lists, everything else is left alone."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (list, tuple)):
        return [to_api_value(item, constants) for item in value]
    if isinstance(value, str):
        return _string_value(value.strip(), constants)
    return value


def _string_value(text: str, constants: dict[str, int]) -> Any:
    """A stripped string: a mm length, an angle, a known constant, or the string itself."""
    mm = _MM.match(text)
    if mm:
        return float(mm.group(1)) / 1000.0
    angle = _ANGLE.match(text)
    if angle:
        return math.radians(float(angle.group(1)))
    if _CONSTANT.match(text):
        if text not in constants:
            raise CadError(f"I don't know the SolidWorks constant {text}, sir.")
        return constants[text]
    return text


def is_creating(member: str) -> bool:
    """True when a member name looks like a call that adds geometry; queries and selections are not."""
    low = str(member).lower()
    if any(fnmatch.fnmatchcase(low, pattern) for pattern in NOT_CREATING):
        return False
    return any(fnmatch.fnmatchcase(low, pattern) for pattern in CREATING)


def closest(name: str, names: list[str], n: int = 5) -> list[str]:
    """Up to `n` of `names` that are closest to `name` (case ignored), best first, as they were spelled."""
    first: dict[str, str] = {}  # lower-cased name -> the first original spelling of it
    for original in names:
        first.setdefault(str(original).lower(), str(original))
    lowered = list(first)
    hits = difflib.get_close_matches(str(name).lower(), lowered, n=n, cutoff=0.5)
    return [first[hit] for hit in hits]
