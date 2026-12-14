"""Running an own tool: arguments, the child's command line and environment, and the call itself."""
import json
import logging
import re
import sys
import sysconfig
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fake_child import (FakeJob, FakeSpawn, answer, exit_before_ready, exit_without_answer, flood, hang, never_ready,
                        stderr_flood, two_results)

from jarvis.addons import runner
from jarvis.addons.files import JOB_MEMORY_BYTES, PRINTED_CHARS, VALUE_CHARS, Param
from jarvis.addons.runner import CHILD_PY, TOOL_ENV, coerce, command, run_call, tool_env
from jarvis.tools.outcome import Changed

INCHES = Param("inches", "string", "The length in inches, e.g. 2.5, 3/8 or 1 1/4.", True, None)
OPT_INT = Param("decimals", "integer", "Decimal places.", False, None)


@pytest.mark.parametrize("empty", ["null", None, "", "none", "None"])
def test_coerce_drops_unknown_and_empty_optional_arguments(empty):
    assert coerce([INCHES, OPT_INT], {"inches": " 2.5 ", "x": 1, "decimals": empty}, "my_t") == {"inches": "2.5"}


@pytest.mark.parametrize("args", [{}, {"inches": None}])
def test_coerce_refuses_a_missing_required_argument(args):
    with pytest.raises(ValueError) as e:
        coerce([INCHES], args, "my_t")
    assert str(e.value) == "The my_t tool needs inches (string): The length in inches, e.g. 2.5, 3/8 or 1 1/4."


def _one(type_, given, enum=None):
    return coerce([Param("n", type_, "A value.", True, enum)], {"n": given}, "my_t")["n"]


@pytest.mark.parametrize("type_, given, wanted", [
    ("integer", 3, 3), ("integer", 3.0, 3), ("integer", "3", 3),
    ("number", 2, 2.0), ("number", "2,5", 2.5), ("number", "2.5", 2.5),
    ("boolean", "Yes", True), ("boolean", "on", True), ("boolean", 1, True), ("boolean", "TRUE", True),
    ("boolean", "off", False), ("boolean", "No", False), ("boolean", 0, False),
    ("string", "x" * 3000, "x" * 2000),
    ("string", "õ 9,52 mm – °", "õ 9,52 mm – °"),
])
def test_coerce_types(type_, given, wanted):
    got = _one(type_, given)
    assert got == wanted and type(got) is type(wanted)


def test_coerce_enum_is_case_insensitive_and_sent_as_declared():
    assert _one("string", "CM", ("mm", "cm")) == "cm"


@pytest.mark.parametrize("type_, given, enum, sentence", [
    ("integer", 3.5, None, "The my_t tool's n must be a whole number."),
    ("integer", "three", None, "The my_t tool's n must be a whole number."),
    ("integer", True, None, "The my_t tool's n must be a whole number."),
    ("number", "abc", None, "The my_t tool's n must be a number."),
    ("number", False, None, "The my_t tool's n must be a number."),
    ("boolean", "maybe", None, "The my_t tool's n must be true or false."),
    ("string", "km", ("mm", "cm"), "The my_t tool's n must be one of: mm, cm."),
])
def test_coerce_refusals(type_, given, enum, sentence):
    with pytest.raises(ValueError) as e:
        _one(type_, given, enum)
    assert str(e.value) == sentence


def test_coerce_refuses_an_enum_unit_by_its_name():
    unit = Param("unit", "string", "The unit.", True, ("mm", "cm"))
    with pytest.raises(ValueError) as e:
        coerce([unit], {"unit": "km"}, "my_t")
    assert str(e.value) == "The my_t tool's unit must be one of: mm, cm."


def test_tool_env_holds_only_the_fourteen_names(monkeypatch):
    monkeypatch.setenv("JARVIS_TEST_SECRET", "x")
    env = tool_env()
    assert set(env) <= set(TOOL_ENV)
    assert "JARVIS_TEST_SECRET" not in env
    assert len(TOOL_ENV) == 14


def test_the_command_line_is_exact():
    assert command(Path("C:/py/python.exe")) == [str(Path("C:/py/python.exe")), "-I", "-S", "-B", "-X", "utf8",
                                                 str(CHILD_PY)]
    assert CHILD_PY.is_absolute() and CHILD_PY.name == "child.py"


def test_the_interpreter_is_never_the_venv_launcher(monkeypatch, tmp_path):
    base = tmp_path / "python.exe"
    base.write_bytes(b"")
    monkeypatch.setattr(runner, "BASE_PYTHON", base)
    assert runner.interpreter() == base
    monkeypatch.setattr(runner, "BASE_PYTHON", tmp_path / "missing.exe")
    monkeypatch.setattr(sys, "prefix", "C:/py")
    monkeypatch.setattr(sys, "base_prefix", "C:/py")
    assert runner.interpreter() == Path(sys.executable)
    monkeypatch.setattr(sys, "prefix", "C:/venv")
    assert runner.interpreter() is None


def test_the_spawn_is_the_suspended_start():
    """The default start is jobs.start_suspended (PC probe 2026-12-13), not subprocess.Popen; read from the source,
    because the autouse fixture has replaced SPAWN in every test that does not ask for a real process."""
    import ast
    tree = ast.parse(Path(runner.__file__).read_text(encoding="utf-8"))
    (value,) = [node.value for node in tree.body if isinstance(node, ast.Assign)
                and [getattr(t, "id", None) for t in node.targets] == ["SPAWN"]]
    assert ast.unparse(value) == "jobs.start_suspended"


def test_a_real_process_is_refused_unless_asked():
    with pytest.raises(AssertionError, match="no real processes"):
        runner.SPAWN(["x"])


# ---- Task 7: running a call with a fake child ----


VALUE = {"ok": True, "value": "9.52 mm", "length": 7, "printed": ""}


@pytest.fixture
def py(monkeypatch, tmp_path):
    exe = tmp_path / "python.exe"
    monkeypatch.setattr(runner, "interpreter", lambda: exe)
    return exe


def _tool(tmp_path, changes_things=False):
    return SimpleNamespace(name="x", source="def run(): pass", path=tmp_path / "x.py", changes_things=changes_things)


def _call(tmp_path, script, *, changes_things=False, stop=None, deadline_s=35, reply_chars=4000, job=None,
          spawn=None, args=None):
    spawn = spawn or FakeSpawn(script)
    job = job or FakeJob()
    try:
        result = run_call(_tool(tmp_path, changes_things), args or {}, work=tmp_path / "work", stop=stop,
                          deadline_s=deadline_s, reply_chars=reply_chars, spawn=spawn, job=job)
    finally:
        if spawn.proc is not None:
            spawn.proc.release()
    return result, spawn, job


def test_the_child_is_started_exactly_so(py, tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_TEST_SECRET", "x")
    result, spawn, _ = _call(tmp_path, answer(VALUE))
    assert result.ok
    assert spawn.argv == command(py)
    assert spawn.kwargs == {"cwd": tmp_path / "work", "env": tool_env()}
    assert (tmp_path / "work").is_dir()
    assert "JARVIS_TEST_SECRET" not in spawn.kwargs["env"]


def test_the_job_comes_before_the_request(py, tmp_path):
    _, spawn, job = _call(tmp_path, answer(VALUE))
    assert spawn.proc.events[:3] == ["job", "resume", "stdin"]
    assert job.memory_bytes == JOB_MEMORY_BYTES


def test_the_request_is_one_json_line(py, tmp_path):
    _, spawn, _ = _call(tmp_path, answer(VALUE), args={"inches": "3/8"})
    data = spawn.proc.stdin.data
    assert data.endswith(b"\n") and data.count(b"\n") == 1
    assert json.loads(data.decode("utf-8")) == {
        "protocol": 1, "file": str(tmp_path / "x.py"), "source": "def run(): pass", "args": {"inches": "3/8"},
        "site": sysconfig.get_paths()["purelib"], "max_value": VALUE_CHARS, "max_printed": PRINTED_CHARS}
    assert spawn.proc.stdin.closed


def test_a_lone_surrogate_in_an_argument_still_gives_a_result(py, tmp_path):
    # half an emoji from a model's tool-call JSON: the request is still sent, and the job is ended and closed
    result, spawn, job = _call(tmp_path, answer(VALUE), args={"s": "half \ud83d"})
    assert isinstance(result, runner.RunResult) and result.ok
    assert job.calls == ["job", "terminate", "close"]
    data = spawn.proc.stdin.data
    assert data.isascii() and json.loads(data.decode("utf-8"))["args"] == {"s": "half \ud83d"}


def test_no_job_means_no_run(py, tmp_path):
    result, spawn, _ = _call(tmp_path, answer(VALUE), job=FakeJob(fail=True), changes_things=True)
    assert result.text == "The my_x tool wasn't run: Windows wouldn't let Jarvis stop it safely."
    assert spawn.proc.killed and spawn.proc.stdin.data == b"" and "resume" not in spawn.proc.events
    assert result.ok is False and not isinstance(result.text, Changed)


def test_a_wrong_ready_pid_is_refused(py, tmp_path):
    result, spawn, job = _call(tmp_path, None, spawn=FakeSpawn(answer(VALUE), pid=42, ready_pid=999))
    assert result.text == "The my_x tool wasn't run: Windows wouldn't let Jarvis stop it safely."
    assert "terminate" in job.calls and spawn.proc.stdin.data == b"" and result.ok is False


def test_a_failed_resume(py, tmp_path):
    result, spawn, job = _call(tmp_path, None, spawn=FakeSpawn(answer(VALUE), resume_error=OSError("x")))
    assert result.text == "The my_x tool couldn't be started: x"
    assert "terminate" in spawn.proc.events and spawn.proc.stdin.data == b""
    assert job.calls[-2:] == ["terminate", "close"]


def test_popen_failure_and_no_interpreter(py, tmp_path, monkeypatch):
    result, _, _ = _call(tmp_path, None, spawn=FakeSpawn(None, error=OSError("boom")))
    assert result.text == "The my_x tool couldn't be started: boom" and result.ok is False
    monkeypatch.setattr(runner, "interpreter", lambda: None)
    spawn = FakeSpawn(answer(VALUE))
    result, _, _ = _call(tmp_path, None, spawn=spawn)
    assert result.text == ("The my_x tool couldn't be started: no Python interpreter outside the venv was found")
    assert spawn.calls == []


@pytest.mark.parametrize("script, call_s, stop_after", [
    (answer(VALUE), 5, None),
    (answer({"ok": False, "kind": "said", "message": "no"}), 5, None),
    (hang(), 0.2, None),
    (hang(), 5, 0.1),
    (exit_without_answer(3), 5, None),
])
def test_the_job_is_terminated_then_closed_after_every_call(py, tmp_path, monkeypatch, script, call_s, stop_after):
    monkeypatch.setattr(runner, "CALL_S", call_s)
    stop = threading.Event()
    if stop_after is not None:
        threading.Timer(stop_after, stop.set).start()
    _, _, job = _call(tmp_path, script, stop=stop)
    assert job.calls[-2:] == ["terminate", "close"]


def test_the_clock_starts_at_the_ready_line(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "START_WAIT_S", 2)
    monkeypatch.setattr(runner, "CALL_S", 0.5)
    result, _, _ = _call(tmp_path, answer(VALUE, ready_after=0.8, answer_after=0.3))
    assert result.ok and result.text == "9.52 mm"


def test_no_ready_line(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "START_WAIT_S", 0.3)
    result, _, _ = _call(tmp_path, never_ready(), changes_things=True)
    assert result.text == "Python took too long to start for the my_x tool; it didn't run. Try again in a moment."
    assert result.seconds < 1 and not isinstance(result.text, Changed) and result.error == result.text


def test_the_time_limit(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "CALL_S", 0.3)
    result, _, _ = _call(tmp_path, hang())
    assert result.text == "The my_x tool took longer than 1 seconds and was stopped."
    assert not isinstance(result.text, Changed)
    result, _, _ = _call(tmp_path, hang(), changes_things=True)
    assert result.text == ("The my_x tool took longer than 1 seconds and was stopped. "
                           "It may have done part of its job.")
    assert isinstance(result.text, Changed) and result.text.partial is True


def test_the_deadline_shortens_the_limit(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "CALL_S", 5)
    started = time.monotonic()
    result, _, _ = _call(tmp_path, hang(), deadline_s=0.4)
    assert time.monotonic() - started < 1.5
    assert "took longer than 1 seconds" in result.text
    result, _, _ = _call(tmp_path, hang(), deadline_s=0.05)
    assert "0 seconds" not in result.text


@pytest.mark.parametrize("envelope, text", [
    ({"ok": True, "value": "9.52 mm", "length": 7, "printed": ""}, "9.52 mm"),
    ({"ok": True, "value": None, "length": 0, "printed": "hi\n"}, "hi\n"),
    ({"ok": True, "value": None, "length": 0, "printed": ""}, "The my_x tool finished and said nothing."),
    ({"ok": False, "kind": "said", "message": "Give a length like 3/8."}, "Give a length like 3/8."),
    ({"ok": False, "kind": "missing", "module": "numpy"},
     "The my_x tool needs the Python module numpy, which isn't installed."),
    ({"ok": False, "kind": "input"},
     "The my_x tool asked for typed input, which tools can't get. Tell the user it needs fixing."),
    ({"ok": False, "kind": "error", "type": "ZeroDivisionError", "message": "division by zero", "line": 12,
      "traceback": "Traceback ...\nZeroDivisionError: division by zero\n"},
     "The my_x tool failed: ZeroDivisionError: division by zero (line 12)."),
    ({"ok": False, "kind": "error", "type": "ZeroDivisionError", "message": "division by zero", "line": None,
      "traceback": "tb"},
     "The my_x tool failed: ZeroDivisionError: division by zero."),
    # OWN-1: what the tool printed before it failed comes back too
    ({"ok": False, "kind": "said", "message": "Give a length like 3/8.", "printed": "parsing next friday\n"},
     "Give a length like 3/8."),
    ({"ok": False, "kind": "missing", "module": "numpy", "printed": "p\n"},
     "The my_x tool needs the Python module numpy, which isn't installed."),
    ({"ok": False, "kind": "input", "printed": "length?\n"},
     "The my_x tool asked for typed input, which tools can't get. Tell the user it needs fixing."),
    ({"ok": False, "kind": "error", "type": "TypeError", "message": "bad", "line": 3, "traceback": "tb",
      "printed": "a\tb\n"},
     "The my_x tool failed: TypeError: bad (line 3)."),
])
def test_every_envelope(py, tmp_path, envelope, text):
    result, _, _ = _call(tmp_path, answer(envelope))
    assert result.text == text
    assert result.ok is envelope["ok"]
    assert result.printed == envelope.get("printed", "")
    assert result.traceback == envelope.get("traceback")
    assert result.error == (None if envelope["ok"] else text)


VALUE_ROWS = [{"ok": True, "value": "v", "length": 1, "printed": ""},
              {"ok": True, "value": None, "length": 0, "printed": "p"},
              {"ok": True, "value": None, "length": 0, "printed": ""}]
UNMARKED_ROWS = [{"ok": False, "kind": "said", "message": "m"}, {"ok": False, "kind": "missing", "module": "m"},
                 {"ok": False, "kind": "input"},
                 {"ok": False, "kind": "error", "type": "E", "message": "m", "line": None, "traceback": ""}]


@pytest.mark.parametrize("changes_things", [False, True])
def test_marks_only_with_changes_things(py, tmp_path, monkeypatch, changes_things):
    for envelope in VALUE_ROWS:
        text = _call(tmp_path, answer(envelope), changes_things=changes_things)[0].text
        assert isinstance(text, Changed) is changes_things
        assert getattr(text, "partial", False) is False
    for envelope in UNMARKED_ROWS:
        assert not isinstance(_call(tmp_path, answer(envelope), changes_things=changes_things)[0].text, Changed)
    assert not isinstance(_call(tmp_path, None, job=FakeJob(fail=True), spawn=FakeSpawn(answer(VALUE)),
                                changes_things=changes_things)[0].text, Changed)
    assert not isinstance(_call(tmp_path, None, spawn=FakeSpawn(None, error=OSError("e")),
                                changes_things=changes_things)[0].text, Changed)
    monkeypatch.setattr(runner, "START_WAIT_S", 0.2)
    assert not isinstance(_call(tmp_path, never_ready(), changes_things=changes_things)[0].text, Changed)
    monkeypatch.setattr(runner, "CALL_S", 0.2)
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    for script, kwargs in [(hang(), {}), (hang(), {"stop": stop}), (flood(2 * 1024 * 1024), {}),
                           (exit_without_answer(3), {})]:
        text = _call(tmp_path, script, changes_things=changes_things, **kwargs)[0].text
        assert isinstance(text, Changed) is changes_things
        if changes_things:
            assert text.partial is True


def test_control_characters_are_removed(py, tmp_path):
    result, _, _ = _call(tmp_path, answer({"ok": True, "value": "a\x00b\x07c\nd\te", "length": 9, "printed": ""}))
    assert result.text == "abc\nd\te"


def test_the_cut_note(py, tmp_path):
    envelope = {"ok": True, "value": "y" * 4500, "length": 4500, "printed": ""}
    result, _, _ = _call(tmp_path, answer(envelope))
    assert result.text == "y" * 4000 + "\n[Cut: the tool returned 4,500 characters; only the first 4,000 are here.]"
    result, _, _ = _call(tmp_path, answer(envelope), reply_chars=2000)
    assert result.text == "y" * 2000 + "\n[Cut: the tool returned 4,500 characters; only the first 2,000 are here.]"


def test_a_stdout_flood_is_stopped(py, tmp_path):
    started = time.monotonic()
    result, _, _ = _call(tmp_path, flood(2 * 1024 * 1024))
    assert result.text == "The my_x tool printed more than 1 MB and was stopped."
    assert time.monotonic() - started < 2


def test_stderr_is_drained_past_its_cap(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "START_WAIT_S", 2)
    result, spawn, _ = _call(tmp_path, stderr_flood(200_000))
    assert result.ok and spawn.proc.stderr_written is True


def test_no_answer(py, tmp_path):
    result, _, _ = _call(tmp_path, exit_without_answer(3))
    assert result.text == "The my_x tool stopped without an answer (exit code 3)."


def test_an_exit_before_the_ready_line_is_no_answer(py, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "START_WAIT_S", 5)
    started = time.monotonic()
    result, _, _ = _call(tmp_path, exit_before_ready(2))
    assert result.text == "The my_x tool stopped without an answer (exit code 2)."
    assert time.monotonic() - started < 1


def test_the_last_result_line_wins(py, tmp_path):
    first = {"ok": True, "value": "first", "length": 5, "printed": ""}
    second = {"ok": True, "value": "second", "length": 6, "printed": ""}
    result, _, _ = _call(tmp_path, two_results(first, second))
    assert result.text == "second"


def test_stop_during_the_call(py, tmp_path):
    stop = threading.Event()

    def script(proc):
        proc.ready()
        threading.Timer(0.2, stop.set).start()
        proc.ended.wait(30)

    started = time.monotonic()
    result, _, _ = _call(tmp_path, script, stop=stop)
    assert result.text == "Stopped by the user."
    assert time.monotonic() - started < 0.5


def test_stop_while_waiting_for_ready(py, tmp_path):
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    started = time.monotonic()
    result, _, _ = _call(tmp_path, never_ready(), stop=stop)
    assert result.text == "Stopped by the user."
    assert time.monotonic() - started < 0.4


def test_a_pipe_thread_that_will_not_end_is_left(py, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(runner, "CALL_S", 0.2)
    caplog.set_level(logging.WARNING, logger="jarvis.addons.runner")
    started = time.monotonic()
    result, _, _ = _call(tmp_path, None, spawn=FakeSpawn(hang(), keep_open=True))
    assert "took longer than" in result.text
    assert time.monotonic() - started < 0.2 + 0.2 + 1.5
    assert len([r for r in caplog.records if r.name == "jarvis.addons.runner"]) == 1


# ---- Task 8: the real child (Windows only; each starts a real Python process) ----

real = pytest.mark.real_tool_process
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")


def _real(tmp_path, source, args=None, *, deadline_s=35, work=None, spawn=None):
    path = tmp_path / "x.py"
    path.write_text(source, encoding="utf-8", newline="\n")
    tool = SimpleNamespace(name="x", source=source, path=path, changes_things=False)
    return run_call(tool, args or {}, work=work or tmp_path / "work", stop=None, deadline_s=deadline_s,
                    reply_chars=4000, spawn=spawn)


def _tool_src(body: str, imports: str = "") -> str:
    return (imports + 'TOOL = {"description": "A test tool for the runner.", "parameters": {}}\n\n\n'
            "def run():\n" + "".join("    " + line + "\n" for line in body.splitlines()))


def _ended(pid: int) -> bool:
    import ctypes
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return True
    try:
        return kernel.WaitForSingleObject(handle, 2000) == 0
    finally:
        kernel.CloseHandle(handle)


@real
@windows
def test_real_value(tmp_path):
    assert _real(tmp_path, _tool_src('return "9.52 mm"')).text == "9.52 mm"


@real
@windows
def test_real_template(tmp_path):
    from jarvis.addons.files import TOOL_TEMPLATE
    assert _real(tmp_path, TOOL_TEMPLATE, {"inches": "3/8"}).text == "3/8 inch is 9.52 mm."


@real
@windows
def test_real_prints(tmp_path):
    result = _real(tmp_path, _tool_src('print("hi")\nreturn None'))
    assert result.text == "hi\n" and result.printed == "hi\n"


@real
@windows
def test_real_value_error(tmp_path):
    assert _real(tmp_path, _tool_src('raise ValueError("Give a length like 3/8.")')).text == "Give a length like 3/8."


@real
@windows
def test_real_failures_keep_the_printed_text(tmp_path):
    said = _real(tmp_path, _tool_src('print("parsing", 7)\nraise ValueError("Give a length like 3/8.")'))
    assert said.text == "Give a length like 3/8." and said.ok is False and said.printed == "parsing 7\n"
    error = _real(tmp_path, _tool_src('print("before")\nx = 0\nreturn 1 / x'))
    assert error.text.startswith("The my_x tool failed: ZeroDivisionError") and error.printed == "before\n"


@real
@windows
def test_real_missing_module(tmp_path):
    result = _real(tmp_path, _tool_src("import no_such_module_xyz\nreturn 1"))
    assert result.text == "The my_x tool needs the Python module no_such_module_xyz, which isn't installed."


@real
@windows
def test_real_input(tmp_path):
    result = _real(tmp_path, _tool_src('return input("length? ")'))
    assert result.text == "The my_x tool asked for typed input, which tools can't get. Tell the user it needs fixing."


@real
@windows
def test_real_error_names_the_line(tmp_path):
    result = _real(tmp_path, _tool_src("x = 0\nreturn 1 / x"))
    assert result.text == "The my_x tool failed: ZeroDivisionError: division by zero (line 6)."
    assert "ZeroDivisionError" in result.traceback


@real
@windows
def test_real_time_limit(tmp_path):
    started = time.monotonic()
    result = _real(tmp_path, _tool_src("time.sleep(30)", "import time\n"), deadline_s=3)
    assert time.monotonic() - started < 6
    assert re.search(r"took longer than [23] seconds", result.text)


@real
@windows
def test_real_stdout_flood(tmp_path):
    result = _real(tmp_path, _tool_src('os.write(1, b"x" * 2_000_000)', "import os\n"))
    assert result.text == "The my_x tool printed more than 1 MB and was stopped."


@real
@windows
def test_real_exit_code(tmp_path):
    result = _real(tmp_path, _tool_src("os._exit(3)", "import os\n"))
    assert result.text == "The my_x tool stopped without an answer (exit code 3)."


@real
@windows
def test_real_no_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_TEST_SECRET", "x")
    assert _real(tmp_path, _tool_src('return str("JARVIS_TEST_SECRET" in os.environ)', "import os\n")).text == "False"


@real
@windows
def test_real_no_jarvis(tmp_path):
    result = _real(tmp_path, _tool_src("import jarvis\nreturn 1"))
    assert result.text == "The my_x tool needs the Python module jarvis, which isn't installed."


@real
@windows
def test_real_pywin32(tmp_path):
    assert _real(tmp_path, _tool_src('import win32api, win32com.client\nreturn "ok"')).text == "ok"


@real
@windows
def test_real_grandchild_ends_with_the_call(tmp_path):
    body = 'p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])\nreturn p.pid'
    started = time.monotonic()
    result = _real(tmp_path, _tool_src(body, "import subprocess\nimport sys\n"))
    assert _ended(int(result.text))
    assert time.monotonic() - started < 10  # the call ends with the child, not at the time limit


@real
@windows
def test_real_outside_package_grandchild_ends_with_the_call(tmp_path):
    """The venv's Scripts\\python.exe is outside the Store Python package: without the desktop-app policy Windows
    starts it, and the interpreter it starts, outside the call's job (PC probe 2026-12-13)."""
    venv_python = Path(sys.prefix) / "Scripts" / "python.exe"
    if not venv_python.exists() or sys.prefix == sys.base_prefix:
        pytest.skip("needs the venv's launcher")
    mark = (tmp_path / "grandchild.pid").as_posix()  # forward slashes: it is quoted twice below
    body = (f"p = subprocess.Popen([{venv_python.as_posix()!r}, \"-c\", "
            f"\"import os, time; open({mark!r}, 'w').write(str(os.getpid())); time.sleep(30)\"])\n"
            f"for _ in range(200):\n"
            f"    if os.path.exists({mark!r}) and open({mark!r}).read():\n"
            f"        break\n"
            f"    time.sleep(0.05)\n"
            f"return str(p.pid) + ' ' + open({mark!r}).read()")
    result = _real(tmp_path, _tool_src(body, "import os\nimport subprocess\nimport time\n"))
    launcher, interpreter = (int(pid) for pid in result.text.split())
    assert _ended(launcher) and _ended(interpreter)


@real
@windows
def test_real_name_is_jarvis_own_tool(tmp_path):
    assert _real(tmp_path, _tool_src("return __name__")).text == "jarvis_own_tool"


@real
@windows
def test_real_pid_is_the_interpreter(tmp_path):
    from jarvis import jobs
    box = {}
    result = _real(tmp_path, _tool_src("return os.getpid()", "import os\n"),
                   spawn=lambda *a, **k: box.setdefault("p", jobs.start_suspended(*a, **k)))
    assert result.text == str(box["p"].pid)


@real
@windows
def test_real_non_ascii_round_trips(tmp_path):
    result = _real(tmp_path, _tool_src('print("ä")\nreturn "õ 9,52 mm – 3/8″ °"'), work=tmp_path / "tool data õ")
    assert result.text == "õ 9,52 mm – 3/8″ °" and result.printed == "ä\n"
