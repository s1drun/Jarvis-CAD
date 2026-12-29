"""The cad_simulate tool: test a part in FreeCAD (strength, heat, vibration, buckling) in the background.

`start` checks the request, finds the part, its STEP and its material, copies the STEP into a job folder of its own
and hands the study to the Runner; the reply comes at once. The worker runs FreeCADCmd until the mesh settles
(jarvis.sim.converge), writes the picture and the report into the part's folder (never overwriting) and passes the
sentence(s) to `announce` with the chat the request came from. `status` and `stop` answer at any time.

A job folder holds `study.json` (which part, which kind, which folder) from the start and a `done` marker at the end
("ok", "failed", "stopped"): a folder without the marker when Jarvis starts again was cut short by Jarvis closing,
and that is written in the part's folder. A successful job's folder is removed; the newest three others are kept
for diagnosis."""

from __future__ import annotations

import dataclasses
import json
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

from jarvis.cad.geometry import CadError
from jarvis.cad.project import PROJECT_FILE, Project
from jarvis.sim import converge as conv
from jarvis.sim import fc_pure, freecad, materials, memory, report
from jarvis.sim.pick import FRAME_OF_SOURCE
from jarvis.sim.runner import Busy, Runner
from jarvis.sim.source import PartRef, choose_material, choose_step, find_part
from jarvis.sim.study import Ask, Study, analysis_of, free_to_grow, parse_study
from jarvis.tools.outcome import Changed

log = logging.getLogger(__name__)

NAME = "cad_simulate"

STARTED = "Testing the {part}'s {kind} now, sir. I'll tell you when it's done (a few minutes)."
STARTED_NEWEST = ("No project is open, so I'm testing the newest part, {part}: its {kind} now, sir. I'll tell you "
                  "when it's done (a few minutes).")
STILL_RUNNING = "I'm still testing the {part}. Stop that one first?"
STOPPED = "Stopped testing the {part}, sir."
JUST_FINISHED = "The test of the {part} had just finished, sir; I'll tell you the result now."
NOTHING_RUNS = "No test is running, sir."
LAST_ENDED = " The last one, the {part}'s {kind}, finished {ago}: {text}"
LAST_STOPPED = " The last one, the {part}'s {kind}, was stopped {ago}."
LAST_CUT_SHORT = " The last one, the {part}'s {kind}, was cut short when Jarvis closed; nothing was resumed."
DONE_USER = "(the test finished)"  # a chat's record of why Jarvis spoke when a test ended: nobody asked
RUNNING = "I'm testing the {part}'s {kind}; it has run for {minutes}, sir."
CUT_SHORT = "This test was cut short when Jarvis closed; nothing was resumed."
ASK_ERRORS = ("faces", "bodies")  # fc_job failures that are questions to him, never a study that failed
FILES = " The picture and the report are in its folder ({png})."
FILES_NO_PICTURE = " The report is in its folder ({txt})."
WHICH_ACTION = "Should I start, check on or stop a test, sir?"
FAILED_HERE = "The cad_simulate tool failed on my side, sir."

STUDY_FILE = "study.json"
DONE_FILE = "done"
STEP_NAME = "part.step"
PICTURE = "picture.png"
VALIDATED_FILE = "sim_validated.json"
KEEP_FAILED = 3

DESCRIPTION = (
    "Test a part in FreeCAD in the background: strength (stress, bending and a safety factor), heat (temperature, "
    "growth, softening; with supports also the thermal stress), vibration (natural frequencies) or buckling (a "
    "factor on the load). action 'start' replies at once and the result is announced later; 'status' says what "
    "runs; 'stop' ends it. One test at a time. The part: 'part' if he names it, else the last one built or the "
    "newest in the project. Sizes mm, forces N, pressure MPa, temperatures °C, power W, in the SolidWorks frame "
    "(Y up). Faces: top, bottom, front, back, left, right (the outermost flat face that way), 'near' a point "
    "[x, y, z] mm to pick between equal faces, or 'hole_d' for the round holes of that diameter. supports: the "
    "fixed faces (strength, vibration and buckling need one; heat may have none: then the part is free to grow). "
    "loads: force_n with direction (down, up, left, right, forward, back, into, out; into the face if not said) or "
    "pressure_mpa for strength and buckling; temp_c (a face held at that temperature) or heat_w for heat. "
    "vibration takes motor_rpm to compare; heat takes air (still or fan), air_c, and gap_mm with gap_face to check "
    "a gap. material: pla, petg, abs, asa, nylon, tpu, aluminium, steel or stainless (else the part's SolidWorks or "
    "remembered material). gravity true adds its own weight. body 'largest' tests only the biggest body of a STEP "
    "whose bodies don't touch: only after he says so. Never guess a support, a load or its size: when he didn't "
    "say them, ask him; the tool's questions come back as its reply, put them to him.")

LOCAL_DESCRIPTION = (
    "Test a part in FreeCAD in the background. action start|status|stop. kind strength|heat|vibration|buckling. "
    "supports: fixed faces [{face: top|bottom|front|back|left|right, hole_d?}]. loads: [{face, force_n, "
    "direction?}] or pressure_mpa; for heat temp_c or heat_w. material e.g. pla, petg, steel. Units mm, N, MPa, "
    "°C, W. body: largest tests only the biggest of separate bodies, when he says so. Never guess supports or "
    "loads: ask him. The result is announced later.")

_REF = {"type": "object", "description": "A face: {face: top|bottom|front|back|left|right, near: [x, y, z] mm, "
                                         "hole_d: mm}."}

TOOL = {
    "name": NAME,
    "description": DESCRIPTION,
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["start", "status", "stop"]},
            "kind": {"anyOf": [{"type": "string", "enum": ["strength", "heat", "vibration", "buckling"]},
                               {"type": "null"}]},
            "part": {"type": ["string", "null"], "description": "The part's name; null for the last or newest."},
            "supports": {"type": ["array", "null"], "items": _REF, "description": "The fixed faces."},
            "loads": {"type": ["array", "null"], "items": {
                "type": "object", "description": "A face (as supports) with one of force_n (N, with direction), "
                                                 "pressure_mpa, temp_c or heat_w."},
                "description": "What acts on the part."},
            "material": {"type": ["string", "null"]},
            "motor_rpm": {"type": ["number", "null"], "description": "Vibration: a motor speed to compare."},
            "gap_mm": {"type": ["number", "null"], "description": "Heat: the gap to check, mm."},
            "gap_face": {"anyOf": [_REF, {"type": "null"}], "description": "Heat: the face at the gap."},
            "air": {"anyOf": [{"type": "string", "enum": ["still", "fan"]}, {"type": "null"}]},
            "air_c": {"type": ["number", "null"], "description": "Heat: the air temperature, °C (20 if null)."},
            "gravity": {"type": ["boolean", "null"], "description": "true: include its own weight."},
            "body": {"anyOf": [{"type": "string", "enum": ["largest"]}, {"type": "null"}],
                     "description": "'largest': test only the biggest of several bodies that don't touch (when he "
                                    "says so)."},
        },
        "required": ["action"],
        "additionalProperties": False,
    },
}


def _minutes(seconds: float) -> str:
    m = int(max(0.0, seconds) // 60)
    if m < 1:
        return "less than a minute"
    return "1 minute" if m == 1 else f"{m} minutes"


def _write_marker(job_dir: Path, what: str) -> None:
    """The done marker, written only into a folder that is still there (never re-making a removed one)."""
    try:
        if job_dir.is_dir():
            (job_dir / DONE_FILE).write_text(what, encoding="utf-8")
    except OSError:
        log.exception("couldn't mark the job folder %s as %s", job_dir, what)


def _band_mm(result: dict) -> float | None:
    """How far in from the fixed face the run took the stress it kept for a peak at that face's edge, or None."""
    band = result.get("zone_band_mm") if result.get("zone_basis") == "band" else None
    try:
        return float(band) if band else None
    except (TypeError, ValueError):
        return None


@dataclasses.dataclass
class _Job:
    """What the worker needs about one started study."""
    study: Study
    part: PartRef
    material: materials.Material
    job_dir: Path
    chat_id: str | None
    stopping: bool = False  # set by a stop, under the write lock: the report is never written after it
    written: bool = False  # the report is in the part's folder: a stop now comes too late to stop anything


class Simulate:
    def __init__(self, *, config, cad, runner: Runner, project_root: Callable[[], Path | None],
                 shared_root: Callable[[], Path], jobs_root: Callable[[], Path],
                 chat_now: Callable[[], str | None], announce: Callable[[str, str | None], None] | None = None,
                 run_job: Callable[..., dict] = freecad.run_job, version: Callable[[Path], str | None] =
                 freecad.freecad_version, clock: Callable[[], float] = time.monotonic,
                 active_part: Callable[[], Path | None] = lambda: None,
                 free_ram_gb: Callable[[], float | None] = memory.free_ram_gb,
                 wall_clock: Callable[[], float] = time.time) -> None:
        self._config = config
        self._cad = cad
        self.runner = runner
        self._project_root = project_root
        self._shared_root = shared_root
        self._jobs_root = jobs_root
        self._chat_now = chat_now
        self.announce = announce  # set later by the wiring (Task 16); None: results are logged
        self._run_job = run_job
        self._version = version
        self._clock = clock
        self._wall_clock = wall_clock  # a report file's age (its time stamp is wall time)
        self._active_part = active_part
        self._free_ram_gb = free_ram_gb  # read once when a study starts: the node cap follows the memory free then
        self.local_model_up: Callable[[], bool] | None = None  # set by the wiring: the local model is loaded here
        self._fc_version: str | None = None  # read once per Simulate, in the worker
        self._version_lock = threading.Lock()
        self._write_lock = threading.Lock()  # a stop and the writing of a report never overlap
        self._slot_lock = threading.Lock()  # the runner's start and self._job/_job_dir change together
        self._job_dir: Path | None = None  # the running study's job folder
        self._job: _Job | None = None  # the running study (a stop is kept for `status` in the chat that asked)
        # chat -> (part, kind, sentence, when); the sentence is '' for a test that was stopped
        self._ended: dict[str | None, tuple[str, str, str, float]] = {}
        self._note_cut_short()

    # --- the tool ------------------------------------------------------------------------------------------------

    def run(self, args: dict, last_part: str | None = None) -> str:
        args = args if isinstance(args, dict) else {}
        action = str(args.get("action") or "").strip().lower()
        try:
            if action == "start":
                return self._start(args, last_part)
            if action == "status":
                return self._status(args, last_part)
            if action == "stop":
                return self._stop()
            return WHICH_ACTION
        except (Ask, CadError) as e:
            return str(e)
        except Exception:  # noqa: BLE001 - a failure must be a sentence, not a crashed turn
            log.exception("cad_simulate failed")
            return FAILED_HERE

    def _status(self, args: dict, last_part: str | None) -> str:
        running = self.runner.status()
        if running is None:
            ended = self._ended.get(self._chat_now())
            if ended is None:  # nothing in memory at all (Jarvis started again since): the newest report says it;
                # once a test has ended in this run, another chat's status stays its own
                return NOTHING_RUNS + ("" if self._ended else self._last_report(args, last_part))
            part, kind, text, when = ended
            ago = _minutes(self._clock() - when)
            ago = "just now" if ago == "less than a minute" else f"{ago} ago"
            if not text:
                return NOTHING_RUNS + LAST_STOPPED.format(part=part, kind=kind, ago=ago)
            return NOTHING_RUNS + LAST_ENDED.format(part=part, kind=kind, ago=ago, text=text)
        return RUNNING.format(part=running.part, kind=running.kind,
                              minutes=_minutes(self._clock() - running.started))

    def _last_report(self, args: dict, last_part: str | None) -> str:
        """The newest report of the part (named, else built last, else the project's newest; SolidWorks is never
        asked) as LAST_ENDED, or '' when there is none."""
        named = args.get("part")
        try:
            part = find_part(named=str(named) if isinstance(named, str) else None, last_built=last_part,
                             project_root=self._project_root(), shared_root=self._shared_root(), active=None)
        except Ask:
            return ""
        found = report.newest_report(part.folder, part.name)
        if found is None:
            return ""
        path, kind, text, mtime = found
        if text == CUT_SHORT:  # its note was written at the restart: no "finished", no age
            return LAST_CUT_SHORT.format(part=part.name, kind=kind) + FILES_NO_PICTURE.format(txt=path.name)
        ago = _minutes(self._wall_clock() - mtime)
        ago = "just now" if ago == "less than a minute" else f"{ago} ago"
        return LAST_ENDED.format(part=part.name, kind=kind, ago=ago, text=text) + FILES_NO_PICTURE.format(txt=path.name)

    def _stop(self) -> str:
        with self._slot_lock:  # a start that is handing its job to the runner finishes first
            running = self.runner.status()
            job_dir, job = self._job_dir, self._job
        flagged = False  # this stop marked the job (so it ended it, even if the worker was quicker to the runner)
        if running is not None and job is not None:
            with self._write_lock:  # waits for a report being written; after this none is started
                if job.written:  # it had finished: its result is on its way, so it is not called stopped
                    return JUST_FINISHED.format(part=running.part)
                # the runner's event, before the lock is let go: a worker that takes the lock next and ends the study
                # is then never handed on as a result (an empty one included). Only the job this stop saw: one that
                # ended meanwhile (a question, a failure) is said as it is, and a newer one is left running
                flagged = self.runner.request_stop(only=running)
                if not flagged:
                    return JUST_FINISHED.format(part=running.part)
                job.stopping = True
        label = self.runner.stop(only=running) if running is not None else self.runner.stop()
        if label is None and not flagged:
            return NOTHING_RUNS
        if label is None:  # the worker ended between the flag and runner.stop: it was this stop that ended it
            label = running.label
        if job is not None:  # a stopped study is never announced: status says it was stopped
            self._ended[job.chat_id] = (job.part.name, job.study.kind, "", self._clock())
        if job_dir is not None:
            _write_marker(job_dir, "stopped")  # a worker still winding down must not leave it "cut short"
        return Changed(STOPPED.format(part=running.part if running is not None else label.removeprefix("the ")))

    def _start(self, args: dict, last_part: str | None) -> str:
        cmd = freecad.find_freecad(self._config)
        if cmd is None:
            return freecad.NOT_SET_UP
        study = parse_study(args)
        root = self._project_root()
        part = find_part(named=study.part, last_built=last_part, project_root=root,
                         shared_root=self._shared_root(), active=self._active_part)
        info = self._cad.sim_part(part.sldprt) if part.sldprt is not None else None
        step = choose_step(part, info, lambda: self._cad.export_step(part.sldprt))
        project = self._project(root)
        remembered = project.sim_material(part.name) if project is not None else None
        material = choose_material(part.name, study.material, info.material if info is not None else None,
                                   remembered)
        if project is not None and remembered != material.key:
            project.set_sim_material(part.name, material.key)
        running = self.runner.status()
        if running is not None:
            return STILL_RUNNING.format(part=running.part)
        study = dataclasses.replace(study, part=part.name, material=material.key)

        job_dir = Path(self._jobs_root()) / uuid.uuid4().hex
        job_dir.mkdir(parents=True)
        try:
            shutil.copyfile(step, job_dir / STEP_NAME)
            (job_dir / STUDY_FILE).write_text(json.dumps(
                {"part": part.name, "kind": study.kind, "folder": str(part.folder)}), encoding="utf-8")
        except BaseException:
            shutil.rmtree(job_dir, ignore_errors=True)  # never an orphan folder nothing cleans up
            raise
        job = _Job(study, part, material, job_dir, self._chat_now())
        with self._slot_lock:  # a stop waits for this: it sees the job only once it runs, never a rejected one
            try:
                self.runner.start(f"the {part.name}", lambda stop: self._work(job, cmd, stop),
                                  lambda text: self._finished(job, text), part=part.name, kind=study.kind)
            except Busy as busy:  # another start got in between
                shutil.rmtree(job_dir, ignore_errors=True)
                return STILL_RUNNING.format(part=busy.part)
            self._job_dir, self._job = job_dir, job
        return Changed((STARTED_NEWEST if part.newest_shared else STARTED).format(part=part.name, kind=study.kind))

    def _project(self, root: Path | None) -> Project | None:
        """The CAD project the part may belong to: the CAD tool's own copy when it is that folder (its next save
        must keep what is remembered here), else the one saved in the folder; None without a project."""
        if root is None:
            return None
        held = getattr(self._cad, "project", None)
        if held is not None and Path(held.folder) == Path(root):
            return held
        if (Path(root) / PROJECT_FILE).is_file():
            try:
                return Project.load(root)
            except (OSError, ValueError, KeyError):
                log.exception("couldn't read the project in %s", root)
        return None

    def _finished(self, job: _Job, text: str) -> None:
        """A study ended with `text` ('' when it was stopped): kept for `status` in the chat that asked, then
        announced."""
        self._ended[job.chat_id] = (job.part.name, job.study.kind, text, self._clock())
        self._deliver(text, job.chat_id)

    def _deliver(self, text: str, chat_id: str | None) -> None:
        if self.announce is None:
            log.info("simulation result: %s", text)
            return
        self.announce(text, chat_id)

    # --- the worker ----------------------------------------------------------------------------------------------

    def _version_of(self, cmd: Path) -> str | None:
        with self._version_lock:
            if self._fc_version is None:
                self._fc_version = self._version(cmd)
            return self._fc_version

    def _work(self, job: _Job, cmd: Path, stop: threading.Event) -> str:
        try:
            return self._study(job, cmd, stop)
        except Exception:
            _write_marker(job.job_dir, "failed")
            self._prune(job.job_dir)
            raise

    def _spec(self, job: _Job, mesh_mm: float | None, mesh_only: bool = False) -> fc_pure.JobSpec:
        study = job.study
        loads = []
        for load in study.loads:
            loads.append({**load.where.spec(), "force_n": load.force_n, "direction": load.direction,
                          "pressure_mpa": load.pressure_mpa, "temp_c": load.temp_c, "heat_w": load.heat_w})
        film = None
        if study.kind == "heat":
            h = materials.FILM_FAN_W_M2K if study.air == "fan" else materials.FILM_STILL_W_M2K
            film = {"h_w_m2k": h, "air_c": study.air_c}
        return fc_pure.JobSpec(
            analysis=analysis_of(study.kind, bool(study.supports)), step=STEP_NAME,
            frame=FRAME_OF_SOURCE[job.part.source], material=job.material.job_dict(),
            supports=[s.spec() for s in study.supports], loads=loads, film=film, free_hold=free_to_grow(study),
            mesh_mm=mesh_mm, gap_face=study.gap_face.spec() if study.gap_face is not None else None,
            picture=PICTURE, gravity=study.gravity, part_name=job.part.name, body=study.body, mesh_only=mesh_only)

    def _study(self, job: _Job, cmd: Path, stop: threading.Event) -> str:
        cfg = self._config
        version = self._version_of(cmd)

        deadline = self._clock() + 60 * cfg.sim_max_minutes

        def limit() -> float:
            """One job's time: the run limit, but never past the study's own deadline."""
            return max(1.0, min(60 * cfg.sim_run_minutes, deadline - self._clock()))

        def run_once(mesh_mm: float | None) -> dict:
            fc_pure.write_job(job.job_dir, self._spec(job, mesh_mm))
            return self._run_job(job.job_dir, cmd=cmd, timeout_s=limit(), stop=stop)

        def count_once(mesh_mm: float) -> int | None:
            """The node count a mesh of this size really gives (a mesh-only job); None when it couldn't tell."""
            fc_pure.write_job(job.job_dir, self._spec(job, mesh_mm, mesh_only=True))
            r = self._run_job(job.job_dir, cmd=cmd, timeout_s=limit(), stop=stop)
            nodes = r.get("nodes") if r.get("ok") else None
            log.info("simulation: a %.4g mm mesh counts %s nodes", mesh_mm, nodes)
            return int(nodes) if isinstance(nodes, (int, float)) and nodes > 0 else None

        analysis = analysis_of(job.study.kind, bool(job.study.supports))
        held_heat = job.study.kind == "heat" and bool(job.study.supports)  # its thermal stress must settle too
        max_nodes, by_memory = self._node_cap()
        outcome = conv.converge(run_once, analysis, deadline=deadline,
                                clock=self._clock, stop=stop, also_stress=held_heat, max_nodes=max_nodes,
                                count=count_once)
        if stop.is_set() or outcome.reason == "stopped":
            return self._end_stopped(job)
        last_ok = outcome.runs[-1].result if outcome.runs else (outcome.last or {})
        version = version or str(last_ok.get("freecad_version") or "unknown")
        faces = [self._face_line(d) for d in (last_ok.get("faces") or []) if isinstance(d, dict)]
        if not outcome.ok and outcome.reason == "failed" and (outcome.last or {}).get("error") in ASK_ERRORS:
            # a question (a face that isn't there, bodies that won't join): nothing was studied, so no report and no
            # leftover folder; the question is the whole answer
            text = report.failure(outcome.reason, job.part.name, outcome.last)
            _write_marker(job.job_dir, "asked")
            shutil.rmtree(job.job_dir, ignore_errors=True)
            return text
        png, txt = report.files_for(job.part.folder, job.part.name, job.study.kind)
        drawn_name = (outcome.last or {}).get("picture") if outcome.ok else None  # this run's drawing, if any
        picture = job.job_dir / str(drawn_name or PICTURE)
        drawn = bool(drawn_name) and picture.is_file()
        if outcome.ok:
            text = report.spoken(finding := self._finding(job, outcome))
            body = report.report_text(finding, job.study, outcome, faces, version, self._validated(),
                                      picture=png.name if drawn else None)
        else:
            # memory is named only when it is what stopped it: sim_max_nodes alone would have let the next run go
            memory_said = (by_memory and outcome.reason == "too_fine" and outcome.next_nodes is not None
                           and outcome.next_nodes <= cfg.sim_max_nodes)
            text = report.failure(outcome.reason, job.part.name, outcome.last, memory=memory_said,
                                  local_model=memory_said and self._local_model_running())
            body = report.report_text(None, job.study, outcome, faces, version, self._validated(),
                                      failure_text=text)
        with self._write_lock:  # a stop either comes before this (nothing is written) or after it (too late)
            if stop.is_set() or job.stopping:  # a stop while the result was put together: nothing in his folder
                return self._end_stopped(job)
            if drawn:
                shutil.copyfile(picture, png)
            txt.write_text(body, encoding="utf-8")
            job.written = True
        if outcome.ok:
            _write_marker(job.job_dir, "ok")
            shutil.rmtree(job.job_dir, ignore_errors=True)
        else:
            _write_marker(job.job_dir, "failed")
            self._prune(job.job_dir)
        return text + (FILES.format(png=png.name) if drawn else FILES_NO_PICTURE.format(txt=txt.name))

    def _node_cap(self) -> tuple[int, bool]:
        """The study's node cap: sim_max_nodes, or less when the memory free now holds fewer nodes; and whether
        the memory set it."""
        cap = int(self._config.sim_max_nodes)
        try:
            free = self._free_ram_gb()
        except Exception:  # noqa: BLE001 - an unreadable memory leaves the configured cap
            log.exception("reading the free memory failed")
            free = None
        if free is None:
            return cap, False
        by_memory = memory.node_cap(free)
        log.info("simulation node cap: %d (%.1f GB free: %d by memory)", min(cap, by_memory), free, by_memory)
        return (by_memory, True) if by_memory < cap else (cap, False)

    def _local_model_running(self) -> bool:
        try:
            return bool(self.local_model_up is not None and self.local_model_up())
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _end_stopped(job: _Job) -> str:
        """He stopped it: marked, its folder removed, no report and nothing said."""
        _write_marker(job.job_dir, "stopped")
        shutil.rmtree(job.job_dir, ignore_errors=True)
        return ""

    @staticmethod
    def _face_line(d: dict) -> dict:
        """A face fc_job found ({"role", "text", "area_mm2"}) as report_text lists it."""
        role, text = str(d.get("role") or "").strip(), str(d.get("text") or "").strip()
        role = {"support": "held", "load": "loaded"}.get(role, role)
        words = f"{role}: {text}" if role and text else (text or role or "a face")
        return {"words": words, "centre_mm": d.get("centre_mm"), "area_mm2": d.get("area_mm2")}

    def _finding(self, job: _Job, outcome: conv.Outcome) -> report.Finding:
        study, r = job.study, outcome.last or {}
        kind = study.kind
        loaded = " and ".join(report.loaded_words(load) for load in study.loads)
        assumed = any((ld.force_n is not None or ld.pressure_mpa is not None) and not ld.direction_said
                      for ld in study.loads)
        fields: dict = {}
        if kind == "strength":
            where = "" if outcome.artefact else str(r.get("stress_where") or "")
            fields.update(stress_mpa=outcome.value, stress_where=where, disp_mm=r.get("max_disp_mm"),
                          disp_where=str(r.get("disp_where") or ""),
                          peak_at_corner=where == "at the inside corner",
                          artefact_edge=str(r.get("peak_edge") or "corner"))
        elif kind == "heat":
            fields.update(temp_c=outcome.value, temp_where=str(r.get("temp_where") or ""),
                          gap_mm=study.gap_mm, gap_move_mm=r.get("gap_move_mm"),
                          gap_face=study.gap_face.words() if study.gap_face is not None else "",
                          free_to_grow=free_to_grow(study), temp_min_c=r.get("min_temp_c"),
                          held_temp_c=next((ld.temp_c for ld in study.loads if ld.temp_c is not None), None))
            if isinstance(r.get("growth_mm"), (list, tuple)) and len(r["growth_mm"]) == 3:
                fields["growth_mm"], fields["growth_axis"] = report.growth([float(c) for c in r["growth_mm"]])
            if study.supports and outcome.stress is not None:  # thermal stress only when it is held and settled
                where = "" if outcome.artefact else str(r.get("stress_where") or "")
                fields.update(stress_mpa=outcome.stress, stress_where=where,
                              peak_at_corner=where == "at the inside corner",
                              artefact_edge=str(r.get("peak_edge") or "corner"))
            elif study.supports:  # held, but only the temperature settled: no stress number, no safety factor
                fields.update(stress_open=True,
                              artefact_edge=str(r.get("peak_edge") or "") if r.get("peak_near_edge") else "")
        elif kind == "vibration":
            fields.update(frequencies_hz=tuple(float(h) for h in r.get("frequencies_hz") or ()),
                          motor_rpm=study.motor_rpm)
        elif kind == "buckling":
            forces = [ld.force_n for ld in study.loads if ld.force_n is not None]
            pressures = {ld.pressure_mpa for ld in study.loads if ld.pressure_mpa is not None}
            fields.update(buckling_factor=outcome.value)
            if len(forces) == 1 and not pressures:  # one force: the factor is on it
                fields["load_n"] = forces[0]
            elif len(pressures) == 1 and not forces:  # one pressure: the factor is on it
                fields["load_mpa"] = pressures.pop()
            # several forces (their sizes don't add up across directions), forces and pressures mixed, or several
            # pressures: the factor is on "your loads"
        return report.Finding(
            part=job.part.name, kind=kind, held=report.held_words(study.supports), loaded=loaded,
            material=job.material, value=float(outcome.value), artefact=outcome.artefact,
            mesh_mm=float(r.get("mesh_mm") or 0.0), direction_assumed=assumed,
            wall_mm=float(r.get("wall_mm") or 0.0), air=study.air, air_c=study.air_c,
            bodies=report.bodies_note(r), band_mm=_band_mm(r), **fields)

    def _validated(self) -> str | None:
        """The FreeCAD version the textbook cases passed on (written by `python -m jarvis.sim.textbook`)."""
        try:
            data = json.loads((Path(self._config.data_dir) / VALIDATED_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        version = data.get("version") if isinstance(data, dict) else None
        return str(version) if version else None

    # --- job folders ---------------------------------------------------------------------------------------------

    def _prune(self, keep: Path) -> None:
        """Keep `keep` and the newest other finished-but-kept job folders, KEEP_FAILED in all."""
        try:
            done = [d for d in Path(self._jobs_root()).iterdir()
                    if d.is_dir() and d != keep and (d / DONE_FILE).is_file()]
        except OSError:
            return
        stamped = []
        for d in done:
            try:
                stamped.append(((d / DONE_FILE).stat().st_mtime_ns, d))
            except OSError:  # removed since it was listed (another prune): nothing to keep or remove
                continue
        stamped.sort(key=lambda t: t[0], reverse=True)
        for _, old in stamped[KEEP_FAILED - 1:]:
            shutil.rmtree(old, ignore_errors=True)

    def _note_cut_short(self) -> None:
        """A job folder left without a done marker was cut short when Jarvis closed: say so in its part's folder
        (a report of its own, never overwriting), then remove the folder."""
        try:
            folders = [d for d in Path(self._jobs_root()).iterdir() if d.is_dir()]
        except OSError:
            return
        for job_dir in folders:
            if (job_dir / DONE_FILE).exists() or not (job_dir / STUDY_FILE).is_file():
                continue
            try:
                data = json.loads((job_dir / STUDY_FILE).read_text(encoding="utf-8"))
                part, kind, folder = str(data["part"]), str(data["kind"]), Path(data["folder"])
                if folder.is_dir():
                    _, txt = report.files_for(folder, part, kind)
                    txt.write_text(f"{part} - {kind} report\n\n{CUT_SHORT}\n", encoding="utf-8")
            except (OSError, ValueError, KeyError, TypeError):
                log.exception("couldn't note the cut-short test in %s", job_dir)
            shutil.rmtree(job_dir, ignore_errors=True)
