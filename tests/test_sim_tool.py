"""The cad_simulate tool: start, status and stop, results and reports in the part's folder (fake FreeCADCmd)."""

import dataclasses
import functools
import json
import os
import threading
import time
import uuid
from pathlib import Path

from fake_cad import FakeApp
from fake_sim import fake_fc_popen, result
from jarvis.cad.project import Project
from jarvis.config import Config
from jarvis.sim import fc_pure, freecad, report
from jarvis.sim.runner import Runner
from jarvis.sim.study import ASK_LOAD
from jarvis.tools.cad import Cad
from jarvis.tools.outcome import Changed
from jarvis.tools.simulate import (
    CUT_SHORT, DESCRIPTION, JUST_FINISHED, LOCAL_DESCRIPTION, NAME, STARTED, TOOL, Simulate)


def grown(mesh_mm):
    """A node count that grows as the mesh shrinks (x2.9 per 0.7 step): every run is a real refinement."""
    return round(1000 * (4.0 / float(mesh_mm)) ** 3)


def strength_args(material=None, **more):
    args = {"action": "start", "kind": "strength", "supports": [{"face": "bottom"}],
            "loads": [{"face": "top", "force_n": 100, "direction": "down"}]}
    if material is not None:
        args["material"] = material
    args.update(more)
    return args


def res(mesh_mm, stress, disp, **more):
    return result(mesh_mm, grown(mesh_mm), max_stress_mpa=stress, max_disp_mm=disp, stress_where="at the inside corner",
                  disp_where="at the tip", **more)


def heat_res(mesh_mm, temp, **more):
    return result(mesh_mm, grown(mesh_mm), max_temp_c=temp, growth_mm=[0.01, 0.12, -0.03], temp_where="on the bottom face",
                  **more)


def make_project(tmp_path, parts=()):
    root = tmp_path / "proj"
    (root / "Bracket").mkdir(parents=True, exist_ok=True)
    (root / "Bracket" / "Bracket.step").write_text("step", encoding="utf-8")
    if parts:
        p = Project("proj", root)
        for name in parts:
            p.add_part(name, [], {"kind": "script"}, root / name / f"{name}.step")
        p.save()
    return root


def make_sim(tmp_path, results=(), freecad_cmd=None, version="26.3.0", validated=None, project_json_parts=(),
             seen=None, run_job=None, announce=None, runner=None):
    root = make_project(tmp_path, project_json_parts)
    exe = tmp_path / "freecadcmd.exe"
    exe.write_text("", encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    if validated is not None:
        (data / "sim_validated.json").write_text(json.dumps(validated), encoding="utf-8")
    config = Config(freecad_cmd=str(exe) if freecad_cmd is None else freecad_cmd, data_dir=data)
    seen = [] if seen is None else seen
    real = functools.partial(freecad.run_job, popen=fake_fc_popen(list(results), seen),
                             kill_tree=lambda pid: None, tie=lambda proc: None, poll_s=0.01)
    return Simulate(config=config, cad=Cad(connect=lambda: FakeApp(), desktop_live=lambda: True),
                    runner=runner or Runner(),
                    project_root=lambda: root, shared_root=lambda: tmp_path / "shared",
                    jobs_root=lambda: tmp_path / "jobs", chat_now=lambda: "chat-1", announce=announce,
                    run_job=run_job or real, version=lambda cmd: version,
                    free_ram_gb=lambda: None)  # the configured cap only: a test never depends on this PC's memory


def make_sim_capturing_jobs(tmp_path, results):
    jobs: list[fc_pure.JobSpec] = []
    seen: list = []
    inner = functools.partial(freecad.run_job, popen=fake_fc_popen(list(results), seen),
                              kill_tree=lambda pid: None, tie=lambda proc: None, poll_s=0.01)

    def run_job(job_dir, **kw):
        jobs.append(fc_pure.read_job(job_dir))
        return inner(job_dir, **kw)

    return make_sim(tmp_path, run_job=run_job), jobs


def wait_done(sim):
    assert sim.runner.wait(5)


def leave_unfinished_job(tmp_path, part_folder, kind):
    job = tmp_path / "jobs" / uuid.uuid4().hex
    job.mkdir(parents=True)
    (job / "study.json").write_text(json.dumps({"part": part_folder.name, "kind": kind, "folder": str(part_folder)}),
                                    encoding="utf-8")
    return job


def bracket(tmp_path):
    return tmp_path / "proj" / "Bracket"


# --- the brief's tests -------------------------------------------------------------------------------------------

def test_not_set_up_is_the_only_answer(tmp_path):
    sim = make_sim(tmp_path, freecad_cmd="")
    assert sim.run(strength_args()) == "Simulations aren't set up on this PC, sir."


def test_start_replies_at_once_and_the_result_is_announced_into_the_asking_chat(tmp_path):
    sim, said = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)]), []
    sim.announce = lambda text, chat: said.append((text, chat))
    reply = sim.run(strength_args(material="pla"))
    assert reply == STARTED.format(part="Bracket", kind="strength") and isinstance(reply, Changed)
    wait_done(sim)
    text, chat = said[0]
    assert chat == "chat-1" and "peaks at 18 MPa" in text and "Final mesh 2.8 mm" in text
    assert (bracket(tmp_path) / "Bracket - strength report.txt").is_file()
    assert "Bracket - strength.png" in text
    assert (bracket(tmp_path) / "Bracket - strength.png").read_bytes().startswith(b"\x89PNG")


def test_a_second_start_and_status_and_stop(tmp_path):
    sim = make_sim(tmp_path, results=["hang"])
    sim.run(strength_args(material="pla"))
    assert sim.run(strength_args(material="pla")) == "I'm still testing the Bracket. Stop that one first?"
    assert sim.run({"action": "status"}).startswith("I'm testing the Bracket's strength; it has run for")
    stopped = sim.run({"action": "stop"})
    assert stopped == "Stopped testing the Bracket, sir." and isinstance(stopped, Changed)
    assert sim.run({"action": "status"}) == ("No test is running, sir. The last one, the Bracket's strength, was "
                                             "stopped just now.")


def test_a_missing_load_is_asked_before_anything_runs(tmp_path):
    sim = make_sim(tmp_path, results=[])
    assert sim.run({"action": "start", "kind": "strength", "supports": [{"face": "bottom"}],
                    "material": "pla"}) == ASK_LOAD
    assert sim.runner.status() is None


def test_a_failed_mesh_says_so_and_keeps_only_three_failure_folders(tmp_path):
    for _ in range(4):
        said = []
        sim = make_sim(tmp_path, results=[{"ok": False, "error": "mesh", "message": "x"}],
                       announce=lambda text, chat: said.append(text))
        sim.run(strength_args(material="pla"))
        wait_done(sim)
        assert said and said[0].startswith("FreeCAD couldn't mesh the Bracket, sir; no number.")
    assert len([d for d in (tmp_path / "jobs").iterdir() if d.is_dir()]) == 3


def test_heat_without_supports_is_free_to_grow_and_uses_still_air(tmp_path):
    sim, jobs = make_sim_capturing_jobs(tmp_path, results=[heat_res(4, 61), heat_res(2.8, 62)])
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run({"action": "start", "kind": "heat", "loads": [{"face": "bottom", "heat_w": 5}], "material": "petg"})
    wait_done(sim)
    assert jobs[0].free_hold and jobs[0].film == {"h_w_m2k": 6.0, "air_c": 20.0} and jobs[0].analysis == "thermomech"
    assert "free to grow" in said[0] and "it grows 0.12 mm" in said[0] and "Held that way" not in said[0]


def test_the_material_is_remembered_in_the_project(tmp_path):
    sim = make_sim(tmp_path, results=["hang"], project_json_parts=["Bracket"])
    sim.run(strength_args(material="petg"))
    sim.run({"action": "stop"})
    assert Project.load(tmp_path / "proj").sim_material("Bracket") == "petg"


def test_a_run_cut_short_by_a_restart_is_written_in_the_part_folder(tmp_path):
    job = leave_unfinished_job(tmp_path, part_folder=bracket(tmp_path), kind="strength")
    make_sim(tmp_path, results=[])
    assert CUT_SHORT in (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")
    assert not job.exists()


def test_a_run_the_user_stopped_is_not_called_cut_short_after_a_restart(tmp_path):
    sim = make_sim(tmp_path, results=["hang"])
    sim.run(strength_args(material="pla"))
    sim.run({"action": "stop"})
    make_sim(tmp_path, results=[])  # Jarvis starts again on the same jobs folder
    assert not (bracket(tmp_path) / "Bracket - strength report.txt").exists()


def test_an_unvalidated_version_is_said_in_the_report(tmp_path):
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)], version="26.3.0",
                   validated={"version": "26.2.0"})
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    text = (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")
    assert "wasn't re-validated on FreeCAD 26.3.0 (validated on 26.2.0)" in text


def test_the_local_description_is_short():
    assert len(LOCAL_DESCRIPTION) <= 600 and "never guess" in DESCRIPTION.lower()


# --- more ----------------------------------------------------------------------------------------------------------

def test_after_a_restart_status_reads_the_newest_report_in_the_parts_folder(tmp_path):
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30), res(4.0, 30.0, 0.5),
                                      res(2.8, 31.0, 0.51)])
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    sim.run(strength_args(material="pla"))  # a second report: "Bracket - strength (2) report.txt"
    wait_done(sim)
    newest = bracket(tmp_path) / "Bracket - strength (2) report.txt"
    older = bracket(tmp_path) / "Bracket - strength report.txt"
    now = time.time()
    os.utime(older, (now - 3600, now - 3600))
    os.utime(newest, (now - 600, now - 600))
    again = make_sim(tmp_path, results=[])  # Jarvis started again: nothing in memory
    said = again.run({"action": "status"})
    assert said.startswith("No test is running, sir. The last one, the Bracket's strength, finished 10 minutes ago: ")
    assert "peaks at 31 MPa" in said and "peaks at 18 MPa" not in said
    assert said.endswith("The report is in its folder (Bracket - strength (2) report.txt).")


def test_after_a_restart_a_cut_short_report_is_what_status_says(tmp_path):
    leave_unfinished_job(tmp_path, part_folder=bracket(tmp_path), kind="heat")
    said = make_sim(tmp_path, results=[]).run({"action": "status"})
    assert said == ("No test is running, sir. The last one, the Bracket's heat, was cut short when Jarvis closed; "
                    "nothing was resumed. The report is in its folder (Bracket - heat report.txt).")


def test_status_and_stop_answer_without_freecad(tmp_path):
    sim = make_sim(tmp_path, freecad_cmd="")
    assert sim.run({"action": "status"}) == "No test is running, sir."
    assert sim.run({"action": "stop"}) == "No test is running, sir."


def test_the_tool_definition_is_not_strict_and_needs_only_the_action():
    assert TOOL["name"] == NAME == "cad_simulate" and "strict" not in TOOL
    assert TOOL["input_schema"]["required"] == ["action"]
    assert TOOL["input_schema"]["additionalProperties"] is False


def test_a_stopped_run_is_not_announced_and_leaves_no_report(tmp_path):
    said = []
    sim = make_sim(tmp_path, results=["hang"], announce=lambda text, chat: said.append(text))
    sim.run(strength_args(material="pla"))
    sim.run({"action": "stop"})
    wait_done(sim)
    assert said == [] and not list(bracket(tmp_path).glob("*report*"))


def test_a_successful_run_removes_its_job_folder(tmp_path):
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert [d for d in (tmp_path / "jobs").iterdir()] == []


def test_the_job_gets_the_copied_step_the_frame_and_the_loads(tmp_path):
    sim, jobs = make_sim_capturing_jobs(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    first, second = jobs
    assert first.step == "part.step" and first.frame == "cq" and first.analysis == "static"
    assert first.mesh_mm is None and second.mesh_mm == 4.0 * 0.7
    assert first.supports == [{"face": "bottom", "near": None, "hole_d": None}]
    assert first.loads[0]["face"] == "top" and first.loads[0]["force_n"] == 100.0
    assert first.loads[0]["direction"] == "down" and first.film is None and first.gravity is False
    assert first.material["name"] == "printed PLA" and first.picture
    assert first.part_name == "Bracket"  # the picture's title


def test_gravity_only_when_asked(tmp_path):
    sim, jobs = make_sim_capturing_jobs(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim.run(strength_args(material="pla", gravity=True))
    wait_done(sim)
    assert jobs[0].gravity is True


def test_heat_with_supports_gives_the_thermal_stress_and_a_fan(tmp_path):
    sim, jobs = make_sim_capturing_jobs(tmp_path, results=[heat_res(4, 61, max_stress_mpa=5.0),
                                                           heat_res(2.8, 62, max_stress_mpa=5.0)])
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run({"action": "start", "kind": "heat", "supports": [{"face": "back"}], "air": "fan", "air_c": 25,
             "loads": [{"face": "bottom", "temp_c": 80}], "material": "abs",
             "gap_mm": 0.5, "gap_face": {"face": "top"}})
    wait_done(sim)
    assert not jobs[0].free_hold and jobs[0].film == {"h_w_m2k": 25.0, "air_c": 25.0}
    assert jobs[0].gap_face == {"face": "top", "near": None, "hole_d": None}
    assert "Held that way, it peaks at 5 MPa" in said[0] and "free to grow" not in said[0]
    assert "gap on the top face" in said[0]


def test_an_ask_from_the_part_search_is_returned(tmp_path):
    sim = make_sim(tmp_path)
    assert sim.run(strength_args(material="pla", part="Wheel")).startswith("I can't find a part called Wheel")


def test_a_missing_material_is_asked(tmp_path):
    sim = make_sim(tmp_path)
    assert sim.run(strength_args()).startswith("What is the Bracket made of, sir?")
    assert sim.runner.status() is None


def test_a_material_remembered_in_the_project_is_used(tmp_path):
    sim = make_sim(tmp_path, results=["hang"], project_json_parts=["Bracket"])
    p = Project.load(tmp_path / "proj")
    p.set_sim_material("Bracket", "abs")
    assert sim.run(strength_args()) == STARTED.format(part="Bracket", kind="strength")
    sim.run({"action": "stop"})


def test_the_material_is_remembered_in_the_cad_tools_open_project(tmp_path):
    sim = make_sim(tmp_path, results=["hang"], project_json_parts=["Bracket"])
    sim._cad.project = Project.load(tmp_path / "proj")  # the CAD tool holds the project: its copy is the one saved
    sim.run(strength_args(material="petg"))
    sim.run({"action": "stop"})
    assert sim._cad.project.sim_material("Bracket") == "petg"
    sim._cad.project.save()
    assert Project.load(tmp_path / "proj").sim_material("Bracket") == "petg"


def test_a_study_that_does_not_settle_writes_a_report_without_a_result(tmp_path):
    said = []
    runs = [res(4.0, 10, 0.3), res(2.8, 14, 0.3), res(1.96, 19, 0.3), res(1.37, 26, 0.3), res(0.96, 35, 0.3)]
    sim = make_sim(tmp_path, results=runs, announce=lambda text, chat: said.append(text))
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said[0].startswith("The result for the Bracket didn't settle")
    assert said[0].endswith(" The report is in its folder (Bracket - strength report.txt).")
    text = (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")
    assert "did not settle" in text and "No picture was drawn." in text
    assert not (bracket(tmp_path) / "Bracket - strength.png").exists()


def test_a_second_result_never_overwrites_the_first(tmp_path):
    for _ in range(2):
        sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
        sim.run(strength_args(material="pla"))
        wait_done(sim)
    assert (bracket(tmp_path) / "Bracket - strength (2) report.txt").is_file()
    assert (bracket(tmp_path) / "Bracket - strength (2).png").is_file()


def test_the_report_lists_the_faces_fc_job_found(tmp_path):
    faces = [{"role": "support", "text": "the bottom face (60 × 40 mm, 2400 mm²)", "area_mm2": 2400.0},
             {"role": "load", "text": "the top face (60 × 10 mm, 600 mm²)", "area_mm2": 600.0}]
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29, faces=faces), res(2.8, 18.0, 0.30, faces=faces)])
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    text = (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")
    assert "- held: the bottom face (60 × 40 mm, 2400 mm²)" in text and "area 2400" not in text
    assert "- loaded: the top face (60 × 10 mm, 600 mm²)" in text


def test_without_announce_the_result_is_logged(tmp_path, caplog):
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    with caplog.at_level("INFO", logger="jarvis.tools.simulate"):
        sim.run(strength_args(material="pla"))
        wait_done(sim)
    assert any("peaks at 18 MPa" in r.getMessage() for r in caplog.records)


def test_an_unknown_action_is_a_question(tmp_path):
    sim = make_sim(tmp_path)
    assert sim.run({"action": "dance"}) == "Should I start, check on or stop a test, sir?"


class QuickStopRunner(Runner):
    """Gives up waiting for a stopped worker at once, like a worker stuck past the 15 s wait."""

    def stop(self, wait_s: float = 15.0, only=None):
        return super().stop(0.05, only)


def test_a_stop_marks_the_job_even_when_the_worker_is_still_winding_down(tmp_path):
    release, entered, job_dirs = threading.Event(), threading.Event(), []

    def stuck(job_dir, **kw):  # FreeCADCmd that ignores the stop until released
        job_dirs.append(Path(job_dir))
        entered.set()
        release.wait(5)
        return {"ok": False, "error": "stopped", "message": "The simulation was stopped."}

    said = []
    sim = make_sim(tmp_path, run_job=stuck, runner=QuickStopRunner(), announce=lambda text, chat: said.append(text))
    sim.run(strength_args(material="pla"))
    assert entered.wait(5)
    assert sim.run({"action": "stop"}) == "Stopped testing the Bracket, sir."
    assert (job_dirs[0] / "done").read_text(encoding="utf-8") == "stopped"
    make_sim(tmp_path, results=[])  # a restart now does not call it cut short
    assert not (bracket(tmp_path) / "Bracket - strength report.txt").exists()
    release.set()
    wait_done(sim)
    assert said == [] and not job_dirs[0].exists()


# --- fix round 1 ---------------------------------------------------------------------------------------------------

def test_buckling_under_a_pressure_alone_names_the_pressure(tmp_path):
    said = []
    runs = [result(4.0, grown(4.0), buckling_factors=[6.4]), result(2.8, grown(2.8), buckling_factors=[6.4])]
    sim = make_sim(tmp_path, results=runs, announce=lambda text, chat: said.append(text))
    sim.run({"action": "start", "kind": "buckling", "supports": [{"face": "bottom"}],
             "loads": [{"face": "top", "pressure_mpa": 0.5}], "material": "steel"})
    wait_done(sim)
    assert said[0].startswith("It buckles at about 6.4 times your 0.5 MPa pressure, so at 3.2 MPa, fixed at the bottom.")


def test_held_heat_runs_until_the_thermal_stress_settles_too(tmp_path):
    sim, jobs = make_sim_capturing_jobs(tmp_path, results=[heat_res(4, 61, max_stress_mpa=5.0),
                                                           heat_res(2.8, 62, max_stress_mpa=8.0),
                                                           heat_res(1.96, 62.2, max_stress_mpa=8.1)])
    said = []
    sim.announce = lambda text, chat: said.append(text)
    sim.run({"action": "start", "kind": "heat", "supports": [{"face": "back"}],
             "loads": [{"face": "bottom", "temp_c": 80}], "material": "abs"})
    wait_done(sim)
    assert len(jobs) == 3 and "Held that way, it peaks at 8.1 MPa" in said[0]


def test_a_failed_step_copy_leaves_no_job_folder(tmp_path, monkeypatch):
    sim = make_sim(tmp_path, results=[])

    def broken(src, dst, *a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr("jarvis.tools.simulate.shutil.copyfile", broken)
    assert sim.run(strength_args(material="pla")) == "The cad_simulate tool failed on my side, sir."
    assert sim.runner.status() is None
    assert not (tmp_path / "jobs").exists() or list((tmp_path / "jobs").iterdir()) == []


def test_a_stop_after_the_study_settles_writes_nothing_into_the_part_folder(tmp_path, monkeypatch):
    said = []
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)],
                   announce=lambda text, chat: said.append(text))
    real_spoken = report.spoken

    def stop_then_speak(finding):  # the stop lands after the mesh settled, while the result is being written
        sim.runner.stop()
        return real_spoken(finding)

    monkeypatch.setattr("jarvis.tools.simulate.report.spoken", stop_then_speak)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said == [] and sorted(p.name for p in bracket(tmp_path).iterdir()) == ["Bracket.step"]
    assert list((tmp_path / "jobs").iterdir()) == []


def test_a_stop_while_the_report_is_being_written_waits_and_says_it_had_just_finished(tmp_path, monkeypatch):
    """A stop and the writing of the report never overlap: one that comes while the files are written waits for
    them, and then the study had finished; the result is said, not swallowed beside files it left behind."""
    said, stops = [], []
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)],
                   announce=lambda text, chat: said.append(text))
    real_write = Path.write_text

    def write_with_a_stop_landing(self, *a, **k):
        if self.name.endswith("report.txt"):
            t = threading.Thread(target=lambda: stops.append(sim.run({"action": "stop"})))
            t.start()
            t.join(0.3)
            assert t.is_alive(), "the stop must wait for the report being written"
            out = real_write(self, *a, **k)
            stops.append(t)
            return out
        return real_write(self, *a, **k)

    monkeypatch.setattr(Path, "write_text", write_with_a_stop_landing)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    stops[0].join(5)
    reply = stops[1]
    assert reply == JUST_FINISHED.format(part="Bracket")
    assert len(said) == 1 and "peaks at 18 MPa" in said[0]
    assert (bracket(tmp_path) / "Bracket - strength report.txt").is_file()


def test_a_stop_that_sets_its_flag_while_the_worker_waits_to_write_is_never_an_empty_announcement(tmp_path,
                                                                                                   monkeypatch):
    """The review's race: the stop marks the job under the write lock, then the worker takes the lock and ends the
    study before the stop reaches the runner. Nothing may be announced (not even an empty line) and the stop must
    say it stopped the test."""
    said = []
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)],
                   announce=lambda text, chat: said.append(text))
    at_write, go = threading.Event(), threading.Event()
    real_files_for = report.files_for

    def files_for_after_a_wait(*a, **k):
        at_write.set()
        go.wait(5)
        return real_files_for(*a, **k)

    monkeypatch.setattr("jarvis.tools.simulate.report.files_for", files_for_after_a_wait)
    real_stop = sim.runner.stop

    def stop_late(*a, **k):  # the turn thread is descheduled after the flag: the worker runs to its end first
        go.set()
        sim.runner._last.join(5)
        return real_stop(*a, **k)

    sim.run(strength_args(material="pla"))
    assert at_write.wait(5)
    monkeypatch.setattr(sim.runner, "stop", stop_late)
    reply = sim.run({"action": "stop"})
    wait_done(sim)
    assert said == [] and reply == "Stopped testing the Bracket, sir."
    assert sim.runner.status() is None
    assert sorted(p.name for p in bracket(tmp_path).iterdir()) == ["Bracket.step"]


def test_a_named_part_never_asks_solidworks_which_part_is_in_front(tmp_path):
    sim, asked = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)]), []
    sim._active_part = lambda: asked.append(1)
    assert isinstance(sim.run(strength_args(material="pla", part="Bracket")), Changed)
    wait_done(sim)
    assert asked == []


def test_an_artefact_at_the_fixed_faces_edge_is_said_as_that(tmp_path):
    runs = [result(m, grown(m), max_stress_mpa=s, max_disp_mm=0.30, stress_where="on the bottom face",
                   peak_near_edge=True, peak_edge="support", zone_max_stress_mpa=z, zone_basis="band",
                   zone_band_mm=2.5) for m, s, z in ((4.0, 60.0, 20.0), (2.8, 72.0, 20.4))]
    sim, said = make_sim(tmp_path, results=runs), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert "edge of the fixed face" in said[0] and "inside corner" not in said[0] and "fillet" not in said[0].lower()
    assert "the stress 2.5 mm in from the fixed face" in said[0]


def test_a_held_heat_test_whose_stress_never_settles_still_answers_the_temperature(tmp_path):
    rows = [heat_res(5 * 0.7 ** i, t, max_stress_mpa=st, peak_near_edge=True, peak_edge="support",
                     zone_max_stress_mpa=z, gap_move_mm=0.04)
            for i, (t, st, z) in enumerate([(99.0, 283, 10.6), (100.0, 325, 20), (100.0, 358, 41.7),
                                            (100.0, 423, 215), (100.0, 481, 232)])]
    sim, said = make_sim(tmp_path, results=rows), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run({"action": "start", "kind": "heat", "material": "petg", "supports": [{"face": "left"}],
             "loads": [{"face": "right", "temp_c": 100}], "gap_mm": 1.0, "gap_face": {"face": "right"}})
    wait_done(sim)
    assert "reaches 100 °C" in said[0] and "gap on the right face stays open" in said[0]
    assert "no safety factor" in said[0] and "safety factor of about" not in said[0]
    report_txt = (bracket(tmp_path) / "Bracket - heat report.txt").read_text(encoding="utf-8")
    assert "Safety factor:" not in report_txt and "no safety factor" in report_txt


def test_the_node_cap_comes_from_the_config_and_ends_the_study_without_a_number(tmp_path):
    rows = [result(m, n, max_stress_mpa=st, max_disp_mm=d)
            for m, n, st, d in ((4.0, 50_000, 17.2, 0.29), (2.8, 145_000, 30.0, 0.40), (1.96, 420_000, 31.0, 0.41))]
    sim, said = make_sim(tmp_path, results=rows), []
    sim._config = dataclasses.replace(sim._config, sim_max_nodes=400_000)
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said[0].startswith("Testing the Bracket any further would need a finer mesh than this PC can run")
    assert "MPa" not in said[0]


def test_an_earlier_runs_picture_never_passes_for_the_results(tmp_path):
    # run 1 draws picture.png; run 2 settles, but its drawing failed (result "picture": None, nothing written)
    inner = functools.partial(freecad.run_job, popen=fake_fc_popen([res(4.0, 17.2, 0.29)], []),
                              kill_tree=lambda pid: None, tie=lambda proc: None, poll_s=0.01)
    calls = []

    def run_job(job_dir, **kw):
        calls.append(job_dir)
        if len(calls) == 1:
            return inner(job_dir, **kw)
        return res(2.8, 18.0, 0.30, picture=None, picture_error="RuntimeError: no display")

    sim, said = make_sim(tmp_path, run_job=run_job), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert "peaks at 18 MPa" in said[0] and "Bracket - strength report.txt" in said[0]
    assert not (bracket(tmp_path) / "Bracket - strength.png").exists()
    assert "No picture was drawn." in (bracket(tmp_path) / "Bracket - strength report.txt").read_text(encoding="utf-8")


def _buckling_said(tmp_path, loads):
    sim, said = make_sim(tmp_path, results=[result(4.0, grown(4.0), buckling_factors=[6.3]),
                                            result(2.8, grown(2.8), buckling_factors=[6.3])]), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run({"action": "start", "kind": "buckling", "supports": [{"face": "bottom"}], "loads": loads,
             "material": "steel"})
    wait_done(sim)
    return said[0]


def test_buckling_names_newtons_only_for_a_single_force(tmp_path):
    one = _buckling_said(tmp_path / "one", [{"face": "top", "force_n": 200, "direction": "down"}])
    assert one.startswith("It buckles at about 6.3 times your 200 N load, so at 1,260 N, fixed at the bottom.")
    two = _buckling_said(tmp_path / "two", [{"face": "top", "force_n": 100, "direction": "down"},
                                            {"face": "top", "force_n": 100, "direction": "up"}])
    assert two.startswith("It buckles at about 6.3 times your loads, fixed at the bottom.") and " N" not in two[:60]


def test_a_job_folder_removed_while_pruning_is_skipped(tmp_path, monkeypatch):
    sim = make_sim(tmp_path)
    jobs = tmp_path / "jobs"
    folders = []
    for n in range(4):
        d = jobs / f"job{n}"
        d.mkdir(parents=True)
        (d / "done").write_text("failed", encoding="utf-8")
        folders.append(d)
    gone = folders[1] / "done"
    real_stat, seen = Path.stat, []

    def stat(self, *a, **kw):  # the folder's marker is there when listed, gone (another prune) when its time is read
        if self == gone:
            seen.append(1)
            if len(seen) > 1:
                raise FileNotFoundError(str(self))
        return real_stat(self, *a, **kw)

    monkeypatch.setattr(Path, "stat", stat)
    sim._prune(folders[0])  # no error
    monkeypatch.undo()
    assert folders[0].is_dir() and len(seen) > 1


def test_with_no_project_the_newest_shared_part_is_named_when_it_starts(tmp_path):
    sim = make_sim(tmp_path, results=[res(4.0, 17.2, 0.29), res(2.8, 18.0, 0.30)])
    sim._project_root = lambda: None
    (tmp_path / "shared" / "Hook").mkdir(parents=True)
    (tmp_path / "shared" / "Hook" / "Hook.step").write_text("step", encoding="utf-8")
    reply = sim.run(strength_args(material="pla"))
    assert reply == ("No project is open, so I'm testing the newest part, Hook: its strength now, sir. "
                     "I'll tell you when it's done (a few minutes).")
    wait_done(sim)
    empty = make_sim(tmp_path / "e")
    empty._project_root = lambda: None
    assert empty.run(strength_args(material="pla")) == "No project is open, sir — which part should I test?"


def test_a_face_the_part_lacks_is_a_question_and_leaves_no_report(tmp_path):
    ask = "The Bracket has no left face, sir; its flat ends are the top and the bottom. Which is held?"
    failed = {"ok": False, "schema": 1, "freecad_version": "26.3.0", "error": "faces", "message": ask}
    sim, said = make_sim(tmp_path, results=[failed]), []
    sim.announce = lambda text, chat: said.append(text)
    sim.run(strength_args(material="pla"))
    wait_done(sim)
    assert said == [ask]
    assert not list(bracket(tmp_path).glob("*report*.txt")) and not list((tmp_path / "jobs").iterdir())


def test_a_second_stop_says_nothing_runs(tmp_path):
    sim = make_sim(tmp_path, results=["hang"])
    sim.run(strength_args(material="pla"))
    assert sim.run({"action": "stop"}) == "Stopped testing the Bracket, sir."
    assert sim.run({"action": "stop"}) == "No test is running, sir."


def test_a_start_the_runner_rejects_never_becomes_the_job_a_stop_sees(tmp_path):
    """Another start got the runner first: while this one is rejected, a stop must still see the job that runs."""
    from jarvis.sim.runner import Busy
    sim = make_sim(tmp_path, results=["hang"])
    sim.run(strength_args(material="pla"))
    running_job = sim._job
    seen = []
    real_start = sim.runner.start

    def busy_start(*a, **k):
        seen.append((sim._job, sim._job_dir))
        raise Busy("the Bracket", "Bracket", "strength")

    real_status = sim.runner.status
    sim.runner.start = busy_start
    sim.runner.status = lambda: None  # the start's own check passes: the race is with the runner's
    try:
        assert sim.run(strength_args(material="pla")) == "I'm still testing the Bracket. Stop that one first?"
    finally:
        sim.runner.status, sim.runner.start = real_status, real_start
        stopped = sim.run({"action": "stop"})
    assert seen == [(running_job, running_job.job_dir)] and sim._job is running_job
    assert stopped == "Stopped testing the Bracket, sir."


class _StopGate:
    """Stands in for Simulate's write lock: the first time the stop takes it, `before()` runs first (the worker
    ends, a new test starts), as if the turn thread were descheduled between its snapshot and the lock."""

    def __init__(self, before):
        self._lock, self._before = threading.Lock(), before

    def __enter__(self):
        if self._before is not None:
            before, self._before = self._before, None
            before()
        self._lock.acquire()

    def __exit__(self, *exc):
        self._lock.release()


FACE_QUESTION = {"ok": False, "schema": 1, "freecad_version": "26.3.0", "error": "faces",
                 "message": "Which face is the top, sir?"}


def _gated_sim(tmp_path, first):
    """A Simulate whose first test waits at FreeCAD until `go` is set and then gives `first`; later tests run
    until they are stopped."""
    go, said, calls = threading.Event(), [], []

    def run_job(job_dir, *, stop, **kw):
        calls.append(job_dir)
        if len(calls) == 1:
            go.wait(5)
            return first
        stop.wait(10)
        return {"ok": False, "error": "stopped", "message": "The simulation was stopped."}

    sim = make_sim(tmp_path, run_job=run_job, announce=lambda text, chat: said.append(text))
    return sim, go, said


def test_a_stop_that_comes_as_the_test_ends_with_a_question_does_not_call_it_stopped(tmp_path):
    sim, go, said = _gated_sim(tmp_path, FACE_QUESTION)
    sim.run(strength_args(material="pla"))
    worker = sim.runner._last

    def the_test_ends():
        go.set()
        worker.join(5)

    sim._write_lock = _StopGate(the_test_ends)
    reply = sim.run({"action": "stop"})
    assert said == ["Which face is the top, sir?"]  # its question is said, not swallowed
    assert reply == JUST_FINISHED.format(part="Bracket")
    assert "was stopped" not in sim.run({"action": "status"})


def test_a_late_stop_never_stops_a_newer_test(tmp_path):
    """The old test ends without writing anything, a new one starts, and only then the stop (which saw the old
    one) reaches the runner: the new test keeps running."""
    sim, go, said = _gated_sim(tmp_path, FACE_QUESTION)
    sim.run(strength_args(material="pla"))
    worker = sim.runner._last

    def old_ends_and_a_new_one_starts():
        go.set()
        worker.join(5)
        assert sim.run(strength_args(material="pla")) == STARTED.format(part="Bracket", kind="strength")

    sim._write_lock = _StopGate(old_ends_and_a_new_one_starts)
    reply = sim.run({"action": "stop"})
    try:
        assert reply == JUST_FINISHED.format(part="Bracket")
        assert sim.runner.status() is not None and not sim._job.stopping  # the new test runs on, unmarked
    finally:
        sim._write_lock = threading.Lock()
        assert sim.run({"action": "stop"}) == "Stopped testing the Bracket, sir."
    assert said == ["Which face is the top, sir?"]
