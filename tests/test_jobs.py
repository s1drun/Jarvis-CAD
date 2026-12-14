"""Processes Jarvis starts die with him, even when he crashes or is ended in Task Manager."""
import logging
import os
import subprocess
import sys
import types

import pytest

from jarvis import jobs


class FakeKernel:
    def __init__(self, assign_ok=True, create_ok=True, set_ok=True, terminate_ok=True):
        self.created, self.limits, self.assigned, self.assign_ok = 0, [], [], assign_ok
        self.create_ok, self.set_ok, self.terminate_ok = create_ok, set_ok, terminate_ok
        self.memory, self.terminated, self.closed = [], [], []

    def CreateJobObjectW(self, security, name):
        if not self.create_ok:
            return 0
        self.created += 1
        return 500 + self.created

    def SetInformationJobObject(self, job, info_class, info, size):
        self.limits.append((job, info_class, info.contents.BasicLimitInformation.LimitFlags, size))
        self.memory.append(info.contents.JobMemoryLimit)
        return 1 if self.set_ok else 0

    def AssignProcessToJobObject(self, job, handle):
        self.assigned.append((job, handle))
        return 1 if self.assign_ok else 0

    def TerminateJobObject(self, job, code):
        self.terminated.append((job, code))
        return 1 if self.terminate_ok else 0

    def CloseHandle(self, handle):
        self.closed.append(handle)
        return 1


def proc(handle):
    return types.SimpleNamespace(_handle=handle)


def test_a_process_is_put_in_a_job_that_kills_it_when_jarvis_ends(monkeypatch):
    monkeypatch.setattr(jobs, "_job", None)
    k = FakeKernel()
    assert jobs.kill_with_jarvis(proc(42), kernel=k) is True
    job = 501
    assert k.assigned == [(job, 42)]
    (got_job, info_class, flags, size), = k.limits
    assert got_job == job and info_class == 9  # JobObjectExtendedLimitInformation
    assert flags & 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE


def test_one_job_holds_them_all(monkeypatch):
    monkeypatch.setattr(jobs, "_job", None)
    k = FakeKernel()
    jobs.kill_with_jarvis(proc(1), kernel=k)
    jobs.kill_with_jarvis(proc(2), kernel=k)
    assert k.created == 1 and [h for _, h in k.assigned] == [1, 2]


def test_failures_are_no_error(monkeypatch):
    monkeypatch.setattr(jobs, "_job", None)
    assert jobs.kill_with_jarvis(proc(7), kernel=FakeKernel(assign_ok=False)) is False
    assert jobs.kill_with_jarvis(types.SimpleNamespace(), kernel=FakeKernel()) is False  # no handle (not Windows)

    class Broken:
        def CreateJobObjectW(self, *a):
            raise OSError("no kernel32")

    monkeypatch.setattr(jobs, "_job", None)
    assert jobs.kill_with_jarvis(proc(7), kernel=Broken()) is False


def test_a_call_job_limits_memory_and_dies_with_its_handle(monkeypatch):
    monkeypatch.setattr(jobs, "_job", None)
    k = FakeKernel()
    j = jobs.call_job(proc(42), 1 << 30, kernel=k)
    assert k.limits[0][2] == 0x2200
    assert k.memory == [1 << 30]
    assert k.assigned == [(501, 42)]
    assert isinstance(j, jobs.CallJob)
    assert jobs._job is None  # Jarvis's own job is not touched


@pytest.mark.parametrize("what", ["no handle", "create", "set", "assign"])
def test_call_job_failures_raise_and_close_the_job(what):
    k = FakeKernel(create_ok=what != "create", set_ok=what != "set", assign_ok=what != "assign")
    with pytest.raises(OSError):
        jobs.call_job(types.SimpleNamespace() if what == "no handle" else proc(42), 1 << 30, kernel=k)
    if what == "no handle":
        assert k.created == 0
    elif what == "create":
        assert k.closed == []
    else:
        assert k.closed == [501]


def test_terminate_any_number_of_times_close_once():
    k = FakeKernel()
    j = jobs.call_job(proc(42), 1 << 30, kernel=k)
    j.terminate()
    j.terminate()
    assert k.terminated == [(501, 1), (501, 1)]
    j.close()
    j.close()
    assert k.closed == [501]
    j.terminate()
    assert k.terminated == [(501, 1), (501, 1)]


def test_a_failed_terminate_is_logged_not_raised(caplog):
    k = FakeKernel(terminate_ok=False)
    j = jobs.call_job(proc(42), 1 << 30, kernel=k)
    with caplog.at_level(logging.WARNING, logger="jarvis.jobs"):
        j.terminate()
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows kernel32 and pipes")


@WINDOWS
def test_kernel32_declares_the_new_calls():
    k = jobs._kernel32()
    for name in ("TerminateJobObject", "CloseHandle", "CreateProcessW", "InitializeProcThreadAttributeList",
                 "UpdateProcThreadAttribute", "DeleteProcThreadAttributeList", "ResumeThread", "TerminateProcess",
                 "GetExitCodeProcess", "WaitForSingleObject"):
        assert getattr(k, name).argtypes, name


class FakeProcessKernel:
    """kernel32 as start_suspended and ToolProcess use it; records what they asked for."""

    def __init__(self, create_ok=True, resume_ok=True, exit_code=7, running=False):
        self.create_ok, self.resume_ok, self.exit_code, self.running = create_ok, resume_ok, exit_code, running
        self.created, self.attributes, self.resumed, self.terminated, self.closed = [], [], [], [], []
        self.deleted = 0

    def InitializeProcThreadAttributeList(self, buf, count, flags, size):
        self.attribute_count = count
        if buf is None:
            size._obj.value = 64
            return 0
        return 1

    def UpdateProcThreadAttribute(self, buf, flags, attribute, value, size, prev, ret):
        obj = value._obj
        self.attributes.append((attribute, obj.value if hasattr(obj, "value") else [int(h) for h in obj]))
        return 1

    def DeleteProcThreadAttributeList(self, buf):
        self.deleted += 1

    def CreateProcessW(self, app, cmd, pa, ta, inherit, flags, env, cwd, si, pi):
        info = si._obj.StartupInfo
        self.created.append({"app": app, "cmd": cmd.value, "inherit": inherit, "flags": flags, "env": env[:],
                             "cwd": cwd, "dwFlags": info.dwFlags,
                             "std": [info.hStdInput, info.hStdOutput, info.hStdError]})
        if not self.create_ok:
            return 0
        pi._obj.hProcess, pi._obj.hThread, pi._obj.dwProcessId = 700, 701, 4242
        return 1

    def ResumeThread(self, thread):
        self.resumed.append(thread)
        return 1 if self.resume_ok else 0xFFFFFFFF

    def TerminateProcess(self, handle, code):
        self.terminated.append((handle, code))
        self.running = False
        self.exit_code = code
        return 1

    def WaitForSingleObject(self, handle, ms):
        return 0x102 if self.running else 0

    def GetExitCodeProcess(self, handle, code):
        code._obj.value = 259 if self.running else self.exit_code
        return 1

    def CloseHandle(self, handle):
        self.closed.append(handle)
        return 1


def _start(k, tmp_path, env=None):
    return jobs.start_suspended(["C:/py/python.exe", "-I", "child.py"], cwd=tmp_path,
                                env={"B": "2", "A": "1"} if env is None else env, kernel=k)


def _close(p):
    for f in (p.stdin, p.stdout, p.stderr):
        f.close()


@WINDOWS
def test_start_suspended_asks_for_the_policy_and_no_window(tmp_path):
    k = FakeProcessKernel()
    p = _start(k, tmp_path)
    try:
        (c,) = k.created
        assert c["flags"] == 0x08000000 | 0x4 | 0x80000 | 0x400
        assert c["app"] is None and c["inherit"] is True
        assert c["cmd"] == subprocess.list2cmdline(["C:/py/python.exe", "-I", "child.py"])
        assert c["cwd"] == str(tmp_path)
        assert c["env"].rstrip("\0").split("\0") == ["A=1", "B=2"]
        assert c["dwFlags"] == 0x100  # STARTF_USESTDHANDLES
        assert k.attribute_count == 2
        assert (0x20012, 2) in k.attributes  # PROCESS_CREATION_DESKTOP_APP_BREAKAWAY_DISABLE_PROCESS_TREE
        (handles,) = [v for a, v in k.attributes if a == 0x20002]
        assert handles == c["std"] and len(set(handles)) == 3
        assert k.deleted == 1
        assert p.pid == 4242 and p._handle == 700 and p.returncode is None
        assert k.resumed == []  # created suspended: nothing has run
    finally:
        _close(p)


def _recording_pipes(monkeypatch):
    made = []
    real_pipe = os.pipe

    def pipe():
        r, w = real_pipe()
        made.extend([r, w])
        return r, w
    monkeypatch.setattr(jobs.os, "pipe", pipe)
    return made


@WINDOWS
def test_the_parent_keeps_only_its_own_pipe_ends(tmp_path, monkeypatch):
    import msvcrt
    made = _recording_pipes(monkeypatch)
    k = FakeProcessKernel()
    p = _start(k, tmp_path)
    try:
        in_r, in_w, out_r, out_w, err_r, err_w = made
        assert [p.stdin.fileno(), p.stdout.fileno(), p.stderr.fileno()] == [in_w, out_r, err_r]
        for f in (p.stdin, p.stdout, p.stderr):
            assert os.get_handle_inheritable(msvcrt.get_osfhandle(f.fileno())) is False
        for fd in (in_r, out_w, err_w):  # the child's ends are closed in the parent right after the start
            with pytest.raises(OSError):
                os.fstat(fd)
    finally:
        _close(p)


@WINDOWS
def test_a_failed_create_closes_the_pipes(tmp_path, monkeypatch):
    made = _recording_pipes(monkeypatch)
    k = FakeProcessKernel(create_ok=False)
    with pytest.raises(OSError):
        _start(k, tmp_path)
    assert len(made) == 6
    for fd in made:
        with pytest.raises(OSError):
            os.fstat(fd)
    assert k.deleted == 1


@WINDOWS
def test_resume_calls_resumethread_once(tmp_path):
    k = FakeProcessKernel()
    p = _start(k, tmp_path)
    try:
        p.resume()
        p.resume()
        assert k.resumed == [701]
        assert 701 in k.closed  # the thread handle is not kept
    finally:
        _close(p)


@WINDOWS
def test_a_failed_resume_raises(tmp_path):
    k = FakeProcessKernel(resume_ok=False)
    p = _start(k, tmp_path)
    try:
        with pytest.raises(OSError):
            p.resume()
        assert 701 in k.closed
    finally:
        _close(p)


@WINDOWS
def test_kill_and_wait(tmp_path):
    k = FakeProcessKernel(running=True)
    p = _start(k, tmp_path)
    try:
        assert p.poll() is None
        with pytest.raises(subprocess.TimeoutExpired):
            p.wait(timeout=0.01)
        p.kill()
        assert k.terminated == [(700, 1)]
        assert p.wait(timeout=1) == 1 and p.returncode == 1 and p.poll() == 1
        assert 700 in k.closed and 701 in k.closed  # both handles closed once it was waited for
        p.kill()  # after the end: nothing more
        assert k.terminated == [(700, 1)]
        assert k.closed.count(700) == 1
    finally:
        _close(p)
