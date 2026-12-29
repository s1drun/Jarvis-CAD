"""The SolidWorks adapter: every COM call Jarvis makes lives in this file, behind SwApp and SwPart.

Rules for everything below:
- Units. The SolidWorks API works in METRES and RADIANS, whatever units the document shows. SwPart takes and gives
  metres; the tools layer (jarvis.tools.cad) converts from the millimetres the owner speaks.
- Jarvis never launches SolidWorks (GetActiveObject only attaches to a running one) and never clicks or types in
  its window: it only calls the API.
- pywin32 is imported lazily in connect(); without it every tool answers PYWIN32_MISSING and Jarvis runs fine.
- Late-bound COM (win32com.client.GetActiveObject without a generated wrapper) hands back a bound method for a method and
  a plain value for a property, and which is which is easy to get wrong from memory. _val() accepts both, so a
  no-argument member (FirstFeature, GetTitle, Normal, ...) works either way.
- Checked against SolidWorks 2026 (34.2.1) on 2026-12-08: every build step, undo, status and export. The few
  "# VERIFY LIVE:" comments left mark what that session did not reach.
"""

from __future__ import annotations

import base64
import inspect
import io
import logging
import math
import os
import tempfile
import threading
import time
from typing import Any

from jarvis.cad.geometry import (Box, CadError, EdgeInfo, FaceInfo, Vec, _TAP_DRILL, edge_selector, pick_face,
                                 plane_axes, select_edges, to_sketch)
from jarvis.cad.fasteners import (COARSE_PITCH, ThreadSize, along_axis, solidworks_size,
                                  thread_size, thread_start)
from jarvis.cad.shapes import Arc, Axis, Circle, Ellipse, Line, Point, Prim, Spline

log = logging.getLogger(__name__)

PYWIN32_MISSING = "SolidWorks control needs the pywin32 package, sir: run setup again after installing it."
NOT_RUNNING = "SolidWorks isn't running, sir. Open it and I'll carry on."
BUSY = "SolidWorks is busy, sir. Close any open dialog and ask again."
AWAY = "SolidWorks can't be used while the PC is locked or its remote session is disconnected, sir."


_realpath = os.path.realpath  # patched in tests: the Store-Python redirect can't be made under the test temp folder


def real_path(path: str) -> str:
    """The path SolidWorks (or any program outside this Python) sees for `path`. The Microsoft Store Python redirects
    %LOCALAPPDATA%: Jarvis writes %LOCALAPPDATA%\\Jarvis\\cad_parts\\Boat\\Boat.step, the file really lives under
    %LOCALAPPDATA%\\Packages\\PythonSoftwareFoundation...\\LocalCache\\Local\\Jarvis, and SolidWorks given the plain path
    finds nothing (live 2026-12-20: "LoadFile4 ...Boat.step: 0.0 s, nothing"). realpath gives the real path only for
    something inside the data folder that exists, so a file not made yet (a save) is resolved from the nearest folder
    above it that exists, its own name kept. A path that doesn't resolve elsewhere is returned exactly as given."""
    if not path:
        return path
    head, rest = os.path.abspath(path), []
    while not os.path.exists(head):
        parent = os.path.dirname(head)
        if parent == head:
            return path
        rest.append(os.path.basename(head))
        head = parent
    real = _realpath(head)
    if os.path.normcase(os.path.normpath(real)) == os.path.normcase(head):
        return path
    return os.path.join(real, *reversed(rest))
UNREACHABLE = "I couldn't reach SolidWorks, sir."
NO_DOCUMENT = "SolidWorks is open with no document, sir."


class NoDocument(CadError):
    """SolidWorks is running with no document open (a build starts a new part itself)."""

# SolidWorks' document types (swDocumentTypes_e): 1 part, 2 assembly, 3 drawing.
_KINDS = {1: "part", 2: "assembly", 3: "drawing"}
# The end-condition numbers (swEndConditions_e): blind 0, through all 1, mid plane 6 (checked live).
_END_BLIND, _END_THROUGH_ALL, _END_MID_PLANE = 0, 1, 6
# swUserPreferenceStringValue_e.swDefaultTemplatePart / Assembly (checked live: Part.prtdot, Assembly.asmdot).
_PREF_TEMPLATE_PART, _PREF_TEMPLATE_ASSEMBLY = 8, 9
# swMateType_e and swMateAlign_e (checked live 2026-12-08); AddMate5's ErrorStatus: 1 is swAddMateError_NoError,
# 5 over-defined, 0 unknown (a selection missing).
_MATE_COINCIDENT, _MATE_GEAR = 0, 10
_ALIGNED, _ANTI_ALIGNED, _CLOSEST = 0, 1, 2
_MATE_OK = 1
_MANY_DOCUMENTS = 20  # open documents from which a refused new one is probably their number
AXIS_Y = "Axis Y"  # every part Jarvis starts has it: the axis a turning part turns about
# swLengthUnit_e, the first number of IModelDoc2.GetUnits (live 2026-12-08: a new part in mm gave 0).
_LENGTH_UNITS = {0: "mm", 1: "cm", 2: "m", 3: "in", 4: "ft", 5: "ft-in"}
# The default template's reference planes, in the order of its feature tree (English names).
_PLANES = {"front": "Front Plane", "top": "Top Plane", "right": "Right Plane"}
_PLANE_ORDER = ("front", "top", "right")
# Feature types of the tree that are not modelling steps (feature.GetTypeName2()); checked live 2026-12-08.
# Hole Wizard: kind -> (swWzdGeneralHoleTypes_e, swWzdHoleStandardFastenerTypes_e for ISO), checked live.
_WIZARD = {"counterbore": (0, 139), "countersink": (1, 140), "clearance": (2, 144), "tapped": (4, 147),
           "tap drill": (2, 145)}
_OWN_SUBFEATURES = ("CosmeticThread",)
_SEL_FACES = 2  # swSelectType_e.swSelFACES  # subfeatures a step makes by itself, listed after their parent
_MAX_SUBFEATURES = 200
_NOT_MODELLING = {"InkMarkupFolder", "HistoryFolder", "SelectionSetFolder", "SensorFolder", "DocsFolder", "DetailCabinet",
                  "MaterialFolder", "EnvFolder", "LiveSnapshotFolder", "FavoriteFolder", "SurfaceBodyFolder",
                  "SolidBodyFolder", "CommentsFolder", "OriginProfileFeature", "RefPlane", "LightFolder",
                  "AmbientLight", "DirectionLight", "CameraFolder", "ViewerFolder", "EqnFolder", "Annotations",
                  "RefAxis", "MateGroup"}
_FACE_WORDS = {"top", "bottom", "front", "back", "left", "right"}
_PRIM_WORDS = {Line: "line", Arc: "arc", Circle: "circle", Axis: "centerline", Spline: "spline", Ellipse: "ellipse",
               Point: "point"}


def _is_face(key: str) -> bool:
    """'top face', 'left side', 'the bottom surface': a face by direction, not a plane's name."""
    words = set(key.replace("the ", "").split())
    return bool(words & {"face", "surface", "side"}) and bool(words & _FACE_WORDS)


_SKETCH_TYPE = "ProfileFeature"  # GetTypeName2 of a sketch (live 2026-12-08)


def _val(member: Any) -> Any:
    """A COM member as its value: call it if late binding gave a method. Only a bound method is called: a COM
    object returned by a property is callable too (its default member), and must stay as it is."""
    return member() if inspect.ismethod(member) else member


def _vec(values: Any, n: int = 3) -> Vec:
    v = tuple(float(x) for x in values)
    if len(v) < n:
        raise CadError("SolidWorks gave back geometry I can't read, sir.")
    return v[:n]  # type: ignore[return-value]


_com = threading.local()

# HRESULTs of GetActiveObject, as signed ints the way pywintypes.com_error gives them.
_NOT_RUNNING_HRESULTS = {-2147221021,  # MK_E_UNAVAILABLE: no running instance
                         -2147221005,  # CO_E_CLASSSTRING: bad class string
                         -2147221164}  # REGDB_E_CLASSNOTREG: not installed
_BUSY_HRESULTS = {-2147418111,  # RPC_E_CALL_REJECTED
                  -2147417846}  # RPC_E_SERVERCALL_RETRYLATER


def ensure_com() -> None:
    """Prepare COM on the calling thread, once per thread. Jarvis runs CAD tools on whichever thread iterates the
    brain (the long-lived assistant thread, or a new short-lived one per typed request), and COM must be set up
    on each. Never un-initialised on purpose: the threads are daemon threads, and CoUninitialize while Python
    still holds COM objects is worse than leaving it to the thread's end."""
    if getattr(_com, "ready", False):
        return
    try:
        import pythoncom  # type: ignore[import-not-found]
    except ImportError:
        return  # no pywin32: connect() reports PYWIN32_MISSING
    try:
        pythoncom.CoInitialize()
    except Exception:  # noqa: BLE001 - pywintypes.com_error, e.g. RPC_E_CHANGED_MODE: COM is already set up here
        log.debug("CoInitialize failed on this thread; carrying on, it is probably set up already", exc_info=True)
    _com.ready = True


def _hresult(e: BaseException) -> int | None:
    """The HRESULT of a pywintypes.com_error (its .hresult, else a first integer argument); None for others."""
    h = getattr(e, "hresult", None)
    if not isinstance(h, int) and e.args and isinstance(e.args[0], int):
        h = e.args[0]
    return h if isinstance(h, int) else None


def _input_desktop() -> str | None:
    """The name of the desktop that takes input now: "Default" while the user's desktop is up, "Winlogon" at the
    lock screen, None when there is none (a disconnected session). API: user32 OpenInputDesktop(0, FALSE,
    DESKTOP_READOBJECTS 1), GetUserObjectInformationW(UOI_NAME 2), CloseDesktop."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    user32.GetUserObjectInformationW.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                 ctypes.POINTER(wintypes.DWORD))
    user32.CloseDesktop.argtypes = (wintypes.HANDLE,)
    desk = user32.OpenInputDesktop(0, False, 1)
    if not desk:
        return None
    try:
        name = ctypes.create_unicode_buffer(256)
        need = wintypes.DWORD()
        if not user32.GetUserObjectInformationW(desk, 2, name, ctypes.sizeof(name), ctypes.byref(need)):
            return None
        return name.value
    finally:
        user32.CloseDesktop(desk)


def desktop_live() -> bool:
    """Whether the user's desktop is up (not locked, not a disconnected remote session): SolidWorks can only show
    a part then. Live 2026-12-17: with the session disconnected an import never returned, and the next SolidWorks
    call crashed it. True when it can't tell (not Windows)."""
    try:
        return _input_desktop() == "Default"
    except Exception:  # noqa: BLE001 - no user32: don't block
        return True


def connect() -> "SwApp":
    """Attach to the running SolidWorks. pywin32 is imported here, lazily, so Jarvis starts without it."""
    try:
        import win32com.client  # type: ignore[import-not-found]
    except ImportError as e:
        raise CadError(PYWIN32_MISSING) from e
    ensure_com()
    try:
        # API: win32com.client.GetActiveObject("SldWorks.Application") attaches to a running SolidWorks and
        # never starts one (Dispatch would).
        app = win32com.client.GetActiveObject("SldWorks.Application")
    except Exception as e:  # noqa: BLE001 - pywintypes.com_error: tell the causes apart by HRESULT
        h = _hresult(e)
        if h in _NOT_RUNNING_HRESULTS:
            raise CadError(NOT_RUNNING) from e
        if h in _BUSY_HRESULTS:
            raise CadError(BUSY) from e
        log.warning("couldn't attach to SolidWorks (hresult %s)", h, exc_info=True)
        raise CadError(UNREACHABLE) from e
    return SwApp(app)


def _nothing() -> Any:
    """A COM 'Nothing' argument (callout, select data): pywin32 needs it as an empty dispatch variant."""
    import pythoncom  # type: ignore[import-not-found]
    from win32com.client import VARIANT  # type: ignore[import-not-found]
    return VARIANT(pythoncom.VT_DISPATCH, None)


def _byref_long() -> Any:
    """An output Long argument (the Errors and Warnings of SaveAs3)."""
    import pythoncom  # type: ignore[import-not-found]
    from win32com.client import VARIANT  # type: ignore[import-not-found]
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


def _doubles(values) -> Any:
    """A SAFEARRAY of doubles (the point list of CreateSpline2): late binding would pass a list as variants."""
    import pythoncom  # type: ignore[import-not-found]
    from win32com.client import VARIANT  # type: ignore[import-not-found]
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in values])


def _byref_bool() -> Any:
    """An output Boolean argument (the IsWarning of IFeature.GetErrorCode2)."""
    import pythoncom  # type: ignore[import-not-found]
    from win32com.client import VARIANT  # type: ignore[import-not-found]
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)


_COPY_APART = ("SolidWorks wouldn't {0} that, sir: every copy has to touch the part. For separate pieces, build one "
               "part and place it several times in the assembly.")


class SwApp:
    """The running SolidWorks application (ISldWorks)."""

    def __init__(self, app: Any) -> None:
        self._app = app

    def active_doc(self) -> "SwPart":
        """The open document. API: ISldWorks.ActiveDoc (a ModelDoc2, or Nothing when nothing is open)."""
        doc = _val(self._app.ActiveDoc)
        if doc is None:
            raise NoDocument(NO_DOCUMENT)
        return SwPart(doc, self._app)

    def new_part(self) -> "SwPart":
        """A new empty part from the user's default part template.
        API: ISldWorks.GetUserPreferenceStringValue(swDefaultTemplatePart) for the template path, then
        ISldWorks.NewDocument(TemplateName, PaperSize, Width, Height) (paper size and sizes only matter for
        drawings: 0, 0.0, 0.0)."""
        template = self._app.GetUserPreferenceStringValue(_PREF_TEMPLATE_PART)
        if not template:
            raise CadError("SolidWorks has no default part template set, sir.")
        doc = self._app.NewDocument(template, 0, 0.0, 0.0)  # checked live
        if doc is None:
            raise CadError(self._refused("part"))
        part = SwPart(doc, self._app)
        part.add_axis_y()
        return part

    def new_assembly(self) -> "SwAssembly":
        """A new empty assembly from the default assembly template (checked live: Assembly.asmdot)."""
        template = self._app.GetUserPreferenceStringValue(_PREF_TEMPLATE_ASSEMBLY)
        if not template:
            raise CadError("SolidWorks has no default assembly template set, sir.")
        doc = self._app.NewDocument(template, 0, 0.0, 0.0)
        if doc is None:
            raise CadError(self._refused("assembly"))
        return SwAssembly(doc, self._app)

    def _refused(self, kind: str) -> str:
        """Why NewDocument gave nothing, as far as we can tell. Live 2026-12-08: with 41 documents open SolidWorks
        2026 refused every new part and assembly until some were closed. API: ISldWorks.GetDocumentCount."""
        said = f"SolidWorks wouldn't start a new {kind}, sir."
        try:
            n = int(_val(self._app.GetDocumentCount))
        except Exception:  # noqa: BLE001 - the count is only a hint
            return said
        if n >= _MANY_DOCUMENTS:
            said += f" It has {n} documents open; close the ones you don't need and I'll carry on."
        return said

    def close(self, title: str) -> None:
        """Close one document Jarvis built and saved. API: ISldWorks.CloseDoc(Title), no prompt; a part an open
        assembly uses stays loaded in it (checked live 2026-12-08)."""
        self._app.CloseDoc(title)

    def activate(self, title: str) -> Any:
        """Bring an open document to the front. API: ISldWorks.ActivateDoc3(Name, UseUserPreferences = False,
        Option = swDontRebuildActiveDoc (1), ByRef Errors); checked live 2026-12-08 (it returns the document)."""
        doc = self._app.ActivateDoc3(title, False, 1, _byref_long())
        if doc is None:
            raise CadError(f"SolidWorks hasn't got {title} open any more, sir.")
        return doc

    def assembly(self, title: str) -> "SwAssembly":
        """The open assembly called `title`, brought to the front."""
        doc = self.activate(title)
        return SwAssembly(doc, self._app)

    def open_part(self, path: str) -> "SwPart":
        """Open a part file and bring it to the front. API: ISldWorks.OpenDoc6(FileName, swDocPART = 1,
        swOpenDocOptions_Silent = 1, Configuration "", ByRef Errors, ByRef Warnings), then ActivateDoc3: live
        2026-12-08, an STL export writes the ACTIVE document (a part opened behind an assembly exported the
        assembly)."""
        # Already open (Jarvis built it this session)? Found by its full path: OpenDoc6 refuses a file whose title
        # is open (error 65536), and activating by title alone could pick another folder's file of that name.
        path = real_path(path)
        doc = self._app.GetOpenDocumentByName(path)
        if doc is None:
            doc = self._app.OpenDoc6(path, 1, 1, "", _byref_long(), _byref_long())
        if doc is None:
            raise CadError(f"SolidWorks wouldn't open {path}, sir.")
        doc = self.activate(str(_val(doc.GetTitle))) or doc
        return SwPart(doc, self._app)

    def save_if_dirty(self, title: str, path: str) -> str:
        """Save an open document that has unsaved changes as `path` (it takes that name): "saved", "clean" (nothing
        to save) or "gone" (not open any more). API: ISldWorks.GetOpenDocumentByName(title) -> ModelDoc2;
        IModelDoc2.GetSaveFlag (True: unsaved changes); IModelDocExtension.SaveAs3(path, 0, swSaveAsOptions_Silent 1,
        Nothing, Nothing, ByRef Errors, ByRef Warnings). Live 2026-12-17 (SolidWorks 2026): a part imported from STEP,
        unsaved and with no path, isn't found by GetOpenDocumentByName under any name, so the open documents
        (GetDocuments, GetTitle) are searched for the title too."""
        doc = self._app.GetOpenDocumentByName(title)
        if doc is None:
            doc = next((d for d in (_val(self._app.GetDocuments) or ())
                        if str(_val(d.GetTitle)).lower() == title.lower()), None)
        if doc is None:
            return "gone"
        if not _val(doc.GetSaveFlag):
            return "clean"
        if not doc.Extension.SaveAs3(real_path(path), 0, 1, _nothing(), _nothing(), _byref_long(), _byref_long()):
            raise CadError(f"SolidWorks couldn't save {title}, sir.")
        return "saved"

    def document(self, title: str) -> "SwPart | None":
        """The open document called `title`, or None when it isn't open. Never activates a document or starts
        anything. API: ISldWorks.GetOpenDocumentByName(title) -> ModelDoc2; else the open documents (GetDocuments,
        GetTitle) searched by title as save_if_dirty does (a title may be shown without its extension)."""
        doc = self._app.GetOpenDocumentByName(title)
        if doc is None:
            want = {title.lower(), title.rsplit(".", 1)[0].lower()}
            doc = next((d for d in (_val(self._app.GetDocuments) or ())
                        if str(_val(d.GetTitle)).lower() in want), None)
        return None if doc is None else SwPart(doc, self._app)

    def unsaved_titles(self) -> list[str]:
        """The titles of the open documents with unsaved changes. API: ISldWorks.GetDocuments -> ModelDoc2 array;
        IModelDoc2.GetSaveFlag, GetTitle."""
        docs = _val(self._app.GetDocuments) or ()
        return [str(_val(d.GetTitle)) for d in docs if _val(d.GetSaveFlag)]

    def ready(self) -> bool:
        """Whether SolidWorks has finished starting up (add-ins loaded). API: ISldWorks.StartupProcessCompleted;
        a SolidWorks without it counts as ready. Live 2026-12-17: an import into a SolidWorks just started never
        returned, and the next import crashed it."""
        try:
            return bool(_val(self._app.StartupProcessCompleted))
        except AttributeError:
            return True

    def open_titles(self) -> list[str]:
        """The titles of every open document. API: ISldWorks.GetDocuments -> ModelDoc2 array; IModelDoc2.GetTitle."""
        return [str(_val(d.GetTitle)) for d in (_val(self._app.GetDocuments) or ())]

    def open_import(self, path: str) -> "SwPart":
        """Open a STEP file as a new part, shown whole from the isometric view. API: ISldWorks.LoadFile4(FileName,
        ArgString "", ImportData Nothing, ByRef Errors) -> ModelDoc2, the call for files that aren't SolidWorks'
        own; OpenDoc6(FileName, swDocPART 1, swOpenDocOptions_Silent 1, "", ByRef Errors, ByRef Warnings) if it
        gives nothing. Checked live 2026-12-17 (SolidWorks 2026): LoadFile4 imported a CadQuery STEP silently, no
        dialog, in about 5 s, as one body titled '<name>.SLDPRT'; GetPartBox is loose on curved parts."""
        path = real_path(path)
        doc = None
        t = time.monotonic()
        try:
            doc = self._app.LoadFile4(path, "", _nothing(), _byref_long())
            log.info("LoadFile4 %s: %.1f s, %s", path, time.monotonic() - t, "a document" if doc is not None else "nothing")
        except Exception:  # noqa: BLE001 - pywintypes.com_error: try the other way
            log.warning("LoadFile4 refused %s; trying OpenDoc6", path, exc_info=True)
        if doc is None:
            doc = self._app.OpenDoc6(path, 1, 1, "", _byref_long(), _byref_long())
        if doc is None:
            raise CadError(f"SolidWorks wouldn't open {os.path.basename(path)}, sir.")
        try:
            t = time.monotonic()
            doc.ShowNamedView2("*Isometric", 7)
            log.info("ShowNamedView2: %.1f s", time.monotonic() - t)
            t = time.monotonic()
            doc.ViewZoomtofit2()
            log.info("ViewZoomtofit2: %.1f s", time.monotonic() - t)
        except Exception:  # noqa: BLE001 - it is open; the view is a nicety
            log.debug("couldn't turn the imported part to the isometric view", exc_info=True)
        return SwPart(doc, self._app)


def _tess(handle: Any, name: str) -> list[float]:
    """A tessellation list of a face (GetTessTriangles(True) or GetTessNorms), [] when there is none."""
    try:
        if hasattr(handle, "_FlagAsMethod"):  # first: late bound, reading it would call it with no arguments
            handle._FlagAsMethod(name)
        method = getattr(handle, name, None)
        if not callable(method):
            return []
        return [float(v) for v in ((method(True) if name == "GetTessTriangles" else method()) or ())]
    except Exception:
        return []


def _point_on(face: FaceInfo) -> Vec:
    """A model point surely on a face, even one with holes or engraved letters: the middle of the largest triangle
    of its tessellation (IFace2.GetTessTriangles(NoConversion True): nine numbers per triangle, metres). The face's
    middle when it has none. Checked live 2026-12-09 on a front face with "JARVIS" engraved in its middle."""
    return _point_and_normal(face)[0]


def _point_and_normal(face: FaceInfo) -> tuple[Vec, Vec | None]:
    """_point_on's point and the face's outward normal there: a flat face's own, else the mean of the vertex normals
    of that same triangle (IFace2.GetTessNorms: three numbers a vertex, in GetTessTriangles' order; checked live
    2026-12-10 on a revolved cone and its hole, both pointing out of the material)."""
    values = _tess(face.handle, "GetTessTriangles")
    triangles = [values[i:i + 9] for i in range(0, len(values) - 8, 9)]
    if not triangles:
        return tuple((a + b) / 2 for a, b in zip(face.box_min, face.box_max)), face.normal  # type: ignore[return-value]

    def area(t: list[float]) -> float:
        a = [t[3 + k] - t[k] for k in range(3)]
        b = [t[6 + k] - t[k] for k in range(3)]
        return math.dist((0, 0, 0), (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]))
    i = max(range(len(triangles)), key=lambda j: area(triangles[j]))
    big = triangles[i]
    point = tuple((big[k] + big[3 + k] + big[6 + k]) / 3 for k in range(3))
    if face.planar and face.normal is not None:
        return point, face.normal  # type: ignore[return-value]
    norms = _tess(face.handle, "GetTessNorms")[i * 9:i * 9 + 9]
    if len(norms) < 9:
        return point, face.normal  # type: ignore[return-value]
    n = [norms[k] + norms[3 + k] + norms[6 + k] for k in range(3)]
    size = math.sqrt(sum(v * v for v in n))
    return point, (tuple(v / size for v in n) if size > 1e-9 else face.normal)  # type: ignore[return-value]


class SwPart:
    """One open document (IModelDoc2 / IPartDoc). Methods that build leave the model in a clean state or raise a
    CadError whose text is the sentence for the user."""

    def __init__(self, doc: Any, app: Any = None) -> None:
        self._doc = doc
        self._app = app

    def add_axis_y(self) -> None:
        """The reference axis "Axis Y" through the origin (where the Front and Right planes meet), so an assembly
        can turn the part about it. API: SelectByID2 both planes, IModelDoc2.InsertAxis2(True), then rename the
        newest feature (IModelDoc2.FeatureByPositionReverse(0)); checked live 2026-12-08."""
        self._doc.ClearSelection2(True)
        ext = self._doc.Extension
        ok = ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, False, 0, _nothing(), 0) and \
            ext.SelectByID2("Right Plane", "PLANE", 0, 0, 0, True, 0, _nothing(), 0)
        if not ok or not self._doc.InsertAxis2(True):
            self._doc.ClearSelection2(True)
            raise CadError("SolidWorks wouldn't add the part's centre axis, sir.")
        self._doc.FeatureByPositionReverse(0).Name = AXIS_Y
        self._doc.ClearSelection2(True)

    # --- what is open -------------------------------------------------------------------------------

    @property
    def title(self) -> str:
        """API: IModelDoc2.GetTitle."""
        return str(_val(self._doc.GetTitle))

    @property
    def kind(self) -> str:
        """'part', 'assembly' or 'drawing'. API: IModelDoc2.GetType (swDocumentTypes_e)."""
        return _KINDS.get(int(_val(self._doc.GetType)), "document")

    @property
    def path(self) -> str:
        """Full path of the saved file, or '' if never saved. API: IModelDoc2.GetPathName."""
        return str(_val(self._doc.GetPathName) or "")

    def units(self) -> str | None:
        """The document's length unit as shown to the user (the API itself is always metres).
        API: IModelDoc2.GetUnits: (length unit, fraction base, denominator, digits, round). Live 2026-12-08 the
        user-preference route (GetUserPreferenceInteger) gave -1 for every value tried."""
        try:
            return _LENGTH_UNITS.get(int(_val(self._doc.GetUnits)[0]))
        except Exception:  # noqa: BLE001
            return None

    def features(self) -> list[tuple[str, str]]:
        """(name, type) of the modelling features in tree order, minus folders and reference geometry.
        API: IModelDoc2.FirstFeature, then IFeature.GetNextFeature; IFeature.Name; IFeature.GetTypeName2."""
        return [(n, t) for n, t in self._all_features() if t not in _NOT_MODELLING]

    def _all_features(self) -> list[tuple[str, str]]:
        return [(str(_val(f.Name)), str(_val(f.GetTypeName2))) for f in self._feature_objects()]

    def _feature_objects(self) -> list[Any]:
        """The tree's features in order, each followed by those of its subfeatures SolidWorks files under it but
        a step of mine makes on its own (a cosmetic thread sits under the extrusion it marks: live 2026-12-09).
        API: IFeature.GetFirstSubFeature, GetNextSubFeature."""
        out = []
        f = _val(self._doc.FirstFeature)
        while f is not None:
            out.append(f)
            sub = _val(f.GetFirstSubFeature)
            for _ in range(_MAX_SUBFEATURES):
                if sub is None:
                    break
                if _val(sub.GetTypeName2) in _OWN_SUBFEATURES:
                    out.append(sub)
                sub = _val(sub.GetNextSubFeature)
            f = _val(f.GetNextFeature)
        return out

    def has_open_sketch(self) -> bool:
        """True when the newest feature is a sketch, so an extrude or cut would use it."""
        feats = self._all_features()
        return bool(feats) and feats[-1][1] == _SKETCH_TYPE

    def bounding_box(self) -> Box | None:
        """The part's box in metres (min, max). API: IPartDoc.GetPartBox(True) returns xmin, ymin, zmin, xmax,
        ymax, zmax (True: the exact box); checked live. An empty part (or one with only a sketch) gives a box with
        no depth in some direction, which here means None: there is no solid."""
        try:
            b = _vec(self._doc.GetPartBox(True), 6)
        except CadError:
            return None
        except Exception:  # noqa: BLE001 - not a part, or no solid yet
            return None
        if any(b[i + 3] - b[i] <= 1e-9 for i in range(3)):
            return None
        return (b[0], b[1], b[2]), (b[3], b[4], b[5])  # type: ignore[return-value]

    def mass_properties(self) -> dict | None:
        """Mass (kg), volume (m^3), surface area (m^2), centre of mass (m) as a dict, or None.
        API: IModelDocExtension.CreateMassProperty, then IMassProperty.Mass / .Volume / .SurfaceArea /
        .CenterOfMass, properties (live 2026-12-08). Mass MUST be read before Volume: once Volume has been read,
        Mass comes back equal to it (seen live). An empty part gives zeros, which here means None."""
        try:
            mp = _val(self._doc.Extension.CreateMassProperty)
            if mp is None:
                return None
            mass = float(_val(mp.Mass))
            volume = float(_val(mp.Volume))
            if volume <= 0:
                return None
            return {"mass": mass, "volume": volume,
                    "surface_area": float(_val(mp.SurfaceArea)), "centre_of_mass": _vec(_val(mp.CenterOfMass))}
        except Exception:  # noqa: BLE001 - an empty part or an assembly without mass
            return None

    def material(self) -> str | None:
        """The material's name if one is set. API: IPartDoc.MaterialIdName, 'database|name|id' (live 2026-12-08:
        'SOLIDWORKS Materials|1060 Alloy|14'; GetMaterialPropertyName2 failed with a type mismatch on its ByRef
        argument)."""
        try:
            r = str(_val(self._doc.MaterialIdName) or "")
        except Exception:  # noqa: BLE001
            return None
        parts = r.split("|")
        return parts[1] if len(parts) > 1 and parts[1] else None

    # --- geometry the selectors work on -----------------------------------------------------------------

    def _bodies(self) -> list[Any]:
        """API: IPartDoc.GetBodies2(swSolidBody = 0, VisibleOnly = False)."""
        bodies = self._doc.GetBodies2(0, False)
        return list(bodies) if bodies else []

    def faces(self) -> list[FaceInfo]:
        """Every face of the solid. API: IBody2.GetFaces; IFace2.GetSurface (ISurface.IsPlane / IsCylinder /
        CylinderParams: origin xyz, axis xyz, radius); IFace2.Normal; IFace2.GetBox; IFace2.GetArea;
        IFace2.FaceInSurfaceSense."""
        out = []
        for body in self._bodies():
            for face in (_val(body.GetFaces) or ()):
                surf = _val(face.GetSurface)
                box = _vec(_val(face.GetBox), 6)  # xmin, ymin, zmin, xmax, ymax, zmax (live)
                common = dict(handle=face, box_min=box[:3], box_max=box[3:], area=float(_val(face.GetArea)))
                if _val(surf.IsPlane):
                    # IFace2.Normal is the outward normal (live: "top face" picked the right face).
                    out.append(FaceInfo(planar=True, normal=_vec(_val(face.Normal)), **common))
                elif _val(surf.IsCylinder):
                    p = _vec(_val(surf.CylinderParams), 7)
                    # Live 2026-12-08 (SolidWorks 2026): cut holes have FaceInSurfaceSense True; a fillet's and an
                    # extruded boss's round faces False. So True = the face looks at the axis: a hole.
                    inward = bool(_val(face.FaceInSurfaceSense))
                    out.append(FaceInfo(planar=False, normal=None, cyl_origin=p[:3], cyl_axis=p[3:6],
                                        cyl_radius=p[6], cyl_inward=inward,
                                        cyl_span_deg=self._span_deg(face, p[6]), **common))
                else:
                    out.append(FaceInfo(planar=False, normal=None, **common))
        return out

    @staticmethod
    def _span_deg(face: Any, radius: float) -> float:
        """How many degrees of a circle a cylindrical face covers: the longest circular edge, as arc length
        over radius. API: IFace2.GetEdges; IEdge.GetCurve (ICurve.IsCircle); IEdge.GetCurveParams2 (start xyz,
        end xyz, tMin, tMax, ...); ICurve.GetLength3(tMin, tMax). Checked live: holes 360, fillets 90."""
        best = 0.0
        for edge in (_val(face.GetEdges) or ()):
            try:
                curve = _val(edge.GetCurve)
                if not _val(curve.IsCircle):
                    continue
                p = _val(edge.GetCurveParams2)
                best = max(best, math.degrees(float(curve.GetLength3(p[6], p[7])) / radius))
            except Exception:  # noqa: BLE001
                continue
        return best

    def edges(self) -> list[EdgeInfo]:
        """Every edge of the solid with its end points. API: IBody2.GetEdges; IEdge.GetStartVertex /
        GetEndVertex (IVertex.GetPoint: xyz); IEdge.GetCurve (ICurve.IsLine / IsCircle / CircleParams: centre
        xyz, axis xyz, radius); IEdge.GetTwoAdjacentFaces2, the same face twice = a cylinder seam."""
        out = []
        for body in self._bodies():
            for edge in (_val(body.GetEdges) or ()):
                curve = _val(edge.GetCurve)
                kind = "line" if _val(curve.IsLine) else "circle" if _val(curve.IsCircle) else "other"
                start = self._vertex_point(_val(edge.GetStartVertex))
                end = self._vertex_point(_val(edge.GetEndVertex))
                if start is None and kind == "circle":  # a whole circle may have no vertex
                    start = _vec(_val(curve.CircleParams), 7)[:3]
                if start is None:
                    continue
                if end is None:
                    end = start
                faces = _val(edge.GetTwoAdjacentFaces2)
                # The same face on both sides. Live 2026-12-08: GetFaceId is 0 for every face, but pywin32's ==
                # compares the COM identities (equal for the same face, not for two different ones).
                seam = bool(faces) and len(faces) == 2 and faces[0] is not None and faces[0] == faces[1]
                out.append(EdgeInfo(handle=edge, start=start, end=end, kind=kind, seam=seam))
        return out

    @staticmethod
    def _vertex_point(vertex: Any) -> Vec | None:
        return None if vertex is None else _vec(_val(vertex.GetPoint))

    # --- building -----------------------------------------------------------------------------------

    def _select_target(self, on: str, near: Vec | None = None) -> None:
        """Select a main plane ('front', 'top', 'right'), a plane by its tree name ('Plane1') or a face by the way
        it looks ('top face', 'left face', ...; `near`, a model point in metres, picks between faces looking the
        same way). API: IModelDocExtension.SelectByID2(Name, Type 'PLANE', X, Y, Z, Append, Mark, Callout,
        SelectOption) for planes, IEntity.Select4(Append, SelectData) for a face; ClearSelection2(True) first."""
        self._doc.ClearSelection2(True)
        key = on.lower().strip()
        if key not in _PLANES and not _is_face(key):
            if self._doc.Extension.SelectByID2(on.strip(), "PLANE", 0.0, 0.0, 0.0, False, 0, _nothing(), 0):
                return
            raise CadError(f"There is no plane called {on.strip()}, sir.")
        if key in _PLANES:
            # SelectByID2 takes Nothing for Callout as an empty dispatch variant (checked live).
            if self._doc.Extension.SelectByID2(_PLANES[key], "PLANE", 0.0, 0.0, 0.0, False, 0, _nothing(), 0):
                return
            # A localised or renamed plane: use the n-th reference plane of the tree (default order Front,
            # Top, Right). API: IFeature.Select2(Append, Mark). VERIFY LIVE.
            planes = [f for f in self._feature_objects() if _val(f.GetTypeName2) == "RefPlane"]
            i = _PLANE_ORDER.index(key)
            if len(planes) > i and planes[i].Select2(False, 0):
                return
            raise CadError(f"I couldn't select the {key} plane, sir.")
        face = pick_face(self.faces(), self._need_box(), key, near)
        if not face.handle.Select4(False, _nothing()):  # SelectData as Nothing (checked live)
            raise CadError(f"I couldn't select the {key} face, sir.")

    def _need_box(self) -> Box:
        box = self.bounding_box()
        if box is None:
            raise CadError("There is no solid to work on yet, sir. Extrude a sketch first.")
        return box

    def _finish_sketch(self) -> str:
        """Leave the sketch (InsertSketch toggles) and select it, ready for a feature. API:
        ISketchManager.InsertSketch(True); IFeature.Select2(False, 0) on the newest feature."""
        self._doc.SketchManager.InsertSketch(True)
        last = self._feature_objects()[-1]
        self._doc.ClearSelection2(True)
        last.Select2(False, 0)
        return str(_val(last.Name))

    def sketch(self, on: str, prims: list[Prim], near: Vec | None = None) -> str:
        """One sketch of lines, 3-point arcs, circles and centerlines (jarvis.cad.shapes), their points in the two
        model axes of the plane (metres): top/bottom [x, z], front/back [x, y], right/left [z, y]. Each point is
        mapped into the sketch with the sketch's own ModelToSketchTransform, so a number means the same place on
        every face (live 2026-12-08: on the Top plane sketch y is model -Z).
        API: ISketchManager.InsertSketch(True) opens a sketch on the selection; ISketch.ModelToSketchTransform
        (IMathTransform.ArrayData); CreateLine, Create3PointArc(start, end, mid), CreateCircleByRadius,
        CreateCenterLine (each returns the segment, or Nothing); CreateSpline2(PointData as doubles, Periodic),
        CreateEllipse(centre, major end, minor end), CreatePoint (VERIFY LIVE). AddToDB = True while drawing, so
        SolidWorks does not snap points to nearby geometry. Returns the sketch's name ('Sketch4')."""
        self._select_target(on, near)
        before = set(self.feature_names())
        sm = self._doc.SketchManager
        sm.InsertSketch(True)
        sketch = _val(sm.ActiveSketch)
        if sketch is None:
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't open a sketch there, sir.")
        try:
            xform = tuple(float(v) for v in _val(_val(sketch.ModelToSketchTransform).ArrayData))
            plane_axes(xform)
        except CadError:
            sm.InsertSketch(True)
            self._drop_new(before)
            raise
        sm.AddToDB = True
        try:
            for prim in prims:
                if not self._draw(sm, xform, prim):
                    sm.AddToDB = False
                    sm.InsertSketch(True)
                    self._drop_new(before)
                    raise CadError(f"SolidWorks wouldn't draw that {_PRIM_WORDS[type(prim)]}, sir.")
        finally:
            sm.AddToDB = False
        return self._finish_sketch()

    @staticmethod
    def _draw(sm: Any, xform: tuple, prim: Prim) -> Any:
        def at(p: tuple[float, float]) -> tuple[float, float, float]:
            x, y = to_sketch(xform, p)
            return (x, y, 0.0)

        if isinstance(prim, Circle):
            return sm.CreateCircleByRadius(*at(prim.c), prim.r)
        if isinstance(prim, Arc):
            return sm.Create3PointArc(*at(prim.a), *at(prim.b), *at(prim.mid))
        if isinstance(prim, Axis):
            return sm.CreateCenterLine(*at(prim.a), *at(prim.b))
        if isinstance(prim, Spline):
            return sm.CreateSpline2(_doubles([v for q in prim.points for v in at(q)]), False)
        if isinstance(prim, Ellipse):
            return sm.CreateEllipse(*at(prim.c), *at(prim.major), *at(prim.minor))
        if isinstance(prim, Point):
            return sm.CreatePoint(*at(prim.p))
        return sm.CreateLine(*at(prim.a), *at(prim.b))

    def _need_sketch(self) -> None:
        if not self.has_open_sketch():
            raise CadError("There is no sketch to use, sir. Sketch something first.")

    def extrude(self, depth: float, both: bool = False, reverse: bool = False) -> None:
        """Extrude the selected sketch as a boss: blind (one way) or mid-plane (both ways, depth in total).
        API: IFeatureManager.FeatureExtrusion3(Sd, Flip, Dir, T1, T2, D1, D2, Dchk1, Dchk2, Ddir1, Ddir2, Dang1,
        Dang2, OffsetReverse1, OffsetReverse2, TranslateSurface1, TranslateSurface2, Merge, UseFeatScope,
        UseAutoSelect, T0, StartOffset, FlipStartOffset), 23 arguments, depth D1 in metres.
        Checked live: blind and mid plane, and a sketch on the top face grows up, away from it. `reverse` is Dir,
        the other way from the sketch."""
        self._need_sketch()
        end = _END_MID_PLANE if both else _END_BLIND
        feature = self._doc.FeatureManager.FeatureExtrusion3(
            True, False, bool(reverse), end, _END_BLIND, depth, 0.0, False, False, False, False, 0.0, 0.0,
            False, False, False, False, True, True, True, 0, 0.0, False)
        if feature is None:
            raise CadError("SolidWorks wouldn't extrude that, sir.")

    def cut(self, depth: float | None, reverse: bool = False) -> None:
        """Cut the selected sketch into the solid: blind to `depth` metres, or through all when depth is None.
        API: IFeatureManager.FeatureCut4(Sd, Flip, Dir, T1, T2, D1, D2, Dchk1, Dchk2, Ddir1, Ddir2, Dang1, Dang2,
        OffsetReverse1, OffsetReverse2, TranslateSurface1, TranslateSurface2, NormalCut, UseFeatScope,
        UseAutoSelect, AssemblyFeatureScope, AutoSelectComponents, PropagateFeatureToParts, T0, StartOffset,
        FlipStartOffset, OptimizeGeometry), 27 arguments.
        Checked live: through all, and a blind 8 mm hole from the top face removed exactly its volume (if it
        cuts the wrong way, Flip is the one to change). `reverse` is Dir: cut the other way from the sketch.
        Through all cuts both ways (Sd False, T2 through all): live 2026-12-08, from the Top plane inside a shelled
        part one way was empty and SolidWorks refused; both ways worked from a mid plane and from a face."""
        self._need_sketch()
        through = depth is None
        end = _END_THROUGH_ALL if through else _END_BLIND
        feature = self._doc.FeatureManager.FeatureCut4(
            not through, False, bool(reverse), end, end, 0.0 if through else depth, 0.0, False, False, False, False,
            0.0, 0.0, False, False, False, False, False, True, True, False, False, False, 0, 0.0, False, False)
        if feature is None:
            raise CadError("SolidWorks wouldn't cut that, sir.")

    def _select_edges(self, edges: list[EdgeInfo]) -> None:
        """API: IModelDoc2.ClearSelection2(True), then IEntity.Select4(Append = True, SelectData) per edge."""
        self._doc.ClearSelection2(True)
        for e in edges:
            if not e.handle.Select4(True, _nothing()):  # checked live
                raise CadError("SolidWorks wouldn't let me select those edges, sir.")

    def fillet(self, radius: float, edges: list[EdgeInfo]) -> None:
        """Round the given edges with a constant radius (metres).
        API: IFeatureManager.FeatureFillet3(Options, R1, Rho, Ftyp, Fp1..., Ra1..., ...) with the edges selected.
        Checked live: 4 vertical edges rounded 3 mm. 195 is the options value macro recorders write
        (tangent propagation on); the 14 arguments are options, radius, conic rho, fillet type, the vertex /
        face-fillet / setback arrays as Nothing. If it fails, record a macro of one fillet in SolidWorks and
        copy its FeatureFillet3 call here."""
        self._select_edges(edges)
        n = len(self._all_features())
        nothing = _nothing()
        feature = self._doc.FeatureManager.FeatureFillet3(195, radius, 0.0, 0, 0, 0, 0, nothing, nothing, nothing,
                                                          nothing, nothing, nothing, nothing)
        if feature is None and len(self._all_features()) == n:
            raise CadError("SolidWorks wouldn't round those edges, sir. The radius may be too large for them.")

    def chamfer(self, distance: float, edges: list[EdgeInfo]) -> None:
        """A 45 degree chamfer of equal distance (metres) on the given edges.
        API: IFeatureManager.InsertFeatureChamfer(Options, ChamferType, Width, Angle, OtherDist,
        VertexChamDist1, VertexChamDist2, VertexChamDist3): options 4 (keep feature), type 1 (angle-distance),
        angle pi/4 in radians. Checked live: 1 mm on the top edges."""
        self._select_edges(edges)
        n = len(self._all_features())
        feature = self._doc.FeatureManager.InsertFeatureChamfer(4, 1, distance, math.pi / 4, distance, 0, 0, 0)
        if feature is None and len(self._all_features()) == n:
            raise CadError("SolidWorks wouldn't chamfer those edges, sir. The distance may be too large.")

    def revolve(self, angle: float, cut: bool = False) -> None:
        """Turn the selected sketch around its centerline by `angle` radians (2 pi = all the way): a boss, or a
        cut out of the solid. API: IFeatureManager.FeatureRevolve2(SingleDir, IsSolid, IsThin, IsCut,
        ReverseDir, BothDirectionUpToSameEntity, Dir1Type, Dir2Type, Dir1Angle, Dir2Angle, OffsetReverse1,
        OffsetReverse2, OffsetDistance1, OffsetDistance2, ThinType, ThinThickness1, ThinThickness2, Merge,
        UseFeatScope, UseAutoSelect), 20 arguments; checked live (a ring around a centerline)."""
        self._need_sketch()
        n = len(self._all_features())
        feature = self._doc.FeatureManager.FeatureRevolve2(
            True, True, False, bool(cut), False, False, 0, 0, angle, 0.0, False, False, 0.0, 0.0, 0, 0.0, 0.0,
            True, True, True)
        if feature is None and len(self._all_features()) == n:
            raise CadError("SolidWorks wouldn't revolve that, sir. The sketch needs a centerline to turn around, "
                           "and the shape must not cross it.")

    # --- patterns and mirror ------------------------------------------------------------------------

    def _select_features(self, features: list[str], mark: int) -> None:
        """API: IModelDocExtension.SelectByID2(name, "BODYFEATURE", 0, 0, 0, Append, Mark, Nothing, 0)."""
        self._doc.ClearSelection2(True)
        for i, name in enumerate(features):
            if not self._doc.Extension.SelectByID2(name, "BODYFEATURE", 0, 0, 0, i > 0, mark, _nothing(), 0):
                self._doc.ClearSelection2(True)
                raise CadError(f"SolidWorks couldn't select {name}, sir.")

    def _check_copies(self, feature: Any, before: set[str], verb: str) -> None:
        """A pattern or mirror whose copies float free of the part comes back as a feature with an error code and
        no geometry (live 2026-12-08: IFeature.GetErrorCode2(ByRef IsWarning) gave 1): remove it and say why."""
        self._doc.ClearSelection2(True)
        if feature is not None and _val(feature.GetErrorCode2(_byref_bool())) == 0:
            return
        self._drop_new(before)
        raise CadError(_COPY_APART.format(verb))

    def pattern_circular(self, features: list[str], count: int, angle: float) -> None:
        """`count` copies (the original is one) spread evenly over `angle` radians about the part's Axis Y.
        API: features selected with mark 4, Axis Y with mark 1, then IFeatureManager.FeatureCircularPattern5(
        Number, Spacing, FlipDirection, DName, GeometryPattern, EqualSpacing, VaryInstance, SyncSubAssemblies,
        BDir2, BSymmetric, Number2, Spacing2, DName2, EqualSpacing2), 14 arguments; checked live 2026-12-08 (six
        holes round a disc cut six times one hole's volume)."""
        before = set(self.feature_names())
        self._select_features(features, 4)
        if not self._doc.Extension.SelectByID2(AXIS_Y, "AXIS", 0, 0, 0, True, 1, _nothing(), 0):
            self._doc.ClearSelection2(True)
            raise CadError("This part has no Axis Y to turn the copies about, sir; I add it to the parts I start.")
        feature = self._doc.FeatureManager.FeatureCircularPattern5(
            count, angle, False, "NULL", False, True, False, False, False, False, 1, 0.0, "NULL", False)
        self._check_copies(feature, before, "pattern")

    def pattern_linear(self, features: list[str], count: int, step: Vec) -> None:
        """`count` copies (the original is one), each `step` (metres, model x, y, z) from the one before.
        The direction is a line in a 3D sketch from the origin along the step, hidden afterwards (a pattern needs an
        edge, axis or line for its direction, and only three axes exist). API: ISketchManager.Insert3DSketch(True),
        CreateLine(0, 0, 0, x, y, z), Insert3DSketch(True) again to close it; features mark 4, the line
        ("Line1@3DSketchN", "EXTSKETCHSEGMENT") mark 1; IFeatureManager.FeatureLinearPattern5 with 22 arguments
        (Num1, Spacing1, Num2, Spacing2, ...); then IModelDoc2.BlankSketch with the sketch selected. Checked live
        2026-12-08: the copies go along +step, diagonals too; a shown sketch line widens GetPartBox."""
        before = set(self.feature_names())
        length = math.sqrt(sum(c * c for c in step))
        doc = self._doc
        doc.ClearSelection2(True)
        sm = doc.SketchManager
        sm.Insert3DSketch(True)
        line = sm.CreateLine(0, 0, 0, step[0], step[1], step[2])
        sm.Insert3DSketch(True)
        sketch = next((n for n in self.feature_names() if n not in before), None)
        if line is None or sketch is None:
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't draw the pattern's direction, sir.")
        try:
            self._select_features(features, 4)
        except CadError:
            self._drop_new(before)
            raise
        if not doc.Extension.SelectByID2(f"Line1@{sketch}", "EXTSKETCHSEGMENT", 0, 0, 0, True, 1, _nothing(), 0):
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't take the pattern's direction, sir.")
        feature = doc.FeatureManager.FeatureLinearPattern5(
            count, length, 1, 0.01, False, False, "NULL", "NULL", False, False, False, False, False, False, False,
            False, False, False, 0.0, 0.0, False, False)
        self._check_copies(feature, before, "pattern")
        doc.Extension.SelectByID2(sketch, "SKETCH", 0, 0, 0, False, 0, _nothing(), 0)
        doc.BlankSketch()
        doc.ClearSelection2(True)

    def mirror(self, features: list[str], plane: str) -> None:
        """Mirror the features about a plane ('front', 'top', 'right' or a plane's name). API: features mark 1, the
        plane mark 2, then IFeatureManager.InsertMirrorFeature2(BMirrorBody, BGeometryPattern, BMerge, BKnit,
        ScopeOptions) = (False, False, False, False, 0); checked live 2026-12-08 (three bosses mirrored about the
        Front plane doubled their volume)."""
        before = set(self.feature_names())
        self._select_features(features, 1)
        if not self._doc.Extension.SelectByID2(_PLANES.get(plane, plane), "PLANE", 0, 0, 0, True, 2, _nothing(), 0):
            self._doc.ClearSelection2(True)
            raise CadError(f"I couldn't find the plane {plane}, sir.")
        feature = self._doc.FeatureManager.InsertMirrorFeature2(False, False, False, False, 0)
        self._check_copies(feature, before, "mirror")

    def plane(self, base: str, offset: float, near: Vec | None = None) -> str:
        """A reference plane `offset` metres from a plane or a flat face (negative: the other side); returns its
        name for later sketches. API: select the base, then IFeatureManager.InsertRefPlane(
        swRefPlaneReferenceConstraint_Distance = 8 (+ OptionFlip 256 for the other side), Distance, 0, 0, 0, 0);
        checked live (Top plane 30 mm up; flipped 20 mm down)."""
        self._select_target(base, near)
        flags = 8 | (256 if offset < 0 else 0)
        feature = self._doc.FeatureManager.InsertRefPlane(flags, abs(offset), 0, 0, 0, 0)
        if feature is None:
            raise CadError("SolidWorks wouldn't make that plane, sir.")
        return str(_val(feature.Name))

    def _sketch3d(self, make) -> list[Any]:
        """Open a 3D sketch, let `make(sm)` draw in model coordinates (metres) and return what it drew, then close
        the sketch. API: ISketchManager.Insert3DSketch(True) toggles a 3D sketch; AddToDB as in sketch().
        VERIFY LIVE."""
        sm = self._doc.SketchManager
        self._doc.ClearSelection2(True)
        sm.Insert3DSketch(True)
        sm.AddToDB = True
        try:
            made = make(sm)
        finally:
            sm.AddToDB = False
            sm.Insert3DSketch(True)
        return made

    def _select_marked(self, entity: Any, append: bool, mark: int) -> bool:
        """IEntity.Select4 with a selection mark (ISelectionMgr.CreateSelectData; ISelectData.Mark): features
        like InsertRefPlane read their first, second and third reference by mark 0, 1 and 2."""
        mgr = _val(self._doc.SelectionManager)
        flag = getattr(mgr, "_FlagAsMethod", None)
        if callable(flag):  # late binding calls it as a property ('Member not found', live 2026-12-09)
            flag("CreateSelectData")
        data = mgr.CreateSelectData()
        data.Mark = mark
        return bool(entity.Select4(append, data))

    def _newest(self, before: set[str], kind: str) -> str | None:
        """The newest feature of type `kind` that was not in the tree before."""
        made = [n for n, t in self._all_features() if t == kind and n not in before]
        return made[-1] if made else None

    def axis(self, a: Vec, b: Vec) -> str:
        """A reference axis through two model points (metres); returns its name. API: a 3D-sketch line, selected,
        then IModelDoc2.InsertAxis2(AutoSize True). VERIFY LIVE."""
        before = set(self.feature_names())
        try:
            line = self._sketch3d(lambda sm: sm.CreateLine(*a, *b))
            self._doc.ClearSelection2(True)
            made = line is not None and line.Select4(False, _nothing()) and self._doc.InsertAxis2(True)
            name = self._newest(before, "RefAxis") if made else None
        except Exception:  # noqa: BLE001 - a COM error is a refusal too; leave the tree as it was
            name = None
        if name is None:
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't make that axis, sir.")
        return name

    def axis_of(self, near: Vec) -> str:
        """The axis of the round face (a hole or a shaft) nearest the model point `near`; returns its name.
        API: IEntity.Select4 on the cylindrical face, then IModelDoc2.InsertAxis2(True). VERIFY LIVE."""
        round_faces = [f for f in self.faces() if f.cyl_axis is not None]
        if not round_faces:
            raise CadError("There is no round face for an axis, sir.")

        def gap(f: FaceInfo) -> float:
            return sum((v - min(max(v, lo), hi)) ** 2 for v, lo, hi in zip(near, f.box_min, f.box_max))
        face = min(round_faces, key=gap)
        before = set(self.feature_names())
        self._doc.ClearSelection2(True)
        if not face.handle.Select4(False, _nothing()) or not self._doc.InsertAxis2(True):
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't make an axis on that face, sir.")
        name = self._newest(before, "RefAxis")
        if name is None:
            raise CadError("SolidWorks wouldn't make an axis on that face, sir.")
        return name

    def plane_at_angle(self, base: str, about: str, angle: float, near: Vec | None = None) -> str:
        """A plane through the axis `about`, `angle` radians from `base` (a plane or flat face); returns its name.
        API: base selected with mark 0, the axis by IModelDocExtension.SelectByID2(name, 'AXIS', ..., Append True,
        Mark 1); IFeatureManager.InsertRefPlane(swRefPlaneReferenceConstraint_Angle 16, angle, _Coincident 4, 0,
        0, 0). VERIFY LIVE."""
        self._select_target(base, near)
        if not self._doc.Extension.SelectByID2(about.strip(), "AXIS", 0.0, 0.0, 0.0, True, 1, _nothing(), 0):
            raise CadError(f"There is no axis called {about.strip()}, sir.")
        feature = self._doc.FeatureManager.InsertRefPlane(16, angle, 4, 0, 0, 0)
        if feature is None:
            raise CadError(f"SolidWorks wouldn't make that plane, sir: {about.strip()} has to lie in the base "
                           "plane.")
        return str(_val(feature.Name))

    def plane_through(self, points: list[Vec]) -> str:
        """A plane through three model points (metres); returns its name. API: three 3D-sketch points selected
        with marks 0, 1, 2; IFeatureManager.InsertRefPlane(Coincident 4, 0, 4, 0, 4, 0). VERIFY LIVE."""
        before = set(self.feature_names())
        try:
            made = self._sketch3d(lambda sm: [sm.CreatePoint(*q) for q in points])
            self._doc.ClearSelection2(True)
            taken = all(q is not None for q in made) and all(
                self._select_marked(q, i > 0, i) for i, q in enumerate(made))
        except Exception:  # noqa: BLE001 - a COM error is a refusal too
            taken = False
        if not taken:
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't take those points, sir.")
        feature = self._doc.FeatureManager.InsertRefPlane(4, 0, 4, 0, 4, 0)
        if feature is None:
            self._drop_new(before)
            raise CadError("SolidWorks wouldn't make a plane through those points, sir: are they in a line?")
        return str(_val(feature.Name))

    def _select_named(self, name: str, append: bool, mark: int) -> None:
        """Select a feature of the tree (a sketch, a helix) by name with a selection mark. API: IFeature.Select2(
        Append, Mark); a sketch not at the top of the tree by IModelDocExtension.SelectByID2(name, 'SKETCH')."""
        for f in self._feature_objects():
            if str(_val(f.Name)) == name:
                if f.Select2(append, mark):
                    return
                break
        if not self._doc.Extension.SelectByID2(name, "SKETCH", 0.0, 0.0, 0.0, append, mark, _nothing(), 0):
            raise CadError(f"I couldn't select {name}, sir.")

    def helix(self, sketch: str, pitch: float, revolutions: float, start: float, clockwise: bool,
              taper: float = 0.0) -> str:
        """A helix on the circle of `sketch`: `pitch` metres, `revolutions` turns, starting `start` radians round;
        returns its name ('Helix/Spiral1'). API: the sketch selected, then IModelDoc2.InsertHelix(Reversed,
        Clockwised, Tapered, Outward, Helixdef swHelixDefinedByPitchAndRevolution 0, Height, Pitch, Revolution,
        TaperAngle, Startangle). VERIFY LIVE."""
        before = set(self.feature_names())
        self._doc.ClearSelection2(True)
        self._select_named(sketch, False, 0)
        self._doc.InsertHelix(False, clockwise, taper != 0, False, 0, pitch * revolutions, pitch, revolutions,
                              abs(taper), start)
        made = [n for n, t in self._all_features() if n not in before and t != "ProfileFeature"]
        if not made:
            raise CadError("A helix needs a sketch of one circle, sir.")
        return made[-1]

    def sweep(self, profile: str, path: str, cut: bool) -> None:
        """Sweep the closed `profile` sketch along `path` (a sketch or a helix), adding or cutting. API: profile
        selected with mark 1, path with mark 4; IFeatureManager.InsertProtrusionSwept4 (20 arguments) or
        InsertCutSwept5 (22). Obsolete since 2018 but simpler than ISweepFeatureData. Direction is
        swSweepBidirectional 1: live 2026-12-09, Direction 0 swept a spring's profile a quarter turn only."""
        self._doc.ClearSelection2(True)
        self._select_named(profile, False, 1)
        self._select_named(path, True, 4)
        fm = self._doc.FeatureManager
        if cut:
            feature = fm.InsertCutSwept5(False, True, 0, False, False, 0, 0, False, 0.0, 0.0, 0, 0, True, True, 0.0,
                                         True, False, False, False, False, 0.0, 1)
        else:
            feature = fm.InsertProtrusionSwept4(False, True, 0, False, False, 0, 0, False, 0.0, 0.0, 0, 0, True, True,
                                                True, 0.0, True, False, 0.0, 1)
        if feature is None:
            raise CadError(f"SolidWorks wouldn't sweep {profile} along {path}, sir: the profile has to be one "
                           "closed shape, and the path one curve.")

    def loft(self, profiles: list[str], cut: bool) -> None:
        """Loft through the closed `profiles` in order, adding or cutting. API: each profile selected with mark 1;
        IFeatureManager.InsertProtrusionBlend2 (18 arguments) or InsertCutBlend (12). VERIFY LIVE."""
        self._doc.ClearSelection2(True)
        for i, name in enumerate(profiles):
            self._select_named(name, i > 0, 1)
        fm = self._doc.FeatureManager
        if cut:
            feature = fm.InsertCutBlend(False, True, False, 1.0, 0, 0, False, 0.0, 0.0, 0, True, True)
        else:
            feature = fm.InsertProtrusionBlend2(False, True, False, 1.0, 0, 0, 1.0, 1.0, False, False, False, 0.0,
                                                0.0, 0, True, True, True, 0)
        if feature is None:
            raise CadError("SolidWorks wouldn't loft those, sir: each profile has to be one closed shape, on its "
                           "own plane.")

    def round_faces(self) -> list[FaceInfo]:
        """The solid's cylindrical faces (shanks and holes), for threads."""
        return [f for f in self.faces() if f.cyl_axis is not None]

    def _thread_edge(self, face: FaceInfo, near: Vec | None) -> Any:
        """The circular edge of a round face a thread starts from (fasteners.thread_start). API: IFace2.GetEdges;
        IEdge.GetCurve; ICurve.IsCircle, CircleParams (centre xyz, axis xyz, radius)."""
        circles = []
        for edge in _val(face.handle.GetEdges) or ():
            curve = _val(edge.GetCurve)
            if curve is not None and _val(curve.IsCircle):
                circles.append((edge, _vec(_val(curve.CircleParams), 7)[:3]))
        if not circles:
            raise CadError("That round face has no circular edge to start a thread from, sir.")
        lo, hi = self._need_box()
        middle = tuple((a + b) / 2 for a, b in zip(lo, hi))
        i = thread_start([c for _, c in circles], face.cyl_axis, middle, near)
        return circles[i][0]

    def thread(self, face: FaceInfo, near: Vec | None, t: ThreadSize, length: float | None, inside: bool) -> str:
        """A real (modelled) metric thread on a shank or in a hole, `length` metres from its start edge or the
        whole face; returns its name. API: IFeatureManager.CreateDefinition(swFmSweepThread 87) ->
        IThreadFeatureData; InitializeThreadData; Type 'Metric Die' (outside) or 'Metric Tap' (inside); Size
        ('M8x1.25'); Edge; ThreadMethod swThreadMethod_Cut 0; EndCondition swThreadEndCondition_Blind 0;
        BlindDepth; IFeatureManager.CreateFeature. A size the profile lacks: the nearest one with DiameterOverride/
        Diameter and PitchOverride/Pitch. Checked live 2026-12-09 (M8 on an 8 mm rod)."""
        edge = self._thread_edge(face, near)
        depth = length if length else along_axis(face)
        fm = self._doc.FeatureManager
        nearest = min(COARSE_PITCH, key=lambda k: (abs(float(k[1:]) - t.diameter), -float(k[1:])))
        for override in (False, True):
            data = fm.CreateDefinition(87)
            data.InitializeThreadData()
            data.Type = "Metric Tap" if inside else "Metric Die"
            if override:
                data.Size = solidworks_size(ThreadSize(nearest, float(nearest[1:]), COARSE_PITCH[nearest]))
                data.DiameterOverride = True
                data.Diameter = t.diameter / 1000
                data.PitchOverride = True
                data.Pitch = t.pitch / 1000
            else:
                data.Size = solidworks_size(t)
            data.Edge = edge
            data.ThreadMethod = 0
            data.EndCondition = 0
            data.BlindDepth = depth
            try:
                feature = fm.CreateFeature(data)
            except Exception:  # noqa: BLE001 - a COM error is a refusal too
                feature = None
            if feature is not None:
                return str(_val(feature.Name))
        raise CadError(f"SolidWorks wouldn't thread that {'hole' if inside else 'shank'} {t.name}, sir.")

    def cosmetic_thread(self, face: FaceInfo, near: Vec | None, t: ThreadSize, length: float | None,
                        inside: bool) -> str:
        """A cosmetic thread (drawn, not modelled: light for printing a tapped hole or a bolt's look); returns its
        name. API: the start edge selected; IFeatureManager.InsertCosmeticThread3(Standard swStandardISO 8,
        StandardType, Size, Diameter (a shank's minor, a hole's nominal), EndType swEndConditionBlind 0 or
        swEndConditionThrough 2, Depth, Note). VERIFY LIVE."""
        edge = self._thread_edge(face, near)
        self._doc.ClearSelection2(True)
        if not edge.Select4(False, _nothing()):
            raise CadError("I couldn't select that thread's edge, sir.")
        dia = t.diameter / 1000 if inside else (t.diameter - 1.0825 * t.pitch) / 1000
        end, depth = (0, length) if length else ((2, 0.0) if inside else (0, along_axis(face)))
        feature = self._doc.FeatureManager.InsertCosmeticThread3(8, "Machine Threads", solidworks_size(t), dia, end,
                                                                 depth, t.name)
        if feature is None:
            raise CadError(f"SolidWorks wouldn't mark an {t.name} cosmetic thread there, sir.")
        return str(_val(feature.Name))

    def hole_wizard(self, on: str, near: Vec | None, positions: list[tuple[float, float]], kind: str, size: str,
                    depth: float | None) -> str:
        """Hole Wizard holes of an ISO screw size ('M4') at `positions` (metres, in the plane's two model axes), blind
        to `depth` metres or through all; returns the feature's name. kind: counterbore (socket head cap screw),
        countersink (countersunk socket screw), clearance, or tapped (SolidWorks' tapped hole through; blind, a
        tap-drill hole and a cosmetic thread, since a blind tapped hole keeps no depth set through the API).
        API: IFeatureManager.CreateDefinition(swFmHoleWzd 25) -> IWizardHoleFeatureData2; InitializeHole(type,
        swStandardISO 8, fastener type, size, swEndCondBlind 0 / ThroughAll 1); the face selected;
        CreateFeature. HoleWizard makes one hole whatever is selected (live 2026-12-09), so its position sketch
        (the first subfeature) is then edited: its point moved (ISketchPoint.SetCoords) and the rest added
        (CreatePoint). A blind depth is set after the hole is made: GetDefinition, AccessSelections, HoleDepth,
        ModifyDefinition (SolidWorks' default is 100 mm). Checked live: M4 of each kind on a 10 mm plate."""
        if kind not in _WIZARD:
            raise CadError("I can make tapped, counterbore, countersink or clearance holes, sir.")
        hole_type, fastener = _WIZARD[kind]
        blind_tap = kind == "tapped" and depth is not None
        if blind_tap:
            hole_type, fastener = _WIZARD["tap drill"]
        before = set(self.feature_names())
        self._select_target(on, near)
        fm = self._doc.FeatureManager
        data = fm.CreateDefinition(25)
        data.InitializeHole(hole_type, 8, fastener, size, 1 if depth is None else 0)
        feature = fm.CreateFeature(data)
        try:
            if feature is None:
                raise CadError(f"SolidWorks wouldn't make those {size} {kind} holes there, sir.")
            if depth is not None:
                for method in ("GetDefinition", "ModifyDefinition"):
                    if hasattr(feature, "_FlagAsMethod"):
                        feature._FlagAsMethod(method)
                d = feature.GetDefinition()
                d.AccessSelections(self._doc, _nothing())
                d.HoleDepth = depth
                if not feature.ModifyDefinition(d, self._doc, _nothing()):
                    raise CadError(f"SolidWorks wouldn't make those {size} holes {depth * 1000:g} mm deep, sir.")
            normal = self._place_wizard_points(feature, positions)
        except Exception:
            self._drop_new(before)
            raise
        if blind_tap:
            try:
                self._thread_wizard_holes(positions, normal, thread_size(size), depth)
            except Exception as e:  # noqa: BLE001 - a COM error too: the holes go with it
                self._drop_new(before)
                if isinstance(e, CadError):
                    raise
                raise CadError(f"SolidWorks wouldn't mark the thread in those {size} holes, sir.") from e
        return str(_val(feature.Name))

    def _thread_wizard_holes(self, positions: list[tuple[float, float]], normal: int, t: ThreadSize,
                             depth: float) -> None:
        """A cosmetic thread in each blind tap-drill hole just made, the hole nearest each position. The faces are
        read again for every thread: live 2026-12-09, a face read before a new feature was a dead handle."""
        drill = _TAP_DRILL.get(t.name, t.diameter - 1.0825 * t.pitch)
        u, v = [i for i in range(3) if i != normal]
        for pos in positions:
            at = {u: pos[0], v: pos[1]}
            holes = [f for f in self.round_faces() if f.cyl_inward and abs(f.cyl_radius * 2000 - drill) <= 0.05]
            if not holes:
                raise CadError(f"I couldn't find the {t.name} holes to thread, sir.")
            face = min(holes, key=lambda f: sum(((f.box_min[i] + f.box_max[i]) / 2 - at[i]) ** 2 for i in (u, v)))
            self.cosmetic_thread(face, None, t, max(depth - 2 * t.pitch / 1000, depth / 2), inside=True)

    def _place_wizard_points(self, feature: Any, positions: list[tuple[float, float]]) -> int:
        """Move the Hole Wizard's one position point to the first position and add the others; returns the model
        axis normal to the sketch."""
        sub = _val(feature.GetFirstSubFeature)
        if sub is None:
            raise CadError("SolidWorks made the hole without a position sketch, sir.")
        self._doc.ClearSelection2(True)
        sub.Select2(False, 0)
        self._doc.EditSketch()
        sm = self._doc.SketchManager
        try:
            sketch = _val(sm.ActiveSketch)
            xform = tuple(float(v) for v in _val(_val(sketch.ModelToSketchTransform).ArrayData))
            normal = plane_axes(xform)[0]
            points = list(_val(sketch.GetSketchPoints2) or ())
            if not points:
                raise CadError("SolidWorks made the hole without a position point, sir.")
            x, y = to_sketch(xform, positions[0])
            points[0].SetCoords(x, y, 0.0)
            sm.AddToDB = True
            try:
                for pos in positions[1:]:
                    x, y = to_sketch(xform, pos)
                    if sm.CreatePoint(x, y, 0.0) is None:
                        raise CadError("SolidWorks wouldn't place every hole, sir.")
            finally:
                sm.AddToDB = False
        finally:
            sm.InsertSketch(True)
        self._doc.ForceRebuild3(False)
        return normal

    def rib(self, sketch: str, thickness: float, both: bool, flip: bool) -> None:
        """A rib from an open sketch (a line between walls), `thickness` metres, both sides of the line or one.
        Tried each way until SolidWorks takes it: in the sketch's plane or normal to it, towards either side.
        API: the sketch selected; IFeatureManager.InsertRib(Is2Sided, ReverseThicknessDir, Thickness,
        ReferenceEdgeIndex, ReverseMaterialDir, IsDrafted, DraftOutward, DraftAngle, IsNormToSketch,
        IsDraftedFromWall), returns nothing. Checked live 2026-12-09: a 3 mm rib in a shelled box added
        56 x 18 x 3 mm from an upright sketch (in its plane), and 36 x 18 x 3 from a line on the open top (normal
        to it)."""
        before = set(self.feature_names())
        for normal in (False, True):
            for reverse in (flip, not flip):
                self._select_named(sketch, False, 0)
                self._doc.FeatureManager.InsertRib(both, False, thickness, 0, reverse, False, False, 0.0, normal,
                                                   False)
                if set(self.feature_names()) - before:
                    return
        raise CadError(f"SolidWorks wouldn't make a rib from {sketch}, sir: a rib grows from an open line sketched "
                       f"at the top of the walls, like on an open box's top face, down to the floor and out to the "
                       f"walls around it.")

    def draft(self, faces: list[str], neutral: str, angle: float, near: Vec | None) -> int:
        """Lean the named faces ('front face', ...) by `angle` radians from the `neutral` face, narrowing away from
        it. API: the neutral face selected with mark 1 and the faces to draft with mark 2, each hit by a ray fired
        from 1 mm outside it (IModelDocExtension.SelectByRay(x, y, z, dx, dy, dz,
        RayRadius, swSelFACES 2, Append, Mark, Option): SelectByID2 picks what the view shows, and live missed the
        back and left faces); IFeatureManager.InsertMultiFaceDraft(Angle, FlipDir,
        EdgeDraft, PropType, IsStepDraft, IsBodyDraft). The ray aims at a point surely on the face
        (_point_on), not its middle, which an engraving may have taken. Live 2026-12-09: selecting them as entities with
        SelectData marks made SolidWorks throw and stop working until restarted; FlipDir False flared the sides
        out. faces ['sides']: every face not parallel to the neutral one, round ones too (a revolve has no front
        face; live 2026-12-10). Returns how many faces were drafted."""
        box = self._need_box()
        all_faces = self.faces()
        base = pick_face(all_faces, box, neutral, near)
        if list(faces) == ["sides"]:
            up = base.normal or (0.0, 1.0, 0.0)
            chosen = [f for f in all_faces if f is not base and not (
                f.planar and f.normal is not None and abs(sum(a * b for a, b in zip(f.normal, up))) > 0.999)]
            if not chosen:
                raise CadError(f"There are no sides to draft from the {neutral}, sir.")
        else:
            chosen = [pick_face(all_faces, box, f, None) for f in faces]
        picked = [base] + chosen
        self._doc.ClearSelection2(True)
        for i, face in enumerate(picked):
            on, n = _point_and_normal(face)
            n = n or (0.0, 0.0, 0.0)
            start = tuple(on[k] + n[k] * 0.001 for k in range(3))
            if not self._doc.Extension.SelectByRay(*start, *(-v for v in n), 0.0002, _SEL_FACES, i > 0,
                                                   1 if i == 0 else 2, 0):
                raise CadError("I couldn't select those faces to draft, sir.")
        if self._doc.FeatureManager.InsertMultiFaceDraft(angle, True, False, 0, False, False) is None:
            raise CadError(f"SolidWorks wouldn't draft those faces from the {neutral}, sir.")
        return len(chosen)

    def dome(self, face: str, height: float, near: Vec | None) -> None:
        """A dome `height` metres on a face. API: the face selected with mark 1; IModelDoc2.InsertDome(Height,
        ReverseDir, DoEllipticSurface), returns nothing. Checked live 2026-12-09: 5 mm on a 40 mm disc added the
        spherical cap's 3,207 mm3."""
        before = set(self.feature_names())
        target = pick_face(self.faces(), self._need_box(), face, near)
        self._doc.ClearSelection2(True)
        if not self._select_marked(target.handle, False, 1):
            raise CadError(f"I couldn't select the {face}, sir.")
        self._doc.InsertDome(height, False, False)
        if not set(self.feature_names()) - before:
            raise CadError(f"SolidWorks wouldn't dome the {face}, sir.")

    def text(self, on: str, text: str, height: float, center: tuple[float, float], angle: float, depth: float,
             emboss: bool, near: Vec | None) -> None:
        """Text `height` metres tall, centred on `center` (the plane's two model axes) and turned `angle` radians,
        cut `depth` metres in, or raised that much when `emboss`. API: IModelDoc2.InsertSketchText(x, y, z, Text,
        Alignment, FlipDirection, HorizontalMirror, WidthFactor, SpaceBetweenChars) in an open sketch, both
        factors 100 (%: live, a spacing of 0 piles the letters up and no feature takes them); ISketchText
        GetTextFormat / SetTextFormat(UseDoc False, ITextFormat with CharHeight, Escapement); its edges
        (GetEdges, IEdge.GetStartVertex) give where it landed in the model, and SetCoordinates moves it so its
        middle is on the point. Checked live 2026-12-09: 'JARVIS' 8 mm tall engraved 1 mm."""
        self._select_target(on, near)
        before = set(self.feature_names())
        sm = self._doc.SketchManager
        sm.InsertSketch(True)
        try:
            sketch = _val(sm.ActiveSketch)
            xform = tuple(float(v) for v in _val(_val(sketch.ModelToSketchTransform).ArrayData))
            _, u, v = plane_axes(xform)
            sm.AddToDB = True
            try:
                x, y = to_sketch(xform, center)
                written = self._doc.InsertSketchText(x, y, 0.0, text, 0, 0, 0, 100, 100)
                if written is None:
                    raise CadError("SolidWorks wouldn't write that text, sir.")
                for method in ("GetTextFormat", "SetTextFormat", "SetCoordinates"):
                    if hasattr(written, "_FlagAsMethod"):
                        written._FlagAsMethod(method)
                fmt = written.GetTextFormat()
                fmt.CharHeight = height
                fmt.Escapement = angle
                written.SetTextFormat(False, fmt)
                points = [_vec(_val(_val(e.GetStartVertex).GetPoint)) for e in (_val(written.GetEdges) or ())]
                if points:
                    mid = [(min(q[i] for q in points) + max(q[i] for q in points)) / 2 for i in (u, v)]
                    x, y = to_sketch(xform, (2 * center[0] - mid[0], 2 * center[1] - mid[1]))
                    written.SetCoordinates(x, y, 0.0)
            finally:
                sm.AddToDB = False
        except Exception:
            sm.InsertSketch(True)
            self._drop_new(before)
            raise
        self._finish_sketch()
        try:
            (self.extrude if emboss else self.cut)(depth)
        except CadError:
            self._drop_new(before)
            raise

    # --- what the cad_api tool needs (jarvis.tools.cad_api) ---------------------------------------------------

    def api_roots(self) -> dict[str, Any]:
        """The active document's five objects cad_api calls start from; never ISldWorks itself."""
        doc = self._doc
        return {"doc": doc, "features": _val(doc.FeatureManager), "sketches": _val(doc.SketchManager),
                "selection": _val(doc.SelectionManager), "extension": _val(doc.Extension)}

    def leave_sketch(self) -> None:
        """Close a sketch being edited (ISketchManager.ActiveSketch; InsertSketch(True) toggles it shut), so a
        batch starts from the part, as a cad_build step does."""
        sm = self._doc.SketchManager
        if _val(sm.ActiveSketch) is not None:
            sm.InsertSketch(True)

    def pick(self, what: str, append: bool, mark: int, near: Vec | None) -> None:
        """A cad_api select step, in cad_build's words: a face by direction ('top face', near), edges by kind
        ('vertical edges'), a main plane ('front'), or a feature, sketch or plane by its tree name. `append` adds
        to the selection (else it is cleared first); `mark` is the selection mark a command may ask for."""
        key = what.lower().strip()
        if not append:
            self._doc.ClearSelection2(True)
        if _is_face(key):
            face = pick_face(self.faces(), self._need_box(), key, near)
            if not self._select_marked(face.handle, append, mark):
                raise CadError(f"I couldn't select the {key}, sir.")
            return
        if "edge" in key:
            for i, e in enumerate(select_edges(self.edges(), self._need_box(), edge_selector(key))):
                if not self._select_marked(e.handle, append or i > 0, mark):
                    raise CadError(f"I couldn't select the {key}, sir.")
            return
        plane = _PLANES.get(key.removesuffix(" plane").strip())
        if plane is not None:
            if not self._doc.Extension.SelectByID2(plane, "PLANE", 0.0, 0.0, 0.0, append, mark, _nothing(), 0):
                raise CadError(f"I couldn't select the {key} plane, sir.")
            return
        self._select_named(what.strip(), append, mark)

    def feature_errors(self, names: list[str]) -> list[tuple[str, int]]:
        """Rebuild, then the named features that report an error (not a mere warning): (name, code). API:
        IModelDoc2.ForceRebuild3(TopOnly False); IFeature.GetErrorCode2(out IsWarning) returns the
        swFeatureError_e code, 0 for none."""
        import pythoncom  # type: ignore[import-not-found]
        from win32com.client import VARIANT  # type: ignore[import-not-found]
        self._doc.ForceRebuild3(False)
        bad = []
        for f in self._feature_objects():
            name = str(_val(f.Name))
            if name not in names:
                continue
            if hasattr(f, "_FlagAsMethod"):
                f._FlagAsMethod("GetErrorCode2")
            warning = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)
            code = int(f.GetErrorCode2(warning) or 0)
            if code and not warning.value:
                bad.append((name, code))
        return bad

    def undo_once(self) -> None:
        """SolidWorks' own undo, one step: IModelDoc2.EditUndo2(1)."""
        self._doc.EditUndo2(1)

    def redo_once(self) -> None:
        """SolidWorks' own redo, one step: IModelDoc2.EditRedo2(1)."""
        self._doc.EditRedo2(1)

    def dimensions(self) -> list[tuple[str, float, bool]]:
        """(name like 'D1@Boss-Extrude1', value in metres or radians, True if an angle) of every dimension of
        the modelling features and their sketches. API: IFeature.GetFirstDisplayDimension /
        GetNextDisplayDimension; IDisplayDimension.GetDimension2(0) (IDimension.FullName, SystemValue);
        IDisplayDimension.Type2, 3 = angular (live: an extrusion depth 2, a revolve angle 3, a radius 5)."""
        out = []
        for f in self._feature_objects():
            if str(_val(f.GetTypeName2)) in _NOT_MODELLING:
                continue
            try:
                dd = _val(f.GetFirstDisplayDimension)
                while dd is not None:
                    dim = dd.GetDimension2(0)
                    name = str(_val(dim.FullName)).rsplit("@", 1)[0]  # drop "@Part1.Part"
                    out.append((name, float(_val(dim.SystemValue)), int(_val(dd.Type2)) == 3))
                    dd = f.GetNextDisplayDimension(dd)
            except Exception:  # noqa: BLE001 - a feature without dimensions
                continue
        return list(dict.fromkeys(out))

    def set_dimension(self, name: str, value: float) -> None:
        """Change a dimension by name (value in metres, or radians for an angle) and rebuild.
        API: IModelDoc2.Parameter(Name) -> IDimension.SystemValue; IModelDoc2.EditRebuild3 (a property under
        late binding: reading it rebuilds; checked live)."""
        prm = self._doc.Parameter(name)
        if prm is None:
            raise CadError(f"There is no dimension called {name}, sir.")
        prm.SystemValue = value
        if not _val(self._doc.EditRebuild3):
            raise CadError(f"SolidWorks couldn't rebuild the part with {name} changed, sir.")

    def set_material(self, name: str) -> None:
        """Set the material from the SOLIDWORKS Materials library by its exact name ('ABS', '1060 Alloy').
        API: IPartDoc.SetMaterialPropertyName2(Configuration, Database, Name) (checked live: the mass follows);
        it says nothing back, so the name is read again to see it took."""
        config = str(_val(_val(self._doc.ConfigurationManager.ActiveConfiguration).Name))
        self._doc.SetMaterialPropertyName2(config, "SOLIDWORKS Materials", name)
        if (self.material() or "").lower() != name.lower():
            raise CadError(f"SolidWorks has no material called {name}, sir. Its library names are like ABS, "
                           f"PC High Viscosity, Nylon 6/10, 1060 Alloy, 6061 Alloy, AISI 304, Plain Carbon Steel.")

    def shell(self, thickness: float, open_face: str, near: Vec | None = None) -> None:
        """Hollow the part to a wall thickness (metres) with the top or bottom face removed.
        API: select the face (IEntity.Select4), then IModelDoc2.InsertFeatureShell(Thickness, Outward = False).
        Checked live: 2 mm, top open (it returns nothing, so success is judged by the new feature). A curved face
        looking that way stands in for a missing flat one: a lofted hull's deck rising to the bow."""
        face = pick_face(self.faces(), self._need_box(), open_face, near,
                         normal_of=lambda f: _point_and_normal(f)[1])
        self._doc.ClearSelection2(True)
        if not face.handle.Select4(False, _nothing()):
            raise CadError(f"I couldn't select the {open_face} face, sir.")
        n = len(self._all_features())
        self._doc.InsertFeatureShell(thickness, False)
        if len(self._all_features()) == n:
            raise CadError("SolidWorks wouldn't shell the part, sir. The walls may be too thick for it.")

    def edges_for(self, which: str) -> list[EdgeInfo]:
        """The edges a selector word means, computed from this part's geometry (see jarvis.cad.geometry)."""
        return select_edges(self.edges(), self._need_box(), which)

    def planes(self) -> list[str]:
        """The reference planes made in this part (not Front, Top, Right), by name."""
        main = set(_PLANES.values())
        return [n for n, t in self._all_features() if t == "RefPlane" and n not in main]

    def view(self) -> str:
        """A picture of the part from the isometric view, zoomed to fit, as base64 JPEG (for Claude to look at).
        API: IModelDoc2.ShowNamedView2("*Isometric", swIsometricView 7); IModelDoc2.ViewZoomtofit2;
        IModelDoc2.SaveBMP(FileName, Width, Height) writes the graphics area (checked live 2026-12-10, 1400 x 900).
        The file is a temporary one, deleted at once."""
        from PIL import Image
        self._doc.ShowNamedView2("*Isometric", 7)
        self._doc.ViewZoomtofit2()
        fd, path = tempfile.mkstemp(suffix=".bmp", dir=tempfile.gettempdir())
        os.close(fd)
        try:
            if not self._doc.SaveBMP(path, 1400, 900):
                raise CadError("SolidWorks couldn't take a picture of the part, sir.")
            with Image.open(path) as image:
                out = io.BytesIO()
                image.convert("RGB").save(out, "JPEG", quality=85)
        finally:
            try:
                os.remove(path)
            except OSError:  # held by something a moment longer: the picture is still good
                log.warning("couldn't delete the part's picture file %s", path)
        return base64.b64encode(out.getvalue()).decode("ascii")

    def feature_names(self) -> list[str]:
        """Every feature of the tree by name, in order (the tools layer diffs these to know what a step made)."""
        return [n for n, _ in self._all_features()]

    def delete_features(self, names: list[str]) -> None:
        """Delete the named features with their absorbed sketches: how "undo that" removes a step. SolidWorks'
        own undo (EditUndo2) counts internal steps, and live 2026-12-08 one sketch took three of them.
        One at a time, newest first: live 2026-12-08, with a cut and its sketch selected together only the cut went.
        The tree is read again before each one, so a sketch that already went with its feature is skipped.
        API: IFeature.Select2(Append = False, Mark = 0), then IModelDocExtension.DeleteSelection2(swDelete_Absorbed
        = 1) (checked live)."""
        for name in reversed(list(dict.fromkeys(names))):
            f = next((x for x in self._feature_objects() if str(_val(x.Name)) == name), None)
            if f is None:
                continue
            self._doc.ClearSelection2(True)
            if not f.Select2(False, 0):
                raise CadError("SolidWorks wouldn't let me select that step to remove it, sir.")
            if not self._doc.Extension.DeleteSelection2(1):
                raise CadError("SolidWorks wouldn't remove that step, sir.")

    def _drop_new(self, before: set[str]) -> None:
        """Delete whatever appeared in the tree since `before` (a sketch SolidWorks refused to finish)."""
        new = [n for n in self.feature_names() if n not in before]
        if new:
            self.delete_features(new)

    # --- files --------------------------------------------------------------------------------------

    def save_as(self, path: str) -> None:
        """Save the document under `path` (it takes that name). API: IModelDocExtension.SaveAs3 with
        swSaveAsOptions_Silent (1) only."""
        ok = self._doc.Extension.SaveAs3(real_path(path), 0, 1, _nothing(), _nothing(), _byref_long(), _byref_long())
        if not ok:
            raise CadError("SolidWorks wouldn't save the part there, sir.")

    def save(self) -> None:
        """Save the document under its own name. API: IModelDoc2.Save3(swSaveAsOptions_Silent = 1, ByRef Errors,
        ByRef Warnings) -> True when saved (checked live 2026-12-08)."""
        if not self._doc.Save3(1, _byref_long(), _byref_long()):
            raise CadError("SolidWorks wouldn't save it, sir.")

    def export(self, path: str) -> None:
        """Save a copy to `path`; the format follows the extension (.step, .stl, .pdf for a drawing).
        API: IModelDocExtension.SaveAs3(Name, Version = 0, Options, ExportData = Nothing,
        AdvancedSaveAsOptions = Nothing, ByRef Errors, ByRef Warnings), Options = swSaveAsOptions_Silent (1) +
        swSaveAsOptions_Copy (2) so the open document keeps its own name. Checked live: STEP and STL, and the
        open part kept its name."""
        ok = self._doc.Extension.SaveAs3(real_path(path), 0, 1 | 2, _nothing(), _nothing(), _byref_long(), _byref_long())
        if not ok:
            raise CadError("SolidWorks wouldn't save that file, sir.")


class SwAssembly(SwPart):
    """An open assembly (IAssemblyDoc). Parts are placed by mating their own Front, Top and Right planes and their
    "Axis Y" to reference planes and axes the assembly makes at the asked offsets, never by picking faces.

    Live facts (SolidWorks 2026, 2026-12-08): AddComponent5's X, Y, Z put the part's BOUNDING-BOX CENTRE there,
    so the mates do the real placing; the first component inserted is fixed (unfixed here before its mates); an
    assembly's newest feature is always the Mates folder, so new planes and axes are found by name; making a
    plane or axis clears the selection, so they are made before the mate's two picks; a mate SolidWorks can't
    solve still returns a Mate with ErrorStatus != 1 and stays in the tree until deleted."""

    def __init__(self, doc: Any, app: Any = None) -> None:
        super().__init__(doc, app)
        self._planes: dict[tuple[str, float], str] = {}
        self._axes: dict[tuple[float, float], str] = {}

    @property
    def _base(self) -> str:
        return self.title.rsplit(".", 1)[0] if self.title.lower().endswith(".sldasm") else self.title

    def _select(self, name: str, kind: str, append: bool, mark: int = 1) -> None:
        if not self._doc.Extension.SelectByID2(name, kind, 0, 0, 0, append, mark, _nothing(), 0):
            self._doc.ClearSelection2(True)
            raise CadError(f"SolidWorks couldn't find {name.split('@')[0]} to line things up with, sir.")

    def _component_ref(self, comp: str, what: str) -> str:
        return f"{what}@{comp}@{self._base}"

    def insert(self, path: str, at: Vec) -> str:
        """Insert a part file near `at` (metres); returns the component's name ('Gearbox - Plate-1').
        API: IAssemblyDoc.AddComponent5(Name, swAddComponentConfigOptions_CurrentSelectedConfig = 0, "", False, "",
        X, Y, Z); IComponent2.Name2. Checked live.

        Live 2026-12-08: AddComponent5 returns None for a part file that isn't open, and Jarvis closes his parts
        once they're saved. So a part that isn't open is opened silently (OpenDoc6), the assembly brought back to
        the front (ActivateDoc3), the part added, and the part's own window closed (CloseDoc): the assembly keeps
        it loaded. A part already open is left as it is."""
        path = real_path(path)
        opened = None
        if self._app is not None and self._app.GetOpenDocumentByName(path) is None:
            doc = self._app.OpenDoc6(path, 1, 1, "", _byref_long(), _byref_long())
            if doc is not None:
                opened = str(_val(doc.GetTitle))
                self._app.ActivateDoc3(self.title, False, 1, _byref_long())
        try:
            comp = self._doc.AddComponent5(path, 0, "", False, "", float(at[0]), float(at[1]), float(at[2]))
        finally:
            if opened is not None:
                self._app.CloseDoc(opened)
        if comp is None:
            raise CadError(f"SolidWorks wouldn't insert {path.replace(chr(92), '/').rsplit('/', 1)[-1]}, sir.")
        return str(_val(comp.Name2))

    def remove(self, comp: str) -> None:
        """Take a component out again, with its mates (a placement whose mates failed). API: SelectByID2 of the
        component ('Name-1@Assembly', "COMPONENT"), then IModelDoc2.EditDelete."""
        self._doc.ClearSelection2(True)
        self._select(f"{comp}@{self._base}", "COMPONENT", False, 0)
        self._doc.EditDelete()
        self._doc.ClearSelection2(True)

    def _plane(self, base: str, offset: float) -> str:
        """An assembly plane `offset` metres from one of its own planes (the plane itself at 0). Reused."""
        if abs(offset) < 1e-9:
            return base
        key = (base, round(offset, 9))
        if key not in self._planes:
            self._doc.ClearSelection2(True)
            self._select(base, "PLANE", False, 0)
            feature = self._doc.FeatureManager.InsertRefPlane(8 | (256 if offset < 0 else 0), abs(offset), 0, 0, 0, 0)
            self._doc.ClearSelection2(True)
            if feature is None:
                raise CadError("SolidWorks wouldn't make a placing plane in the assembly, sir.")
            self._planes[key] = str(_val(feature.Name))
        return self._planes[key]

    def _axis(self, x: float, z: float) -> str:
        """An assembly axis parallel to Y through (x, z): where a plane x from the Right plane meets one z from the
        Front plane (live: + is +X and +Z). Reused for the same spot."""
        key = (round(x, 9), round(z, 9))
        if key not in self._axes:
            px, pz = self._plane("Right Plane", x), self._plane("Front Plane", z)
            before = {n for n, _ in self._all_features()}
            self._doc.ClearSelection2(True)
            self._select(px, "PLANE", False, 0)
            self._select(pz, "PLANE", True, 0)
            self._doc.InsertAxis2(True)
            self._doc.ClearSelection2(True)
            new = [n for n, t in self._all_features() if n not in before and t == "RefAxis"]
            if not new:
                raise CadError("SolidWorks wouldn't make a turning axis in the assembly, sir.")
            self._axes[key] = new[0]
        return self._axes[key]

    def _mate(self, kind: int, align: int, what: str, num: float = 1.0, den: float = 1.0) -> str:
        """Mate the two things selected. API: IAssemblyDoc.AddMate5(MateType, Align, Flip, Distance, DistanceAbsUpper,
        DistanceAbsLower, GearRatioNumerator, GearRatioDenominator, Angle, AngleAbsUpper, AngleAbsLower,
        ForPositioningOnly, LockRotation, WidthMateOption, ByRef ErrorStatus). A failed mate is deleted."""
        err = _byref_long()
        mate = self._doc.AddMate5(kind, align, False, 0.0, 0.0, 0.0, float(num), float(den), 0.0, 0.0, 0.0,
                                  False, False, 0, err)
        self._doc.ClearSelection2(True)
        code = getattr(err, "value", _MATE_OK)
        name = str(_val(mate.Name)) if mate is not None else ""
        if mate is None or code != _MATE_OK:
            if name:
                self._doc.Extension.SelectByID2(name, "MATE", 0, 0, 0, False, 0, _nothing(), 0)
                self._doc.EditDelete()
                self._doc.ClearSelection2(True)
            raise CadError(f"SolidWorks couldn't line up {what} that way, sir"
                           f"{' (it would be over-defined)' if code == 5 else ''}.")
        return name

    def _unfix(self, comp: str) -> None:
        """The first component is fixed by SolidWorks; mates place it instead. API: IAssemblyDoc.UnfixComponent
        on the selected component (harmless on one that isn't fixed). Checked live."""
        self._doc.ClearSelection2(True)
        self._select(f"{comp}@{self._base}", "COMPONENT", False, 0)
        self._doc.UnfixComponent()
        self._doc.ClearSelection2(True)

    def fix(self, comp: str, at: Vec, flip: bool) -> None:
        """Place a part that doesn't move: its Front, Top and Right planes on assembly planes z, y and x metres
        from the assembly's own. flip turns it upside down (about X: Front and Top anti-aligned)."""
        self._unfix(comp)
        x, y, z = (float(v) for v in at)
        top, front, right = self._plane("Top Plane", y), self._plane("Front Plane", z), self._plane("Right Plane", x)
        align = _ANTI_ALIGNED if flip else _ALIGNED
        for own, target, al in (("Front Plane", front, align), ("Top Plane", top, align), ("Right Plane", right, _ALIGNED)):
            self._select(self._component_ref(comp, own), "PLANE", False)
            self._select(target, "PLANE", True)
            self._mate(_MATE_COINCIDENT, al, comp)

    def turn_on_axis(self, comp: str, at: Vec, flip: bool) -> None:
        """Place a part that turns: its "Axis Y" on an assembly axis through (x, z), its Top plane at height y. Only
        turning about that axis stays free."""
        self._unfix(comp)
        x, y, z = (float(v) for v in at)
        axis, top = self._axis(x, z), self._plane("Top Plane", y)
        self._select(self._component_ref(comp, AXIS_Y), "AXIS", False)
        self._select(axis, "AXIS", True)
        self._mate(_MATE_COINCIDENT, _CLOSEST, comp)
        self._select(self._component_ref(comp, "Top Plane"), "PLANE", False)
        self._select(top, "PLANE", True)
        self._mate(_MATE_COINCIDENT, _ANTI_ALIGNED if flip else _ALIGNED, comp)

    def gear_mate(self, comp_a: str, comp_b: str, teeth_a: int, teeth_b: int) -> None:
        """Gear a to b about their "Axis Y": ratio teeth_a : teeth_b (checked live with two axes)."""
        self._select(self._component_ref(comp_a, AXIS_Y), "AXIS", False)
        self._select(self._component_ref(comp_b, AXIS_Y), "AXIS", True)
        self._mate(_MATE_GEAR, _CLOSEST, f"{comp_a} and {comp_b}", float(teeth_a), float(teeth_b))

    def turn_together(self, comp_a: str, comp_b: str) -> None:
        """Make two components on one axis turn as one (a gear on its shaft): their Right planes, which hold their
        Axis Y, coincident. Not a lock mate: live 2026-12-08, with lock mates dragging the input shaft left its gear
        behind (an angle mate on the shaft didn't drive the gear mates either); with the Right planes coincident a
        drag of the input shaft turned the whole gear train at its ratio."""
        self._select(self._component_ref(comp_a, "Right Plane"), "PLANE", False)
        self._select(self._component_ref(comp_b, "Right Plane"), "PLANE", True)
        self._mate(_MATE_COINCIDENT, _ALIGNED, f"{comp_a} and {comp_b}")

    def interferences(self) -> list[tuple[str, str, float]]:
        """Clashes over the whole assembly: (component, component, overlap in m^3). API:
        IAssemblyDoc.InterferenceDetectionManager; GetInterferences (IInterference.Components, .Volume); Done.
        Checked live."""
        mgr = _val(self._doc.InterferenceDetectionManager)
        try:
            found = _val(mgr.GetInterferences) or ()
            out = []
            for itf in found:
                comps = [str(_val(c.Name2)) for c in (_val(itf.Components) or ())]
                if len(comps) >= 2:
                    out.append((comps[0], comps[1], float(_val(itf.Volume))))
            return out
        finally:
            mgr.Done()
