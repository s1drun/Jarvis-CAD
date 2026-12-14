"""SolidWorks' own type libraries, read once and cached: every interface's members with their parameters, and every
sw... constant. The cad_api gate checks a call against these before SolidWorks sees it.

Checked live 2026-12-09 (SolidWorks 2026): sldworks.tlb has 496 dispatch interfaces (IModelDoc2 has 804 members),
loads in well under a second; parameter flags say in (1) and out (2). Most SolidWorks objects can't name their own
interface (IDispatch.GetTypeInfo raises "Invalid index"; an IBody2 can), but QueryInterface with an interface's IID
answers in about 20 ms, so an object is asked about a few common interfaces only when a call is made on it."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from jarvis.cad.geometry import CadError

log = logging.getLogger(__name__)

_SW = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS")
DEFAULT_PATHS = [_SW / "sldworks.tlb", _SW / "swconst.tlb"]

VT_DISPATCH, VT_I4, VT_ARRAY, VT_BYREF = 9, 3, 0x2000, 0x4000
_VT_PTR, _VT_SAFEARRAY, _VT_USERDEFINED, _VT_VOID, _VT_HRESULT = 26, 27, 29, 24, 25
_TKIND_ENUM, _TKIND_DISPATCH = 0, 4
_INVOKE = {1: "method", 2: "get", 4: "put", 8: "put"}
_PARAM_OUT = 2

# Interfaces an object of unknown kind is asked about, most likely first.
COMMON = ("ISldWorks", "IFeature", "IFace2", "IEdge", "IBody2", "ISketch", "ISketchSegment", "ISketchPoint", "IVertex",
          "IRefPlane", "IRefAxis", "ISketchText", "IDimension", "IDisplayDimension", "IAnnotation")


@dataclass(frozen=True)
class Member:
    name: str
    kind: str  # "method", "get" or "put"
    params: tuple[str, ...]
    types: tuple[int, ...]  # VT codes, VT_BYREF / VT_ARRAY included; an interface pointer is VT_DISPATCH
    out: tuple[bool, ...]
    optional: int  # how many of the last parameters may be left out
    returns: str = ""  # "" nothing (a void), "value", "object" (of no declared interface), or an interface name


def returns_interface(returns: str) -> bool:
    return returns not in ("", "value", "object")


class TypeInfo:
    """The type libraries' contents: {"interfaces": {name: {member: [kind, params, types, out, optional,
    returns]}}, "constants": {name: value}, "iids": {interface: "{...}"}}."""

    def __init__(self, data: dict) -> None:
        self._data = data
        self._members: dict[str, dict[str, Member]] = {}
        self._by_iid = {iid: name for name, iid in data.get("iids", {}).items()}

    def interfaces(self) -> list[str]:
        return sorted(self._data.get("interfaces", {}))

    def members(self, interface: str) -> dict[str, Member]:
        if interface not in self._members:
            raw = self._data.get("interfaces", {}).get(interface, {})
            self._members[interface] = {n: Member(n, v[0], tuple(v[1]), tuple(v[2]), tuple(v[3]), int(v[4]),
                                                  v[5] if len(v) > 5 else "") for n, v in raw.items()}
        return self._members[interface]

    def find(self, member: str) -> list[Member]:
        """Every interface's member of that name (for an object whose interface isn't known)."""
        return [self.members(i)[member] for i in self.interfaces() if member in self._data["interfaces"][i]]

    def all_member_names(self) -> list[str]:
        return sorted({n for i in self._data.get("interfaces", {}).values() for n in i})

    def constants(self) -> dict[str, int]:
        return self._data.get("constants", {})

    def iid(self, interface: str) -> str | None:
        return self._data.get("iids", {}).get(interface)

    def interface_of_iid(self, iid: str) -> str | None:
        return self._by_iid.get(iid)


def vt(typedesc: Any) -> int:
    """A COM TYPEDESC as pywin32 gives it (an int, or (VT_PTR | VT_SAFEARRAY | VT_USERDEFINED, inner)) as one VT
    code: a pointer to an interface is VT_DISPATCH, any other pointer is VT_BYREF, an array VT_ARRAY, and a bare
    user-defined type (an enumeration) a long."""
    if isinstance(typedesc, int):
        return typedesc
    kind, inner = typedesc[0], typedesc[1] if len(typedesc) > 1 else None
    if kind == _VT_PTR:
        if isinstance(inner, tuple) and inner[0] == _VT_USERDEFINED:
            return VT_DISPATCH
        return VT_BYREF | vt(inner)
    if kind == _VT_SAFEARRAY:
        return VT_ARRAY | vt(inner)
    if kind == _VT_USERDEFINED:
        return VT_I4
    return int(kind)


def _returns(ti: Any, rettype: Any) -> str:
    t = rettype[0]  # an ELEMDESC: (typedesc, flags, default)
    if isinstance(t, tuple) and t[0] == _VT_PTR and isinstance(t[1], tuple) and t[1][0] == _VT_USERDEFINED:
        try:
            return str(ti.GetRefTypeInfo(t[1][1]).GetDocumentation(-1)[0])
        except Exception:  # noqa: BLE001 - an interface from another library: still an object
            return "object"
    code = vt(t)
    if code in (_VT_VOID, _VT_HRESULT):
        return ""
    if code in (VT_DISPATCH, 12, 13):  # IDispatch, VARIANT, IUnknown: may well be an object
        return "object"
    return "value"


def read(paths: list[Path]) -> dict:
    """Read the type libraries with pythoncom.LoadTypeLib: dispatch interfaces' members, and enumerations'
    constants."""
    import pythoncom  # type: ignore[import-not-found]
    from jarvis.cad.solidworks import ensure_com
    ensure_com()
    interfaces: dict[str, dict[str, list]] = {}
    constants: dict[str, int] = {}
    iids: dict[str, str] = {}
    for path in paths:
        lib = pythoncom.LoadTypeLib(str(path))
        for i in range(lib.GetTypeInfoCount()):
            kind = lib.GetTypeInfoType(i)
            if kind not in (_TKIND_ENUM, _TKIND_DISPATCH):
                continue
            name = str(lib.GetDocumentation(i)[0])
            ti = lib.GetTypeInfo(i)
            attr = ti.GetTypeAttr()
            if kind == _TKIND_ENUM:
                for j in range(attr.cVars):
                    vd = ti.GetVarDesc(j)
                    constants[str(ti.GetNames(vd.memid)[0])] = int(vd.value)
                continue
            iids[name] = str(attr.iid)
            members = interfaces.setdefault(name, {})
            for j in range(attr.cFuncs):
                fd = ti.GetFuncDesc(j)
                names = [str(n) for n in ti.GetNames(fd.memid)]
                kind_name = _INVOKE.get(fd.invkind, "method")
                if names[0] in members and kind_name == "put":
                    continue  # a property's get is what the gate reads; its put shares the name
                params = names[1:] + [f"Value{k}" for k in range(len(fd.args) - len(names) + 1)]
                members[names[0]] = [kind_name, params[:len(fd.args)], [vt(a[0]) for a in fd.args],
                                     [bool(a[1] & _PARAM_OUT) for a in fd.args], int(fd.cParamsOpt),
                                     _returns(ti, fd.rettype)]
    return {"interfaces": interfaces, "constants": constants, "iids": iids}


def _key(paths: list[Path]) -> list:
    return [[str(p), p.stat().st_size, p.stat().st_mtime_ns] for p in paths]


def load(tlb_paths: list[Path], cache: Path, read: Callable[[list[Path]], dict] = read) -> TypeInfo:
    """The type libraries' contents, from `cache` while the files are the same size and age, else read again."""
    paths = [Path(p) for p in tlb_paths]
    missing = [p.name for p in paths if not p.is_file()]
    if missing:
        raise CadError(f"I can't find SolidWorks' type library ({', '.join(missing)}), sir; is SolidWorks "
                       f"installed?")
    key = _key(paths)
    try:
        data = json.loads(Path(cache).read_text(encoding="utf-8"))
        if data.get("key") == key:
            return TypeInfo(data)
    except (OSError, ValueError):
        pass
    data = dict(read(paths))
    data["key"] = key
    try:
        Path(cache).parent.mkdir(parents=True, exist_ok=True)
        Path(cache).write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        log.warning("couldn't write the SolidWorks API cache %s", cache)
    return TypeInfo(data)


def interface_finder(types: TypeInfo, candidates: tuple[str, ...] = COMMON) -> Callable[[Any], str]:
    """interface_of(obj) for live COM objects: the type info's IID when the object gives one, else the first of
    `candidates` it answers QueryInterface for, else "" (unknown)."""
    import pythoncom  # type: ignore[import-not-found]

    def interface_of(obj: Any) -> str:
        from jarvis.cad.solidworks import ensure_com
        ensure_com()
        ole = getattr(obj, "_oleobj_", None)
        if ole is None:
            return ""
        try:
            name = types.interface_of_iid(str(ole.GetTypeInfo().GetTypeAttr().iid))
            if name:
                return name
        except Exception:  # noqa: BLE001 - most SolidWorks objects can't say (live: "Invalid index")
            pass
        for name in candidates:
            iid = types.iid(name)
            if not iid:
                continue
            try:
                ole.QueryInterface(pythoncom.MakeIID(iid), pythoncom.IID_IDispatch)
                return name
            except Exception:  # noqa: BLE001 - not that one
                continue
        return ""
    return interface_of
