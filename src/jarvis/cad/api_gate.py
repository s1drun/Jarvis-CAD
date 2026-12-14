"""The gate in front of raw SolidWorks API calls (the cad_api tool): each step is checked against the type library
and the deny rules before SolidWorks sees it, its values are marshalled the way the API takes them, and what it
returns can be used by later steps as "$n" (1-based; "$n[k]" for item k of a list it returned).

A step is {on, method | get, args} or {select, append, mark, near}. `on` is one of the five roots of the active
document (doc, features, sketches, selection, extension) or "$n". Nothing here reaches ISldWorks itself."""

from __future__ import annotations

import fnmatch
import inspect
import logging
import re
from typing import Any, Callable

from jarvis.cad.api_rules import (DENIED_INTERFACES, closest, denied_name, is_creating, looks_like_path,
                                  path_param, to_api_value)
from jarvis.cad.geometry import CadError
from jarvis.cad.typelib import VT_ARRAY, VT_BYREF, VT_DISPATCH, VT_I4, Member, TypeInfo, returns_interface

log = logging.getLogger(__name__)

MAX_CALLS = 40
ROOTS: dict[str, tuple[str, ...]] = {"doc": ("IModelDoc2", "IPartDoc"), "features": ("IFeatureManager",),
                                     "sketches": ("ISketchManager",), "selection": ("ISelectionMgr",),
                                     "extension": ("IModelDocExtension",)}
_REF = re.compile(r"^\$(\d+)(?:\[(\d+)\])?$")
_VT_R8, _VT_BOOL, _VT_BSTR, _VT_VARIANT = 5, 11, 8, 12
_PLAIN = (str, int, float, bool, type(None))
_TOGGLES = ("insertsketch*", "insert3dsketch*")  # open or close a sketch: closing one adds nothing
_LOOKUPS = ("featureby*", "featurestatistics*", "featuremanager*")  # find a feature or read about them


class StepFailed(CadError):
    """Step `step` (1-based) failed or was refused (`refused`: by the gate, before SolidWorks saw it)."""

    def __init__(self, step: int, what: str, reason: str, refused: bool = False) -> None:
        super().__init__(reason)
        self.step, self.what, self.refused = step, what, refused


def _is_object(value: Any) -> bool:
    return not isinstance(value, (*_PLAIN, tuple, list))


def _plain(value: Any, returns: str = "") -> Any:
    """A value as the tool reports it: numbers, strings and lists as they are; an object only by its kind."""
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    if _is_object(value):
        return f"{returns} object" if returns_interface(returns) else "an object"
    return value


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return []


def _com_text(e: Exception) -> str:
    """A COM error's own words (pywintypes.com_error: (hresult, text, excepinfo, arg)), else the exception's."""
    args = getattr(e, "args", ())
    if len(args) >= 2 and isinstance(args[1], str):
        info = args[2] if len(args) > 2 else None
        if isinstance(info, tuple) and len(info) > 2 and info[2]:
            return f"{args[1]} {info[2]}"
        return args[1]
    return str(e) or type(e).__name__


class Gate:
    def __init__(self, doc_roots: dict[str, Any], types: TypeInfo, interface_of: Callable[[Any], str],
                 pick: Callable[[dict], None], log: logging.Logger = log,
                 tree: Callable[[], int] | None = None) -> None:
        """`tree`: how many features the part has; a creating call that returns nothing (a void, like InsertRib)
        has to add one, or it made nothing."""
        self._tree = tree
        self._roots = doc_roots
        self._types = types
        self._interface_of = interface_of
        self._pick = pick
        self._log = log

    # --- checks that need no SolidWorks: all of them run before the first call --------------------------------

    def _precheck(self, i: int, step: Any) -> None:
        if not isinstance(step, dict):
            raise StepFailed(i, "?", "each step needs on and method (or get), or select", True)
        if "select" in step:
            if not isinstance(step["select"], str) or not step["select"].strip():
                raise StepFailed(i, "select", "say what to select, like 'top face' or 'Sketch2'", True)
            return
        member = step.get("method") if step.get("method") is not None else step.get("get")
        if not isinstance(member, str) or not member.strip():
            raise StepFailed(i, "?", "each step needs a method or get (or a select)", True)
        on = str(step.get("on") or "")
        ref = _REF.match(on)
        if on not in self._roots and not ref:
            raise StepFailed(i, member, f"there is no {on or 'object named'}; on is doc, features, sketches, "
                                        f"selection, extension, or $n for what step n returned", True)
        if ref and not 1 <= int(ref.group(1)) < i:
            raise StepFailed(i, member, f"{on} isn't an earlier step's result", True)
        rule = denied_name(member)
        if rule:
            raise StepFailed(i, member, f"{member} isn't allowed (it matches {rule}: macros, saving, exporting, "
                                        f"settings, closing, add-ins, printing and files stay out of reach)", True)
        args = step.get("args") if step.get("args") is not None else []
        if not isinstance(args, list):
            raise StepFailed(i, member, "args must be a list", True)
        for s in _strings(args):
            if looks_like_path(s):
                raise StepFailed(i, member, f"the argument {s!r} looks like a file path, and files stay out of "
                                            f"reach", True)

    # --- running ----------------------------------------------------------------------------------------------

    def run(self, calls: list[dict]) -> list[dict]:
        if not isinstance(calls, list) or not calls:
            raise CadError("Give me the calls as a list of steps, sir.")
        if len(calls) > MAX_CALLS:
            raise CadError(f"That is more than {MAX_CALLS} calls, sir; split it into batches.")
        for i, step in enumerate(calls, 1):
            self._precheck(i, step)
        held: list[tuple[Any, tuple[str, ...] | None, str]] = []  # per step: value, its interfaces, returns
        results = []
        for i, step in enumerate(calls, 1):
            try:
                if "select" in step:
                    self._pick(step)
                    self._log.info("cad_api step %d: select %r", i, step.get("select"))
                    held.append((None, None, ""))
                    results.append({"step": i, "value": None, "out": []})
                    continue
                value, out, returns = self._call(i, step, held)
            except StepFailed:
                raise
            except Exception as e:  # noqa: BLE001 - any error is the step's failure, so the batch is taken back
                what = "select" if "select" in step else str(step.get("method") or step.get("get"))
                self._log.info("cad_api step %d: %s raised %r", i, what, e)
                reason = (str(e).removesuffix(" sir.").rstrip(", ") if isinstance(e, CadError) else _com_text(e))
                raise StepFailed(i, what, reason) from None
            held.append((value, (returns,) if returns_interface(returns) else None, returns))
            results.append({"step": i, "value": _plain(value, returns), "out": [_plain(v) for v in out]})
        return results

    def _target(self, i: int, step: dict, held: list) -> tuple[Any, tuple[str, ...]]:
        on = str(step["on"])
        if on in self._roots:
            return self._roots[on], ROOTS.get(on, ())
        ref = _REF.match(on)
        n, k = int(ref.group(1)), ref.group(2)
        value, ifaces, returns = held[n - 1]
        if k is not None:
            if not isinstance(value, (tuple, list)) or int(k) >= len(value):
                raise StepFailed(i, str(step.get("method") or step.get("get")), f"step {n} gave no item {k}")
            value, ifaces = value[int(k)], None
        if not _is_object(value):
            raise StepFailed(i, str(step.get("method") or step.get("get")), f"step {n} returned no object to call")
        if ifaces is None:
            found = self._interface_of(value)
            ifaces = (found,) if found else ()
            if k is None:
                held[n - 1] = (held[n - 1][0], ifaces, returns)
        app = next((f for f in ifaces if f in DENIED_INTERFACES), None)
        if app:
            raise StepFailed(i, str(step.get("method") or step.get("get")),
                             f"step {n} gave SolidWorks itself ({app}), which stays out of reach", True)
        return value, ifaces

    def _member(self, i: int, name: str, ifaces: tuple[str, ...], nargs: int) -> Member:
        if ifaces:
            union: dict[str, Member] = {}
            for iface in ifaces:
                union.update(self._types.members(iface))
            if name not in union:
                near = closest(name, list(union))
                raise StepFailed(i, name, f"{ifaces[-1]} has no {name}; the closest are "
                                          f"{', '.join(near) or 'none'}", True)
            candidates = [union[name]]
        else:  # an object that can't say what it is: the member has to exist somewhere, not only on SolidWorks itself
            owners = [f for f in self._types.interfaces() if name in self._types.members(f)]
            if owners and all(f in DENIED_INTERFACES for f in owners):
                raise StepFailed(i, name, f"{name} belongs to SolidWorks itself ({owners[0]}), which stays out of "
                                          f"reach", True)
            candidates = [self._types.members(f)[name] for f in owners if f not in DENIED_INTERFACES]
            if not candidates:
                near = closest(name, self._types.all_member_names())
                raise StepFailed(i, name, f"no SolidWorks object has {name}; the closest are "
                                          f"{', '.join(near) or 'none'}", True)
        for m in candidates:
            lo, hi = self._counts(m)
            if lo <= nargs <= hi:
                return m
        lo, hi = self._counts(candidates[0])
        takes = f"{hi}" if lo == hi else f"{lo} to {hi}"
        raise StepFailed(i, name, f"{name} takes {takes} argument{'s' if hi != 1 else ''}, not {nargs}", True)

    @staticmethod
    def _counts(m: Member) -> tuple[int, int]:
        ins = sum(1 for o in m.out if not o)
        return max(0, ins - m.optional), ins

    def _call(self, i: int, step: dict, held: list) -> tuple[Any, list, str]:
        name = str(step.get("method") if step.get("method") is not None else step.get("get"))
        args = list(step.get("args") or [])
        obj, ifaces = self._target(i, step, held)
        m = self._member(i, name, ifaces, len(args))
        rule = path_param(list(m.params))
        if rule:
            raise StepFailed(i, name, f"{name} takes a file or folder ({rule}), and files stay out of reach", True)
        full, outs = self._marshal(i, name, m, args, held)
        # a call that makes a feature has to add one to the tree, whatever it returns: live, InsertRib (void) on a
        # used sketch and FeatureRevolve2 as a thin surface (it returned a value) both quietly made nothing.
        # Sketch entities (Create*) and sketch toggles add no feature.
        low = name.lower()
        tree_checked = (m.kind == "method" and is_creating(name) and self._tree is not None
                        and not low.startswith("create")
                        and (not m.returns or low.startswith(("insert", "feature")))
                        and not any(fnmatch.fnmatchcase(low, t) for t in _TOGGLES + _LOOKUPS))
        count = self._tree() if tree_checked else 0
        try:
            if m.kind == "get" and not full:
                value = getattr(obj, name)  # a COM object is callable too: only a bound method is called
                value = value() if inspect.ismethod(value) else value
            else:
                if hasattr(obj, "_FlagAsMethod"):
                    obj._FlagAsMethod(name)
                value = getattr(obj, name)(*full)
        except Exception as e:  # noqa: BLE001 - SolidWorks' error becomes the step's reason
            self._log.info("cad_api step %d: %s raised %s", i, name, e)
            raise StepFailed(i, name, f"SolidWorks raised an error: {_com_text(e)}") from None
        self._log.info("cad_api step %d: %s -> %s", i, name, _plain(value, m.returns))
        lookup = any(fnmatch.fnmatchcase(low, t) for t in _TOGGLES + _LOOKUPS)
        if m.kind == "method" and m.returns and is_creating(name) and not lookup and (value is None or value is False):
            raise StepFailed(i, name, f"{name} made nothing")
        if tree_checked and self._tree() <= count:
            raise StepFailed(i, name, f"{name} made nothing")
        return value, [v.value for v in outs], m.returns

    def _marshal(self, i: int, name: str, m: Member, args: list, held: list) -> tuple[list, list]:
        """The call's full argument list (out-arguments slotted in where they go) and the out VARIANTs."""
        import pythoncom  # type: ignore[import-not-found]
        from win32com.client import VARIANT  # type: ignore[import-not-found]
        from jarvis.cad.solidworks import ensure_com
        ensure_com()
        given = iter(args)
        full, outs = [], []
        for t, out in zip(m.types, m.out):
            if out:
                base = t & ~VT_BYREF
                v = VARIANT(VT_BYREF | base, {_VT_BOOL: False, _VT_BSTR: ""}.get(base, None if base in (
                    VT_DISPATCH, _VT_VARIANT) else 0))
                full.append(v)
                outs.append(v)
                continue
            try:
                raw = next(given)
            except StopIteration:
                break  # the optional rest is left out
            full.append(self._value(i, name, raw, t, held, VARIANT, pythoncom))
        return full, outs

    def _value(self, i: int, name: str, raw: Any, t: int, held: list, VARIANT: Any, pythoncom: Any) -> Any:
        if isinstance(raw, str) and _REF.match(raw.strip()):
            ref = _REF.match(raw.strip())
            n, k = int(ref.group(1)), ref.group(2)
            if not 1 <= n < i:
                raise StepFailed(i, name, f"{raw} isn't an earlier step's result", True)
            value = held[n - 1][0]
            return value[int(k)] if k is not None and isinstance(value, (tuple, list)) else value
        try:
            value = to_api_value(raw, self._types.constants())
        except CadError as e:
            raise StepFailed(i, name, str(e).removesuffix(" sir.").rstrip(", "), True) from None
        base = t & ~VT_BYREF
        if value is None:
            return VARIANT(VT_DISPATCH, None) if base == VT_DISPATCH else pythoncom.Empty
        if isinstance(value, list):
            items = [held[int(_REF.match(v).group(1)) - 1][0] if isinstance(v, str) and _REF.match(v) else v
                     for v in value]
            if base & VT_ARRAY:
                kind = base & ~VT_ARRAY
            elif items and all(_is_object(v) for v in items):
                kind = VT_DISPATCH
            elif items and all(isinstance(v, str) for v in items):
                kind = _VT_BSTR
            else:
                kind = _VT_R8
            if kind == VT_I4:
                items = [int(v) for v in items]
            elif kind == _VT_R8:
                items = [float(v) for v in items]
            return VARIANT(VT_ARRAY | kind, items)
        return value
