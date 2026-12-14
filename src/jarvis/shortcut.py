"""The Jarvis shortcut on the Desktop and in the Start menu (pin it to the taskbar from there)."""

from __future__ import annotations

from pathlib import Path

from jarvis.web.window import APP_ID, ICON_PATH

SHORTCUT_NAME = "Jarvis.lnk"
CSIDL_DESKTOPDIRECTORY = 0x10
CSIDL_PROGRAMS = 0x02
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _shell_folder(csidl: int) -> str:
    """Where Windows says this folder is (the Desktop may live in OneDrive)."""
    from win32com.shell import shell

    return shell.SHGetFolderPath(0, csidl, None, 0)


def default_folders() -> list[Path]:
    return [Path(_shell_folder(CSIDL_DESKTOPDIRECTORY)), Path(_shell_folder(CSIDL_PROGRAMS))]


def write_lnk(path: Path, target: Path, arguments: str, workdir: Path, icon: Path, app_id: str) -> None:
    """A .lnk that carries the taskbar identity, so the pinned icon and the running window are one button."""
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    link.SetPath(str(target))
    link.SetArguments(arguments)
    link.SetWorkingDirectory(str(workdir))
    link.SetIconLocation(str(icon), 0)
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id, pythoncom.VT_LPWSTR))
    store.Commit()
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)


def set_shortcut(enabled: bool, folders: list[Path] | None = None, write=write_lnk,
                 pythonw: Path | None = None) -> list[Path]:
    """Add or remove the shortcut in each folder. Returns the shortcut paths."""
    folders = folders if folders is not None else default_folders()
    paths = [folder / SHORTCUT_NAME for folder in folders]
    if not enabled:
        for p in paths:
            p.unlink(missing_ok=True)
        return paths
    pythonw = pythonw or PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        raise FileNotFoundError(f"{pythonw} is missing: create the .venv first (see README)")
    for folder, p in zip(folders, paths):
        folder.mkdir(parents=True, exist_ok=True)
        write(path=p, target=pythonw, arguments="-m jarvis", workdir=PROJECT_ROOT, icon=ICON_PATH, app_id=APP_ID)
    return paths
