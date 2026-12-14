"""The own-tool child: one call of one tool, in a Python process of its own (section 8.3 of the design).

Started by jarvis.addons.runner as `python -I -S -B -X utf8 child.py`, inside a job object; never imported by
Jarvis. Standard library only. It reads no environment variable.

Lines on the real stdout: `JARVIS-READY <pid>` once Python runs (the runner checks the pid is the process in the
job, then sends the request), and at the end `JARVIS-RESULT:` with one JSON envelope."""

import io
import json
import os
import sys
import traceback

TOOL_NAME = "jarvis_own_tool"
SAID_CHARS = 500
MESSAGE_CHARS = 300
TRACEBACK_LINES = 20


class _Kept(io.TextIOBase):
    """stdout for the tool: keeps the first `cap` characters printed, drops the rest."""

    def __init__(self, cap: int):
        self._parts: list[str] = []
        self._room = cap

    def writable(self) -> bool:
        return True

    def write(self, text) -> int:
        text = str(text)
        if self._room > 0:
            kept = text[:self._room]
            self._parts.append(kept)
            self._room -= len(kept)
        return len(text)

    def value(self) -> str:
        return "".join(self._parts)


def _safe(text: str) -> str:
    """Text that encodes as UTF-8 (a lone surrogate becomes "?")."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _line(out, text: str) -> None:
    out.write(text.encode("utf-8") + b"\n")
    out.flush()


def _add_site(site_dir: str) -> None:
    """The venv's packages without Jarvis itself: each .pth except the editable install's, as site would."""
    import site

    sys.path.append(site_dir)
    try:
        names = sorted(os.listdir(site_dir))
    except OSError:
        names = []
    for name in names:
        if name.endswith(".pth") and not name.startswith("__editable__"):
            try:
                site.addpackage(site_dir, name, None)
            except Exception:  # noqa: BLE001 - one bad .pth must not stop the tool
                pass
    sys.path[:] = [p for p in sys.path if not os.path.isfile(os.path.join(p, "jarvis", "__init__.py"))]


def _as_text(value):
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)):
        return str(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _failure(e: BaseException, file: str) -> dict:
    if isinstance(e, ModuleNotFoundError):
        return {"ok": False, "kind": "missing", "module": str(e.name)}
    if isinstance(e, ValueError):
        return {"ok": False, "kind": "said", "message": _safe(str(e))[:SAID_CHARS]}
    if isinstance(e, EOFError):
        return {"ok": False, "kind": "input"}
    line = None
    for frame in traceback.extract_tb(e.__traceback__):
        if frame.filename == file:
            line = frame.lineno
    lines = "".join(traceback.format_exception(e)).splitlines()[-TRACEBACK_LINES:]
    return {"ok": False, "kind": "error", "type": type(e).__name__, "message": _safe(str(e))[:MESSAGE_CHARS],
            "line": line, "traceback": _safe("\n".join(lines))}


def main() -> None:
    out = sys.__stdout__.buffer
    _line(out, f"JARVIS-READY {os.getpid()}")
    request = json.loads(sys.stdin.buffer.readline().decode("utf-8"))
    file, cap = request["file"], request["max_value"]
    _add_site(request["site"])
    printed = _Kept(request["max_printed"])
    sys.stdout = printed
    sys.stdin = io.StringIO()
    try:
        namespace = {"__name__": TOOL_NAME, "__file__": file}
        exec(compile(request["source"], file, "exec"), namespace)  # noqa: S102 - the owner's switched-on tool
        text = _as_text(namespace["run"](**request["args"]))
        if text is not None:
            text = _safe(text)
        envelope = {"ok": True, "value": None if text is None else text[:cap],
                    "length": 0 if text is None else len(text), "printed": _safe(printed.value())}
    except BaseException as e:  # noqa: BLE001 - SystemExit included: every way out is an envelope
        envelope = _failure(e, file)
        envelope["printed"] = _safe(printed.value())  # what it printed before it failed: the test run shows it
    _line(out, "JARVIS-RESULT:" + json.dumps(envelope, ensure_ascii=False))
    os._exit(0)


if __name__ == "__main__":
    main()
