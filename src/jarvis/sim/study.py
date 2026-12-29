"""What a test asks for, and the questions back.

parse_study turns the tool's arguments into a Study. Nothing missing is ever guessed: a support, a load, an amount or
a gap that was not given becomes an `Ask`, whose message is the question for the model to put to the user. The one
default is a force's direction (`into` the face), and the Load records that it was not said."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from jarvis.cad import geometry
from jarvis.sim.pick import DIRECTION_VECTORS  # noqa: F401  (the direction words' vectors live in pick)

KINDS = ("strength", "heat", "vibration", "buckling")
DIRECTIONS = ("down", "up", "left", "right", "forward", "back", "into", "out")

ASK_KIND = "Which test, sir: strength, heat, vibration or buckling?"
ASK_SUPPORT = ("Where is the part held, sir? Name the fixed face: top, bottom, front, back, left, right, "
               "or a hole by its size.")
ASK_LOAD = "What load does it carry, sir: how many newtons or what pressure, and on which face?"
ASK_HEAT = "What heats it, sir: a face held at a temperature, or a face putting in watts?"
ASK_GAP = "Which gap should I check, sir: how wide is it and on which face?"
ASK_AMOUNT = "How big is the load on {where}, sir?"
ASK_DIRECTION = ("Which way does the load on {where} push, sir: down, up, left, right, forward, back, into or out "
                 "of the face?")
ASK_WRONG_LOAD = ("For a {kind} test I need forces or pressures, sir; temperatures and watts go with a heat "
                  "test.")
ASK_NUMBER = "I need a positive number for {what}, sir."
ASK_ANY_NUMBER = "I need a number for {what}, sir."  # a temperature may be zero or below
ASK_AIR = "Is the air still or is there a fan, sir?"
ASK_NEAR = "I need a point as three numbers in millimetres for {what}, sir."
ASK_BODY = "Shall I test the biggest body alone, sir, or will you join them first?"
BODIES = ("largest",)  # which body of a STEP of several to test alone

_NOTHING = {"", "null", "none"}  # what the local model writes for "not given"
_FACE_WORD_DROP = r"\b(?:the|face|surface|side)\b"


class Ask(Exception):
    """A question back to the model: the message is the sentence to ask."""


@dataclass(frozen=True)
class FaceRef:
    face: str | None
    near: tuple[float, float, float] | None
    hole_d: float | None

    def spec(self) -> dict:
        return {"face": self.face, "near": None if self.near is None else list(self.near), "hole_d": self.hole_d}

    def words(self) -> str:
        if self.hole_d is not None:
            holes = f"the {self.hole_d:g} mm holes"
            return f"{holes} in the {self.face} face" if self.face else holes
        return f"the {self.face} face"


@dataclass(frozen=True)
class Load:
    where: FaceRef
    force_n: float | None = None
    direction: str = "into"
    direction_said: bool = False
    pressure_mpa: float | None = None
    temp_c: float | None = None
    heat_w: float | None = None


@dataclass(frozen=True)
class Study:
    kind: str
    part: str | None = None
    supports: tuple[FaceRef, ...] = ()
    loads: tuple[Load, ...] = ()
    material: str | None = None
    motor_rpm: float | None = None
    gap_mm: float | None = None
    gap_face: FaceRef | None = None
    air: str = "still"
    air_c: float = 20.0
    gravity: bool = False
    body: str | None = None  # "largest": of a STEP of several bodies that don't touch, test only the biggest


def _missing(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip().lower() in _NOTHING)


def _number(v, what: str, positive: bool = True) -> float:
    """A finite number (positive unless told otherwise) from a number or numeric text; else an Ask (one that says
    "positive" only when the number must be)."""
    question = (ASK_NUMBER if positive else ASK_ANY_NUMBER).format(what=what)
    try:
        if isinstance(v, bool):
            raise ValueError
        x = float(v.strip() if isinstance(v, str) else v)
    except (TypeError, ValueError):
        raise Ask(question) from None
    if not math.isfinite(x) or (positive and x <= 0):
        raise Ask(question)
    return x


def _text(v) -> str | None:
    return None if _missing(v) else str(v).strip()


def _items(v) -> list:
    if _missing(v):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _face_ref(item, question: str) -> FaceRef:
    """A FaceRef from {"face", "near", "hole_d"} (or a bare face word); `question` if it names nothing usable."""
    if isinstance(item, str):
        item = {"face": item}
    if not isinstance(item, dict):
        raise Ask(question)
    word = _text(item.get("face"))
    if word is not None:
        word = re.sub(_FACE_WORD_DROP, "", word.lower()).strip()
        if word not in geometry.FACE_DIRS:
            raise Ask(question)
    hole_d = None if _missing(item.get("hole_d")) else _number(item["hole_d"], "the hole size")
    if word is None and hole_d is None:
        raise Ask(question)
    near = None
    if not _missing(item.get("near")):
        raw = item["near"]
        if not isinstance(raw, (list, tuple)) or len(raw) != 3:
            raise Ask(ASK_NEAR.format(what="the point"))
        try:
            near = tuple(_number(c, "the point", positive=False) for c in raw)
        except Ask:
            raise Ask(ASK_NEAR.format(what="the point")) from None
    return FaceRef(word, near, hole_d)


def _load(item, kind: str) -> Load:
    where = _face_ref(item, ASK_LOAD if kind != "heat" else ASK_HEAT)
    get = item.get if isinstance(item, dict) else (lambda k: None)
    given = {k: get(k) for k in ("force_n", "pressure_mpa", "temp_c", "heat_w") if not _missing(get(k))}
    heat_kind = kind == "heat"
    if any((k in ("temp_c", "heat_w")) != heat_kind for k in given):
        raise Ask(ASK_WRONG_LOAD.format(kind=kind))
    amounts = {k: _number(v, {"force_n": "the force", "pressure_mpa": "the pressure", "temp_c": "the temperature",
                              "heat_w": "the heat power"}[k], positive=k != "temp_c") for k, v in given.items()}
    if len(amounts) != 1:  # none given, or two that could not both be meant
        raise Ask(ASK_AMOUNT.format(where=where.words()))
    direction, said = "into", False
    if not heat_kind and not _missing(get("direction")):
        direction = str(get("direction")).strip().lower()
        said = True
        if direction not in DIRECTIONS:
            raise Ask(ASK_DIRECTION.format(where=where.words()))
    return Load(where, direction=direction, direction_said=said, **amounts)


def parse_study(args: dict) -> Study:
    """The Study the arguments describe, or an Ask in the order kind, supports, loads, wrong load kind,
    amounts and directions, gap, numbers."""
    kind = _text(args.get("kind"))
    kind = kind.lower() if kind else None
    if kind not in KINDS:
        raise Ask(ASK_KIND)
    supports = tuple(_face_ref(s, ASK_SUPPORT) for s in _items(args.get("supports")))
    raw_loads = [] if kind == "vibration" else _items(args.get("loads"))
    if kind != "heat" and not supports:
        raise Ask(ASK_SUPPORT)
    if kind in ("strength", "buckling") and not raw_loads:
        raise Ask(ASK_LOAD)
    if kind == "heat" and not raw_loads:
        raise Ask(ASK_HEAT)
    loads = tuple(_load(item, kind) for item in raw_loads)

    gap_mm = gap_face = None
    if kind == "heat":
        has_mm, has_face = not _missing(args.get("gap_mm")), not _missing(args.get("gap_face"))
        if has_mm != has_face:
            raise Ask(ASK_GAP)
        if has_mm:
            gap_mm = _number(args["gap_mm"], "the gap width")
            gap_face = _face_ref(args["gap_face"], ASK_GAP)

    air = _text(args.get("air"))
    air = "still" if air is None else air.lower()
    if air not in ("still", "fan"):
        raise Ask(ASK_AIR)
    air_c = 20.0 if _missing(args.get("air_c")) else _number(args["air_c"], "the air temperature", positive=False)
    rpm = None if _missing(args.get("motor_rpm")) else _number(args["motor_rpm"], "the motor speed")
    body = _text(args.get("body"))
    body = body.lower() if body else None
    if body is not None and body not in BODIES:
        raise Ask(ASK_BODY)
    return Study(kind, part=_text(args.get("part")), supports=supports, loads=loads,
                 material=_text(args.get("material")), motor_rpm=rpm, gap_mm=gap_mm, gap_face=gap_face,
                 air=air, air_c=air_c, gravity=args.get("gravity") is True, body=body)


def analysis_of(kind: str, has_supports: bool) -> str:
    """The solver's analysis for a kind (a heat test is a thermal one; fc_job adds the coupling when it is held)."""
    try:
        return {"strength": "static", "buckling": "buckling", "vibration": "frequency",
                "heat": "thermomech"}[kind]
    except KeyError:
        raise ValueError(f"unknown kind {kind!r}") from None


def free_to_grow(study: Study) -> bool:
    """A heat test with nothing held: the part may expand freely."""
    return study.kind == "heat" and not study.supports
