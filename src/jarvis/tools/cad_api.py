"""The cad_api tool: a batch of raw SolidWorks API calls on the active part, through the gate (jarvis.cad.api_gate),
all or nothing. What a clean batch makes counts as Jarvis's like a cad_build step; a failed batch is undone back
to the feature list it started from, and the user's own features are never touched."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Callable

from jarvis.cad.api_gate import Gate, StepFailed
from jarvis.cad.geometry import CadError
from jarvis.cad.typelib import TypeInfo
from jarvis.tools.outcome import Changed

if TYPE_CHECKING:
    from jarvis.tools.cad import Cad

log = logging.getLogger(__name__)

_VALUES_SHOWN = 8


def _show(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, list):
        return "[" + ", ".join(_show(v) for v in value[:12]) + (", ..." if len(value) > 12 else "") + "]"
    return str(value)


class CadApi:
    def __init__(self, cad: "Cad", types: Callable[[], TypeInfo], interface_of: Callable[[Any], str] | None) -> None:
        self._cad = cad
        self._types = types
        self._interface_of = interface_of
        self._loaded: TypeInfo | None = None

    def _type_info(self) -> TypeInfo:
        if self._loaded is None:
            self._loaded = self._types()
        return self._loaded

    def run(self, app, a: dict) -> str:
        from jarvis.tools.cad import _near  # here: cad imports this module
        calls = a.get("calls")
        if not isinstance(calls, list) or not calls or not all(isinstance(c, dict) for c in calls):
            raise CadError("I need the calls as a list of steps, sir: each with on and method (or get), or a "
                           "select.")
        part = app.active_doc()
        if part.kind != "part":
            raise CadError(f"The open document is a{'n' if part.kind[0] in 'ae' else ''} {part.kind}, sir; "
                           f"SolidWorks commands only run in a part.")
        types = self._type_info()
        interface_of = self._interface_of
        if interface_of is None:
            from jarvis.cad.typelib import interface_finder
            interface_of = self._interface_of = interface_finder(types)
        self._cad._touched = []
        part.leave_sketch()
        before = part.feature_names()

        def pick(step: dict) -> None:
            try:
                mark = int(step.get("mark") or 0)
            except (TypeError, ValueError):
                raise CadError("a select's mark is a whole number, sir.") from None
            part.pick(str(step["select"]).strip(), bool(step.get("append")), mark, _near(step.get("near")))
        log.info("cad_api batch of %d on %s", len(calls), part.title)
        try:
            results = Gate(part.api_roots(), types, interface_of, pick, log,
                           tree=lambda: len(part.feature_names())).run(calls)
        except StepFailed as e:
            verb = "was refused" if e.refused else "failed"
            reason = str(e).rstrip(".")
            return f"Step {e.step} ({e.what}) {verb}: {reason}. {self._take_back(part, before, len(calls))}"
        except CadError:
            raise  # refused before anything ran: too many calls
        except Exception as e:  # noqa: BLE001 - whatever broke, the batch is taken back and said
            log.exception("cad_api batch broke")
            return f"The batch broke: {e}. {self._take_back(part, before, len(calls))}"
        after = part.feature_names()
        made = [n for n in after if n not in before]
        removed = [n for n in before if n not in after]
        bad = part.feature_errors(made) if made else []
        if bad:
            name, code = bad[0]
            return (f"After the last step, {name} has a rebuild error (code {code}). "
                    f"{self._take_back(part, before, len(calls))}")
        if made:
            self._cad._history.setdefault(part.title, []).append(("commands", made))
            self._cad._record(part, {"action": "cad_api", "calls": calls})
        changes = ([f"made {', '.join(made)}"] if made else []) + ([f"removed {', '.join(removed)}"] if removed else [])
        said = f"Done, sir: {'; '.join(changes)}." if changes else "Done, sir; nothing new in the tree."
        values = []
        for step, r in zip(calls, results):
            if "get" in step and r["value"] is not None:
                values.append(f"step {r['step']} = {_show(r['value'])}")
            if r["out"]:
                values.append(f"step {r['step']} out = {', '.join(_show(v) for v in r['out'])}")
        if values:
            said += " Values: " + "; ".join(values[:_VALUES_SHOWN]) + "."
        note, saved = self._cad._save_touched()
        said += note
        # made or removed something (partly, if the save then failed); else, as a read, nothing (O8)
        return Changed(said, partial=not saved) if changes else said

    @staticmethod
    def _undo_towards(part, before: list[str], most: int) -> None:
        """SolidWorks' undo, one step at a time, at most `most`, until the tree is `before`; an undo that takes one
        of the user's features is redone at once and ends it."""
        for _ in range(most):
            if part.feature_names() == before:
                return
            missing = set(before) - set(part.feature_names())
            part.undo_once()
            if (set(before) - set(part.feature_names())) - missing:
                part.redo_once()  # it went past the batch: the user's feature comes straight back
                return

    @classmethod
    def _take_back(cls, part, before: list[str], most: int) -> str:
        """Put the feature tree back to `before`. An open sketch is closed first (live: SolidWorks won't delete the
        sketch being edited). The batch's new features are deleted by name: SolidWorks' EditUndo2 counts its
        internal steps (live, one sketch took three), so undo could reach the user's own. Undo, guarded, is used
        only for a user feature the batch removed, or when SolidWorks refuses a delete."""
        try:
            if part.feature_names() == before:
                return "Nothing was changed, sir."
        except Exception:  # noqa: BLE001
            log.exception("cad_api: couldn't read the tree to take the batch back")
            return "I couldn't check what is left of it, sir."
        for step in ("close", "restore", "delete", "undo"):
            try:
                now = part.feature_names()
                extra = [n for n in now if n not in before]
                if step == "close":
                    part.leave_sketch()
                elif step == "restore" and set(before) - set(now):
                    cls._undo_towards(part, before, most)
                elif step == "delete" and extra:
                    part.delete_features(extra)
                elif step == "undo" and extra:
                    cls._undo_towards(part, before, most)
            except Exception:  # noqa: BLE001 - go on to the next way, then say what is left
                log.exception("cad_api: taking the batch back (%s) failed", step)
        try:
            now = part.feature_names()
        except Exception:  # noqa: BLE001
            log.exception("cad_api: couldn't read the tree after taking the batch back")
            return "I couldn't check what is left of it, sir."
        left = [n for n in now if n not in before]
        gone = [n for n in before if n not in now]
        if not left and not gone:
            return "I undid this batch, sir."
        log.warning("cad_api: taking back left %s and lost %s", left, gone)
        parts = ([f"{', '.join(left)} {'is' if len(left) == 1 else 'are'} still there"] if left else []) + (
            [f"{', '.join(gone)} {'is' if len(gone) == 1 else 'are'} gone"] if gone else [])
        return f"I couldn't undo all of it, sir: {' and '.join(parts)}."
