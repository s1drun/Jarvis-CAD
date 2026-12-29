import pytest


@pytest.fixture
def message_boxes():
    return []


@pytest.fixture(autouse=True)
def local_app_data(monkeypatch, tmp_path_factory):
    """No test may write to the real data folder: a default Config() puts it under %LOCALAPPDATA%\\Jarvis, so that
    points at a temporary folder (a test that sets LOCALAPPDATA itself still wins)."""
    base = tmp_path_factory.mktemp("localappdata")
    monkeypatch.setenv("LOCALAPPDATA", str(base))
    return base


def pytest_collection_modifyitems(config, items):
    """The real_freecad tests (fc_job in the real FreeCADCmd, the textbook cases) run only when asked for with
    `-m real_freecad`: a normal run never starts FreeCAD."""
    if "real_freecad" in (config.getoption("markexpr") or ""):
        return
    skip = pytest.mark.skip(reason="runs the real FreeCAD: select it with -m real_freecad")
    for item in items:
        if "real_freecad" in item.keywords:
            item.add_marker(skip)


def _refuse_spawn(*args, **kwargs):
    raise AssertionError("no real processes")


@pytest.fixture(autouse=True)
def _no_real_tool_processes(monkeypatch, request):
    if "real_tool_process" not in request.keywords:
        monkeypatch.setattr("jarvis.addons.runner.SPAWN", _refuse_spawn)
    if "real_cadquery" not in request.keywords:
        monkeypatch.setattr("jarvis.cad.script_run.POPEN", _refuse_spawn)
    if "real_freecad" not in request.keywords:
        monkeypatch.setattr("jarvis.sim.freecad.POPEN", _refuse_spawn)


@pytest.fixture(autouse=True)
def _no_real_windows_places(monkeypatch, tmp_path_factory, message_boxes):
    """No test may write to the real Startup folder or show a real message box."""
    base = tmp_path_factory.mktemp("winplaces")
    monkeypatch.setattr("jarvis.autostart._startup_dir", lambda: base / "Startup")

    monkeypatch.setattr("jarvis.shortcut._shell_folder", lambda csidl: str(base / f"shell-{csidl}"))

    class FakeUser32:
        def MessageBoxW(self, hwnd, text, title, flags):
            message_boxes.append(text)
            return 1
    monkeypatch.setattr("jarvis.msgbox._user32", lambda: FakeUser32())


@pytest.fixture(autouse=True)
def _no_real_bin_or_desktop(monkeypatch, tmp_path_factory):
    """No test may reach the real Recycle Bin or the real Desktop: the shell call fails the test, and the service's
    default Desktop is a fresh temporary folder."""
    class NoBin:
        def SHFileOperationW(self, *args, **kwargs):
            raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr("jarvis.recycle._shell32", lambda: NoBin())

    desktop = tmp_path_factory.mktemp("desk") / "Desktop"
    desktop.mkdir()
    monkeypatch.setattr("jarvis.web.service._default_desktop", lambda: desktop)


@pytest.fixture(autouse=True)
def _brain_does_not_calibrate(request, monkeypatch):
    """The fake client says "1 token in" for every request, which would teach the brain's token estimate a factor
    of 0.5 and skew every budget test. Only the calibration tests (test_brain_context) let the brain learn."""
    if request.module.__name__.endswith("test_brain_context"):
        return
    monkeypatch.setattr("jarvis.brain.Brain._learn", lambda self, mode, estimated, real: None)


@pytest.fixture(autouse=True)
def _desktop_in_use(monkeypatch):
    """No test depends on whether this PC is locked: the user's desktop counts as live (a test sets it itself)."""
    monkeypatch.setattr("jarvis.cad.solidworks._input_desktop", lambda: "Default")
