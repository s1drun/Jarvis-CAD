"""Live 2026-12-18: hull_v3, a part of the rowing boat project, was opened in SolidWorks by hand and made stronger
(walls to 8 mm); the steps never reached project.json, because only the parts built or opened by Jarvis that session
were known by their document titles. A document he opened himself is now known by its file."""

import json

from fake_cad import FakeApp, FakePart
from jarvis.cad.project import Project
from jarvis.tools.cad import Cad

HULL = [("Loft1", "Blend"), ("Shell1", "Shell")]
OLD_STEPS = [{"action": "new_part", "name": "hull_v3"}, {"action": "loft"}, {"action": "shell", "thickness": 6}]


def rig(tmp_path, path=None, title="rowing boat - hull_v3.SLDPRT"):
    folder = tmp_path / "Jarvis CAD" / "rowing boat"
    folder.mkdir(parents=True)
    file = folder / "rowing boat - hull_v3.SLDPRT"
    file.write_bytes(b"part")
    project = Project("rowing boat", folder)
    project.add_part("hull_v3", OLD_STEPS, {}, file)
    project.save()
    part = FakePart(title=title, path=str(file) if path is None else path, features=HULL,
                    dims=[("D1@Shell1", 0.006, False)])
    app = FakeApp(part)
    c = Cad(connect=lambda: app, desktop_live=lambda: True)
    c.use_project(Project.load(folder))  # as after a restart
    return c, app, part, folder


def saved_steps(folder):
    return json.loads((folder / "project.json").read_text(encoding="utf-8"))["parts"]["hull_v3"]["steps"]


def test_a_step_on_a_part_he_reopened_is_recorded_and_saved_in_the_project(tmp_path):
    c, app, part, folder = rig(tmp_path)
    said = c.run("cad_build", {"action": "set_dimension", "name": "D1@Shell1", "value": 8})
    assert said == "Set D1@Shell1 to 8 mm, sir. Saved rowing boat - hull_v3.SLDPRT."
    assert ("save",) in part.calls
    assert saved_steps(folder) == OLD_STEPS + [{"action": "set_dimension", "name": "D1@Shell1", "value": 8}]
    c.run("cad_build", {"action": "undo"})
    assert saved_steps(folder)[-1] == {"action": "undo"}


def test_the_file_matches_whatever_its_case_and_slashes(tmp_path):
    folder = tmp_path / "Jarvis CAD" / "rowing boat"
    c, app, part, folder = rig(tmp_path, path=str(folder / "ROWING BOAT - hull_v3.sldprt").replace("\\", "/"))
    c.run("cad_build", {"action": "material", "name": "ABS"})
    assert saved_steps(folder)[-1] == {"action": "material", "name": "ABS"}


def test_his_window_is_never_closed_by_a_new_part(tmp_path):
    c, app, part, folder = rig(tmp_path)
    c.run("cad_build", {"action": "material", "name": "ABS"})
    c.run("cad_build", {"action": "new_part", "name": "deck"})
    assert app.closed() == []


def test_a_document_outside_the_project_is_left_alone(tmp_path):
    other = tmp_path / "elsewhere" / "Bracket.SLDPRT"
    for path in (str(other), ""):  # another file, or one never saved
        c, app, part, folder = rig(tmp_path / (path and "a" or "b"), path=path, title="Bracket.SLDPRT")
        said = c.run("cad_build", {"action": "material", "name": "ABS"})
        assert said == "The part is ABS now, sir."
        assert ("save",) not in part.calls
        assert saved_steps(folder) == OLD_STEPS


def test_saving_a_part_he_reopened_elsewhere_is_refused(tmp_path):
    c, app, part, folder = rig(tmp_path)
    said = c.run("cad_build", {"action": "save", "name": "hull copy"})
    assert said.startswith("hull_v3 is a part of the project, sir; the project saves it itself")
    assert not any(k[0] == "save_as" for k in part.calls)
