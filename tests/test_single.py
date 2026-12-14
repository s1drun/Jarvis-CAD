"""Only one Jarvis at a time: a second start shows the running one's window and quits."""
import httpx

from jarvis import single


class FakeKernel:
    def __init__(self, last_error):
        self.last_error = last_error
        self.names = []

    def CreateMutexW(self, security, owner, name):
        self.names.append(name)
        return 77

    def GetLastError(self):
        return self.last_error


def test_the_first_jarvis_claims_the_marker():
    k = FakeKernel(0)
    assert single.claim(kernel=k) is True
    assert k.names == [single.MUTEX_NAME]


def test_a_second_jarvis_finds_it_taken():
    assert single.claim(kernel=FakeKernel(183)) is False  # ERROR_ALREADY_EXISTS


def test_no_windows_api_means_no_guard():
    class Broken:
        def CreateMutexW(self, *a):
            raise OSError("not Windows")

    assert single.claim(kernel=Broken()) is True  # never stop Jarvis starting over this


def test_the_running_jarvis_is_asked_to_show_its_window():
    seen = {}

    def post(url, headers, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return httpx.Response(204)

    assert single.show_running(8765, post=post) is True
    assert seen["url"] == "http://127.0.0.1:8765/api/window/show"
    assert seen["headers"]["origin"] == "http://127.0.0.1:8765"  # the server refuses actions without it
    assert seen["timeout"] <= 5


def test_a_running_jarvis_that_does_not_answer_is_no_error():
    def post(url, headers, timeout):
        raise httpx.ConnectError("still starting")

    assert single.show_running(8765, post=post, sleep=lambda s: None) is False
    assert single.show_running(8765, post=lambda *a, **kw: httpx.Response(500), sleep=lambda s: None) is False


def test_show_running_retries_while_the_first_jarvis_starts():
    answers = iter([httpx.ConnectError("not up"), httpx.ConnectError("not up"), httpx.Response(204)])

    def post(url, headers, timeout):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a
    slept = []
    assert single.show_running(8765, post=post, sleep=slept.append) is True
    assert slept == [1.0, 1.0]


def test_show_running_gives_up_after_its_tries():
    calls = []

    def post(url, headers, timeout):
        calls.append(url)
        raise httpx.ConnectError("gone")
    assert single.show_running(8765, post=post, sleep=lambda s: None) is False
    assert len(calls) == 4


def test_quit_gives_up_the_marker_so_a_new_start_can_claim_it(monkeypatch):
    monkeypatch.setattr(single, "_held", [])
    closed = []

    class Kernel(FakeKernel):
        def CloseHandle(self, handle):
            closed.append(handle)
            return 1
    k = Kernel(0)
    assert single.claim(kernel=k) is True
    single.release()
    assert closed == [77]  # closed with the same API that made it: the last handle gone, the marker is gone
    single.release()  # twice is harmless
    assert closed == [77]


def test_giving_up_the_marker_never_raises(monkeypatch):
    monkeypatch.setattr(single, "_held", [])
    single.claim(kernel=FakeKernel(0))  # this one can't close anything
    single.release()
    assert single._held == []


def test_the_marker_name_is_exact_and_compiles_cleanly():
    import warnings
    from pathlib import Path
    assert single.MUTEX_NAME == "Local" + chr(92) + "Jarvis.Assistant"  # one backslash: the same marker as before
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a bare backslash escape is a SyntaxWarning
        compile(Path(single.__file__).read_text(encoding="utf-8"), single.__file__, "exec")
