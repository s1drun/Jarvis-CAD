"""Which faces a study means: face words, the two frames a part can be in, and holes by diameter.

Imported by Jarvis and, next to fc_job.py, inside FreeCAD's own Python: the standard library and jarvis.cad.geometry
only. Faces are FaceInfo (metres). The words and every `near` / direction a user or model gives are in the
SolidWorks frame (Y up); a part's own faces may be in the CadQuery frame (Z up), so `in_sw` maps them first."""

from __future__ import annotations

import dataclasses
import re

from jarvis.cad import geometry
from jarvis.cad.geometry import Box, CadError, FaceInfo, Vec

FRAMES = ("sw", "cq")
# Which frame a part's own coordinates are in, by where its STEP came from (user 2026-12-17: "top as built").
FRAME_OF_SOURCE: dict[str, str] = {"solidworks": "sw", "cad_script": "cq"}

# In the SolidWorks frame. "into" and "out" are resolved against a face's normal by fc_job.
DIRECTION_VECTORS: dict[str, Vec] = {
    "down": (0.0, -1.0, 0.0), "up": (0.0, 1.0, 0.0), "left": (-1.0, 0.0, 0.0), "right": (1.0, 0.0, 0.0),
    "forward": (0.0, 0.0, 1.0), "back": (0.0, 0.0, -1.0),
}

WHICH_FACE = "Which face, sir: top, bottom, front, back, left, right, or a hole by its size?"
_FACE_WORD_DROP = r"\b(?:the|face|surface|side)\b"  # what geometry.pick_face ignores around a face word
_MM2 = 1e6  # m² -> mm²


def _check(frame: str) -> None:
    if frame not in FRAMES:
        raise ValueError(f"unknown frame {frame!r}")


def to_sw(v: Vec, frame: str) -> Vec:
    """A vector or point from the part's frame into the SolidWorks frame: `cq` (Z up) -> (x, z, -y)."""
    _check(frame)
    x, y, z = v
    return (x, z, -y) if frame == "cq" else (x, y, z)


def from_sw(v: Vec, frame: str) -> Vec:
    """The inverse of to_sw: `cq` -> (x, -z, y)."""
    _check(frame)
    x, y, z = v
    return (x, -z, y) if frame == "cq" else (x, y, z)


def box_to_sw(box: Box, frame: str) -> Box:
    a, b = to_sw(box[0], frame), to_sw(box[1], frame)
    return (tuple(min(a[i], b[i]) for i in range(3)), tuple(max(a[i], b[i]) for i in range(3)))  # type: ignore


def in_sw(face: FaceInfo, frame: str) -> FaceInfo:
    """The face with normal, box and cylinder axis and origin in the SolidWorks frame; same handle."""
    _check(frame)
    if frame == "sw":
        return face
    lo, hi = box_to_sw((face.box_min, face.box_max), frame)
    return dataclasses.replace(
        face,
        normal=None if face.normal is None else to_sw(face.normal, frame),
        box_min=lo, box_max=hi,
        cyl_origin=None if face.cyl_origin is None else to_sw(face.cyl_origin, frame),
        cyl_axis=None if face.cyl_axis is None else to_sw(face.cyl_axis, frame))


def _face_word(word: str) -> str:
    key = re.sub(_FACE_WORD_DROP, "", str(word).lower()).strip()
    if key not in geometry.FACE_DIRS:
        raise CadError(f"I can pick the {geometry.FACE_SELECTORS} face, sir; I can't pick a face by any other "
                       f"description.")
    return key


class NoFace(CadError):
    """A face word that names no flat face on the part: `word`, and `have`, the face words the part does have."""

    def __init__(self, word: str, have: list[str]):
        super().__init__(f"There is no flat {word} face, sir.")
        self.word, self.have = word, have


def flat_words(faces: list[FaceInfo], frame: str) -> list[str]:
    """The face words (top, bottom, front, back, right, left) some flat face of the part looks towards."""
    _check(frame)
    mapped = [in_sw(f, frame) for f in faces]
    return [w for w, (axis, sign) in geometry.FACE_DIRS.items()
            if any(f.planar and f.normal is not None and f.normal[axis] * sign > 1 - 1e-6 for f in mapped)]


_OPPOSITE = {"top": "bottom", "bottom": "top", "front": "back", "back": "front", "right": "left", "left": "right"}
_ROLE_ASK = {"held": "Which is held", "loaded": "which gets the load"}


def _words_text(words: list[str], joiner: str) -> str:
    texts = [f"the {w}" for w in words]
    return texts[0] if len(texts) == 1 else ", ".join(texts[:-1]) + f" {joiner} " + texts[-1]


def no_face_text(part: str, missing: list[str], have: list[str], roles: list[str]) -> str:
    """The question for face words that name no face: what is missing, the flat faces the part does have, and what
    is asked (`roles`: "held" and/or "loaded", in the order they were asked for)."""
    name = str(part).replace("_", " ")
    lack = " or ".join(dict.fromkeys(missing))
    if not have:
        has = "it has no flat faces I can name"
    elif len(have) == 2 and _OPPOSITE[have[0]] == have[1]:
        has = f"its flat ends are {_words_text(have, 'and')}"
    else:
        has = f"its flat faces are {_words_text(have, 'and')}"
    asks = [_ROLE_ASK[r] for r in dict.fromkeys(roles) if r in _ROLE_ASK]
    tail = ", and ".join(asks) + "?" if asks else "Which one do you mean?"
    tail = tail[0].upper() + tail[1:]
    return f"The {name} has no {lack} face, sir; {has}. {tail}"


def _sizes_text(sizes: list[float]) -> str:
    texts = [f"{s:g}" for s in sizes]
    return texts[0] if len(texts) == 1 else ", ".join(texts[:-1]) + " and " + texts[-1]


def _hole_sizes(faces: list[FaceInfo]) -> list[float]:
    return sorted({round(2000 * f.cyl_radius, 2) for f in faces if f.cyl_origin is not None and f.cyl_inward
                   and f.cyl_span_deg >= 170})


def pick_faces(faces: list[FaceInfo], box: Box, spec: dict, frame: str) -> list[FaceInfo]:
    """The faces `spec` means ({"face": word|None, "near": [x, y, z] mm|None, "hole_d": mm|None}, SolidWorks
    frame), as the original FaceInfo objects. A hole size picks every hole of it (narrowed to those along a given
    face word's normal); otherwise the face word picks one face, `near` deciding between equals. Raises CadError
    worded as a question or a sentence."""
    _check(frame)
    word, near, hole_d = spec.get("face"), spec.get("near"), spec.get("hole_d")
    if not word and hole_d is None:
        raise CadError(WHICH_FACE)
    mapped = [in_sw(f, frame) for f in faces]
    if hole_d is not None:
        found = geometry.hole_faces(mapped, box_to_sw(box, frame), float(hole_d))
        if not found:
            sizes = _hole_sizes(mapped)
            have = f"the holes are {_sizes_text(sizes)} mm" if sizes else "the part has no round holes"
            raise CadError(f"There is no round hole of {float(hole_d):g} mm, sir; {have}.")
        if word:
            key = _face_word(word)
            axis, _ = geometry.FACE_DIRS[key]
            found = [m for m in found if abs(m.cyl_axis[axis]) > 1 - 1e-6]  # type: ignore[index]
            if not found:
                raise CadError(f"There is no round hole of {float(hole_d):g} mm in the {key} face, sir.")
        chosen = found
    else:
        key = _face_word(word)
        have = flat_words(faces, frame)
        if key not in have:
            raise NoFace(key, have)
        point = None if near is None else tuple(float(c) / 1000 for c in near)
        chosen = [geometry.pick_face(mapped, box_to_sw(box, frame), str(word), point)]  # type: ignore[arg-type]
    by_id = {id(m): f for m, f in zip(mapped, faces)}
    return [by_id[id(m)] for m in chosen]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def describe(faces: list[FaceInfo], frame: str) -> str:
    """'the top face (60 × 40 mm, 2400 mm²)' for a flat face, '2 holes of 5 mm' for holes; several kinds joined
    with ' and '. A hole split in two half faces counts once."""
    _check(frame)
    words = {(axis, sign): w for w, (axis, sign) in geometry.FACE_DIRS.items()}
    parts: list[str] = []
    holes: dict[float, set] = {}
    for f in (in_sw(f, frame) for f in faces):
        if f.planar and f.normal is not None:
            axis = max(range(3), key=lambda i: abs(f.normal[i]))
            word = words.get((axis, 1.0 if f.normal[axis] > 0 else -1.0)) if abs(f.normal[axis]) > 1 - 1e-6 else None
            spans = sorted((round((f.box_max[i] - f.box_min[i]) * 1000, 1) for i in range(3) if i != axis),
                           reverse=True)
            area = f.area * _MM2 if f.area > 0 else spans[0] * spans[1]
            size = f"{spans[0]:g} × {spans[1]:g} mm, {area:.0f} mm²"
            parts.append(f"the {word} face ({size})" if word else f"a slanted face ({size})")
        elif f.cyl_origin is not None and f.cyl_inward and f.cyl_span_deg >= 170 and f.cyl_axis is not None:
            ax, o = f.cyl_axis, f.cyl_origin
            along = sum(o[i] * ax[i] for i in range(3))
            spot = tuple(round((o[i] - ax[i] * along) * 1000, 2) for i in range(3))
            holes.setdefault(round(2000 * f.cyl_radius, 2), set()).add(spot)
        else:
            parts.append("a curved face")
    parts += [f"{_count(len(spots), 'hole')} of {d:g} mm" for d, spots in sorted(holes.items())]
    return " and ".join(parts)
