import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fake_sim import FakeFcProc, fake_fc_popen, result
from jarvis.config import Config
from jarvis.sim import freecad
from jarvis.sim.freecad import FC_JOB, SRC_ROOT, boot_argv, freecad_version, run_job

REAL_FC = Path(r"E:\FreeCAD\FreeCAD_26.3-Windows-x86_64\bin\freecadcmd.exe")


class _AnyStr:
    def __eq__(self, other):
        return isinstance(other, str) and other != ""


ANY_STR = _AnyStr()


def test_the_tests_never_start_a_real_freecad_unless_marked():
    with pytest.raises(AssertionError, match="no real processes"):
        freecad.POPEN(["freecadcmd.exe"])


def test_freecad_is_found_only_through_the_setting(tmp_path):
    exe = tmp_path / "freecadcmd.exe"
    exe.write_bytes(b"")
    assert freecad.find_freecad(Config(freecad_cmd=str(exe))) == exe
    assert freecad.find_freecad(Config()) is None
    assert freecad.find_freecad(Config(freecad_cmd=str(tmp_path / "gone.exe"))) is None
    assert freecad.NOT_SET_UP == "Simulations aren't set up on this PC, sir."


def test_the_job_runs_in_freecad_with_the_real_job_folder_and_low_priority(tmp_path):
    seen = []
    out = run_job(tmp_path, cmd=Path("C:/fc/freecadcmd.exe"), timeout_s=60,
                  popen=fake_fc_popen([result(2.0, 1000, max_stress_mpa=10.0)], seen), kill_tree=lambda pid: None,
                  tie=lambda p: True)
    assert out["ok"] and out["max_stress_mpa"] == 10.0
    argv, kw = seen[0]
    assert argv[:2] == [str(Path("C:/fc/freecadcmd.exe")), "-c"] and ascii(os.path.realpath(tmp_path)) in argv[2]
    assert ascii(str(SRC_ROOT)) in argv[2] and ascii(str(FC_JOB)) in argv[2] and argv[2].isascii()
    assert kw["creationflags"] & 0x00004000 and kw["cwd"] == os.path.realpath(tmp_path)
    assert "PYTHONPATH" not in kw["env"]


def test_a_run_past_its_time_is_killed_as_a_tree(tmp_path):
    killed = []
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=0.05, popen=fake_fc_popen(["hang"], []),
                  kill_tree=killed.append, tie=lambda p: True, poll_s=0.01)
    assert killed == [5151] and out == {"ok": False, "error": "timeout", "message": ANY_STR}


def test_stop_kills_the_tree_within_a_second(tmp_path):
    killed, ev = [], threading.Event()
    threading.Timer(0.05, ev.set).start()
    t = time.monotonic()
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=600, stop=ev, popen=fake_fc_popen(["hang"], []),
                  kill_tree=killed.append, tie=lambda p: True, poll_s=0.01)
    assert out["error"] == "stopped" and killed == [5151] and time.monotonic() - t < 1.0


def test_a_crash_reports_the_last_log_lines(tmp_path):
    (tmp_path / "fc.log").write_text("a\nOCC StdFail_NotDone\n", encoding="utf-8")  # the fake leaves it
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=60, popen=fake_fc_popen([None], []),
                  kill_tree=lambda pid: None, tie=lambda p: True)
    assert out["error"] == "crashed" and "StdFail_NotDone" in out["message"]


def test_a_missing_program_is_a_setup_error(tmp_path):
    def popen(*a, **k):
        raise FileNotFoundError("fc.exe")
    assert run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=60, popen=popen, kill_tree=lambda pid: None,
                   tie=lambda p: True)["error"] == "setup"


def test_an_old_result_that_cannot_be_removed_is_a_setup_error_and_nothing_starts(tmp_path, monkeypatch):
    (tmp_path / "result.json").write_text('{"ok": true}', encoding="utf-8")
    real_unlink = Path.unlink

    def locked(self, *a, **k):
        if self.name == "result.json":
            raise PermissionError(13, "in use", str(self))
        return real_unlink(self, *a, **k)

    def popen(*a, **k):
        raise AssertionError("FreeCAD must not start beside an old result")
    monkeypatch.setattr(Path, "unlink", locked)
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=60, popen=popen, kill_tree=lambda pid: None,
                  tie=lambda p: True)
    assert out["ok"] is False and out["error"] == "setup" and "result" in out["message"]


def test_the_version_is_read_from_freecad():
    def popen(argv, **kw):
        return FakeFcProc(stdout="FreeCAD banner\n26.3.0\n")
    assert freecad_version(Path("fc.exe"), popen=popen) == "26.3.0"

    def broken(argv, **kw):
        raise OSError("no")
    assert freecad_version(Path("fc.exe"), popen=broken) is None


def test_a_job_path_with_non_ascii_letters_stays_ascii_in_the_boot_code():
    argv = boot_argv(Path("C:/fc/freecadcmd.exe"), "C:\\Users\\Jüri\\töö õ")
    assert argv[2].isascii() and "\\xfc" in argv[2]
    assert "sys.argv = ['fc_job'," in argv[2] and "run_name='__main__'" in argv[2]


def test_a_stuck_process_after_the_kill_still_gives_the_stopped_answer(tmp_path):
    ev = threading.Event()
    ev.set()
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=600, stop=ev, popen=fake_fc_popen(["hang"], []),
                  kill_tree=lambda pid: None, tie=lambda p: True, poll_s=0.01)
    assert out["error"] == "stopped"  # the fake's wait(10) raises TimeoutExpired: swallowed


@pytest.mark.real_freecad
@pytest.mark.skipif(not REAL_FC.is_file(), reason="FreeCAD 26.3 is not installed here")
def test_the_real_freecad_reports_its_version():
    assert freecad_version(REAL_FC) == "26.3.0"


def test_an_old_result_is_not_taken_for_a_run_that_crashed(tmp_path):
    (tmp_path / "result.json").write_text('{"ok": true, "max_stress_mpa": 1.0}', encoding="utf-8")
    out = run_job(tmp_path, cmd=Path("fc.exe"), timeout_s=60, popen=fake_fc_popen([None], []),
                  kill_tree=lambda pid: None, tie=lambda p: True)
    assert out["ok"] is False and out["error"] == "crashed"


def test_a_hung_version_read_kills_the_process_tree():
    killed = []

    def popen(argv, **kw):
        return FakeFcProc(hang=True)
    assert freecad_version(Path("fc.exe"), popen=popen, timeout=0.01, kill_tree=killed.append) is None
    assert killed == [5151]
