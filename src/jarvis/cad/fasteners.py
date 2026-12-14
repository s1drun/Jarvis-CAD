"""Metric threads: the sizes I know, and what to say about threads too small to print well."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis.cad.geometry import CadError, FaceInfo, Vec, _TAP_DRILL

# Coarse pitches in millimetres (ISO 261), keyed by nominal diameter.
COARSE_PITCH: dict[str, float] = {"M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "M5": 0.8, "M6": 1.0,
                                  "M8": 1.25, "M10": 1.5, "M12": 1.75, "M14": 2.0, "M16": 2.0, "M20": 2.5,
                                  "M24": 3.0}
PRINT_MIN_MM = 6.0  # below this a printed thread comes out too rough to be worth its salt

_SIZES_TEXT = ("I know metric threads from M2 to M24, sir: M2, M2.5, M3, M4, M5, M6, M8, M10, M12, M14, M16, M20 "
               "and M24.")
_SIZE_RE = re.compile(r"m(\d+(?:\.\d+)?)(?:[x×](\d+(?:\.\d+)?))?", re.IGNORECASE)
_STANDARD_WITHIN_MM = 0.2  # a diameter this far from a standard one is taken as that standard size


@dataclass(frozen=True)
class ThreadSize:
    name: str        # "M8", or "M8x1" when the pitch isn't the coarse one
    diameter: float  # mm
    pitch: float     # mm


def _fmt(x: float) -> str:
    """A number with no trailing '.0': 8.0 is '8', 1.25 is '1.25'."""
    return f"{x:g}"


def _bad_pitch() -> CadError:
    return CadError("The thread pitch has to be more than zero, sir.")


def thread_size(size: str | None = None, diameter: float | None = None,
                pitch: float | None = None) -> ThreadSize:
    """The thread `size` ("M8", "m8 x 1", "M 10 × 1.5"), or the standard size within 0.2 mm of `diameter`."""
    if size is None and diameter is None:
        raise CadError("Give me a thread size or a diameter, sir, like M8.")
    if pitch is not None and pitch <= 0:
        raise _bad_pitch()
    if size is not None:
        found = _SIZE_RE.fullmatch(re.sub(r"\s+", "", str(size)))
        if found is None:
            raise CadError(_SIZES_TEXT)
        key = "M" + _fmt(float(found.group(1)))
        if key not in COARSE_PITCH:
            raise CadError(_SIZES_TEXT)
        d = float(key[1:])
        if pitch is not None:
            p = pitch
        elif found.group(2) is not None:
            p = float(found.group(2))
            if p <= 0:
                raise _bad_pitch()
        else:
            p = COARSE_PITCH[key]
    else:
        d = float(diameter)
        key = next((name for name in COARSE_PITCH if abs(d - float(name[1:])) <= _STANDARD_WITHIN_MM), None)
        if key is None:
            if pitch is None:
                raise CadError(f"What pitch, sir? {_fmt(d)} mm isn't a standard metric size.")
            return ThreadSize(f"M{_fmt(d)}x{_fmt(pitch)}", d, pitch)
        d = float(key[1:])
        p = pitch if pitch is not None else COARSE_PITCH[key]
    name = key if abs(p - COARSE_PITCH[key]) <= 1e-12 else f"{key}x{_fmt(p)}"
    return ThreadSize(name, d, p)


def printed_thread_advice(t: ThreadSize, inside: bool) -> str | None:
    """What to say about a thread smaller than PRINT_MIN_MM, or None when it is big enough to print."""
    if t.diameter >= PRINT_MIN_MM:
        return None
    if not inside:
        return (f"A printed {t.name} thread comes out rough, sir: a metal {t.name} screw is far stronger. "
                f"Say thread it anyway and I'll model it.")
    tap = _TAP_DRILL.get("M" + _fmt(t.diameter))
    if tap is None:
        return (f"Printed {t.name} threads come out rough, sir: I'd make a hole for a heat-set insert instead. "
                f"Say thread it anyway and I'll model the thread.")
    return (f"Printed {t.name} threads come out rough, sir: I'd make a {_fmt(tap)} mm hole to tap by hand, or a "
            f"hole for a heat-set insert. Say thread it anyway and I'll model the thread.")


# --- where a thread goes ----------------------------------------------------------------------------------------------

def thread_fits(faces: list[FaceInfo], t: ThreadSize) -> list[tuple[FaceInfo, bool]]:
    """(face, inside) for every round face a thread of size `t` fits: a shank within 0.5 mm of its diameter
    (outside), or a hole from just under its minor diameter up to its nominal one (inside: tap-drill or minor size,
    the way a hole for a thread is modelled). Faces covering under half a circle (fillets) never fit."""
    out = []
    for f in faces:
        if f.cyl_axis is None or f.cyl_span_deg < 180:
            continue
        dia = f.cyl_radius * 2000
        if f.cyl_inward:
            if t.diameter - 1.3 * t.pitch - 0.2 <= dia <= t.diameter + 0.2:
                out.append((f, True))
        elif abs(dia - t.diameter) <= 0.5:
            out.append((f, False))
    return out


def _gap(f: FaceInfo, p: Vec) -> float:
    return sum((v - min(max(v, lo), hi)) ** 2 for v, lo, hi in zip(p, f.box_min, f.box_max))


def nearest_face(fits: list[tuple[FaceInfo, bool]], near: Vec) -> tuple[FaceInfo, bool]:
    """The fitting face whose box is nearest the model point `near` (metres)."""
    return min(fits, key=lambda fit: _gap(fit[0], near))


def thread_start(centres: list[Vec], axis: Vec, middle: Vec, near: Vec | None) -> int:
    """Which round edge a thread starts from (an index into `centres`, metres): the one nearest `near`, else the
    free end, the one farthest along the axis from the part's middle (a bolt's tip, not the head side); on a tie
    (a hole through a plate) the one further up the axis."""
    if near is not None:
        return min(range(len(centres)), key=lambda i: sum((a - b) ** 2 for a, b in zip(centres[i], near)))

    def along(i: int) -> float:
        return sum((c - m) * a for c, m, a in zip(centres[i], middle, axis))
    return max(range(len(centres)), key=lambda i: (round(abs(along(i)), 6), along(i)))


def along_axis(f: FaceInfo) -> float:
    """How long a round face is along its axis, metres."""
    if f.cyl_axis is None:
        return 0.0
    return abs(sum((hi - lo) * a for lo, hi, a in zip(f.box_min, f.box_max, f.cyl_axis)))


def solidworks_size(t: ThreadSize) -> str:
    """The size as SolidWorks' Metric Die and Metric Tap thread profiles name it (live 2026-12-09): 'M8x1.25',
    'M6x1.0'."""
    pitch = _fmt(t.pitch)
    return f"M{_fmt(t.diameter)}x{pitch if '.' in pitch else pitch + '.0'}"

