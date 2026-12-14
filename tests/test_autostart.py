from pathlib import Path

from jarvis.autostart import set_autostart


def test_autostart_writes_and_removes_cmd(tmp_path: Path):
    set_autostart(True, startup_dir=tmp_path)
    cmd = tmp_path / "Jarvis.cmd"
    text = cmd.read_text(encoding="utf-8")
    assert "pythonw.exe" in text and "-m jarvis" in text
    assert str(Path(".venv").as_posix()) in text.replace("\\", "/")
    set_autostart(False, startup_dir=tmp_path)
    assert not cmd.exists()
    set_autostart(False, startup_dir=tmp_path)  # removing twice is fine


from jarvis.autostart import cmd_text, refresh_autostart  # noqa: E402

def _read(p):
    return (p / "Jarvis.cmd").read_bytes().decode("utf-8")


def test_autostart_starts_jarvis_minimized(tmp_path):
    set_autostart(True, startup_dir=tmp_path)
    assert "-m jarvis --minimized" in _read(tmp_path)


def _checkout(base, name, venv=True):
    """A project folder; with `venv`, one that has its pythonw.exe."""
    root = base / name
    scripts = root / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    if venv:
        (scripts / "pythonw.exe").write_bytes(b"")
    return root


def _old_script(root):
    return f'@echo off\r\ncd /d "{root}"\r\nstart "" "{root}\\.venv\\Scripts\\pythonw.exe" -m jarvis\r\n'


def test_an_older_autostart_script_is_brought_up_to_date(tmp_path):
    startup, root = tmp_path / "Startup", _checkout(tmp_path, "Jarvis")
    startup.mkdir()
    (startup / "Jarvis.cmd").write_bytes(_old_script(root).encode("utf-8"))
    assert refresh_autostart(startup, root=root) is True
    assert _read(startup) == cmd_text(root)
    assert "-m jarvis --minimized" in _read(startup)


def test_a_start_from_another_checkout_leaves_the_login_script_alone(tmp_path):
    # Started from a git worktree or a copy: the Startup script still names the real Jarvis folder.
    startup, real = tmp_path / "Startup", _checkout(tmp_path, "Jarvis")
    other = _checkout(tmp_path, "Jarvis-worktree")
    startup.mkdir()
    (startup / "Jarvis.cmd").write_bytes(_old_script(real).encode("utf-8"))
    assert refresh_autostart(startup, root=other) is False
    assert _read(startup) == _old_script(real)


def test_a_script_is_never_pointed_at_a_pythonw_that_is_not_there(tmp_path):
    # This folder's own script, but this copy has no .venv: rewriting it would break the start at login.
    startup, root = tmp_path / "Startup", _checkout(tmp_path, "Jarvis", venv=False)
    startup.mkdir()
    (startup / "Jarvis.cmd").write_bytes(_old_script(root).encode("utf-8"))
    assert refresh_autostart(startup, root=root) is False
    assert _read(startup) == _old_script(root)


def test_refresh_leaves_autostart_off_when_it_is_off(tmp_path):
    assert refresh_autostart(tmp_path) is False
    assert not (tmp_path / "Jarvis.cmd").exists()


def test_refresh_leaves_a_current_script_alone(tmp_path):
    set_autostart(True, startup_dir=tmp_path)
    assert refresh_autostart(tmp_path) is False
