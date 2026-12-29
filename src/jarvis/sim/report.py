"""Turning a settled Finding into spoken sentences and the plain-text report."""

from __future__ import annotations
import math
import re
from dataclasses import dataclass
from pathlib import Path

from jarvis.sim.converge import TOLERANCE, Outcome, error_estimate, refined
from jarvis.sim.freecad import NOT_SET_UP
from jarvis.sim.materials import (
    FILM_FAN_W_M2K, FILM_SOURCE, FILM_STILL_W_M2K, KNOCK_DOWN, MATERIALS, Material, find)
from jarvis.sim.study import FaceRef, Load, Study

NOT_SAID = " (pressing into the face, as you didn't say)"


def say_number(v: float) -> str:
    """A number the way it is said aloud."""
    if v < 0:
        return "-" + say_number(-v)
    if v >= 100:
        return f"{round(v):,}"
    if v >= 10:
        return str(round(v))
    if v >= 1:
        s = f"{v:.1f}"
        return s[:-2] if s.endswith(".0") else s
    if v == 0:
        return "0"
    decimals = 1 - math.floor(math.log10(v))
    s = f"{v:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


SMALL_MPA = 0.001  # under this a stress is said in pascals
SMALL_MM = 0.0001  # under this a move is said as "under 0.0001 mm"
HUGE_FACTOR = 1000.0  # at or over this a safety factor is "over 1,000", never a figure like 833,333


def say_stress(mpa: float) -> str:
    """A stress in words: MPa, or pascals when it is tiny (the hull's 4.2e-5 MPa is "42 Pa")."""
    if 0 < abs(mpa) < SMALL_MPA:
        return f"{say_number(mpa * 1e6)} Pa"
    return f"{say_number(mpa)} MPa"


def say_move(mm: float) -> str:
    """A move in words: mm, or "under 0.0001 mm" when it is smaller than that."""
    if abs(mm) < SMALL_MM:
        return "under 0.0001 mm"
    return f"{say_number(mm)} mm"


def say_rpm(hz: float) -> str:
    """Hertz said as a rounded motor speed in rpm."""
    return f"{round(hz * 60 / 100) * 100:,}"


def files_for(folder: Path, part: str, kind: str) -> tuple[Path, Path]:
    """The first (png, txt) pair for this part and kind whose two names are both free in folder."""
    safe = re.sub(r'[<>:"/\\|?*]', "_", part)
    n = 1
    while True:
        if n == 1:
            png_name = f"{safe} - {kind}.png"
            txt_name = f"{safe} - {kind} report.txt"
        else:
            png_name = f"{safe} - {kind} ({n}).png"
            txt_name = f"{safe} - {kind} ({n}) report.txt"
        png_path = folder / png_name
        txt_path = folder / txt_name
        if not png_path.exists() and not txt_path.exists():
            return png_path, txt_path
        n += 1


def newest_report(folder: Path, part: str) -> tuple[Path, str, str, float] | None:
    """The part's newest report in folder (by its time stamp) as (path, kind, the result's sentence(s), mtime), or
    None when it has none that can be read."""
    safe = re.sub(r'[<>:"/\\|?*]', "_", part)
    pattern = re.compile(rf"^{re.escape(safe)} - (\w+)( \(\d+\))? report\.txt$")
    found: list[tuple[float, Path, str]] = []
    try:
        for p in folder.iterdir():
            m = pattern.match(p.name)
            if m and p.is_file():
                found.append((p.stat().st_mtime, p, m.group(1)))
    except OSError:
        return None
    for mtime, path, kind in sorted(found, key=lambda t: t[0], reverse=True):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        # the line under "Result" (a cut-short note has no sections: its line follows the title)
        start = lines.index("Result") + 2 if "Result" in lines else 1
        text = next((ln.strip() for ln in lines[start:] if ln.strip()), "")
        if text:
            return path, kind, text, mtime
    return None


@dataclass(frozen=True)
class Finding:
    """What a settled run says about one part, in the fields the sentences need."""

    part: str
    kind: str
    held: str
    loaded: str
    material: Material
    value: float
    stress_mpa: float | None = None
    stress_where: str = ""
    disp_mm: float | None = None
    disp_where: str = ""
    temp_c: float | None = None
    temp_where: str = ""
    growth_mm: float | None = None
    growth_axis: str = ""
    gap_mm: float | None = None
    gap_move_mm: float | None = None
    frequencies_hz: tuple = ()
    buckling_factor: float | None = None
    load_n: float | None = None
    motor_rpm: float | None = None
    artefact: bool = False
    mesh_mm: float = 0.0
    free_to_grow: bool = False
    direction_assumed: bool = False
    wall_mm: float = 0.0
    peak_at_corner: bool = False
    air: str = "still"
    air_c: float = 20.0
    gap_face: str = ""  # extra, last: the gap's face in words ("the top face")
    load_mpa: float | None = None  # buckling under a pressure alone: the pressure the factor multiplies
    stress_open: bool = False  # held heat: its thermal stress didn't settle, so no stress number or safety factor
    artefact_edge: str = "corner"  # where the artefact peak is: "corner" (inside), "support" or "load" (a face's edge)
    temp_min_c: float | None = None  # heat: the coolest point
    held_temp_c: float | None = None  # heat: the temperature a face is held at, if one is
    bodies: str = ""  # a STEP of several bodies: how they were taken (bodies_note), said after the result
    band_mm: float | None = None  # an artefact at the fixed face's edge: how far in from it the stress was taken


def growth(xyz: list[float]) -> tuple[float, str]:
    """The component of largest magnitude of a growth vector, and its axis letter."""
    best = 0
    for i in (1, 2):
        if abs(xyz[i]) > abs(xyz[best]):
            best = i
    return abs(xyz[best]), "XYZ"[best]


def held_words(supports: tuple[FaceRef, ...]) -> str:
    """'Fixed at ...', with a trailing ' face' dropped from each support's name."""
    if not supports:
        return ""
    words = []
    for ref in supports:
        w = ref.words()
        if w.endswith(" face"):
            w = w[: -len(" face")]
        words.append(w)
    return "Fixed at " + " and ".join(words)


def loaded_words(load: Load) -> str:
    """One load in words."""
    where = load.where.words()
    if load.temp_c is not None:
        return f"{say_number(load.temp_c)} °C on {where}"
    if load.heat_w is not None:
        return f"{say_number(load.heat_w)} W on {where}"
    amount = f"{say_number(load.force_n)} N" if load.force_n is not None else f"{say_number(load.pressure_mpa)} MPa"
    if load.direction in ("into", "out"):
        text = f"{amount} on {where}"
    else:
        text = f"{amount} {load.direction} on {where}"
    if not load.direction_said:
        text += NOT_SAID
    return text


def safety_factor(f: Finding) -> float | None:
    """Strength over peak stress, or None for elastomers and missing or non-positive stress."""
    if f.material.elastomer or f.stress_mpa is None or f.stress_mpa <= 0:
        return None
    return f.material.strength_mpa / f.stress_mpa


def factor_words(f: Finding) -> str:
    """': a safety factor of about 2.5 for printed PLA.', or for a stress far below the strength ': far stronger
    than this load needs (a safety factor over 1,000 for printed PLA).' (a huge figure would only sound precise)."""
    sf = safety_factor(f)
    if sf is None:  # no stress (or none above zero): no factor to give
        return ": no measurable stress under this load."
    if sf >= HUGE_FACTOR:
        return (f": far stronger than this load needs (a safety factor over {say_number(HUGE_FACTOR)} "
                f"for {f.material.name}).")
    return f": a safety factor of about {say_number(sf)} for {f.material.name}."


def factor_line(sf: float) -> str:
    """The report's safety factor: the figure, or "over 1,000"."""
    return f"over {say_number(HUGE_FACTOR)}" if sf >= HUGE_FACTOR else say_number(sf)


def _joined(items: list[str]) -> str:
    """'a, b and c' (or 'a' alone)."""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _ordinal(index: int) -> str:
    words = ["first", "second", "third", "fourth", "fifth"]
    return words[index] if index <= 4 else f"{index + 1}th"


def _strength_sentence(f: Finding, loaded: str) -> str:
    head = f"{f.held} with {loaded}, the {f.part}"
    if f.stress_mpa is not None and f.stress_mpa <= 0:  # nothing measurable: no peak, no factor (review M1)
        peak = "shows no measurable stress under this load."
        moves = "" if f.disp_mm is None else f"moves {say_move(f.disp_mm)} and "
        return f"{head} {moves}{peak}"
    peak = f"peaks at {say_stress(f.stress_mpa)}"
    if f.stress_where:
        peak = f"{peak} {f.stress_where}"
    if f.disp_mm is None:
        measure = peak
    else:
        bend = f"moves {say_move(f.disp_mm)}"
        if f.disp_where:
            bend = f"{bend} {f.disp_where}"
        measure = f"{bend} and {peak}"
    text = f"{head} {measure}"
    if f.material.elastomer:
        text += (f", against its {say_number(f.material.strength_mpa)} MPa tensile strength; "
                 f"for TPU this linear result is rough.")
    else:
        text += factor_words(f)
    return text


def _vibration_sentence(f: Finding) -> str:
    fr = list(f.frequencies_hz[:3])
    n = len(fr)
    if n == 0:
        return "I found no natural frequencies."
    if n == 3:
        head = "The first three natural frequencies are "
    elif n == 2:
        head = "The first two natural frequencies are "
    else:
        head = "The first natural frequency is "
    hz_words = _joined([say_number(h) for h in fr])
    rpm_words = _joined([say_rpm(h) for h in fr])
    text = f"{head}{hz_words} Hz ({rpm_words} rpm)"
    if f.motor_rpm is None:
        return text + "."
    motor = f.motor_rpm
    best_index, best_rel = 0, None
    for i, hz in enumerate(f.frequencies_hz):
        rel = abs(motor - hz * 60) / (hz * 60)
        if best_rel is None or rel < best_rel:
            best_index, best_rel = i, rel
    pct = max(1, round(best_rel * 100))
    if best_rel <= 0.10:
        text += (f"; your motor's {say_number(motor)} rpm is within {pct} % of the {_ordinal(best_index)} one, "
                 f"which is a risk.")
    else:
        text += f"; your motor's {say_number(motor)} rpm is clear of them."
    return text


def _buckling_sentence(f: Finding) -> str:
    factor = f.buckling_factor if f.buckling_factor is not None else f.value
    held = f.held[:1].lower() + f.held[1:]
    if f.load_n is not None:
        return (f"It buckles at about {say_number(factor)} times your {say_number(f.load_n)} N load, "
                f"so at {say_number(factor * f.load_n)} N, {held}.")
    if f.load_mpa is not None:
        return (f"It buckles at about {say_number(factor)} times your {say_number(f.load_mpa)} MPa pressure, "
                f"so at {say_number(factor * f.load_mpa)} MPa, {held}.")
    return f"It buckles at about {say_number(factor)} times your loads, {held}."


def _heat_sentence(f: Finding, loaded: str) -> str:
    t = f.temp_c if f.temp_c is not None else f.value
    if f.air == "fan":
        air_words = f"a fan blowing {say_number(f.air_c)} °C air"
    else:
        air_words = f"still room air at {say_number(f.air_c)} °C"
    verdict = "at or above" if t >= f.material.soft_c else "below"
    text = f"With {loaded} and {air_words}, the {f.part} "
    if f.held_temp_c is not None and f.temp_min_c is not None and abs(t - f.held_temp_c) <= 0.5:
        # the hottest point is the face held at that temperature: no news, so give the range across the part
        text += f"ranges from {say_number(f.temp_min_c)} to {say_number(t)} °C across it"
    else:
        text += f"reaches {say_number(t)} °C"
        if f.temp_where:
            text = f"{text} {f.temp_where}"
    text += f", {verdict} its softening point of {say_number(f.material.soft_c)} °C ({f.material.soft_kind})"
    if f.growth_mm is not None:
        text += f"; it grows {say_number(f.growth_mm)} mm"
    if f.gap_mm is not None:
        closes = f.gap_move_mm is not None and f.gap_move_mm >= f.gap_mm
        gap = f"the {say_number(f.gap_mm)} mm gap"
        if f.gap_face:
            gap = f"{gap} on {f.gap_face}"
        text += f"; {gap} {'closes' if closes else 'stays open'}"
    text += "."
    if f.free_to_grow:
        text += " It is free to grow (not held)."
    if f.stress_open:
        text += " Its thermal stress didn't settle as the mesh got finer"
        if f.artefact_edge == "support":
            text += " (it keeps rising at the edge of the fixed face, which is held perfectly rigid)"
        text += ", so there is no safety factor."
    if f.stress_mpa is not None:
        text += f" Held that way, it peaks at {say_stress(f.stress_mpa)}"
        if f.stress_where:
            text = f"{text} {f.stress_where}"
        if f.material.elastomer:
            text += (f", against its {say_number(f.material.strength_mpa)} MPa tensile strength; "
                     f"for TPU this linear result is rough.")
        else:
            text += factor_words(f)
    return text


def _result_sentence(f: Finding, loaded: str) -> str:
    if f.kind == "strength":
        return _strength_sentence(f, loaded)
    if f.kind == "vibration":
        return _vibration_sentence(f)
    if f.kind == "buckling":
        return _buckling_sentence(f)
    if f.kind == "heat":
        return _heat_sentence(f, loaded)
    return ""


def _strength_risk(f: Finding, group: str) -> str:
    sf = safety_factor(f)
    th = 2.0 if f.material.printed else 1.5
    if sf is None or sf >= th:
        return ""
    why = f"a safety factor under {say_number(th)} for {group}."
    if f.peak_at_corner:
        r = max(1, round(f.wall_mm / 2))
        return f"That is a risk: {why} A fillet of about {r} mm there would help."
    for m in MATERIALS.values():
        if m.key == f.material.key or m.elastomer or m.printed != f.material.printed:
            continue
        ratio = m.strength_mpa / f.stress_mpa
        if ratio >= th:
            name = m.name[0].upper() + m.name[1:]
            return f"That is a risk: {why} {name} would reach about {say_number(ratio)}."
    return f"That is a risk: {why} A thicker wall there would help."


def _buckling_risk(f: Finding, group: str) -> str:
    factor = f.buckling_factor if f.buckling_factor is not None else f.value
    th = 3.0 if f.material.printed else 2.0
    if factor >= th:
        return ""
    why = f"a buckling factor under {say_number(th)} for {group}."
    return f"That is a risk: {why} A thicker wall or a rib along it would help."


def _heat_risk(f: Finding, group: str) -> str:
    t = f.temp_c if f.temp_c is not None else f.value
    if t >= f.material.soft_c:
        why = "it reaches or passes its softening point."
        if f.material.printed:
            for m in MATERIALS.values():
                if m.key == f.material.key or m.elastomer or m.printed != f.material.printed:
                    continue
                if m.soft_c > t + 10:
                    name = m.name[0].upper() + m.name[1:]
                    return f"That is a risk: {why} {name} softens at {say_number(m.soft_c)} °C."
        return f"That is a risk: {why} More air (a fan) would help."
    if f.stress_mpa is not None:
        return _strength_risk(f, group)
    return ""


def _vibration_risk(f: Finding) -> str:
    if f.motor_rpm is None or not f.frequencies_hz:
        return ""
    for hz in f.frequencies_hz:
        if abs(f.motor_rpm - hz * 60) / (hz * 60) <= 0.10:
            return ("That is a risk: your motor's speed is within 10 % of a natural frequency. "
                    "Stiffen it or change the speed.")
    return ""


def risk(f: Finding) -> str:
    """One risk sentence for this finding, or '' when it is safe."""
    group = "a printed part" if f.material.printed else "a metal part"
    if f.kind == "strength":
        return _strength_risk(f, group)
    if f.kind == "buckling":
        return _buckling_risk(f, group)
    if f.kind == "heat":
        return _heat_risk(f, group)
    if f.kind == "vibration":
        return _vibration_risk(f)
    return ""


def bodies_note(last: dict) -> str:
    """How a STEP of several bodies was tested, as one sentence for the spoken result ('' for a single body)."""
    fused, total = last.get("fused"), last.get("bodies_total") or "several"
    if last.get("body") == "largest" and fused:
        return f"I tested its biggest group of touching bodies ({fused} of its {total}) joined as one, as asked."
    if last.get("body") == "largest":
        return f"I tested only the biggest of its {total} bodies, as asked."
    if fused:
        return f"Its {fused} touching bodies were joined and tested as one."
    return ""


def spoken(f: Finding) -> str:
    """The result sentence(s), then the printed-material tail, mesh, risk and artefact notes."""
    loaded = f.loaded
    if f.direction_assumed and NOT_SAID not in loaded:
        loaded = loaded + NOT_SAID
    result = _result_sentence(f, loaded) + (f" {f.bodies}" if f.bodies else "")
    tail = (" Assuming solid material; real prints are weaker across layers and at low infill."
            if f.material.printed else "")
    mesh = f" Final mesh {say_number(f.mesh_mm)} mm."
    risk_text = risk(f)
    risk_part = f" {risk_text}" if risk_text else ""
    artefact_part = (f" {artefact_note(f.artefact_edge)}, so the factor is from {_basis(f.artefact_edge, f.band_mm)}."
                     if f.artefact else "")
    return result + tail + mesh + risk_part + artefact_part


def _basis(edge: str, band_mm: float | None = None) -> str:
    """Where the artefact case's number is taken from: at a held face's edge, a band just in from the hold (a root's
    bending stress is there, so it is not called the rest of the part); otherwise the part away from the edges."""
    if edge == "support":
        if band_mm:  # the depth the run used: one first-mesh size or one wall thickness, the smaller
            return f"the stress {say_number(band_mm)} mm in from the fixed face"
        return "the stress a short way in from the fixed face"
    return "the rest of the part"


def artefact_note(edge: str) -> str:
    """What an artefact peak at this kind of edge means and what decides the real stress there (no full stop)."""
    if edge == "support":
        return ("The peak at the edge of the fixed face is an artefact of holding it perfectly rigid; the real stress "
                "there depends on how it is really held (a hold spread over more of it, or a rounded edge, lowers it)")
    if edge == "load":
        return ("The peak at the edge of the loaded face is an artefact of a load ending at a sharp edge; the real "
                "stress there depends on how the load really comes in (spreading the load, or a rounded edge, lowers "
                "it)")
    return "The peak at the inside corner is a sharp-corner artefact; a fillet there decides the real stress"


TABLE_VALUE = {"strength": "peak stress MPa", "heat": "peak temperature °C", "vibration": "first frequency Hz",
               "buckling": "buckling factor"}  # what the mesh table's value column is (converge.checked_value)

def _extra_values(kind: str, runs) -> list:
    """The values besides the table's main one that the study also settles on (header, name in words, getter),
    only those a run actually gave: a strength test's max move, a held heat test's thermal stress."""
    if kind == "strength":
        extras = [("max move mm", "max move", lambda r: r.disp)]
    elif kind == "heat":
        extras = [("thermal stress MPa", "thermal stress", lambda r: r.stress)]
    else:
        extras = []
    return [e for e in extras if any(e[2](r) is not None for r in runs)]


def _held_back(kind: str, runs, extras, zoned: bool = False) -> list[str]:
    """One line for each value that was still moving between the last two runs (error left, by the converge rule,
    over the tolerance); nothing when the last two weren't a refinement (no estimate is honest then)."""
    if len(runs) < 2 or not refined(runs[-2], runs[-1]):
        return []
    a, b = runs[-2], runs[-1]
    main = {"strength": "peak stress", "heat": "peak temperature", "vibration": "first frequency",
            "buckling": "buckling factor"}.get(kind, "value")
    # a rising raw peak at a sharp edge is expected: when the zone value is the answer's basis, that is what is checked
    checks = [("zone value", a.zone, b.zone)] if zoned else [(main, a.value, b.value)]
    checks += [(label, get(a), get(b)) for _, label, get in extras]
    out = []
    for label, x, y in checks:
        if x is None or y is None:
            continue
        left = error_estimate(x, y, a.nodes, b.nodes)
        if left >= TOLERANCE:  # settled means under it (converge.settled_pair)
            change = abs(y - x) / max(abs(x), abs(y))
            out.append(f"Not settled: the {label} still changed {change * 100:.1f} % between the last two runs "
                       f"(about {left * 100:.0f} % error left by the rule above).")
    return out


BODIES_ASK = "Shall I test the biggest one alone, or will you join them first?"


def _box_words(box) -> str:
    return " × ".join(say_number(float(c)).replace(",", "") for c in box) + " mm"


def bodies_question(part: str, last: dict) -> str:
    """A STEP of several bodies that couldn't be joined: how many, their sizes, and the question (fc_job's
    "bodies" failure; never an unreadable STEP)."""
    name = part.replace("_", " ")
    bodies = [b for b in (last.get("bodies") or []) if isinstance(b, dict) and len(b.get("box_mm") or ()) == 3]
    bodies.sort(key=lambda b: float(b.get("volume_mm3") or 0.0), reverse=True)
    count = len(bodies) or "several"
    if last.get("touching"):
        head = f"The {name} is {count} bodies that touch only along an edge or at a point, so I can't join them"
    elif any(b.get("touches") for b in bodies):
        head = f"The {name} is {count} bodies and not all of them touch"
    else:
        head = f"The {name} is {count} separate bodies that don't touch"
    if len(bodies) < 2:
        return f"{head}, sir. {BODIES_ASK}"
    others: list[str] = []
    for b in bodies[1:]:
        words = _box_words(b["box_mm"])
        if words not in others:
            others.append(words)
    rest = "the other" if len(bodies) == 2 else "the others"
    return (f"{head}: the biggest is {_box_words(bodies[0]['box_mm'])}, {rest} {_joined(others)}. {BODIES_ASK}")


def failure(reason: str, part: str, last: dict | None, memory: bool = False, local_model: bool = False) -> str:
    """What to say when no number settled, or '' after a stop. `memory`: a "too_fine" end came from the memory
    free when the study started, not from sim_max_nodes; `local_model`: the local model was loaded then."""
    if reason == "not_settled":
        return (f"The result for the {part} didn't settle as the mesh got finer, "
                f"so I have no number I'd trust, sir.")
    if reason == "artefact_not_settled":
        last = last or {}
        edge = last.get("peak_edge")
        where = {"support": "the edge of the fixed face", "load": "the edge of the loaded face"}.get(
            edge, "a sharp inside corner")
        if not last.get("zone_empty"):
            rest = " and the rest didn't settle either"
        elif last.get("zone_basis") == "band":  # no node lay in the band just in from the hold, away from edges
            rest = (", and no part of it lies far enough in from the fixed face, away from its edges, to measure the "
                    "stress there instead")
        else:  # no node lay away from the sharp edges
            rest = ", and no part of it lies far enough from its sharp edges to measure the stress away from them"
        head = f"The stress in the {part} keeps rising at {where}{rest}, so I have no number, sir."
        if edge == "support":
            return (f"{head} That peak depends on how it is really held; a hold spread over more of it, or a rounded "
                    f"edge there, would let me measure it.")
        if edge == "load":
            return (f"{head} That peak depends on how the load really comes in; spreading the load, or a rounded "
                    f"edge there, would let me measure it.")
        return f"{head} A fillet there would let me measure it."
    if reason == "count_failed":  # a mesh-only count failed or ran out of time: not memory, not the cap
        return f"I couldn't mesh the {part} any finer to check the result, sir, so I have no number."
    if reason == "not_refined":  # a wall-bound mesh: finer sizes meshed the same until a limit came first
        return (f"I couldn't refine the {part}'s mesh any further within this PC's limits, sir, so I have no number: "
                f"finer sizes kept giving the same mesh.")
    if reason == "too_fine" and memory:
        return (f"Testing the {part} any further would need a finer mesh than the memory free right now allows, sir, "
                f"so I have no number." + (" With the local model closed I could go finer." if local_model else ""))
    if reason == "too_fine":
        return (f"Testing the {part} any further would need a finer mesh than this PC can run, sir, so I have "
                f"no number.")
    if reason == "time":
        return f"The test of the {part} ran out of time before it settled, sir; no number."
    if reason == "failed":
        error = (last or {}).get("error", "")
        if error == "mesh":
            return f"FreeCAD couldn't mesh the {part}, sir; no number."
        if error == "solve":
            return f"The solver failed on the {part}, sir; no number."
        if error == "step":
            return f"FreeCAD couldn't read the {part}'s STEP file, sir."
        if error == "bodies":
            return bodies_question(part, last or {})
        if error == "faces" and (last or {}).get("message"):
            return last["message"]
        if error == "timeout":
            return f"One run of the {part} took too long and was stopped, sir; no number."
        if error == "setup":
            return NOT_SET_UP
    if reason == "stopped":
        return ""
    return f"FreeCAD stopped unexpectedly on the {part}, sir; no number."


def report_text(f: Finding | None, study: Study, outcome: Outcome, faces: list[dict], version: str,
                validated: str | None, failure_text: str = "", picture: str | None = None) -> str:
    """The whole plain-text report."""
    lines: list[str] = []
    if f is not None and not outcome.ok:
        f = None  # a study that did not settle has no result: its runs are listed, nothing is summarised
    part = f.part if f is not None else (study.part or "part")
    lines.append(f"{part} - {study.kind} report")
    lines.append("")

    material = f.material if f is not None else find(study.material or "")

    lines.append("What was tested")
    lines.append("-" * len("What was tested"))
    for d in faces:
        label = d.get("words") or d.get("label") or "a face"
        line = f"- {label}"
        centre = d.get("centre_mm")
        if isinstance(centre, (list, tuple)) and len(centre) == 3:
            line += f", centre {centre[0]:g}, {centre[1]:g}, {centre[2]:g} mm"
        if d.get("area_mm2"):
            if "mm²" not in line:  # the face's own words usually give the area already
                line += f", area {d['area_mm2']:.0f} mm²"
        lines.append(line)
    held = f.held if f is not None else held_words(study.supports)
    loads = f.loaded if f is not None else "; ".join(loaded_words(load) for load in study.loads)
    if held:
        lines.append(f"Held: {held}")
    if loads:
        lines.append(f"Loads: {loads}")
    if material is not None:
        lines.append(f"Material: {material.name} (E {say_number(material.e_mpa)} MPa, "
                     f"Poisson {material.nu:g}, density {say_number(material.density_kg_m3)} kg/m³, "
                     f"strength {say_number(material.strength_mpa)} MPa {material.strength_kind}, "
                     f"softens at {say_number(material.soft_c)} °C: {material.soft_kind})")
        lines.append(f"Source: {material.source}")
    lines.append("")

    lines.append("Assumptions")
    lines.append("-" * len("Assumptions"))
    lines.append("- assuming solid isotropic material")
    lines.append("- including its own weight" if study.gravity else "- ignoring its own weight")
    if study.kind == "heat":
        lines.append(f"- air film: still air {FILM_STILL_W_M2K:g} W/m²K, fan {FILM_FAN_W_M2K:g} W/m²K "
                     f"({FILM_SOURCE})")
        lines.append(f"- air: {study.air} at {say_number(study.air_c)} °C")
    if material is not None and material.printed:
        lines.append(f"- {KNOCK_DOWN}")
        lines.append("- real prints are weaker across layers and at low infill")
    lines.append("- first mesh: the smaller of a twentieth of the part's diagonal and half the smaller of its "
                 "thinnest bounding-box side and its smallest hole diameter, but never under 0.2 mm; each next run "
                 "is 0.7 times the mesh size; settled means the error left, estimated as the change between two runs "
                 "over (r² - 1) with r the cube root of their node ratio, is under 5 %; a run counts only when its "
                 "nodes grew at least 1.3 times (a size that meshes the same is counted, not solved, and shrunk "
                 "again)")
    for load in study.loads:
        if (load.force_n is not None or load.pressure_mpa is not None) and not load.direction_said:
            lines.append("- the load direction wasn't said, so it presses into the face")
    last = outcome.last or {}
    if last.get("fused") and last.get("body") == "largest":
        lines.append(f"- only the largest group of touching bodies ({last['fused']} of its "
                     f"{last.get('bodies_total') or 'several'}) was tested, joined as one, as asked; the others were "
                     f"left out")
    elif last.get("fused"):
        lines.append(f"- the STEP held {last['fused']} bodies that touch; they were joined and tested as one")
    elif last.get("body") == "largest":
        lines.append(f"- only the largest of its {last.get('bodies_total') or 'several'} bodies was tested, as asked; "
                     f"the others were left out")
    lines.append("")

    heading = ("Mesh convergence" if f is not None
               else "Mesh runs (these values did not settle and are not a result)")
    lines.append(heading)
    lines.append("-" * len(heading))
    zoned = (f.kind == "strength" and f.artefact) if f is not None else (study.kind == "strength" and outcome.artefact)
    extras = _extra_values(study.kind, outcome.runs)  # the other values the study settles on: (header, label, getter)
    head = ("mesh mm | nodes | raw peak MPa | zone away from the edge MPa" if zoned
            else f"mesh mm | nodes | {TABLE_VALUE.get(study.kind, 'value')}")
    lines.append(head + "".join(f" | {h}" for h, _, _ in extras))
    if outcome.runs:
        for r in outcome.runs:
            if zoned:
                zone = f"{r.zone:.4g}" if r.zone is not None else "-"
                row = f"{r.mesh_mm:.1f} | {r.nodes} | {r.value:.4g} | {zone}"
            else:
                row = f"{r.mesh_mm:.1f} | {r.nodes} | {r.value:.4g}"
            for _, _, get in extras:
                v = get(r)
                row += f" | {v:.4g}" if v is not None else " | -"
            lines.append(row)
        if zoned and f is None and (outcome.last or {}).get("zone_empty"):
            lines.append("The raw peak keeps rising at a sharp edge as the mesh gets finer; the zone value is the "
                         "one that has to settle, and the last run had no node where it is measured.")
        elif zoned and f is None:
            lines.append("The raw peak keeps rising at a sharp edge as the mesh gets finer; the zone value is the "
                         "one that has to settle, and it did not.")
        elif zoned:
            lines.append("The raw peak keeps rising at a sharp edge as the mesh gets finer; the answer below is "
                         f"the zone value, from {_basis(f.artefact_edge, f.band_mm)}.")
        if f is None or not outcome.ok:
            lines.extend(_held_back(study.kind, outcome.runs, extras, zoned))
    else:
        lines.append("(no run finished)")
    lines.append("")

    lines.append("Result")
    lines.append("-" * len("Result"))
    if f is None:
        lines.append(failure_text or "No result.")
    else:
        lines.append(spoken(f))
        sf = safety_factor(f)
        if sf is not None:
            lines.append(f"Safety factor: {factor_line(sf)}")
        if f.frequencies_hz:
            lines.append("Natural frequencies: "
                         + ", ".join(f"{say_number(h)} Hz ({say_rpm(h)} rpm)" for h in f.frequencies_hz))
        if f.growth_mm is not None:
            if f.growth_axis:
                lines.append(f"Thermal growth: {say_number(f.growth_mm)} mm along {f.growth_axis}")
            else:
                lines.append(f"Thermal growth: {say_number(f.growth_mm)} mm")
        lines.append(f"Final mesh: {say_number(f.mesh_mm)} mm")
    lines.append("")

    if f is not None and f.artefact:
        lines.append("Artefact notes")
        lines.append("-" * len("Artefact notes"))
        lines.append(f"{artefact_note(f.artefact_edge)}. The safety factor is from "
                     f"{_basis(f.artefact_edge, f.band_mm)}.")
        lines.append("")

    lines.append("FreeCAD")
    lines.append("-" * len("FreeCAD"))
    lines.append(f"FreeCAD {version}")
    if validated == version:
        lines.append("The setup was validated on this version.")
    elif validated is not None:
        lines.append(f"The setup wasn't re-validated on FreeCAD {version} (validated on {validated}).")
    else:
        lines.append(f"The setup wasn't re-validated on FreeCAD {version} (never validated).")
    lines.append("")

    lines.append("Picture")
    lines.append("-" * len("Picture"))
    lines.append(f"Picture: {picture}" if picture else "No picture was drawn.")
    lines.append("")

    return "\n".join(lines).rstrip("\n") + "\n"
