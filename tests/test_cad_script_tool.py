"""The cad_script tool: a fake runner stands in for the CadQuery process, a fake SolidWorks for SolidWorks."""

from pathlib import Path

import pytest

from fake_cad import FakeApp
from jarvis.cad import solidworks
from jarvis.cad.geometry import CadError
from jarvis.tools.cad import Cad
from jarvis.tools.cad_script import CADQUERY_MISSING, CLOSEST_KEPT, DESCRIPTION, MAX_SCRIPT_RUNS, CadScript
from jarvis.tools.outcome import Changed

SCRIPT = 'import cadquery as cq\nresult = cq.Workplane("XY").box(80, 50, 5)\n'
PLATE = {"solids": 1, "valid": True, "bbox": [80.0, 50.0, 5.0], "volume": 19607.0,
         "holes": [{"d": 5.0, "angle": 360.0, "at": [0, 0, 0], "axis": [0, 0, 1]}] * 4}


class FakeRunner:
    """Writes the files the real child writes, and returns what it is told to."""

    def __init__(self, *results, picture=True):
        self.results = list(results)
        self.calls = []
        self.picture = picture

    def __call__(self, src, workdir: Path, *, python, timeout):
        self.calls.append((src, workdir, python, timeout))
        res = self.results.pop(0)
        workdir.mkdir(parents=True, exist_ok=True)
        (workdir / "part.py").write_text(src, encoding="utf-8")
        if res.get("ok"):
            (workdir / "part.step").write_text("ISO-10303-21;", encoding="utf-8")
            (workdir / "part.stl").write_text("solid part", encoding="utf-8")
            if self.picture:
                (workdir / "part.png").write_bytes(b"\x89PNG")
        return res


def tool(tmp_path, runner, shown=None):
    shown = [] if shown is None else shown

    def show(path):
        shown.append(path)
        return " I opened it in SolidWorks."
    return CadScript(folder=lambda: tmp_path / "cad_parts", python=Path("C:/cq/python.exe"), runner=runner,
                     show=show), shown


def args(**over):
    a = {"name": "Plate", "script": SCRIPT, "size_mm": [80, 50, 5], "holes": [{"diameter_mm": 5, "count": 4}]}
    a.update(over)
    return a


def test_a_good_part_is_saved_in_its_own_folder_opened_and_described(tmp_path):
    runner = FakeRunner({"ok": True, "metrics": PLATE})
    t, shown = tool(tmp_path, runner)
    said = t.run(args())
    assert isinstance(said, Changed)
    folder = tmp_path / "cad_parts" / "Plate"
    assert sorted(p.name for p in folder.iterdir()) == ["Plate.png", "Plate.py", "Plate.step", "Plate.stl"]
    assert shown == [folder / "Plate.step"]
    assert said.startswith("Built Plate: 80 x 50 x 5 mm, one solid, 4 round holes of 5 mm.")
    assert str(folder) in said and "I opened it in SolidWorks." in said and "Plate.png" in said
    assert runner.calls[0][2] == Path("C:/cq/python.exe") and runner.calls[0][3] == 60
    assert not list((tmp_path / "cad_parts").glob(".work*/*"))  # the work folder is gone


def test_a_name_used_before_gets_a_new_folder_never_overwriting(tmp_path):
    runner = FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE})
    t, _ = tool(tmp_path, runner)
    t.run(args())
    said = t.run(args())
    assert (tmp_path / "cad_parts" / "Plate (2)" / "Plate (2).step").exists()
    assert "Built Plate (2)" in said


def test_a_part_without_a_picture_still_counts(tmp_path):
    runner = FakeRunner({"ok": True, "metrics": PLATE}, picture=False)
    t, _ = tool(tmp_path, runner)
    said = t.run(args())
    assert isinstance(said, Changed) and ".png" not in said


def test_a_failed_script_gives_a_short_reason_first_then_the_run_count_and_the_error(tmp_path):
    err = 'Traceback (script lines only):\n  File "part.py", line 2\n    result = x\nNameError: name \'x\' is not defined'
    runner = FakeRunner({"ok": False, "error": err})
    t, shown = tool(tmp_path, runner)
    said = t.run(args(), failed_before=0)
    assert not isinstance(said, Changed)
    assert said.startswith(f"The script stopped with a NameError. Run 1 of {MAX_SCRIPT_RUNS}.")
    assert "call cad_script again" in said and "line 2" in said
    assert shown == [] and not (tmp_path / "cad_parts" / "Plate").exists()


def test_a_part_of_the_wrong_size_says_so_with_what_was_measured(tmp_path):
    wrong = dict(PLATE, bbox=[80.0, 50.0, 8.0])
    t, _ = tool(tmp_path, FakeRunner({"ok": True, "metrics": wrong}))
    said = t.run(args(), failed_before=1)
    assert said.startswith(f"The part measured 80 x 50 x 8 mm, not 80 x 50 x 5. Run 2 of {MAX_SCRIPT_RUNS}.")
    assert "overall size X 80 x Y 50 x Z 8 mm" in said
    assert not (tmp_path / "cad_parts" / "Plate").exists()


def test_the_last_allowed_run_tells_the_model_to_stop(tmp_path):
    t, _ = tool(tmp_path, FakeRunner({"ok": False, "error": "ValueError: bad"}))
    said = t.run(args(), failed_before=MAX_SCRIPT_RUNS - 1)
    assert f"Run {MAX_SCRIPT_RUNS} of {MAX_SCRIPT_RUNS}." in said and "That was the last run" in said
    assert "call cad_script again" not in said


def test_a_refused_script_never_runs(tmp_path):
    runner = FakeRunner()
    t, _ = tool(tmp_path, runner)
    said = t.run(args(script="import os\nresult = os.getcwd()"))
    assert runner.calls == [] and said.startswith("The script uses import os") and "Run 1 of" in said


def test_bad_expectations_never_run_the_script(tmp_path):
    runner = FakeRunner()
    t, _ = tool(tmp_path, runner)
    said = t.run(args(size_mm=[80, 50]))
    assert runner.calls == [] and "size_mm" in said and "Run 1 of" in said


def test_a_missing_cadquery_python_is_said_plainly(tmp_path):
    t, _ = tool(tmp_path, FakeRunner({"ok": False, "setup": True, "error": "The CadQuery Python isn't there."}))
    said = t.run(args())
    assert said.startswith(CADQUERY_MISSING)


def test_the_description_carries_the_bench_prompt_material():
    for words in ("import cadquery as cq", "result", "CANNOT", "polarArray", "shell(-", "StdFail_NotDone",
                  "size_mm"):
        assert words in DESCRIPTION
    assert len(DESCRIPTION) < 9000


# --- inside the Cad tools: no SolidWorks needed, and the STEP opened when SolidWorks runs --------------------------

def test_cad_script_needs_no_solidworks_and_says_it_is_only_in_the_files(tmp_path):
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    cad = Cad(connect=not_running, script=script)
    said = cad.script(args())
    assert isinstance(said, Changed) and "SolidWorks isn't running, so the part is only in the files" in said


def test_cad_script_opens_the_step_in_a_running_solidworks(tmp_path):
    app = FakeApp(None)
    opened = []
    app.open_import = lambda path: opened.append(path)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: app, script=script)
    said = cad.script(args())
    assert opened == [str(tmp_path / "parts" / "Plate" / "Plate.step")]
    assert "I opened it in SolidWorks" in said


def test_a_solidworks_that_hangs_on_the_import_never_holds_the_turn(tmp_path, monkeypatch):
    import threading

    import jarvis.tools.cad as cad_module
    monkeypatch.setattr(cad_module, "OPEN_WAIT_S", 0.05)
    release = threading.Event()
    app = FakeApp(None)
    app.open_import = lambda path: release.wait(5)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    try:
        said = Cad(connect=lambda: app, script=script).script(args())
    finally:
        release.set()
    assert isinstance(said, Changed) and "asked SolidWorks to open it" in said


def test_without_a_script_runner_cad_script_says_it_is_not_set_up():
    assert "aren't set up" in Cad(connect=lambda: None).script(args())


# --- what the model is told to say must match what happened in SolidWorks (live 2026-12-17: "it's open to view"
# after a build with SolidWorks not running) ---------------------------------------------------------------------

def test_with_solidworks_not_running_the_model_is_told_to_say_files_only(tmp_path):
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    said = Cad(connect=not_running, script=script).script(args())
    assert said.endswith("Tell the user in a sentence what you built and its size, and that it is saved as files "
                         "only: it is NOT open in SolidWorks. Don't read out the folder.")


def test_with_the_part_opened_the_model_is_told_to_say_it_is_open(tmp_path):
    app = FakeApp(None)
    app.open_import = lambda path: None
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    said = Cad(connect=lambda: app, script=script).script(args())
    assert said.endswith("Tell the user in a sentence what you built and its size, and that it is open in "
                         "SolidWorks. Don't read out the folder.")


def test_an_open_still_waiting_is_not_said_to_be_open(tmp_path, monkeypatch):
    import threading

    import jarvis.tools.cad as cad_module
    monkeypatch.setattr(cad_module, "OPEN_WAIT_S", 0.05)
    release = threading.Event()
    app = FakeApp(None)
    app.open_import = lambda path: release.wait(5)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    try:
        said = Cad(connect=lambda: app, script=script).script(args())
    finally:
        release.set()
    assert "saved as files" in said and "and that it is open in SolidWorks" not in said


# --- the closest attempt that ran but missed a size or a hole is kept, never opened ---------------------------------

def test_a_valid_part_of_the_wrong_size_is_kept_as_not_accepted_and_never_opened(tmp_path):
    t, shown = tool(tmp_path, FakeRunner({"ok": True, "metrics": dict(PLATE, bbox=[80.0, 50.0, 8.0])}))
    said = t.run(args())
    kept = tmp_path / "cad_parts" / "Plate - not accepted"
    assert sorted(p.name for p in kept.iterdir() if p.suffix != ".json") == [
        "Plate - not accepted.png", "Plate - not accepted.py", "Plate - not accepted.step", "Plate - not accepted.stl"]
    assert f"{CLOSEST_KEPT}{kept}." in said and shown == []
    assert said.startswith("The part measured 80 x 50 x 8 mm, not 80 x 50 x 5.")


@pytest.mark.parametrize("metrics", [dict(PLATE, solids=2, bbox=[80.0, 50.0, 8.0]),
                                     dict(PLATE, valid=False, bbox=[80.0, 50.0, 8.0])])
def test_an_invalid_or_split_part_is_not_kept(tmp_path, metrics):
    t, _ = tool(tmp_path, FakeRunner({"ok": True, "metrics": metrics}))
    said = t.run(args())
    assert CLOSEST_KEPT not in said and not (tmp_path / "cad_parts" / "Plate - not accepted").exists()


def test_only_a_closer_attempt_replaces_the_kept_one_and_a_good_part_clears_it(tmp_path):
    near = {"ok": True, "metrics": dict(PLATE, bbox=[80.0, 50.0, 7.0])}
    far = {"ok": True, "metrics": dict(PLATE, bbox=[80.0, 50.0, 9.0])}
    t, _ = tool(tmp_path, FakeRunner(far, near, far, {"ok": True, "metrics": PLATE}))
    kept = tmp_path / "cad_parts" / "Plate - not accepted"
    t.run(args())
    t.run(args(script=SCRIPT + "# near\n"), failed_before=1)
    said = t.run(args(script=SCRIPT + "# far again\n"), failed_before=2)
    assert "# near" in (kept / "Plate - not accepted.py").read_text(encoding="utf-8")
    assert f"{CLOSEST_KEPT}{kept}." in said  # the kept one is still named
    t.run(args(), failed_before=3)
    assert not kept.exists() and (tmp_path / "cad_parts" / "Plate" / "Plate.step").exists()



# --- an update keeps the part's name (live 2026-12-17: a corrected boat became "Model race boat (2)") ---------------

def test_the_same_name_as_the_last_part_built_replaces_it_and_keeps_the_old_one_as_previous(tmp_path):
    runner = FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE})
    t, _ = tool(tmp_path, runner)
    t.run(args())
    root = tmp_path / "cad_parts"
    (root / "Plate" / "Plate.py").write_text("old script", encoding="utf-8")
    said = t.run(args(script=SCRIPT + "# changed\n"), last_part="Plate")
    assert "Built Plate:" in said and not (root / "Plate (2)").exists()
    assert (root / "Plate" / "Plate.py").read_text(encoding="utf-8").endswith("# changed\n")
    assert (root / "Plate - previous" / "Plate.py").read_text(encoding="utf-8") == "old script"
    assert "Plate - previous" in said  # the model may tell the user the old version is kept


def test_a_second_update_replaces_the_previous_version(tmp_path):
    runner = FakeRunner(*[{"ok": True, "metrics": PLATE}] * 3)
    t, _ = tool(tmp_path, runner)
    t.run(args(script=SCRIPT + "# one\n"))
    t.run(args(script=SCRIPT + "# two\n"), last_part="Plate")
    t.run(args(script=SCRIPT + "# three\n"), last_part="Plate")
    root = tmp_path / "cad_parts"
    assert (root / "Plate" / "Plate.py").read_text(encoding="utf-8").endswith("# three\n")
    assert (root / "Plate - previous" / "Plate.py").read_text(encoding="utf-8").endswith("# two\n")
    assert sorted(p.name for p in root.iterdir() if not p.name.startswith(".")) == ["Plate", "Plate - previous"]


def test_an_update_of_a_numbered_part_keeps_its_number(tmp_path):
    runner = FakeRunner(*[{"ok": True, "metrics": PLATE}] * 3)
    t, _ = tool(tmp_path, runner)
    t.run(args())
    t.run(args())  # a new request with the same name: Plate (2)
    said = t.run(args(script=SCRIPT + "# fixed\n"), last_part="Plate (2)")
    root = tmp_path / "cad_parts"
    assert "Built Plate (2):" in said and not (root / "Plate (3)").exists()
    assert (root / "Plate (2) - previous" / "Plate (2).step").exists()


@pytest.mark.parametrize("last", [None, "Bracket"])
def test_a_new_request_or_another_name_still_gets_its_own_folder(tmp_path, last):
    runner = FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE})
    t, _ = tool(tmp_path, runner)
    t.run(args())
    said = t.run(args(), last_part=last)
    assert "Built Plate (2)" in said and not (tmp_path / "cad_parts" / "Plate - previous").exists()


def test_the_result_gives_the_size_to_say(tmp_path):
    # live 2026-12-17: the spoken answer said "two hundred and sixty" for a 200 mm beam
    runner = FakeRunner({"ok": True, "metrics": dict(PLATE, bbox=[550.0, 200.02, 60.01])})
    t, _ = tool(tmp_path, runner)
    said = t.run(args(size_mm=[550, 200, 60], holes=[]))
    assert "Say the size as: 550 by 200 by 60 millimetres." in said


# --- a machine-written summary of a hull() call to describe the part from (live 2026-12-17: "transom about 95 per
# cent of the width" said of a parallel_to hull, whose transom is the full beam) -------------------------------------

HULL_SCRIPT = ('from jarvis_cad import hull\nresult = hull(500, 230, 80, bow="pointed", stern="transom", '
               'parallel_to=0.4, rocker_bow=0.85 * 80, rocker_stern=0, bilge=3, deadrise=14, chine=0.8, '
               'strakes=(1, 0.57), wall=4, deck="closed", cockpit=(0.18, 0.58, 0.30, 12))\n')
BOAT_M = {"solids": 1, "valid": True, "bbox": [500.0, 230.0, 80.0], "volume": 1.0, "holes": []}


def built(tmp_path, script, bbox=(500, 230, 80)):
    runner = FakeRunner({"ok": True, "metrics": dict(BOAT_M, bbox=list(map(float, bbox)))})
    t, _ = tool(tmp_path, runner)
    return t.run({"name": "Boat", "script": script, "size_mm": list(bbox)})


def test_a_hull_call_is_summed_up_for_the_answer(tmp_path):
    said = built(tmp_path, HULL_SCRIPT)
    for words in ("What was built (describe the part only from this):",
                  "full beam from the transom to 40 % of the length, then tapering to a pointed bow",
                  "the transom is the full beam wide", "a V bottom (14 degrees) with a keel line",
                  "the bottom rises 68 mm toward the bow and stays flat aft",
                  "a hard chine along each side where the V meets the side",
                  "1 lifting strake each side from 57 % of the length back to the transom",
                  "a closed flat deck", "a cockpit opening from 18 % to 58 % of the length, 30 % of the beam wide, "
                  "12 mm deep", "hollow, 4 mm walls"):
        assert words in said, words


def test_a_hull_widest_somewhere_says_how_wide_its_transom_is(tmp_path):
    said = built(tmp_path, 'from jarvis_cad import hull\nresult = hull(400, 160, 50, widest_at=0.15, rocker=10)\n',
                 (400, 160, 50))
    assert "widest at 15 % of the length from the stern" in said and "the transom is 93 % of the beam wide" in said
    assert "a rounded bottom" in said and "the bottom rises 10 mm toward the bow and 5 mm toward the stern" in said
    assert "solid" in said


def test_a_hull_call_it_cant_read_or_another_part_gets_no_summary(tmp_path):
    said = built(tmp_path, "from jarvis_cad import hull\nL = 500\nresult = hull(L, 230, 80)\n")
    assert "What was built" not in said and said.startswith("Built Boat:")
    assert "What was built" not in built(tmp_path, SCRIPT, (80, 50, 5))


# --- a part Jarvis opened in SolidWorks is saved before the next one is opened; others are never touched ----------

class SavingSw:
    """A running SolidWorks: what was opened, saved and asked, in order."""

    def __init__(self, unsaved=(), others=()):
        self.events, self.unsaved, self.open = [], list(unsaved), list(others)

    def open_import(self, path):
        self.events.append(("open", path))
        from types import SimpleNamespace
        self.open.append(Path(path).stem + ".SLDPRT")
        return SimpleNamespace(title=Path(path).stem + ".SLDPRT")

    def open_titles(self):
        return list(self.open)

    def close(self, title):
        self.events.append(("close", title))
        self.open.remove(title)

    def save_if_dirty(self, title, path):
        self.events.append(("save", title, path))
        return "saved"

    def unsaved_titles(self):
        return list(self.unsaved)


def test_the_part_jarvis_opened_is_saved_to_its_folder_before_the_next_is_opened(tmp_path):
    sw = SavingSw(unsaved=["Plate.SLDPRT", "Bracket.SLDPRT"])
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script)
    first = cad.script(args())
    assert "saved your changes" not in first and ("open", str(tmp_path / "parts" / "Plate" / "Plate.step")) in sw.events
    second = cad.script(args(name="Washer"))
    saves = [e for e in sw.events if e[0] == "save"]
    assert saves == [("save", "Plate.SLDPRT", str(tmp_path / "parts" / "Plate" / "Plate.SLDPRT"))]
    assert sw.events.index(saves[0]) < sw.events.index(("open", str(tmp_path / "parts" / "Washer" / "Washer.step")))
    assert "Before opening it, I saved your changes to Plate.SLDPRT in its part folder." in second
    assert "Unsaved changes in Bracket.SLDPRT were left alone: Jarvis didn't open it." in second


def test_an_update_saves_the_old_version_into_the_previous_folder(tmp_path):
    sw = SavingSw()
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script)
    cad.script(args())
    cad.script(args(script=SCRIPT + "# changed\n"), last_part="Plate")
    (save,) = [e for e in sw.events if e[0] == "save"]
    assert save[2] == str(tmp_path / "parts" / "Plate" / "Plate.SLDPRT")  # saved before the folder moved...
    assert (tmp_path / "parts" / "Plate - previous").is_dir()  # ...so it went along to "Plate - previous"


def test_an_update_closes_the_old_version_jarvis_opened_before_opening_the_new_one(tmp_path):
    # live 2026-12-17: SolidWorks 2026 crashed importing Boat.step with an unsaved Boat.SLDPRT already open
    sw = SavingSw()
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script)
    cad.script(args())
    said = cad.script(args(script=SCRIPT + "# changed\n"), last_part="Plate")
    kinds = [e[0] for e in sw.events]
    assert kinds == ["open", "save", "close", "open"] and sw.events[2] == ("close", "Plate.SLDPRT")
    assert "I closed the old Plate.SLDPRT in SolidWorks to open the new version." in said
    assert sw.open == ["Plate.SLDPRT"]


def test_a_document_of_the_same_name_jarvis_didnt_open_stops_only_the_opening(tmp_path):
    sw = SavingSw(others=["Plate.SLDPRT"])
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script)
    said = cad.script(args())
    assert sw.events == [] and sw.open == ["Plate.SLDPRT"]  # nothing opened, saved or closed
    assert "Plate.SLDPRT is already open in SolidWorks and Jarvis didn't open it, so the new part isn't opened " \
           "there" in said and "Built Plate:" in said


# --- live 2026-12-17, SolidWorks 2026 SP2.1 just started: the first import never returned, and the next LoadFile4
# crashed SolidWorks (mfc140u.dll access violation), twice ---------------------------------------------------------

def test_no_second_import_while_the_first_is_still_opening(tmp_path, monkeypatch):
    import threading

    import jarvis.tools.cad as cad_module
    monkeypatch.setattr(cad_module, "OPEN_WAIT_S", 0.05)
    release = threading.Event()
    sw = SavingSw()
    opened = []
    sw.open_import = lambda path: (opened.append(path), release.wait(5))
    saves = []
    sw.save_if_dirty = lambda title, path: saves.append(title) or "clean"
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script)
    try:
        first = cad.script(args())
        second = cad.script(args(name="Washer"))
    finally:
        release.set()
    assert "hasn't finished" in first and len(opened) == 1 and saves == []
    assert "SolidWorks is still busy opening the part before, so I didn't open this one there; it's in the " \
           "files." in second


def test_a_solidworks_still_starting_up_isnt_asked_to_import(tmp_path):
    sw = SavingSw()
    sw.ready = lambda: False
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    said = Cad(connect=lambda: sw, script=script).script(args())
    assert sw.events == [] and "SolidWorks is still starting up, so I didn't open the part there; it's in the " \
                                "files." in said


# --- away from the PC (live 2026-12-17: the session disconnected, an import never returned): parts wait in a queue
# and open when the user is back -----------------------------------------------------------------------------------

def test_away_from_the_pc_a_part_is_queued_not_imported(tmp_path):
    sw = SavingSw()
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script, desktop_live=lambda: False, poll_s=60)
    said = cad.script(args())
    assert sw.events == [] and "It's in the files; I'll open it in SolidWorks when you're back at the PC." in said
    assert cad.queued == [tmp_path / "parts" / "Plate" / "Plate.step"]


def test_no_solidworks_call_at_all_while_away(tmp_path):
    calls = []
    cad = Cad(connect=lambda: calls.append(1), desktop_live=lambda: False)
    with pytest.raises(CadError) as e:
        cad._connect()
    assert calls == [] and str(e.value) == solidworks.AWAY


def test_queued_parts_open_when_the_user_is_back_oldest_first_newest_replacing_its_older_version(tmp_path):
    import time
    sw = SavingSw()
    live = {"now": False}
    runner = FakeRunner(*({"ok": True, "metrics": PLATE},) * 3)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"), runner=runner)
    cad = Cad(connect=lambda: sw, script=script, desktop_live=lambda: live["now"], poll_s=0.01)
    cad.script(args())  # Plate
    cad.script(args(name="Washer"))
    cad.script(args(script=SCRIPT + "# changed\n"), last_part="Plate")  # a newer Plate replaces the queued one
    assert [p.name for p in cad.queued] == ["Washer.step", "Plate.step"] and sw.events == []
    live["now"] = True
    for _ in range(300):
        if not cad.queued and len([e for e in sw.events if e[0] == "open"]) == 2:
            break
        time.sleep(0.01)
    opened = [Path(e[1]).name for e in sw.events if e[0] == "open"]
    assert opened == ["Washer.step", "Plate.step"] and cad.queued == []
    assert set(cad._sw_opened) == {"Washer.SLDPRT", "Plate.SLDPRT"}


def test_queued_parts_wait_while_solidworks_is_still_starting(tmp_path):
    import time
    sw = SavingSw()
    sw.ready = lambda: False
    live = {"now": False}
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}))
    cad = Cad(connect=lambda: sw, script=script, desktop_live=lambda: live["now"], poll_s=0.01)
    cad.script(args())
    live["now"] = True
    time.sleep(0.2)
    assert sw.events == [] and len(cad.queued) == 1


def test_with_solidworks_not_running_nothing_is_saved_or_said(tmp_path):
    def not_running():
        raise CadError(solidworks.NOT_RUNNING)
    script = CadScript(folder=lambda: tmp_path / "parts", python=Path("p.exe"),
                       runner=FakeRunner({"ok": True, "metrics": PLATE}, {"ok": True, "metrics": PLATE}))
    cad = Cad(connect=not_running, script=script)
    cad.script(args())
    said = cad.script(args(name="Washer"))
    assert "saved your changes" not in said and "left alone" not in said


def test_the_description_states_one_convention_for_hull_fractions_and_a_default_size():
    # live 2026-12-17: strakes=(1, 0.3) was meant as "from 0.3 of the length from the bow"
    assert "Every hull() fraction (widest_at, parallel_to, strakes' start, cockpit's start and end) is a share of " \
           "the length measured from the stern" in DESCRIPTION
    assert "strakes=(1, 0.6) is one strake each side from 0.6 of the length (from the stern) back to the transom" \
        in DESCRIPTION
    assert "a model boat with no size given is 500 mm long" in DESCRIPTION


# --- Jarvis says the hull's summary itself (live 2026-12-17: "parallel over the aft fifth" said of parallel_to=0.8) --

def test_a_hull_gets_a_spoken_summary_from_code_and_the_model_only_a_remark(tmp_path):
    from jarvis.tools.cad_script import SPOKEN_HEAD
    said = built(tmp_path, HULL_SCRIPT)
    line = next(ln for ln in said.splitlines() if ln.startswith(SPOKEN_HEAD))
    assert line[len(SPOKEN_HEAD):] == (
        "Done, sir: 500 by 230 by 80 millimetres, pointed bow, full-width square transom, sides parallel over the "
        "back 40 percent, V bottom with a keel line and a hard chine, one strake each side along the back 57 "
        "percent, the bottom rising 68 millimetres toward the bow, closed deck with a cockpit from 18 to 58 percent "
        "of the length from the stern, hollow with 4 millimetre walls. It's open in SolidWorks.")
    assert "Tell the user in a sentence what you built" not in said
    assert "at most one short sentence on which reading of the drawing you used" in said


def test_a_hull_widest_somewhere_is_said_so(tmp_path):
    from jarvis.tools.cad_script import hull_spoken
    src = 'result = hull(400, 160, 50, widest_at=0.15, rocker=10, stern="transom")'
    assert hull_spoken(src, (400, 160, 50), "") == (
        "Done, sir: 400 by 160 by 50 millimetres, pointed bow, square transom 93 percent of the beam wide, widest "
        "at 15 percent of the length from the stern, rounded bottom, the bottom rising 10 millimetres toward the "
        "bow and 5 toward the stern, solid. It's in the files, not open in SolidWorks.")
    assert hull_spoken('result = hull(300, 100, 40, widest_at=0)', (300, 100, 40), " I opened it in SolidWorks.") \
        .endswith("pointed bow, widening all the way to a full-width square transom, rounded bottom, straight "
                  "keel, solid. It's open in SolidWorks.")


def test_other_parts_keep_their_spoken_answer(tmp_path):
    from jarvis.tools.cad_script import SPOKEN_HEAD
    said = built(tmp_path, SCRIPT, (80, 50, 5))
    assert SPOKEN_HEAD not in said and "Tell the user in a sentence what you built" in said
