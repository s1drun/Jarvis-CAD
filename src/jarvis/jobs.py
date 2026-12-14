"""Processes Jarvis starts (llama-server) end with him, however he ends: Quit, a crash, or Task Manager.

atexit only runs on a clean exit. A Windows job object with "kill on job close" covers the rest: Jarvis holds the
only handle to the job, Windows closes it when his process goes, and that ends every process in the job."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
CREATE_NO_WINDOW = 0x08000000
CREATE_SUSPENDED = 0x4
EXTENDED_STARTUPINFO_PRESENT = 0x80000
CREATE_UNICODE_ENVIRONMENT = 0x400
STARTF_USESTDHANDLES = 0x100
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY = 0x00020012
PROCESS_CREATION_DESKTOP_APP_BREAKAWAY_DISABLE_PROCESS_TREE = 2
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102
INFINITE = 0xFFFFFFFF
RESUME_FAILED = 0xFFFFFFFF
_job = None  # one job for the life of this process; never closed by hand


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfo), ("lpAttributeList", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


def _kernel32():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                      wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                      ctypes.c_void_p, ctypes.c_void_p]
    kernel.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                         ctypes.POINTER(ctypes.c_size_t)]
    kernel.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                                 ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    kernel.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    kernel.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel.ResumeThread.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    return kernel


def kill_with_jarvis(proc, kernel=None) -> bool:
    """Put `proc` (a subprocess.Popen) in Jarvis's job. False, with nothing changed, if Windows won't."""
    global _job
    handle = getattr(proc, "_handle", None)  # Popen's process handle on Windows
    if handle is None:
        return False
    try:
        kernel = kernel if kernel is not None else _kernel32()
        if _job is None:
            job = kernel.CreateJobObjectW(None, None)
            if not job:
                raise OSError("CreateJobObjectW failed")
            info = _ExtendedLimits()
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.pointer(info),
                                                  ctypes.sizeof(info)):
                raise OSError("SetInformationJobObject failed")
            _job = job
        if not kernel.AssignProcessToJobObject(_job, int(handle)):
            raise OSError("AssignProcessToJobObject failed")
        return True
    except Exception as e:  # noqa: BLE001 - the clean-exit path (atexit) still stops it
        log.warning("couldn't tie a process to Jarvis's lifetime: %s", e)
        return False


class CallJob:
    """The job one own-tool call runs in: every process the tool starts ends with `terminate()`."""

    def __init__(self, handle: int, kernel):
        self._handle, self._kernel, self._closed = handle, kernel, False

    def terminate(self) -> None:
        """TerminateJobObject(handle, 1); any number of times; nothing after close(); a failure is logged."""
        if self._closed:
            return
        try:
            ok = self._kernel.TerminateJobObject(self._handle, 1)
        except Exception as e:  # noqa: BLE001 - the kill on close still ends the job's processes
            log.warning("couldn't end an own tool's job: %s", e)
            return
        if not ok:
            log.warning("couldn't end an own tool's job (TerminateJobObject failed)")

    def close(self) -> None:
        """CloseHandle(handle) the first time; later calls do nothing."""
        if self._closed:
            return
        self._closed = True
        try:
            self._kernel.CloseHandle(self._handle)
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't close an own tool's job: %s", e)


def call_job(proc, memory_bytes: int, kernel=None) -> CallJob:
    """A new job for one own-tool call, holding `proc` (kill on close, `memory_bytes` for the whole job, no
    breakaway). Never touches Jarvis's own `_job`. Raises OSError, with the job handle closed, if Windows won't."""
    handle = getattr(proc, "_handle", None)
    if handle is None:
        raise OSError("the process has no handle")
    kernel = kernel if kernel is not None else _kernel32()
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise OSError("CreateJobObjectW failed")
    try:
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_JOB_MEMORY
        info.JobMemoryLimit = memory_bytes
        if not kernel.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.pointer(info),
                                              ctypes.sizeof(info)):
            raise OSError("SetInformationJobObject failed")
        if not kernel.AssignProcessToJobObject(job, int(handle)):
            raise OSError("AssignProcessToJobObject failed")
    except BaseException as e:
        kernel.CloseHandle(job)
        if isinstance(e, Exception) and not isinstance(e, OSError):
            raise OSError(str(e)) from e
        raise
    return CallJob(job, kernel)


class ToolProcess:
    """A child started by `start_suspended`, shaped like subprocess.Popen as the runner uses it."""

    def __init__(self, args, pid: int, process: int, thread: int, stdin, stdout, stderr, kernel):
        self.args, self.pid, self._handle, self._thread = args, pid, process, thread
        self.stdin, self.stdout, self.stderr = stdin, stdout, stderr
        self.returncode: int | None = None
        self._kernel = kernel

    def resume(self) -> None:
        """Let the suspended child run (once); the thread handle is closed either way. OSError if Windows won't."""
        thread, self._thread = self._thread, None
        if thread is None:
            return
        try:
            failed = self._kernel.ResumeThread(thread) == RESUME_FAILED
        finally:
            self._kernel.CloseHandle(thread)
        if failed:
            raise OSError("ResumeThread failed")

    def _ended(self) -> int:
        code = wintypes.DWORD()
        self._kernel.GetExitCodeProcess(self._handle, ctypes.byref(code))
        self.returncode = int(code.value)
        self._release()
        return self.returncode

    def _release(self) -> None:
        if self._thread is not None:
            self._kernel.CloseHandle(self._thread)
            self._thread = None
        if self._handle is not None:
            self._kernel.CloseHandle(self._handle)
            self._handle = None

    def poll(self) -> int | None:
        if self.returncode is None and self._kernel.WaitForSingleObject(self._handle, 0) == WAIT_OBJECT_0:
            self._ended()
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is not None:
            return self.returncode
        ms = INFINITE if timeout is None else max(0, int(timeout * 1000))
        if self._kernel.WaitForSingleObject(self._handle, ms) != WAIT_OBJECT_0:
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self._ended()

    def kill(self) -> None:
        """TerminateProcess; nothing once it has ended (as Popen.kill)."""
        if self.returncode is None and self._handle is not None:
            self._kernel.TerminateProcess(self._handle, 1)


def start_suspended(argv: list[str], *, cwd: Path, env: dict[str, str], kernel=None) -> ToolProcess:
    """Start `argv` suspended, with no window, pipes for stdin, stdout and stderr, `env` as its whole environment and
    `cwd`, through CreateProcessW: the desktop-app policy keeps every program the child starts, also one from outside
    the Python package, inside the job it is put in before `resume()` (PC probe 2026-12-13). Raises OSError."""
    if kernel is None:
        if sys.platform != "win32":
            raise OSError("own tools run only on Windows")
        kernel = _kernel32()
    import msvcrt  # Windows only

    fds: list[int] = []
    attributes = None
    try:
        for _ in range(3):
            fds.extend(os.pipe())
        in_r, in_w, out_r, out_w, err_r, err_w = fds
        child = [msvcrt.get_osfhandle(fd) for fd in (in_r, out_w, err_w)]
        for handle in child:
            os.set_handle_inheritable(handle, True)
        info = _StartupInfoEx()
        info.StartupInfo.cb = ctypes.sizeof(info)
        info.StartupInfo.dwFlags = STARTF_USESTDHANDLES
        info.StartupInfo.hStdInput, info.StartupInfo.hStdOutput, info.StartupInfo.hStdError = child
        size = ctypes.c_size_t(0)
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not kernel.InitializeProcThreadAttributeList(buffer, 2, 0, ctypes.byref(size)):
            raise OSError(ctypes.get_last_error(), "InitializeProcThreadAttributeList failed")
        attributes = buffer
        policy = wintypes.DWORD(PROCESS_CREATION_DESKTOP_APP_BREAKAWAY_DISABLE_PROCESS_TREE)
        handles = (wintypes.HANDLE * 3)(*child)
        if not kernel.UpdateProcThreadAttribute(buffer, 0, PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY,
                                                ctypes.byref(policy), ctypes.sizeof(policy), None, None):
            raise OSError(ctypes.get_last_error(), "UpdateProcThreadAttribute (policy) failed")
        if not kernel.UpdateProcThreadAttribute(buffer, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                                ctypes.byref(handles), ctypes.sizeof(handles), None, None):
            raise OSError(ctypes.get_last_error(), "UpdateProcThreadAttribute (handles) failed")
        info.lpAttributeList = ctypes.cast(buffer, ctypes.c_void_p)
        block = "".join(f"{name}={value}\0" for name, value in sorted(env.items())) + "\0"
        environment = ctypes.create_unicode_buffer(block)
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in argv]))
        flags = CREATE_NO_WINDOW | CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
        pi = _ProcessInformation()
        ok = kernel.CreateProcessW(None, command, None, None, True, flags, environment, str(cwd),
                                   ctypes.byref(info), ctypes.byref(pi))
        if not ok:
            raise OSError(ctypes.get_last_error(), "CreateProcessW failed")
    except BaseException:
        if attributes is not None:
            kernel.DeleteProcThreadAttributeList(attributes)
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
        raise
    kernel.DeleteProcThreadAttributeList(attributes)
    for fd in (in_r, out_w, err_w):
        os.close(fd)
    return ToolProcess(list(argv), int(pi.dwProcessId), pi.hProcess, pi.hThread,
                       os.fdopen(in_w, "wb"), os.fdopen(out_r, "rb"), os.fdopen(err_r, "rb"), kernel)
