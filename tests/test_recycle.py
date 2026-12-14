"""The Recycle Bin helper, against a fake shell32 (the conftest fixture keeps every test off the real bin)."""

import ctypes
import logging
import shutil
from pathlib import Path

import pytest

from jarvis import recycle
from jarvis.recycle import RecycleError, to_recycle_bin

FLAGS = 0x40 | 0x10 | 0x4 | 0x400 | 0x4000  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI | WANTNUKEWARNING


class FakeShell:
    """Records the struct it is given; by default 'recycles' the item (removes it) and answers 0."""

    def __init__(self, result=0, aborted=False, remove=True):
        self.result, self.aborted, self.remove = result, aborted, remove
        self.calls = []

    def SHFileOperationW(self, ref):
        op = ref._obj
        first = ctypes.wstring_at(op.pFrom)  # up to the first NUL
        # a double-NUL-terminated list: the one name, then a second NUL
        terminated = ctypes.wstring_at(op.pFrom + 2 * (len(first) + 1), 1) == "\0"
        self.calls.append({"first": first, "terminated": terminated, "func": op.wFunc, "flags": op.fFlags,
                           "hwnd": op.hwnd, "to": op.pTo})
        if self.remove:
            target = Path(first)
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        op.fAnyOperationsAborted = 1 if self.aborted else 0
        return self.result


@pytest.fixture
def shell(monkeypatch):
    fake = FakeShell()
    monkeypatch.setattr(recycle, "_shell32", lambda: fake)
    return fake


def test_a_file_goes_to_windows_with_the_real_path_and_the_right_flags(tmp_path, shell):
    f = tmp_path / "a.txt"
    f.write_text("x")
    to_recycle_bin(f)
    (call,) = shell.calls
    assert call["first"] == str(Path(f).resolve()) == __import__("os").path.realpath(f)
    assert call["terminated"] is True
    assert call["func"] == 3
    assert call["flags"] == FLAGS == 0x4454
    assert not call["hwnd"] and not call["to"]
    assert not f.exists()


def test_a_folder_with_content_goes_too(tmp_path, shell):
    d = tmp_path / "proj"
    (d / "notes").mkdir(parents=True)
    (d / "notes" / "n.md").write_text("x")
    to_recycle_bin(d)
    assert not d.exists()


def test_windows_is_given_the_real_path_not_the_one_asked_for(tmp_path, shell, monkeypatch):
    asked = tmp_path / "asked"
    real = tmp_path / "real"
    asked.mkdir()
    real.mkdir()
    monkeypatch.setattr(recycle.os.path, "realpath", lambda p: str(real))
    to_recycle_bin(asked)
    assert shell.calls[0]["first"] == str(real)
    assert asked.exists() and not real.exists()  # checked afterwards against the real one


def test_a_nonzero_result_is_an_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(recycle, "_shell32", lambda: FakeShell(result=0x78, remove=False))
    with pytest.raises(RecycleError, match="SHFileOperationW returned 0x78"):
        to_recycle_bin(f)


def test_an_aborted_move_is_an_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(recycle, "_shell32", lambda: FakeShell(aborted=True, remove=False))
    with pytest.raises(RecycleError, match="cancelled"):
        to_recycle_bin(f)


def test_an_item_still_there_is_an_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(recycle, "_shell32", lambda: FakeShell(remove=False))
    with pytest.raises(RecycleError, match="still there"):
        to_recycle_bin(f)


def test_a_relative_path_is_refused(shell):
    with pytest.raises(ValueError):
        to_recycle_bin(Path("relative.txt"))
    assert shell.calls == []


def test_a_missing_path_is_refused(tmp_path, shell):
    with pytest.raises(FileNotFoundError):
        to_recycle_bin(tmp_path / "nope")
    assert shell.calls == []


def test_a_shell_that_cannot_load_is_a_recycle_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.undo()  # the real _shell32 again ...
    monkeypatch.delattr(ctypes, "windll", raising=False)  # ... on a system without Windows' shell
    monkeypatch.setattr(recycle, "_shell32", recycle._shell32)
    with pytest.raises(RecycleError, match="no Recycle Bin"):
        to_recycle_bin(f)
    assert f.exists()


def test_a_shell_call_that_blows_up_is_a_recycle_error(tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")

    class Broken:
        def SHFileOperationW(self, ref):
            raise OSError("access violation")

    monkeypatch.setattr(recycle, "_shell32", lambda: Broken())
    with pytest.raises(RecycleError):
        to_recycle_bin(f)


def test_success_is_logged_with_the_real_path(tmp_path, shell, caplog):
    f = tmp_path / "a.txt"
    f.write_text("x")
    with caplog.at_level(logging.INFO, logger="jarvis.recycle"):
        to_recycle_bin(f)
    assert any(str(f) in r.getMessage() for r in caplog.records)
