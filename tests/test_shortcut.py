from pathlib import Path

import pytest

from jarvis import shortcut
from jarvis.web import window


def fake_venv(tmp_path):
    p = tmp_path / "venv" / "pythonw.exe"
    p.parent.mkdir()
    p.write_bytes(b"")
    return p


def test_shortcut_on_writes_one_link_per_folder(tmp_path):
    calls, py = [], fake_venv(tmp_path)
    folders = [tmp_path / "Desktop", tmp_path / "Programs"]
    out = shortcut.set_shortcut(True, folders, write=lambda **kw: calls.append(kw), pythonw=py)
    assert out == [f / "Jarvis.lnk" for f in folders] and all(f.is_dir() for f in folders)
    assert [c["path"] for c in calls] == out
    for c in calls:
        assert c["target"] == py and c["arguments"] == "-m jarvis" and c["workdir"] == shortcut.PROJECT_ROOT
        assert c["icon"] == window.ICON_PATH and c["app_id"] == "Jarvis.Assistant"


def test_shortcut_off_removes_both_and_twice_is_fine(tmp_path):
    folders = [tmp_path / "a", tmp_path / "b"]
    for f in folders:
        f.mkdir()
        (f / "Jarvis.lnk").write_bytes(b"x")
    shortcut.set_shortcut(False, folders)
    shortcut.set_shortcut(False, folders)
    assert not any((f / "Jarvis.lnk").exists() for f in folders)


def test_shortcut_needs_the_venv(tmp_path):
    with pytest.raises(FileNotFoundError):
        shortcut.set_shortcut(True, [tmp_path / "d"], write=lambda **kw: None, pythonw=tmp_path / "none.exe")
    assert not (tmp_path / "d").exists()


def test_default_folders_ask_windows_so_a_onedrive_desktop_is_found(monkeypatch):
    places = {0x10: r"D:\OneDrive\Desktop", 0x02: r"C:\Users\u\AppData\Roaming\Microsoft\Windows\Start Menu\Programs"}
    monkeypatch.setattr(shortcut, "_shell_folder", places.__getitem__)
    assert shortcut.default_folders() == [Path(places[0x10]), Path(places[0x02])]


def test_write_lnk_round_trip_carries_the_taskbar_identity(tmp_path):
    pythoncom = pytest.importorskip("pythoncom")
    from win32com.shell import shell
    from win32com.propsys import propsys, pscon
    lnk = tmp_path / "Jarvis.lnk"
    shortcut.write_lnk(lnk, tmp_path / "pythonw.exe", "-m jarvis", tmp_path, window.ICON_PATH, "Jarvis.Assistant")
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(lnk))
    assert link.GetArguments() == "-m jarvis" and link.GetWorkingDirectory() == str(tmp_path)
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    assert store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == "Jarvis.Assistant"
