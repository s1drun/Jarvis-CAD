import os
from pathlib import Path

import pytest

from jarvis.cad.geometry import CadError
from jarvis.cad.project import Project
from jarvis.cad import solidworks
from fake_cad import FakeApp, FakePart
from jarvis.sim.pick import FRAME_OF_SOURCE
from jarvis.sim.source import PartRef, SwPartInfo, choose_material, choose_step, find_part, project_parts
from jarvis.sim.study import Ask
from jarvis.tools.cad import Cad


def boom():
    raise AssertionError("export must not be called")


def _stamp(path: Path, age: int) -> Path:
    """Set the modified time `age` seconds after a fixed base (bigger = newer)."""
    t = 1_700_000_000 + age
    os.utime(path, (t, t))
    return path


def touch_newer(path: Path) -> None:
    newest = max((p.stat().st_mtime for p in path.parent.rglob("*") if p.is_file()), default=1_700_000_000)
    os.utime(path, (newest + 100, newest + 100))


def make_local(root: Path, name: str, step: bool = True) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    if step:
        (folder / f"{name}.step").write_text("step", encoding="utf-8")
    return folder


def project_with(tmp_path: Path, sw=(), local=()) -> Path:
    root = tmp_path / "Rover"
    root.mkdir()
    for stem in sw:  # a SolidWorks part and the STEP exported beside it
        (root / f"{stem}.SLDPRT").write_text("sw", encoding="utf-8")
        (root / f"{stem}.step").write_text("step", encoding="utf-8")
    for name in local:
        make_local(root, name)
    return root


def sw_part(tmp_path: Path, step_newer: bool = True, step: str | None = "x") -> PartRef:
    sldprt = tmp_path / "Rover - Plate.SLDPRT"
    sldprt.write_text("sw", encoding="utf-8")
    _stamp(sldprt, 100)
    step_path = None
    if step is not None:
        step_path = tmp_path / "Rover - Plate.step"
        step_path.write_text("step", encoding="utf-8")
        _stamp(step_path, 200 if step_newer else 50)
    return PartRef("Plate", tmp_path, step_path, sldprt, "solidworks")


def local_part_with_newer_sldprt(tmp_path: Path, name: str) -> PartRef:
    folder = make_local(tmp_path / "Rover", name)
    _stamp(folder / f"{name}.step", 50)
    (folder / f"{name}.SLDPRT").write_text("sw", encoding="utf-8")
    _stamp(folder / f"{name}.SLDPRT", 100)
    (part,) = project_parts(tmp_path / "Rover")
    return part


def test_a_named_part_wins_and_an_unknown_name_lists_the_parts(tmp_path):
    root = project_with(tmp_path, sw=["Rover - Plate"], local=["Bracket"])
    assert find_part(named="plate", last_built="Bracket", project_root=root, shared_root=tmp_path / "s").name == "Plate"
    assert find_part(named="Rover - plate", last_built=None, project_root=root, shared_root=tmp_path / "s").name == "Plate"
    with pytest.raises(Ask, match="I can't find a part called wheel, sir. The parts here: Bracket, Plate."):
        find_part(named="wheel", last_built=None, project_root=root, shared_root=tmp_path / "s")


def test_the_last_built_part_then_the_newest_in_the_project(tmp_path):
    root = project_with(tmp_path, sw=["Rover - Plate"], local=["Bracket"])
    touch_newer(root / "Rover - Plate.SLDPRT")
    assert find_part(named=None, last_built="Bracket", project_root=root, shared_root=tmp_path).name == "Bracket"
    assert find_part(named=None, last_built=None, project_root=root, shared_root=tmp_path).name == "Plate"


def test_a_last_built_part_of_another_project_is_not_used(tmp_path):
    root = project_with(tmp_path, local=["Bracket"])
    assert find_part(named=None, last_built="Hook", project_root=root, shared_root=tmp_path).name == "Bracket"


def test_the_part_open_in_solidworks_in_front_beats_the_newest(tmp_path):
    root = project_with(tmp_path, sw=["Rover - Plate"], local=["Bracket"])
    touch_newer(root / "Bracket" / "Bracket.step")
    got = find_part(named=None, last_built=None, project_root=root, shared_root=tmp_path,
                    active=root / "Rover - Plate.SLDPRT")
    assert got.name == "Plate"
    elsewhere = tmp_path / "other" / "Hook.SLDPRT"  # a file outside the project does not count
    assert find_part(named=None, last_built=None, project_root=root, shared_root=tmp_path,
                     active=elsewhere).name == "Bracket"


def test_previous_and_not_accepted_folders_never_count(tmp_path):
    root = project_with(tmp_path, local=["Bracket", "Bracket - previous", "Bracket - not accepted"])
    make_local(root, ".work-abc123")
    make_local(root, ".old-abc123")
    touch_newer(root / "Bracket - previous" / "Bracket - previous.step")
    assert [p.name for p in project_parts(root)] == ["Bracket"]


def test_the_parts_come_sorted_by_name_ignoring_case(tmp_path):
    root = project_with(tmp_path, sw=["Rover - plate"], local=["Bracket", "axle"])
    assert [p.name for p in project_parts(root)] == ["axle", "Bracket", "plate"]


def test_a_solidworks_part_takes_the_newest_step_beside_it(tmp_path):
    root = project_with(tmp_path, sw=["Rover - Plate"])
    two = root / "Rover - Plate (2).step"
    two.write_text("step", encoding="utf-8")
    _stamp(root / "Rover - Plate.step", 10)
    _stamp(two, 20)
    (part,) = project_parts(root)
    assert part.source == "solidworks" and part.step == two and part.sldprt == root / "Rover - Plate.SLDPRT"
    assert part.folder == root


def test_a_script_part_has_its_folder_and_step(tmp_path):
    root = project_with(tmp_path, local=["Bracket"])
    (part,) = project_parts(root)
    assert part == PartRef("Bracket", root / "Bracket", root / "Bracket" / "Bracket.step", None, "cad_script")


def test_no_project_takes_a_named_built_or_else_the_newest_shared_part_and_with_none_asks(tmp_path):
    # the 2026-12-18 live check: with no project open, "this part" must not be about "the current project"
    import os
    shared = tmp_path / "cad_parts"
    make_local(shared, "Hook")
    make_local(shared, "Clip")
    os.utime(shared / "Hook" / "Hook.step", (2_000_000_000, 2_000_000_000))  # Hook is the newest
    named = find_part(named="clip", last_built=None, project_root=None, shared_root=shared)
    assert named.name == "Clip" and not named.newest_shared
    assert find_part(named=None, last_built="Clip", project_root=None, shared_root=shared).name == "Clip"
    for said in (None, "this part", "This", "it", "the part"):
        got = find_part(named=said, last_built=None, project_root=None, shared_root=shared)
        assert got.name == "Hook" and got.newest_shared
    with pytest.raises(Ask, match="^No project is open, sir — which part should I test\\?$"):
        find_part(named=None, last_built=None, project_root=None, shared_root=tmp_path / "empty")
    root = project_with(tmp_path, local=["Bracket"])
    assert not find_part(named=None, last_built=None, project_root=root, shared_root=shared).newest_shared


def test_this_part_in_a_project_is_its_newest_not_a_part_called_this_part(tmp_path):
    root = project_with(tmp_path, local=["Bracket"])
    assert find_part(named="this part", last_built=None, project_root=root, shared_root=tmp_path).name == "Bracket"


def test_a_project_with_no_parts_asks_which_part(tmp_path):
    root = project_with(tmp_path)
    with pytest.raises(Ask, match="I can't find one in this project"):
        find_part(named=None, last_built=None, project_root=root, shared_root=tmp_path)


def test_an_open_part_with_unsaved_changes_gets_a_fresh_step(tmp_path):
    part = sw_part(tmp_path, step_newer=True)
    fresh = tmp_path / "fresh.step"
    assert choose_step(part, SwPartInfo(True, "PLA", True), lambda: fresh) == fresh


def test_an_open_clean_part_with_a_current_step_uses_it_and_an_old_step_is_made_again(tmp_path):
    part = sw_part(tmp_path, step_newer=True)
    assert choose_step(part, SwPartInfo(True, None, False), boom) == part.step
    old = sw_part(tmp_path, step_newer=False)
    fresh = tmp_path / "fresh.step"
    assert choose_step(old, SwPartInfo(True, None, False), lambda: fresh) == fresh
    missing = sw_part(tmp_path, step=None)
    assert choose_step(missing, SwPartInfo(True, None, False), lambda: fresh) == fresh


def test_a_current_step_with_solidworks_closed_is_used(tmp_path):
    part = sw_part(tmp_path, step_newer=True)
    assert choose_step(part, SwPartInfo(False, None, False), boom) == part.step
    assert choose_step(part, None, boom) == part.step


def test_an_old_or_missing_step_with_solidworks_closed_is_asked_about(tmp_path):
    with pytest.raises(Ask, match="older than your last SolidWorks save"):
        choose_step(sw_part(tmp_path, step_newer=False), SwPartInfo(False, None, False), boom)
    with pytest.raises(Ask, match="There is no STEP of the Plate"):
        choose_step(sw_part(tmp_path, step=None), SwPartInfo(False, None, False), boom)


def test_a_local_part_saved_in_solidworks_later_follows_the_solidworks_rule(tmp_path):
    part = local_part_with_newer_sldprt(tmp_path, "Bracket")
    assert part.source == "solidworks"
    with pytest.raises(Ask, match="older than your last SolidWorks save"):
        choose_step(part, SwPartInfo(False, None, False), boom)


def test_a_script_part_uses_its_step_without_asking_solidworks(tmp_path):
    root = project_with(tmp_path, local=["Bracket"])
    (part,) = project_parts(root)
    assert choose_step(part, None, boom) == part.step


def test_the_project_remembers_a_parts_simulation_material(tmp_path):
    p = Project.start(tmp_path, "Rover")
    p.add_part("Plate", [], {}, tmp_path / "x.SLDPRT")
    p.save()
    p.set_sim_material("Plate", "petg")  # saves by itself: no p.save() after it
    assert Project.load(p.folder).sim_material("Plate") == "petg" and p.sim_material("Nope") is None
    p.set_sim_material("Nope", "abs")  # not a part of the project: nothing happens
    assert "Nope" not in Project.load(p.folder).parts()


def test_material_order_said_then_solidworks_then_remembered_then_asked():
    assert choose_material("Plate", "petg", "ABS", "pla").key == "petg"
    assert choose_material("Plate", None, "ABS", "pla").key == "abs"
    assert choose_material("Plate", None, None, "pla").key == "pla"
    with pytest.raises(Ask, match="What is the Plate made of, sir?"):
        choose_material("Plate", None, None, None)
    with pytest.raises(Ask, match="SolidWorks says the Plate is 1060 Alloy"):
        choose_material("Plate", None, "1060 Alloy", None)
    with pytest.raises(Ask, match="What is the Plate made of, sir?"):
        choose_material("Plate", "unobtainium", "ABS", "pla")


def test_sim_part_never_starts_solidworks_and_reads_an_open_document(tmp_path):
    app = FakeApp()
    app.docs["Rover - Plate.SLDPRT"] = FakePart(title="Rover - Plate.SLDPRT", material="ABS")
    app.dirty.add("Rover - Plate.SLDPRT")
    cad = Cad(connect=lambda: app, desktop_live=lambda: True)
    assert cad.sim_part(tmp_path / "Rover - Plate.SLDPRT") == SwPartInfo(True, "ABS", True)
    app.dirty.clear()
    assert cad.sim_part(tmp_path / "Rover - Plate.SLDPRT") == SwPartInfo(True, "ABS", False)
    assert cad.sim_part(tmp_path / "Other.SLDPRT").open is False  # not open: nothing activated, nothing opened
    assert app.calls == []

    def not_running():
        raise CadError(solidworks.NOT_RUNNING)

    assert Cad(connect=not_running, desktop_live=lambda: True).sim_part(tmp_path / "x.SLDPRT").open is False


def test_sim_part_does_not_connect_while_the_desktop_is_locked(tmp_path):
    connects = []
    away = Cad(connect=lambda: connects.append("connect"), desktop_live=lambda: False)
    assert away.sim_part(tmp_path / "x.SLDPRT") == SwPartInfo(False, None, False)
    assert connects == []


# --- C1: the simulation's SolidWorks calls are guarded, on their own thread, with a timeout ---------------------

import threading  # noqa: E402
import time  # noqa: E402

import jarvis.tools.cad as cad_module  # noqa: E402


def _pending_import(cad: Cad) -> threading.Event:
    """Make `cad` look as if a STEP import into SolidWorks hasn't returned; set the event to end it."""
    gate = threading.Event()
    worker = threading.Thread(target=gate.wait, args=(10,), daemon=True)
    worker.start()
    cad._opening = worker
    return gate


def test_no_sim_call_reaches_solidworks_while_an_import_is_pending(tmp_path):
    connects = []
    cad = Cad(connect=lambda: connects.append("connect") or FakeApp(), desktop_live=lambda: True)
    gate = _pending_import(cad)
    try:
        assert cad.sim_part(tmp_path / "x.SLDPRT") == SwPartInfo(False, None, False)
        assert cad.active_part() is None
        with pytest.raises(CadError, match="still busy"):
            cad.export_step(tmp_path / "x.SLDPRT")
        assert connects == []
    finally:
        gate.set()


def test_no_sim_call_while_the_desktop_is_away(tmp_path):
    connects = []
    cad = Cad(connect=lambda: connects.append("connect"), desktop_live=lambda: False)
    assert cad.active_part() is None
    with pytest.raises(CadError, match="locked"):
        cad.export_step(tmp_path / "x.SLDPRT")
    assert connects == []


def test_a_solidworks_still_starting_is_not_asked_about_the_part(tmp_path):
    class Starting(FakeApp):
        def ready(self):
            return False

        def document(self, title):
            raise AssertionError("no document call while SolidWorks starts")

        def active_doc(self):
            raise AssertionError("no active_doc call while SolidWorks starts")

    cad = Cad(connect=lambda: Starting(), desktop_live=lambda: True)
    assert cad.sim_part(tmp_path / "x.SLDPRT") == SwPartInfo(False, None, False)
    assert cad.active_part() is None
    with pytest.raises(CadError, match="starting"):
        cad.export_step(tmp_path / "x.SLDPRT")


def test_a_hung_solidworks_never_holds_the_sim_call(tmp_path, monkeypatch):
    monkeypatch.setattr(cad_module, "SIM_WAIT_S", 0.2)
    gate = threading.Event()
    connects = []

    class Hung(FakeApp):
        def document(self, title):
            gate.wait(10)
            return None

        def active_doc(self):
            gate.wait(10)
            raise AssertionError("unreachable")

    cad = Cad(connect=lambda: connects.append("connect") or Hung(), desktop_live=lambda: True)
    try:
        t0 = time.monotonic()
        assert cad.sim_part(tmp_path / "x.SLDPRT") == SwPartInfo(False, None, False)
        assert time.monotonic() - t0 < 2
        # the hung call hasn't returned: nothing more goes into SolidWorks until it does
        assert cad.active_part() is None
        with pytest.raises(CadError, match="still busy"):
            cad.export_step(tmp_path / "x.SLDPRT")
        assert connects == ["connect"]
        assert cad._import_pending()  # cad_script's import waits for it too
    finally:
        gate.set()


def test_active_part_is_the_saved_part_in_front(tmp_path):
    app = FakeApp(FakePart(title="Plate.SLDPRT", path=str(tmp_path / "Plate.SLDPRT")))
    assert Cad(connect=lambda: app, desktop_live=lambda: True).active_part() == tmp_path / "Plate.SLDPRT"
    assert Cad(connect=lambda: FakeApp(), desktop_live=lambda: True).active_part() is None  # nothing open


def test_the_part_in_front_is_asked_only_when_no_named_or_last_built_part_matched(tmp_path):
    root = project_with(tmp_path, sw=["Rover - Plate"], local=["Bracket"])

    def never():
        raise AssertionError("SolidWorks must not be asked")

    assert find_part(named="plate", last_built=None, project_root=root, shared_root=tmp_path,
                     active=never).name == "Plate"
    assert find_part(named=None, last_built="Bracket", project_root=root, shared_root=tmp_path,
                     active=never).name == "Bracket"
    asked = []
    got = find_part(named=None, last_built=None, project_root=root, shared_root=tmp_path,
                    active=lambda: asked.append(1) or root / "Rover - Plate.SLDPRT")
    assert got.name == "Plate" and asked == [1]


def test_a_script_part_saved_in_solidworks_later_keeps_its_cadquery_frame(tmp_path):
    # ruling I3: the folder still holds the script cad_script built it from, so "top" stays the top as built (Z up)
    folder = make_local(tmp_path / "Rover", "Bracket")
    (folder / "Bracket.py").write_text("import cadquery as cq", encoding="utf-8")
    part = local_part_with_newer_sldprt(tmp_path, "Bracket")
    assert part.source == "cad_script" and FRAME_OF_SOURCE[part.source] == "cq"
    assert part.sldprt == folder / "Bracket.SLDPRT"  # the SolidWorks rule still picks the STEP
    with pytest.raises(Ask, match="older than your last SolidWorks save"):
        choose_step(part, SwPartInfo(False, None, False), boom)


def test_a_remembered_material_that_is_not_in_the_table_is_a_question():
    with pytest.raises(Ask, match="What is the Plate made of, sir?"):
        choose_material("Plate", None, None, "unobtainium")
    with pytest.raises(Ask, match="What is the Plate made of, sir?"):
        choose_material("Plate", None, "  ", " ")


def test_a_step_export_that_finishes_after_the_wait_leaves_no_file_behind(tmp_path, monkeypatch):
    """Past SIM_WAIT_S he is told SolidWorks is busy; when the export finishes later its new file (one this export
    named, never one of his) is removed, and a file of his beside it is left alone."""
    monkeypatch.setattr(cad_module, "SIM_WAIT_S", 0.2)
    gate, finished = threading.Event(), threading.Event()
    (tmp_path / "x.step").write_text("his own STEP", encoding="utf-8")

    class SlowPart(FakePart):
        def export(self, path):
            gate.wait(10)
            Path(path).write_text("late STEP", encoding="utf-8")

    part = SlowPart(title="x.SLDPRT", path=str(tmp_path / "x.SLDPRT"))

    class App(FakeApp):
        def document(self, title):
            return part

    cad = Cad(connect=lambda: App(), desktop_live=lambda: True)
    with pytest.raises(CadError, match="still busy"):
        cad.export_step(tmp_path / "x.SLDPRT")
    gate.set()
    cad._sim_worker.join(5)
    assert not cad._sim_worker.is_alive()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.step"]
    assert (tmp_path / "x.step").read_text(encoding="utf-8") == "his own STEP"
