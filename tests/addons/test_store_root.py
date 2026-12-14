"""Where the store's root is, under the owner's packaged Python: a redirected %LOCALAPPDATA% makes the data folder
resolve to its plain path while everything that exists inside it resolves into the package's own storage. Also the
guard rails (a linked tools or skills folder never moves the root) and housekeeping that must not fail its action."""
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.addons import store as store_module
from jarvis.addons.files import REMOVED_KEEP, TOOL_TEMPLATE
from jarvis.addons.runner import RunResult
from jarvis.addons.store import Addons

windows_only = pytest.mark.skipif(os.name != "nt", reason="directory junctions are a Windows thing")


def sha(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def junction(target: Path, link: Path) -> None:
    import _winapi
    _winapi.CreateJunction(str(target), str(link))


def dir_link(target: Path, link: Path, how: str) -> None:
    """A symlink when the test user may make one, otherwise a junction (both are links the store must not follow)."""
    if how == "symlink":
        try:
            os.symlink(target, link, target_is_directory=True)
            return
        except OSError:  # making a symlink needs a privilege the test user may lack
            pass
    junction(target, link)


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, tool, args, **kwargs):
        self.calls.append(SimpleNamespace(tool=tool, args=args, **kwargs))
        return RunResult("9.52 mm", True, "", None, None, 0.01)


def turn_of(store):
    return SimpleNamespace(addons=store.snapshot(), asked="", stop=None, local=False, seconds_left=45.0,
                           loaded_skills=set())


@pytest.fixture
def redirected(tmp_path, monkeypatch):
    """The owner's PC inside tmp_path: `real` plays the package's storage, `plain` (a junction to it) plays
    %LOCALAPPDATA%\\Jarvis, and os.path.realpath leaves `plain` itself unresolved, as measured on his PC."""
    if os.name != "nt":
        pytest.skip("directory junctions are a Windows thing")
    real_dir = tmp_path / "Packages" / "LocalCache" / "Local" / "Jarvis"
    (real_dir / "logs").mkdir(parents=True)
    plain = tmp_path / "Local" / "Jarvis"
    plain.parent.mkdir(parents=True)
    junction(real_dir, plain)
    resolve = os.path.realpath
    top = os.path.normcase(os.path.abspath(plain))

    def realpath(path, *args, **kwargs):
        full = os.path.abspath(os.fspath(path))
        norm = os.path.normcase(full)
        if norm == top:
            return full
        if norm.startswith(top + os.sep) and not os.path.lexists(full):
            head, tail = full, []  # as ntpath does: resolve the part that exists, keep the rest
            while not os.path.lexists(head):
                head, last = os.path.split(head)
                tail.append(last)
            return os.path.join(os.path.realpath(head), *reversed(tail))
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", realpath)
    real = Path(resolve(real_dir))
    # the three results measured on the owner's PC for his real data folder
    assert os.path.realpath(plain) == str(plain)
    assert os.path.realpath(plain / "logs") == str(real / "logs")
    assert os.path.realpath(plain / "not_there") == str(plain / "not_there")
    return SimpleNamespace(plain=plain, real=real)


def under(path, folder: Path) -> bool:
    return os.path.normcase(str(path)).startswith(os.path.normcase(str(folder)) + os.sep)


# ---- the owner's PC ---------------------------------------------------------------------------------------------

def test_root_is_the_folder_the_files_live_in(redirected):
    s = Addons(redirected.plain)
    assert s.root == redirected.real


def test_delete_says_where_the_file_really_is(redirected):
    s = Addons(redirected.plain)
    (redirected.plain / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    where = s.delete("tools", "x_tool")
    assert under(where, redirected.real / "addons_removed")
    assert where.read_text("utf-8") == TOOL_TEMPLATE


def test_a_delete_past_the_keep_limit_succeeds_and_prunes(redirected):
    s = Addons(redirected.plain)
    removed = redirected.plain / "addons_removed"
    removed.mkdir()
    for i in range(REMOVED_KEEP + 1):
        (removed / f"20260101-0000{i:02d} old{i}.md").write_text("x")
    (redirected.plain / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    s.delete("tools", "x_tool")
    assert [r["name"] for r in s.view()["tools"]] == []
    assert len(list(removed.iterdir())) == REMOVED_KEEP


def test_a_failed_write_raises_its_own_error_and_leaves_no_tmp(redirected, monkeypatch):
    s = Addons(redirected.plain)
    (redirected.plain / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()

    def refuse(src, dst):
        raise PermissionError("held by a scanner")

    with monkeypatch.context() as m:
        m.setattr(os, "replace", refuse)
        with pytest.raises(PermissionError):  # addons.json: _write_atomic
            s.switch_on("tools", "x_tool", sha(TOOL_TEMPLATE), in_window=True)
        with pytest.raises(PermissionError):  # an item file only: _commit_file
            s.save("tools", "new_tool", TOOL_TEMPLATE, new=True, sha256_before=None)
    assert not list(redirected.real.rglob("*.tmp"))
    assert not (redirected.real / "tools" / "new_tool.py").exists()


def test_the_removed_folder_is_shown_under_the_real_folder_before_it_exists(redirected):
    s = Addons(redirected.plain)
    shown = s.view()["folders"]["removed"]
    assert not os.path.lexists(shown)
    assert under(shown, redirected.real)
    assert Path(shown).name == "addons_removed"


def test_a_tool_call_works_in_the_real_folder(redirected):
    runner = FakeRunner()
    s = Addons(redirected.plain, runner=runner)
    (redirected.plain / "tools" / "inches_to_mm.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    s.switch_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), in_window=True)
    assert s.call("my_inches_to_mm", {"inches": "1"}, turn_of(s)) == "9.52 mm"
    assert runner.calls[0].work == redirected.real / "tool_data" / "inches_to_mm"


# ---- guard rails: a linked folder never moves root, addons.json or addons_removed ---------------------------------

@windows_only
@pytest.mark.parametrize("how", ["junction", "symlink"])
def test_a_linked_tools_folder_does_not_move_the_root(tmp_path, how):
    data = tmp_path / "data"
    data.mkdir()
    elsewhere = tmp_path / "elsewhere" / "tools"
    elsewhere.mkdir(parents=True)
    dir_link(elsewhere, data / "tools", how)
    s = Addons(data)
    assert s.root == Path(os.path.realpath(data))
    (data / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    s.switch_on("tools", "x_tool", sha(TOOL_TEMPLATE), in_window=True)
    assert json.loads((data / "addons.json").read_text("utf-8"))["tools"]["x_tool"]["on"] == sha(TOOL_TEMPLATE)
    where = s.delete("tools", "x_tool")
    assert where.parent == Path(os.path.realpath(data)) / "addons_removed"
    assert where.exists()
    assert not (elsewhere.parent / "addons.json").exists() and not (elsewhere.parent / "addons_removed").exists()


@windows_only
def test_linked_tools_and_skills_folders_leave_the_root_where_it_is(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for kind in ("tools", "skills"):
        (tmp_path / "elsewhere" / kind).mkdir(parents=True)
        junction(tmp_path / "elsewhere" / kind, data / kind)
    assert Addons(data).root == Path(os.path.realpath(data))


def test_a_file_in_place_of_tools_and_no_skills_folder(tmp_path, monkeypatch, caplog):
    data = tmp_path / "data"
    data.mkdir()
    (data / "tools").write_text("not a folder")
    real_mkdir = Path.mkdir

    def mkdir(self, *args, **kwargs):
        if self.name == "skills":
            raise PermissionError("refused")
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with caplog.at_level(logging.ERROR):
        s = Addons(data)
    assert not (data / "skills").exists()
    assert s.root == Path(os.path.realpath(data))


# ---- housekeeping never fails the action it follows (_discard's refusal is logged) --------------------------------

def _refusing_discard(monkeypatch):
    def refuse(path, *, root):
        raise ValueError(f"Jarvis does not delete {path}.")
    monkeypatch.setattr(store_module, "_discard", refuse)


def test_a_refused_prune_does_not_fail_the_delete(tmp_path, monkeypatch, caplog):
    s = Addons(tmp_path / "data")
    removed = s.root / "addons_removed"
    removed.mkdir()
    for i in range(REMOVED_KEEP + 1):
        (removed / f"20260101-0000{i:02d} old{i}.md").write_text("x")
    (s.root / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    _refusing_discard(monkeypatch)
    with caplog.at_level(logging.WARNING):
        where = s.delete("tools", "x_tool")
    assert where.exists() and [r["name"] for r in s.view()["tools"]] == []
    assert any("Jarvis does not delete" in r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)


def test_a_refused_tmp_clean_up_does_not_hide_the_write_error(tmp_path, monkeypatch, caplog):
    s = Addons(tmp_path / "data")
    (s.root / "tools" / "x_tool.py").write_bytes(TOOL_TEMPLATE.encode("utf-8"))
    s.reload()
    _refusing_discard(monkeypatch)

    def refuse(src, dst):
        raise PermissionError("held by a scanner")

    monkeypatch.setattr(os, "replace", refuse)
    with caplog.at_level(logging.WARNING):
        with pytest.raises(PermissionError):  # _write_atomic
            s.switch_on("tools", "x_tool", sha(TOOL_TEMPLATE), in_window=True)
        with pytest.raises(PermissionError):  # _commit_file
            s.save("tools", "new_tool", TOOL_TEMPLATE, new=True, sha256_before=None)
    assert sum("Jarvis does not delete" in r.getMessage() for r in caplog.records) >= 2
