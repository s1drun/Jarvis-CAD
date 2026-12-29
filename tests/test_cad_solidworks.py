"""The real adapter against a mock COM object: it pins which API calls are made and in what units. Nothing here
touches SolidWorks or needs pywin32."""

import math
import sys
import threading
import types
from unittest.mock import MagicMock

import pytest

from jarvis.cad import solidworks
from jarvis.cad.geometry import CadError
from jarvis.cad.shapes import Arc, Axis, Circle, Ellipse, Line, Point, Spline


@pytest.fixture(autouse=True)
def no_pythoncom(monkeypatch):
    monkeypatch.setattr(solidworks, "_nothing", lambda: None)
    monkeypatch.setattr(solidworks, "_byref_long", lambda: 0)
    monkeypatch.setattr(solidworks, "_byref_bool", lambda: False)
    monkeypatch.setattr(solidworks, "_doubles", lambda xs: list(xs))


def m(value):
    """A no-argument COM method as late binding gives it: a bound method returning the value."""
    return types.MethodType(lambda self: value, object())


def feature(name, type_name, nxt=None, subs=()):
    """A tree feature; subs: its subfeatures (name, type), as SolidWorks hangs a sketch or a cosmetic thread
    under the feature it belongs to."""
    f = MagicMock()
    f.Name, f.GetTypeName2, f.GetNextFeature = name, m(type_name), m(nxt)
    chain = None
    for sub_name, sub_type in reversed(subs):
        sub = MagicMock()
        sub.Name, sub.GetTypeName2, sub.GetNextSubFeature = sub_name, m(sub_type), m(chain)
        chain = sub
    f.GetFirstSubFeature = m(chain)
    return f


def part_with(*features):
    """A doc whose feature chain is `features` (name, type)."""
    chain = None
    objs = []
    for name, t in reversed(features):
        chain = feature(name, t, chain)
        objs.insert(0, chain)
    doc = MagicMock()
    doc.FirstFeature = m(objs[0] if objs else None)
    return doc, objs


def test_connect_without_pywin32_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "win32com", None)  # makes `import win32com.client` raise ImportError
    with pytest.raises(CadError) as e:
        solidworks.connect()
    assert str(e.value) == "SolidWorks control needs the pywin32 package, sir: run setup again after installing it."


def test_connect_attaches_and_never_launches(monkeypatch):
    fake_com(monkeypatch)
    client = sys.modules["win32com.client"]
    assert solidworks.connect()._app == "app"
    client.GetActiveObject.assert_called_once_with("SldWorks.Application")
    client.Dispatch.assert_not_called()


class FakeComError(Exception):
    """pywintypes.com_error as pywin32 raises it: the HRESULT is both .hresult and args[0]."""

    def __init__(self, hresult):
        super().__init__(hresult, "text", None, None)
        self.hresult = hresult


def fake_com(monkeypatch, get_active=None, events=None):
    """Fake pythoncom and win32com.client; `events` records CoInitialize and GetActiveObject calls in order."""
    events = events if events is not None else []
    client = MagicMock()

    def get(prog_id):
        events.append(("get", threading.get_ident()))
        if isinstance(get_active, BaseException):
            raise get_active
        return get_active if get_active is not None else "app"

    client.GetActiveObject.side_effect = get
    pythoncom = MagicMock()
    pythoncom.CoInitialize.side_effect = lambda: events.append(("init", threading.get_ident()))
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", MagicMock(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    return events


def in_thread(fn):
    out = []
    t = threading.Thread(target=lambda: out.append(fn()))
    t.start()
    t.join()
    return out[0]


def test_com_is_prepared_on_the_calling_thread_before_attaching(monkeypatch):
    events = fake_com(monkeypatch)
    in_thread(solidworks.connect)
    kinds = [k for k, _ in events]
    assert kinds == ["init", "get"]
    assert events[0][1] == events[1][1]  # initialised on the very thread that attaches


def test_com_is_prepared_once_per_thread_not_once_per_process(monkeypatch):
    events = fake_com(monkeypatch)

    def twice():
        solidworks.connect()
        solidworks.connect()

    in_thread(twice)
    in_thread(twice)
    assert [k for k, _ in events].count("init") == 2  # one per thread
    assert [k for k, _ in events].count("get") == 4


def test_a_failing_com_init_does_not_stop_connect_attaching(monkeypatch, caplog):
    events = fake_com(monkeypatch, "the app")
    # RPC_E_CHANGED_MODE: the thread was already initialised another way; attaching still works there.
    sys.modules["pythoncom"].CoInitialize.side_effect = FakeComError(-2147417850)
    with caplog.at_level("DEBUG", logger=solidworks.log.name):
        app = in_thread(solidworks.connect)
    assert app is not None and [k for k, _ in events] == ["get"]
    assert any("CoInitialize" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("hresult", [-2147221021, -2147221005, -2147221164])
def test_connect_not_running_or_not_installed(monkeypatch, hresult):
    fake_com(monkeypatch, FakeComError(hresult))
    with pytest.raises(CadError) as e:
        solidworks.connect()
    assert str(e.value) == solidworks.NOT_RUNNING


@pytest.mark.parametrize("hresult", [-2147418111, -2147417846])
def test_connect_when_solidworks_is_busy(monkeypatch, hresult):
    fake_com(monkeypatch, FakeComError(hresult))
    with pytest.raises(CadError) as e:
        solidworks.connect()
    assert str(e.value) == solidworks.BUSY
    assert "busy" in solidworks.BUSY and "isn't running" not in solidworks.BUSY


def test_connect_unknown_failure_is_logged_and_not_called_not_running(monkeypatch, caplog):
    fake_com(monkeypatch, FakeComError(-2147221008))  # CO_E_NOTINITIALIZED
    with caplog.at_level("WARNING", logger="jarvis.cad.solidworks"):
        with pytest.raises(CadError) as e:
            solidworks.connect()
    assert str(e.value) == solidworks.UNREACHABLE
    assert "isn't running" not in str(e.value)
    assert any("-2147221008" in r.getMessage() or r.exc_info for r in caplog.records)


def test_connect_failure_without_an_hresult_is_unknown(monkeypatch):
    fake_com(monkeypatch, OSError("odd"))
    with pytest.raises(CadError) as e:
        solidworks.connect()
    assert str(e.value) == solidworks.UNREACHABLE


def test_no_open_document():
    app = MagicMock()
    app.ActiveDoc = None
    with pytest.raises(solidworks.NoDocument, match="open with no document"):
        solidworks.SwApp(app).active_doc()


def test_title_kind_and_path_work_as_methods_or_properties():
    doc = MagicMock()
    doc.GetTitle, doc.GetType, doc.GetPathName = m("Bracket"), m(1), m("C:/p/a.SLDPRT")
    p = solidworks.SwPart(doc)
    assert (p.title, p.kind, p.path) == ("Bracket", "part", "C:/p/a.SLDPRT")
    doc2 = MagicMock()
    doc2.GetTitle, doc2.GetType, doc2.GetPathName = "A1", 2, ""
    q = solidworks.SwPart(doc2)
    assert (q.title, q.kind, q.path) == ("A1", "assembly", "")


def test_features_skip_folders_and_reference_geometry():
    doc, _ = part_with(("History", "HistoryFolder"), ("Top Plane", "RefPlane"), ("Origin", "OriginProfileFeature"),
                       ("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion"))
    p = solidworks.SwPart(doc)
    assert p.features() == [("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")]
    assert p.has_open_sketch() is False
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    assert solidworks.SwPart(doc).has_open_sketch() is True


def test_bounding_box_in_metres():
    doc = MagicMock()
    doc.GetPartBox.return_value = (-0.05, 0.0, -0.03, 0.05, 0.02, 0.03)
    assert solidworks.SwPart(doc).bounding_box() == ((-0.05, 0.0, -0.03), (0.05, 0.02, 0.03))


def test_mass_properties_and_material():
    doc = MagicMock()
    mp = MagicMock()
    doc.Extension.CreateMassProperty = m(mp)
    mp.Mass, mp.Volume, mp.SurfaceArea, mp.CenterOfMass = 0.5, 1e-4, 0.01, (0.0, 0.01, 0.0)
    doc.MaterialIdName = "SOLIDWORKS Materials|1060 Alloy|14"
    p = solidworks.SwPart(doc)
    assert p.mass_properties() == {"mass": 0.5, "volume": 1e-4, "surface_area": 0.01,
                                   "centre_of_mass": (0.0, 0.01, 0.0)}
    assert p.material() == "1060 Alloy"
    doc.MaterialIdName = ""
    assert p.material() is None


TOP = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 1.0)  # live: sketch y = -model z
FRONT = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


def sketching_part(xform=TOP):
    """A part with the Top plane, whose sketches open with the transform `xform`."""
    doc, objs = part_with(("Top Plane", "RefPlane"))
    sketch = feature("Sketch1", "ProfileFeature")
    objs[-1].GetNextFeature = m(sketch)  # the new sketch appears at the end of the chain
    doc.Extension.SelectByID2.return_value = True
    doc.SketchManager.ActiveSketch.ModelToSketchTransform.ArrayData = xform
    return doc, sketch


def test_a_sketch_maps_model_points_through_the_sketch_transform():
    doc, sketch = sketching_part(TOP)
    solidworks.SwPart(doc).sketch("top", [Line((0.0, 0.0), (0.01, 0.02)), Circle((0.03, 0.015), 0.004)])
    doc.Extension.SelectByID2.assert_called_once_with("Top Plane", "PLANE", 0.0, 0.0, 0.0, False, 0, None, 0)
    sm = doc.SketchManager
    # on the top plane the second number is model z, and sketch y runs the other way
    assert sm.CreateLine.call_args.args == (0.0, 0.0, 0.0, 0.01, -0.02, 0.0)
    assert sm.CreateCircleByRadius.call_args.args == (0.03, -0.015, 0.0, 0.004)
    assert sm.InsertSketch.call_count == 2  # in, then out
    assert sm.AddToDB is False  # left as it was found
    sketch.Select2.assert_called_once_with(False, 0)


def test_arcs_and_centerlines_on_the_front_plane():
    doc, _ = sketching_part(FRONT)
    solidworks.SwPart(doc).sketch("front", [Arc((0.0, 0.0), (0.02, 0.0), (0.01, 0.01)),
                                            Axis((0.0, -0.05), (0.0, 0.05))])
    sm = doc.SketchManager
    assert sm.Create3PointArc.call_args.args == (0.0, 0.0, 0.0, 0.02, 0.0, 0.0, 0.01, 0.01, 0.0)
    assert sm.CreateCenterLine.call_args.args == (0.0, -0.05, 0.0, 0.0, 0.05, 0.0)


def test_points_do_not_snap_while_drawing():
    doc, _ = sketching_part()
    seen = []
    doc.SketchManager.CreateLine.side_effect = lambda *a: seen.append(doc.SketchManager.AddToDB) or "line"
    solidworks.SwPart(doc).sketch("top", [Line((0.0, 0.0), (0.01, 0.0))])
    assert seen == [True]


def test_a_tilted_sketch_is_refused_and_closed():
    doc, _ = sketching_part((1.0, 0.0, 0.0, 0.0, 0.7071, 0.7071, 0.0, -0.7071, 0.7071, 0.0, 0.0, 0.0, 1.0))
    doc.Extension.DeleteSelection2.return_value = True
    with pytest.raises(CadError, match="square"):
        solidworks.SwPart(doc).sketch("top", [Circle((0.0, 0.0), 0.01)])
    doc.SketchManager.CreateCircleByRadius.assert_not_called()
    assert doc.SketchManager.InsertSketch.call_count == 2


def test_a_circle_solidworks_refuses_leaves_no_sketch_behind():
    plane = feature("Top Plane", "RefPlane")
    sketch = feature("Sketch1", "ProfileFeature")
    sketch.Select2.return_value = True
    plane.GetNextFeature = types.MethodType(lambda self: sketch if opened else None, object())
    opened = False

    def insert_sketch(_):
        nonlocal opened
        opened = True  # opening a sketch adds it to the tree, and it stays when the sketch is closed

    doc = MagicMock()
    doc.FirstFeature = m(plane)
    doc.Extension.SelectByID2.return_value = True
    doc.Extension.DeleteSelection2.return_value = True
    doc.SketchManager.InsertSketch.side_effect = insert_sketch
    doc.SketchManager.ActiveSketch.ModelToSketchTransform.ArrayData = TOP
    doc.SketchManager.CreateCircleByRadius.return_value = None
    with pytest.raises(CadError, match="circle"):
        solidworks.SwPart(doc).sketch("top", [Circle((0.0, 0.0), 0.005)])
    sketch.Select2.assert_called_once_with(False, 0)
    doc.Extension.DeleteSelection2.assert_called_once_with(1)
    doc.EditUndo2.assert_not_called()
    assert doc.SketchManager.AddToDB is False


def test_a_named_plane_is_selected_by_its_name():
    doc, _ = sketching_part(FRONT)
    solidworks.SwPart(doc).sketch("Plane1", [Circle((0.0, 0.0), 0.005)])
    doc.Extension.SelectByID2.assert_called_once_with("Plane1", "PLANE", 0.0, 0.0, 0.0, False, 0, None, 0)


def test_a_missing_named_plane_says_so():
    doc, _ = sketching_part()
    doc.Extension.SelectByID2.return_value = False
    with pytest.raises(CadError, match="no plane called Plane7"):
        solidworks.SwPart(doc).sketch("Plane7", [Circle((0.0, 0.0), 0.005)])
    doc.SketchManager.InsertSketch.assert_not_called()


def test_revolve_passes_20_arguments_angle_in_radians():
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    solidworks.SwPart(doc).revolve(math.pi)
    args = doc.FeatureManager.FeatureRevolve2.call_args.args
    assert len(args) == 20 and args[3] is False and args[8] == math.pi
    solidworks.SwPart(doc).revolve(2 * math.pi, cut=True)
    assert doc.FeatureManager.FeatureRevolve2.call_args.args[3] is True


def test_a_revolve_without_a_centerline_says_why():
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    doc.FeatureManager.FeatureRevolve2.return_value = None
    with pytest.raises(CadError, match="centerline"):
        solidworks.SwPart(doc).revolve(math.pi)


def test_extrude_and_cut_can_go_the_other_way():
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    solidworks.SwPart(doc).extrude(0.01, reverse=True)
    assert doc.FeatureManager.FeatureExtrusion3.call_args.args[2] is True
    solidworks.SwPart(doc).cut(0.01, reverse=True)
    assert doc.FeatureManager.FeatureCut4.call_args.args[2] is True


def test_an_offset_plane_flips_for_a_negative_offset():
    doc, _ = part_with(("Top Plane", "RefPlane"))
    doc.Extension.SelectByID2.return_value = True
    doc.FeatureManager.InsertRefPlane.return_value.Name = "Plane1"
    assert solidworks.SwPart(doc).plane("top", 0.03) == "Plane1"
    doc.FeatureManager.InsertRefPlane.assert_called_with(8, 0.03, 0, 0, 0, 0)
    solidworks.SwPart(doc).plane("top", -0.02)
    doc.FeatureManager.InsertRefPlane.assert_called_with(8 | 256, 0.02, 0, 0, 0, 0)


def display_dimension(full_name, value, kind):
    dd = MagicMock()
    dd.GetDimension2.return_value.FullName = full_name
    dd.GetDimension2.return_value.SystemValue = value
    dd.Type2 = kind
    return dd


def test_dimensions_are_read_from_each_modelling_feature():
    doc, objs = part_with(("Top Plane", "RefPlane"), ("Boss-Extrude1", "Extrusion"), ("Revolve1", "Revolution"))
    depth = display_dimension("D1@Boss-Extrude1@Part1.Part", 0.02, 2)
    angle = display_dimension("D1@Revolve1@Part1.Part", math.pi, 3)
    objs[1].GetFirstDisplayDimension = m(depth)
    objs[1].GetNextDisplayDimension.return_value = None
    objs[2].GetFirstDisplayDimension = m(angle)
    objs[2].GetNextDisplayDimension.return_value = None
    assert solidworks.SwPart(doc).dimensions() == [("D1@Boss-Extrude1", 0.02, False), ("D1@Revolve1", math.pi, True)]
    objs[0].GetFirstDisplayDimension.assert_not_called()  # planes are skipped


def test_set_dimension_changes_the_value_and_rebuilds():
    doc = MagicMock()
    doc.EditRebuild3 = True
    solidworks.SwPart(doc).set_dimension("D1@Boss-Extrude1", 0.03)
    doc.Parameter.assert_called_once_with("D1@Boss-Extrude1")
    assert doc.Parameter.return_value.SystemValue == 0.03


def test_an_unknown_dimension_says_so():
    doc = MagicMock()
    doc.Parameter.return_value = None
    with pytest.raises(CadError, match="no dimension called D9@Nothing"):
        solidworks.SwPart(doc).set_dimension("D9@Nothing", 0.03)


def test_set_material_uses_the_active_configuration_and_checks_it_took():
    doc = MagicMock()
    doc.ConfigurationManager.ActiveConfiguration.Name = "Default"
    doc.MaterialIdName = "SOLIDWORKS Materials|ABS|3"
    solidworks.SwPart(doc).set_material("ABS")
    doc.SetMaterialPropertyName2.assert_called_once_with("Default", "SOLIDWORKS Materials", "ABS")
    doc.MaterialIdName = ""
    with pytest.raises(CadError, match="no material called Unobtainium"):
        solidworks.SwPart(doc).set_material("Unobtainium")


def test_save_as_takes_the_new_name():
    doc = MagicMock()
    doc.Extension.SaveAs3.return_value = True
    solidworks.SwPart(doc).save_as("C:/x/Clock.SLDPRT")
    args = doc.Extension.SaveAs3.call_args.args
    assert args[0] == "C:/x/Clock.SLDPRT" and args[2] == 1  # silent, not a copy
    doc.Extension.SaveAs3.return_value = False
    with pytest.raises(CadError, match="save"):
        solidworks.SwPart(doc).save_as("C:/x/Clock.SLDPRT")


def test_extrude_passes_23_arguments_depth_in_metres():
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    solidworks.SwPart(doc).extrude(0.02)
    args = doc.FeatureManager.FeatureExtrusion3.call_args.args
    assert len(args) == 23 and args[3] == 0 and args[5] == 0.02
    solidworks.SwPart(doc).extrude(0.02, both=True)
    assert doc.FeatureManager.FeatureExtrusion3.call_args.args[3] == 6  # mid plane


def test_extrude_without_a_sketch_is_refused():
    doc, _ = part_with(("Boss-Extrude1", "Extrusion"))
    with pytest.raises(CadError, match="no sketch"):
        solidworks.SwPart(doc).extrude(0.02)
    doc.FeatureManager.FeatureExtrusion3.assert_not_called()


def test_cut_passes_27_arguments_blind_or_through():
    doc, _ = part_with(("Sketch2", "ProfileFeature"))
    p = solidworks.SwPart(doc)
    p.cut(0.005)
    args = doc.FeatureManager.FeatureCut4.call_args.args
    assert len(args) == 27 and args[0] is True and args[3] == 0 and args[5] == 0.005
    p.cut(None)
    args = doc.FeatureManager.FeatureCut4.call_args.args
    # through everything goes both ways (live 2026-12-08: from the Top plane inside a shelled part one way was
    # empty and SolidWorks refused; both ways cut from a mid plane and from a face alike)
    assert args[0] is False and args[3] == 1 and args[4] == 1


def test_a_cut_solidworks_refuses_says_so():
    doc, _ = part_with(("Sketch2", "ProfileFeature"))
    doc.FeatureManager.FeatureCut4.return_value = None
    with pytest.raises(CadError, match="wouldn't cut"):
        solidworks.SwPart(doc).cut(0.005)


def test_chamfer_is_45_degrees_in_radians():
    doc, _ = part_with(("Boss-Extrude1", "Extrusion"))
    edge = MagicMock()
    edge.Select4.return_value = True
    from jarvis.cad.geometry import EdgeInfo
    solidworks.SwPart(doc).chamfer(0.002, [EdgeInfo(edge, (0, 0, 0), (0, 1, 0))])
    assert doc.FeatureManager.InsertFeatureChamfer.call_args.args == (4, 1, 0.002, math.pi / 4, 0.002, 0, 0, 0)
    edge.Select4.assert_called_once_with(True, None)


def test_delete_features_selects_them_and_deletes_with_absorbed_sketches():
    doc, objs = part_with(("Sketch1", "ProfileFeature"), ("Cut-Extrude1", "ICE"), ("Fillet1", "Fillet"))
    for f in objs:
        f.Select2.return_value = True
    doc.Extension.DeleteSelection2.return_value = True
    p = solidworks.SwPart(doc)
    assert p.feature_names() == ["Sketch1", "Cut-Extrude1", "Fillet1"]
    order = []
    objs[0].Select2.side_effect = lambda *a: order.append("Sketch1") or True
    objs[1].Select2.side_effect = lambda *a: order.append("Cut-Extrude1") or True
    p.delete_features(["Sketch1", "Cut-Extrude1"])
    # Live 2026-12-08: with a cut and its sketch selected together only the cut went. One at a time, newest first.
    assert order == ["Cut-Extrude1", "Sketch1"]
    objs[0].Select2.assert_called_once_with(False, 0)
    objs[2].Select2.assert_not_called()
    assert doc.Extension.DeleteSelection2.call_args_list == [((1,),), ((1,),)]  # swDelete_Absorbed
    doc.Extension.DeleteSelection2.return_value = False
    with pytest.raises(CadError, match="wouldn't remove"):
        p.delete_features(["Fillet1"])


def test_export():
    doc = MagicMock()
    doc.Extension.SaveAs3.return_value = True
    p = solidworks.SwPart(doc)
    p.export("C:/p/a.step")
    args = doc.Extension.SaveAs3.call_args.args
    assert args[0] == "C:/p/a.step" and args[2] == 3  # silent + copy: the open file keeps its name
    doc.Extension.SaveAs3.return_value = False
    with pytest.raises(CadError, match="wouldn't save"):
        p.export("C:/p/a.step")


# --- what SolidWorks 2026 actually gave back in the live check (2026-12-08) ---------------------------
def test_units_come_from_getunits():
    doc = MagicMock()
    doc.GetUnits = (0, 1, 8, 2, 0)  # live: a property; the first number is swLengthUnit_e (0 = mm)
    assert solidworks.SwPart(doc).units() == "mm"
    doc.GetUnits = m((3, 1, 8, 2, 0))
    assert solidworks.SwPart(doc).units() == "in"


def test_the_markups_folder_is_not_a_modelling_step():
    doc, _ = part_with(("Markups", "InkMarkupFolder"), ("Sketch1", "ProfileFeature"))
    assert solidworks.SwPart(doc).features() == [("Sketch1", "ProfileFeature")]


def test_an_empty_part_has_no_box_and_no_mass():
    doc = MagicMock()
    doc.GetPartBox.return_value = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)  # live: an empty part gives zeros, not Nothing
    mp = MagicMock()
    mp.Mass, mp.Volume, mp.SurfaceArea, mp.CenterOfMass = 0.0, 0.0, 0.0, (0.0, 0.0, 0.0)
    doc.Extension.CreateMassProperty = m(mp)
    p = solidworks.SwPart(doc)
    assert p.bounding_box() is None and p.mass_properties() is None


def _live_body():
    """One hole face and its circular edge, with members as values or methods exactly as late binding gave them."""
    curve = MagicMock()
    curve.IsCircle, curve.IsLine = True, False
    curve.CircleParams = (0.035, 0.0, -0.015, 0.0, 1.0, 0.0, 0.0042)
    curve.GetLength3 = lambda t0, t1: 0.0042 * (t1 - t0)
    other = MagicMock()
    other.GetFaceId = 0  # live: every face id is 0 unless set, so ids cannot tell faces apart
    edge = MagicMock()
    edge.GetCurve = m(curve)
    edge.GetCurveParams2 = (0.035, 0.0, -0.0108, 0.035, 0.0, -0.0108, 0.0, 2 * math.pi, 0.0, 0.0, 0.0)
    edge.GetStartVertex = edge.GetEndVertex = None
    surf = MagicMock()
    surf.IsPlane, surf.IsCylinder = False, True
    surf.CylinderParams = (0.035, 0.0, -0.015, 0.0, 1.0, 0.0, 0.0042)
    face = MagicMock()
    face.GetSurface = m(surf)
    face.GetEdges = (edge,)  # live: a value, not a method
    face.GetBox = (0.0308, 0.0, -0.0192, 0.0392, 0.02, -0.0108)
    face.GetArea = 0.000528
    face.FaceInSurfaceSense = True
    face.GetFaceId = 0
    edge.GetTwoAdjacentFaces2 = (face, other)  # live: a value
    body = MagicMock()
    body.GetFaces = m((face,))  # live: a method
    body.GetEdges = m((edge,))
    doc = MagicMock()
    doc.GetBodies2.return_value = (body,)
    return doc


def test_faces_read_members_whether_values_or_methods():
    (f,) = solidworks.SwPart(_live_body()).faces()
    assert f.planar is False and f.cyl_radius == pytest.approx(0.0042)
    assert f.cyl_span_deg == pytest.approx(360.0)
    assert f.cyl_inward is True  # live: a cut hole has FaceInSurfaceSense True


def test_a_convex_round_face_is_not_a_hole():
    doc = _live_body()
    (face,) = doc.GetBodies2.return_value[0].GetFaces()
    face.FaceInSurfaceSense = False  # live: a fillet's and an extruded boss's round faces
    assert solidworks.SwPart(doc).faces()[0].cyl_inward is False


def test_edges_read_members_whether_values_or_methods():
    (e,) = solidworks.SwPart(_live_body()).edges()
    assert e.kind == "circle" and e.start == pytest.approx((0.035, 0.0, -0.015)) and e.seam is False


def test_mass_is_read_before_volume():
    """Live 2026-12-08: once Volume has been read, IMassProperty.Mass comes back equal to the volume."""
    class Quirky:
        read_volume = False

        @property
        def Mass(self):
            return 1e-4 if self.read_volume else 0.1

        @property
        def Volume(self):
            self.read_volume = True
            return 1e-4

        SurfaceArea, CenterOfMass = 0.02, (0.0, 0.01, 0.0)

    doc = MagicMock()
    doc.Extension.CreateMassProperty = m(Quirky())
    assert solidworks.SwPart(doc).mass_properties()["mass"] == 0.1


def test_a_seam_is_an_edge_with_the_same_face_on_both_sides():
    doc = _live_body()
    body = doc.GetBodies2.return_value[0]
    (edge,) = body.GetEdges()
    face = edge.GetTwoAdjacentFaces2[0]
    edge.GetTwoAdjacentFaces2 = (face, face)
    assert solidworks.SwPart(doc).edges()[0].seam is True


# --- the part's Axis Y and assemblies -----------------------------------------------------------------------


def test_new_part_adds_axis_y():
    app, doc = MagicMock(), MagicMock()
    app.GetUserPreferenceStringValue.return_value = "Part.prtdot"
    app.NewDocument.return_value = doc
    doc.Extension.SelectByID2.return_value = True
    doc.InsertAxis2.return_value = True
    axis = MagicMock()
    axis.Name = "Axis1"
    doc.FeatureByPositionReverse.return_value = axis
    solidworks.SwApp(app).new_part()
    sels = [c.args for c in doc.Extension.SelectByID2.call_args_list]
    assert [(s[0], s[1], s[5]) for s in sels] == [("Front Plane", "PLANE", False), ("Right Plane", "PLANE", True)]
    doc.InsertAxis2.assert_called_once_with(True)
    assert axis.Name == "Axis Y"


def test_axis_y_is_not_a_modelling_feature():
    doc, _ = part_with(("Axis Y", "RefAxis"), ("Sketch1", "ProfileFeature"))
    assert solidworks.SwPart(doc).features() == [("Sketch1", "ProfileFeature")]


class Err:
    """A ByRef Long as pywin32 gives it: the call writes .value."""
    def __init__(self):
        self.value = 0


@pytest.fixture
def asm(monkeypatch):
    """An assembly doc whose top-level features grow as planes and axes are made, and whose mates answer with
    the error code in `codes` (1 = no error)."""
    monkeypatch.setattr(solidworks, "_byref_long", Err)
    doc = MagicMock()
    doc.GetTitle = m("Gearbox.SLDASM")
    doc.GetType = m(2)
    tree = [("Front Plane", "RefPlane"), ("Top Plane", "RefPlane"), ("Right Plane", "RefPlane")]
    doc.tree = tree

    def first():
        chain = None
        for name, t in reversed(tree):
            chain = feature(name, t, chain)
        return chain
    type(doc).FirstFeature = property(lambda self: first())
    doc.Extension.SelectByID2.return_value = True

    def plane(*_):
        name = f"PLANE{sum(t == 'RefPlane' for _, t in tree) - 2}"
        tree.append((name, "RefPlane"))
        return MagicMock(Name=name)
    doc.FeatureManager.InsertRefPlane.side_effect = plane

    def axis(_):
        tree.append((f"Axis{sum(t == 'RefAxis' for _, t in tree) + 1}", "RefAxis"))
        return True
    doc.InsertAxis2.side_effect = axis
    doc.codes = []
    made = []

    def add_mate(kind, align, flip, d, d1, d2, num, den, *rest):
        err = rest[-1]
        err.value = doc.codes.pop(0) if doc.codes else 1
        mate = MagicMock()
        mate.Name = f"Mate{len(made) + 1}"
        made.append((kind, align, num, den))
        return mate
    doc.AddMate5.side_effect = add_mate
    doc.made = made
    return doc


def selected(doc):
    return [(c.args[0], c.args[1], c.args[5]) for c in doc.Extension.SelectByID2.call_args_list]


def test_insert_returns_the_component_name(asm):
    comp = MagicMock()
    comp.Name2 = "Gearbox - Plate-1"
    asm.AddComponent5.return_value = comp
    assert solidworks.SwAssembly(asm).insert("C:/p/Gearbox - Plate.SLDPRT", (0.01, 0.0, 0.0)) == "Gearbox - Plate-1"
    assert asm.AddComponent5.call_args.args == ("C:/p/Gearbox - Plate.SLDPRT", 0, "", False, "", 0.01, 0.0, 0.0)
    asm.AddComponent5.return_value = None
    with pytest.raises(CadError, match="insert"):
        solidworks.SwAssembly(asm).insert("C:/p/x.SLDPRT", (0, 0, 0))


def test_fix_makes_three_plane_mates_at_the_offsets(asm):
    a = solidworks.SwAssembly(asm)
    a.fix("Plate-1", (0.0, 0.005, -0.02), flip=False)
    sels = selected(asm)
    pairs = [(sels[i][0], sels[i + 1][0]) for i in range(len(sels) - 1) if sels[i][1] == "PLANE"
             and "@" in sels[i][0]]
    assert pairs == [("Front Plane@Plate-1@Gearbox", "PLANE2"), ("Top Plane@Plate-1@Gearbox", "PLANE1"),
                     ("Right Plane@Plate-1@Gearbox", "Right Plane")]
    assert asm.made == [(0, 0, 1.0, 1.0)] * 3  # coincident, aligned
    flags = [c.args[:2] for c in asm.FeatureManager.InsertRefPlane.call_args_list]
    assert flags == [(8, 0.005), (8 | 256, 0.02)]  # Top up 5 mm; Front the other way 20 mm


def test_a_fixed_component_is_unfixed_before_its_mates(asm):
    a = solidworks.SwAssembly(asm)
    a.fix("Plate-1", (0, 0, 0), flip=False)
    asm.UnfixComponent.assert_called_once()
    assert ("Plate-1@Gearbox", "COMPONENT", False) in selected(asm)


def test_flip_turns_the_part_upside_down(asm):
    solidworks.SwAssembly(asm).fix("Plate-1", (0, 0, 0), flip=True)
    assert [al for _, al, _, _ in asm.made] == [1, 1, 0]  # Front and Top anti-aligned: turned about X


def test_turn_on_axis_reuses_the_axis_for_the_same_spot(asm):
    a = solidworks.SwAssembly(asm)
    a.turn_on_axis("Wheel-1", (0.02, 0.006, 0.01), flip=False)
    a.turn_on_axis("Wheel-2", (0.02, 0.012, 0.01), flip=False)
    assert asm.InsertAxis2.call_count == 1
    sels = selected(asm)
    assert ("Axis Y@Wheel-1@Gearbox", "AXIS", False) in sels and ("Axis1", "AXIS", True) in sels
    assert [k for k, *_ in asm.made] == [0, 0, 0, 0]


def test_a_failed_mate_is_removed(asm):
    asm.codes = [5]  # over-defined
    with pytest.raises(CadError, match="Wheel-1"):
        solidworks.SwAssembly(asm).turn_on_axis("Wheel-1", (0, 0.006, 0), flip=False)
    assert ("Mate1", "MATE", False) in selected(asm)
    asm.EditDelete.assert_called_once()


def test_gear_mate_ratio_from_teeth(asm):
    solidworks.SwAssembly(asm).gear_mate("Gear15-1", "Gear45-1", 15, 45)
    assert asm.made == [(10, 2, 15.0, 45.0)]
    assert selected(asm)[:2] == [("Axis Y@Gear15-1@Gearbox", "AXIS", False),
                                 ("Axis Y@Gear45-1@Gearbox", "AXIS", True)]


def test_turn_together_makes_the_right_planes_coincident(asm):
    # live 2026-12-08: with a lock mate, dragging the input shaft left its gear behind; with the Right planes
    # coincident (both already on one axis) the drag turned the whole gear train
    solidworks.SwAssembly(asm).turn_together("Gear15-1", "Shaft-1")
    assert asm.made == [(0, 0, 1.0, 1.0)]
    assert selected(asm)[:2] == [("Right Plane@Gear15-1@Gearbox", "PLANE", False),
                                 ("Right Plane@Shaft-1@Gearbox", "PLANE", True)]


def test_interferences_are_listed_with_volumes(asm):
    def comp(n):
        c = MagicMock()
        c.Name2 = n
        return c
    itf = MagicMock(Components=[comp("Plate-1"), comp("Wheel-1")], Volume=7.5e-7)
    mgr = MagicMock()
    mgr.GetInterferences = m([itf])
    asm.InterferenceDetectionManager = mgr
    assert solidworks.SwAssembly(asm).interferences() == [("Plate-1", "Wheel-1", 7.5e-7)]
    mgr.Done.assert_called_once()
    mgr.GetInterferences = m(None)
    assert solidworks.SwAssembly(asm).interferences() == []


def test_new_assembly_uses_the_assembly_template():
    app = MagicMock()
    app.GetUserPreferenceStringValue.side_effect = lambda i: {9: "Assembly.asmdot"}.get(i, "")
    doc = MagicMock()
    app.NewDocument.return_value = doc
    assert isinstance(solidworks.SwApp(app).new_assembly(), solidworks.SwAssembly)
    app.NewDocument.assert_called_once_with("Assembly.asmdot", 0, 0.0, 0.0)


def test_save_keeps_the_name_and_says_when_it_cannot():
    doc = MagicMock()
    doc.Save3.return_value = True
    solidworks.SwPart(doc).save()
    assert doc.Save3.call_args.args[0] == 1  # silent
    doc.Save3.return_value = False
    with pytest.raises(CadError, match="save"):
        solidworks.SwPart(doc).save()


def test_insert_opens_a_closed_part_and_closes_its_window_after(asm):
    # live 2026-12-08: AddComponent5 returned None for a saved part that wasn't open (Jarvis closes his parts once
    # they're saved), so the part is opened silently, the assembly brought back, and the part's window closed
    app, part = MagicMock(), MagicMock()
    part.GetTitle = m("Gearbox - Plate.SLDPRT")
    asm.GetTitle = m("Assem1")
    comp = MagicMock()
    comp.Name2 = "Gearbox - Plate-1"
    asm.AddComponent5.return_value = comp
    app.GetOpenDocumentByName.return_value = None
    app.OpenDoc6.return_value = part
    order = []
    app.OpenDoc6.side_effect = lambda *a: order.append("open") or part
    app.ActivateDoc3.side_effect = lambda *a: order.append(("front", a[0])) or asm
    asm.AddComponent5.side_effect = lambda *a: order.append("insert") or comp
    app.CloseDoc.side_effect = lambda t: order.append(("close", t))
    assert solidworks.SwAssembly(asm, app).insert("C:/p/Gearbox - Plate.SLDPRT", (0, 0, 0)) == "Gearbox - Plate-1"
    assert app.OpenDoc6.call_args.args[:3] == ("C:/p/Gearbox - Plate.SLDPRT", 1, 1)
    assert order == ["open", ("front", "Assem1"), "insert", ("close", "Gearbox - Plate.SLDPRT")]
    # already open (the user has it, or Jarvis is still building it): left as it is
    order.clear()
    app.GetOpenDocumentByName.return_value = part
    solidworks.SwAssembly(asm, app).insert("C:/p/Gearbox - Plate.SLDPRT", (0, 0, 0))
    assert order == ["insert"]
    # an insert that fails still closes the part it opened
    order.clear()
    app.GetOpenDocumentByName.return_value = None
    asm.AddComponent5.side_effect = lambda *a: order.append("insert")
    with pytest.raises(CadError, match="insert"):
        solidworks.SwAssembly(asm, app).insert("C:/p/Gearbox - Plate.SLDPRT", (0, 0, 0))
    assert order[-1] == ("close", "Gearbox - Plate.SLDPRT")


def test_remove_deletes_a_component_with_its_mates(asm):
    asm.GetTitle = m("Gearbox.SLDASM")
    asm.Extension.SelectByID2.return_value = True
    solidworks.SwAssembly(asm).remove("Gearbox - Wheel-1")
    assert selected(asm)[-1] == ("Gearbox - Wheel-1@Gearbox", "COMPONENT", False)
    asm.EditDelete.assert_called_once_with()


def test_open_part_brings_it_to_the_front_for_export():
    # live 2026-12-08: an STL export writes the ACTIVE document, so a part opened behind an assembly exported the
    # assembly instead
    app, doc = MagicMock(), MagicMock()
    doc.GetTitle = m("Gearbox - Pin.SLDPRT")
    app.GetOpenDocumentByName.return_value = doc  # already open (Jarvis built it): found by its full path
    app.ActivateDoc3.return_value = doc
    solidworks.SwApp(app).open_part("C:/p/Gearbox - Pin.SLDPRT")
    assert app.ActivateDoc3.call_args.args[0] == "Gearbox - Pin.SLDPRT"
    app.OpenDoc6.assert_not_called()
    app.GetOpenDocumentByName.return_value = None  # not open: opened from the file
    app.OpenDoc6.return_value = doc
    solidworks.SwApp(app).open_part("C:/p/Gearbox - Pin.SLDPRT")
    assert app.OpenDoc6.call_args.args[:3] == ("C:/p/Gearbox - Pin.SLDPRT", 1, 1)


def pattern_part(code=0):
    doc, objs = part_with(("Boss-Extrude1", "Extrusion"), ("Cut-Extrude1", "ICE"))
    doc.Extension.SelectByID2.return_value = True
    for f in (doc.FeatureManager.FeatureCircularPattern5.return_value,
              doc.FeatureManager.FeatureLinearPattern5.return_value,
              doc.FeatureManager.InsertMirrorFeature2.return_value):
        f.GetErrorCode2.return_value = code
    return doc


def selections(doc):
    return [(c.args[0], c.args[1], c.args[5], c.args[6]) for c in doc.Extension.SelectByID2.call_args_list]


def test_circular_pattern_selects_the_features_and_axis_y():
    doc = pattern_part()
    solidworks.SwPart(doc).pattern_circular(["Cut-Extrude1"], 6, 2 * math.pi)
    # live 2026-12-08: features mark 4, the axis mark 1; six holes cut exactly six times the volume
    assert selections(doc) == [("Cut-Extrude1", "BODYFEATURE", False, 4), ("Axis Y", "AXIS", True, 1)]
    args = doc.FeatureManager.FeatureCircularPattern5.call_args.args
    assert len(args) == 14 and args[:2] == (6, 2 * math.pi) and args[5] is True  # equal spacing over the angle


def test_linear_pattern_draws_its_direction_and_hides_it():
    doc = pattern_part()
    names = iter([["Boss-Extrude1", "Cut-Extrude1"], ["Boss-Extrude1", "Cut-Extrude1", "3DSketch1"]])
    p = solidworks.SwPart(doc)
    p.feature_names = lambda: next(names)
    p.pattern_linear(["Boss-Extrude1"], 3, (0.006, 0.0, 0.008))
    doc.SketchManager.CreateLine.assert_called_once_with(0, 0, 0, 0.006, 0.0, 0.008)
    assert selections(doc)[:2] == [("Boss-Extrude1", "BODYFEATURE", False, 4),
                                   ("Line1@3DSketch1", "EXTSKETCHSEGMENT", True, 1)]
    args = doc.FeatureManager.FeatureLinearPattern5.call_args.args
    assert len(args) == 22 and args[0] == 3 and args[1] == pytest.approx(0.01)
    assert selections(doc)[2] == ("3DSketch1", "SKETCH", False, 0) and doc.BlankSketch.called


def test_mirror_selects_the_plane_with_mark_2():
    doc = pattern_part()
    solidworks.SwPart(doc).mirror(["Boss-Extrude1", "Cut-Extrude1"], "right")
    assert selections(doc) == [("Boss-Extrude1", "BODYFEATURE", False, 1), ("Cut-Extrude1", "BODYFEATURE", True, 1),
                               ("Right Plane", "PLANE", True, 2)]
    assert doc.FeatureManager.InsertMirrorFeature2.call_args.args == (False, False, False, False, 0)


def test_a_pattern_solidworks_leaves_empty_is_removed_and_explained():
    # live 2026-12-08: copies that don't touch the part give a pattern feature with error code 1 and no geometry
    doc = pattern_part(code=1)
    p = solidworks.SwPart(doc)
    names = iter([["Boss-Extrude1"], ["Boss-Extrude1", "CirPattern1"]])
    p.feature_names = lambda: next(names)
    deleted = []
    p.delete_features = deleted.append
    with pytest.raises(CadError, match="has to touch the part"):
        p.pattern_circular(["Boss-Extrude1"], 4, 2 * math.pi)
    assert deleted == [["CirPattern1"]]


def test_a_feature_solidworks_cannot_select_says_so():
    doc = pattern_part()
    doc.Extension.SelectByID2.return_value = False
    with pytest.raises(CadError, match="couldn't select Boss-Extrude1"):
        solidworks.SwPart(doc).mirror(["Boss-Extrude1"], "front")


@pytest.mark.parametrize("kind", ["part", "assembly"])
def test_a_refused_new_document_says_how_many_are_open(kind):
    # live 2026-12-08: with 41 documents open SolidWorks 2026 returned nothing from NewDocument, for parts and
    # assemblies alike, until some were closed
    app = MagicMock()
    app.NewDocument.return_value = None
    app.GetDocumentCount = 41
    sw = solidworks.SwApp(app)
    with pytest.raises(CadError) as e:
        sw.new_part() if kind == "part" else sw.new_assembly()
    assert str(e.value) == (f"SolidWorks wouldn't start a new {kind}, sir. It has 41 documents open; close the "
                            f"ones you don't need and I'll carry on.")
    app.GetDocumentCount = 3
    with pytest.raises(CadError) as e:
        sw.new_part() if kind == "part" else sw.new_assembly()
    assert str(e.value) == f"SolidWorks wouldn't start a new {kind}, sir."


def test_close_uses_closedoc_with_the_title():
    app = MagicMock()
    solidworks.SwApp(app).close("Gearbox - Plate.SLDPRT")
    app.CloseDoc.assert_called_once_with("Gearbox - Plate.SLDPRT")


# --- new sketch shapes, named sketches, axes and planes (2026-12-09) -------------------------------------------------
def test_draw_maps_spline_ellipse_and_point_to_the_sketch_manager():
    doc, _ = sketching_part(FRONT)
    name = solidworks.SwPart(doc).sketch("front", [Spline(((0.0, 0.0), (0.01, 0.02), (0.03, 0.0))),
                                                   Ellipse((0.0, 0.0), (0.02, 0.0), (0.0, 0.01)),
                                                   Point((0.005, 0.005))])
    sm = doc.SketchManager
    assert sm.CreateSpline2.call_args.args == ([0.0, 0.0, 0.0, 0.01, 0.02, 0.0, 0.03, 0.0, 0.0], False)
    assert sm.CreateEllipse.call_args.args == (0.0, 0.0, 0.0, 0.02, 0.0, 0.0, 0.0, 0.01, 0.0)
    assert sm.CreatePoint.call_args.args == (0.005, 0.005, 0.0)
    assert name == "Sketch1"


def test_sketch_says_its_name():
    doc, _ = sketching_part(TOP)
    assert solidworks.SwPart(doc).sketch("top", [Circle((0.0, 0.0), 0.005)]) == "Sketch1"


def test_a_spline_solidworks_refuses_says_so():
    doc, _ = sketching_part(FRONT)
    doc.SketchManager.CreateSpline2.return_value = None
    with pytest.raises(CadError, match="spline"):
        solidworks.SwPart(doc).sketch("front", [Spline(((0.0, 0.0), (0.01, 0.0)))])


def growing(doc, objs, *made):
    """Each call of the returned side effect adds the next of `made` (name, type) to the end of the tree."""
    chain = list(objs)
    queue = list(made)

    def grow(*_a, **_k):
        if queue:
            name, t = queue.pop(0)
            f = feature(name, t)
            chain[-1].GetNextFeature = m(f)
            chain.append(f)
        return True
    return grow


def test_an_axis_through_two_points_is_a_3d_sketch_line_and_insertaxis2():
    doc, objs = part_with(("Top Plane", "RefPlane"))
    sm = doc.SketchManager
    sm.Insert3DSketch.side_effect = growing(doc, objs, ("3DSketch1", "3DProfileFeature"))
    line = sm.CreateLine.return_value
    line.Select4.return_value = True
    doc.InsertAxis2.side_effect = None
    doc.InsertAxis2.return_value = True
    p = solidworks.SwPart(doc)

    def axis_appears(*_):
        last = p._feature_objects()[-1]
        last.GetNextFeature = m(feature("Axis1", "RefAxis"))
        return True
    doc.InsertAxis2.side_effect = axis_appears
    assert p.axis((0.0, 0.0, 0.0), (0.0, 0.05, 0.0)) == "Axis1"
    assert sm.CreateLine.call_args.args == (0.0, 0.0, 0.0, 0.0, 0.05, 0.0)  # model coordinates in a 3D sketch
    doc.InsertAxis2.assert_called_once_with(True)


def test_an_axis_solidworks_refuses_leaves_nothing_behind():
    doc, objs = part_with(("Top Plane", "RefPlane"))
    doc.SketchManager.Insert3DSketch.side_effect = growing(doc, objs, ("3DSketch1", "3DProfileFeature"))
    doc.SketchManager.CreateLine.return_value.Select4.return_value = True
    doc.InsertAxis2.return_value = False
    p = solidworks.SwPart(doc)
    p.delete_features = MagicMock()
    with pytest.raises(CadError, match="axis"):
        p.axis((0.0, 0.0, 0.0), (0.0, 0.05, 0.0))
    p.delete_features.assert_called_once_with(["3DSketch1"])


def test_a_plane_at_an_angle_about_an_axis():
    doc, _ = part_with(("Top Plane", "RefPlane"), ("Axis1", "RefAxis"))
    doc.Extension.SelectByID2.return_value = True
    doc.FeatureManager.InsertRefPlane.return_value.Name = "Plane1"
    assert solidworks.SwPart(doc).plane_at_angle("top", "Axis1", math.radians(30)) == "Plane1"
    calls = doc.Extension.SelectByID2.call_args_list
    assert calls[0].args[:2] == ("Top Plane", "PLANE") and calls[0].args[5:7] == (False, 0)
    assert calls[1].args[:2] == ("Axis1", "AXIS") and calls[1].args[5:7] == (True, 1)
    doc.FeatureManager.InsertRefPlane.assert_called_once_with(16, pytest.approx(math.radians(30)), 4, 0, 0, 0)


def test_a_plane_about_a_missing_axis_says_so():
    doc, _ = part_with(("Top Plane", "RefPlane"))
    doc.Extension.SelectByID2.side_effect = lambda name, kind, *a: kind == "PLANE"
    with pytest.raises(CadError, match="no axis called Axis9"):
        solidworks.SwPart(doc).plane_at_angle("top", "Axis9", 0.5)


def test_a_plane_through_three_points():
    doc, objs = part_with(("Top Plane", "RefPlane"))
    sm = doc.SketchManager
    sm.Insert3DSketch.side_effect = growing(doc, objs, ("3DSketch1", "3DProfileFeature"))
    points = [MagicMock(), MagicMock(), MagicMock()]
    for pt in points:
        pt.Select4.return_value = True
    sm.CreatePoint.side_effect = points
    marks = []
    doc.SelectionManager.CreateSelectData.side_effect = lambda: MagicMock()
    doc.FeatureManager.InsertRefPlane.return_value.Name = "Plane1"
    p = solidworks.SwPart(doc)
    assert p.plane_through([(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.01)]) == "Plane1"
    assert [c.args for c in sm.CreatePoint.call_args_list] == [(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.01)]
    for i, pt in enumerate(points):
        append, data = pt.Select4.call_args.args
        marks.append((append, data.Mark))
    assert marks == [(False, 0), (True, 1), (True, 2)]
    doc.FeatureManager.InsertRefPlane.assert_called_once_with(4, 0, 4, 0, 4, 0)


def test_a_com_error_mid_plane_leaves_no_3d_sketch_behind():
    """Live 2026-12-09: CreateSelectData raised 'Member not found' and 3DSketch2 stayed in the tree."""
    doc, objs = part_with(("Top Plane", "RefPlane"))
    doc.SketchManager.Insert3DSketch.side_effect = growing(doc, objs, ("3DSketch1", "3DProfileFeature"))
    doc.SelectionManager.CreateSelectData.side_effect = RuntimeError("Member not found")
    p = solidworks.SwPart(doc)
    p.delete_features = MagicMock()
    with pytest.raises(CadError, match="points"):
        p.plane_through([(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.01)])
    p.delete_features.assert_called_once_with(["3DSketch1"])


# --- helix, sweep and loft (2026-12-09) -----------------------------------------------------------------------------
def test_helix_selects_the_sketch_and_passes_pitch_and_turns():
    doc, objs = part_with(("Top Plane", "RefPlane"), ("Sketch1", "ProfileFeature"))
    doc.InsertHelix.side_effect = growing(doc, objs, ("Helix/Spiral1", "Helix"))
    assert solidworks.SwPart(doc).helix("Sketch1", 0.00125, 8.0, math.radians(90), True) == "Helix/Spiral1"
    objs[1].Select2.assert_called_once_with(False, 0)
    doc.InsertHelix.assert_called_once_with(False, True, False, False, 0, pytest.approx(0.01), 0.00125, 8.0, 0.0,
                                            pytest.approx(math.pi / 2))


def test_a_helix_that_does_not_appear_says_why():
    doc, _ = part_with(("Top Plane", "RefPlane"), ("Sketch1", "ProfileFeature"))
    with pytest.raises(CadError, match="one circle"):
        solidworks.SwPart(doc).helix("Sketch1", 0.001, 3.0, 0.0, False)


def test_sweep_marks_the_profile_1_and_the_path_4():
    doc, objs = part_with(("Sketch1", "ProfileFeature"), ("Helix/Spiral1", "Helix"), ("Sketch2", "ProfileFeature"))
    solidworks.SwPart(doc).sweep("Sketch2", "Helix/Spiral1", cut=False)
    objs[2].Select2.assert_called_once_with(False, 1)
    objs[1].Select2.assert_called_once_with(True, 4)
    args = doc.FeatureManager.InsertProtrusionSwept4.call_args.args
    # live 2026-12-09: with Direction 0 a profile a quarter turn into a helix swept only that quarter turn;
    # swSweepBidirectional 1 covers the whole path, and SolidWorks ignores it for a profile at the path's end
    assert len(args) == 20 and args[-1] == 1
    solidworks.SwPart(doc).sweep("Sketch2", "Sketch1", cut=True)
    args = doc.FeatureManager.InsertCutSwept5.call_args.args
    assert len(args) == 22 and args[-1] == 1


def test_a_sweep_solidworks_refuses_says_so():
    doc, _ = part_with(("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature"))
    doc.FeatureManager.InsertProtrusionSwept4.return_value = None
    with pytest.raises(CadError, match="sweep Sketch2 along Sketch1"):
        solidworks.SwPart(doc).sweep("Sketch2", "Sketch1", cut=False)


def test_loft_marks_every_profile_1_in_order():
    doc, objs = part_with(("Sketch1", "ProfileFeature"), ("Sketch2", "ProfileFeature"), ("Sketch3", "ProfileFeature"))
    solidworks.SwPart(doc).loft(["Sketch3", "Sketch1"], cut=False)
    objs[2].Select2.assert_called_once_with(False, 1)
    objs[0].Select2.assert_called_once_with(True, 1)
    assert len(doc.FeatureManager.InsertProtrusionBlend2.call_args.args) == 18
    solidworks.SwPart(doc).loft(["Sketch1", "Sketch2"], cut=True)
    assert len(doc.FeatureManager.InsertCutBlend.call_args.args) == 12
    doc.FeatureManager.InsertCutBlend.return_value = None
    with pytest.raises(CadError, match="loft"):
        solidworks.SwPart(doc).loft(["Sketch1", "Sketch2"], cut=True)


def test_a_curve_that_cannot_be_selected_says_so():
    doc, _ = part_with(("Sketch1", "ProfileFeature"))
    doc.Extension.SelectByID2.return_value = False
    with pytest.raises(CadError, match="couldn't select Sketch7"):
        solidworks.SwPart(doc).sweep("Sketch7", "Sketch1", cut=False)


# --- threads (2026-12-09) ---------------------------------------------------------------------------------------------
def threadable(doc, ends=((0.0, 0.005, 0.0), (0.0, 0.035, 0.0)), r=0.004):
    """A round face along Y whose two circular edges are at `ends` (as late binding gives members: values)."""
    from jarvis.cad.geometry import FaceInfo
    edges = []
    for c in ends:
        e = MagicMock()
        e.GetCurve.IsCircle = True
        e.GetCurve.CircleParams = (*c, 0.0, 1.0, 0.0, r)
        edges.append(e)
    line = MagicMock()
    line.GetCurve.IsCircle = False
    handle = MagicMock()
    handle.GetEdges = (edges[0], line, edges[1])
    face = FaceInfo(handle=handle, planar=False, normal=None, box_min=(-r, ends[0][1], -r), box_max=(r, ends[1][1], r),
                    cyl_origin=(0.0, 0.0, 0.0), cyl_axis=(0.0, 1.0, 0.0), cyl_radius=r, cyl_span_deg=360.0)
    return face, edges


def thread_part(box=((-0.008, 0.0, -0.008), (0.008, 0.035, 0.008))):
    doc, _ = part_with(("Top Plane", "RefPlane"))
    p = solidworks.SwPart(doc)
    p.bounding_box = lambda: box
    return doc, p


def test_a_thread_is_solidworks_thread_feature_from_the_free_end():
    from jarvis.cad.fasteners import thread_size
    doc, p = thread_part()
    face, edges = threadable(doc)
    data = doc.FeatureManager.CreateDefinition.return_value
    doc.FeatureManager.CreateFeature.return_value.Name = "Thread1"
    assert p.thread(face, None, thread_size("M8"), 0.02, inside=False) == "Thread1"
    doc.FeatureManager.CreateDefinition.assert_called_once_with(87)  # swFmSweepThread
    data.InitializeThreadData.assert_called_once_with()
    assert (data.Type, data.Size, data.ThreadMethod, data.EndCondition, data.BlindDepth) == (
        "Metric Die", "M8x1.25", 0, 0, 0.02)
    assert data.Edge is edges[1]  # the tip, far from the head
    doc.FeatureManager.CreateFeature.assert_called_once_with(data)


def test_a_full_length_thread_in_a_hole_is_a_tap_thread():
    from jarvis.cad.fasteners import thread_size
    doc, p = thread_part(((-0.02, 0.0, -0.02), (0.02, 0.01, 0.02)))
    face, edges = threadable(doc, ends=((0.0, 0.0, 0.0), (0.0, 0.01, 0.0)), r=0.0034)
    data = doc.FeatureManager.CreateDefinition.return_value
    p.thread(face, (0.0, -0.001, 0.0), thread_size("M8"), None, inside=True)
    assert (data.Type, data.BlindDepth) == ("Metric Tap", pytest.approx(0.01))
    assert data.Edge is edges[0]  # nearest the point given


def test_a_size_solidworks_lacks_gets_its_diameter_and_pitch_set():
    from jarvis.cad.fasteners import thread_size
    doc, p = thread_part()
    face, _ = threadable(doc, r=0.0045)
    first, second = MagicMock(), MagicMock()
    doc.FeatureManager.CreateDefinition.side_effect = [first, second]
    made = MagicMock()
    made.Name = "Thread1"
    doc.FeatureManager.CreateFeature.side_effect = [None, made]
    assert p.thread(face, None, thread_size(diameter=9, pitch=1), 0.01, inside=False) == "Thread1"
    assert second.Size == "M10x1.5"  # the nearest size SolidWorks has, then overridden
    assert (second.DiameterOverride, second.Diameter, second.PitchOverride, second.Pitch) == (
        True, pytest.approx(0.009), True, pytest.approx(0.001))


def test_a_thread_solidworks_refuses_twice_says_so():
    from jarvis.cad.fasteners import thread_size
    doc, p = thread_part()
    face, _ = threadable(doc)
    doc.FeatureManager.CreateFeature.return_value = None
    with pytest.raises(CadError, match="wouldn't thread"):
        p.thread(face, None, thread_size("M8"), 0.02, inside=False)


def test_a_cosmetic_thread_marks_the_edge():
    from jarvis.cad.fasteners import thread_size
    doc, p = thread_part()
    face, edges = threadable(doc)
    edges[1].Select4.return_value = True
    doc.FeatureManager.InsertCosmeticThread3.return_value.Name = "CosmeticThread1"
    assert p.cosmetic_thread(face, None, thread_size("M8"), 0.02, inside=False) == "CosmeticThread1"
    edges[1].Select4.assert_called_once_with(False, None)
    args = doc.FeatureManager.InsertCosmeticThread3.call_args.args
    assert args[0] == 8 and args[2] == "M8x1.25" and args[4] == 0 and args[5] == pytest.approx(0.02)
    assert args[3] == pytest.approx(0.008 - 1.0825 * 0.00125)  # a shank's thread shows its minor diameter
    p.cosmetic_thread(face, None, thread_size("M8"), None, inside=True)
    args = doc.FeatureManager.InsertCosmeticThread3.call_args.args
    assert args[3] == pytest.approx(0.008) and args[4] == 2  # a hole's shows the nominal one; all the way through


def test_a_cosmetic_thread_under_its_feature_is_listed_and_undone():
    sketch = feature("Sketch1", "ProfileFeature")
    boss = feature("Boss-Extrude1", "Extrusion", subs=(("Sketch1", "ProfileFeature"),
                                                      ("Cosmetic Thread1", "CosmeticThread")))
    sketch.GetNextFeature = m(boss)
    doc = MagicMock()
    doc.FirstFeature = m(sketch)
    p = solidworks.SwPart(doc)
    assert p.features() == [("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion"),
                            ("Cosmetic Thread1", "CosmeticThread")]
    assert p.feature_names().count("Sketch1") == 1  # an absorbed sketch is not listed twice
    cosmetic = boss.GetFirstSubFeature().GetNextSubFeature()
    cosmetic.Select2.return_value = True
    p.delete_features(["Cosmetic Thread1"])
    cosmetic.Select2.assert_called_once_with(False, 0)
    boss.Select2.assert_not_called()


# --- Hole Wizard (2026-12-09) -----------------------------------------------------------------------------------------
def wizard_part():
    """A part on whose Top plane the Hole Wizard makes one hole; its position sketch opens with the Top transform."""
    doc, _ = part_with(("Top Plane", "RefPlane"))
    doc.Extension.SelectByID2.return_value = True
    made = doc.FeatureManager.CreateFeature.return_value
    made.Name = "CBORE for M4 Hex Socket Head Cap Screw1"
    sub = feature("Sketch2", "ProfileFeature")
    made.GetFirstSubFeature = m(sub)
    sketch = doc.SketchManager.ActiveSketch
    sketch.ModelToSketchTransform.ArrayData = TOP
    point = MagicMock()
    sketch.GetSketchPoints2 = (point,)
    return doc, made, sub, point


def test_hole_wizard_makes_one_hole_then_places_them_all():
    doc, made, sub, point = wizard_part()
    p = solidworks.SwPart(doc)
    assert p.hole_wizard("top", None, [(0.01, 0.005), (-0.01, 0.005)], "counterbore", "M4", None) == made.Name
    data = doc.FeatureManager.CreateDefinition.return_value
    doc.FeatureManager.CreateDefinition.assert_called_once_with(25)  # swFmHoleWzd
    data.InitializeHole.assert_called_once_with(0, 8, 139, "M4", 1)  # counterbore, ISO, socket head cap, through all
    made.ModifyDefinition.assert_not_called()  # through: SolidWorks' own sizes as they are
    sub.Select2.assert_called_once_with(False, 0)
    doc.EditSketch.assert_called_once_with()
    point.SetCoords.assert_called_once_with(0.01, -0.005, 0.0)  # the first hole moves to the first position
    doc.SketchManager.CreatePoint.assert_called_once_with(-0.01, -0.005, 0.0)  # the others are added
    doc.SketchManager.InsertSketch.assert_called_with(True)


def test_a_blind_wizard_hole_gets_its_depth_after_it_is_made():
    doc, made, _, _ = wizard_part()
    p = solidworks.SwPart(doc)
    p.hole_wizard("top", None, [(0.0, 0.0)], "countersink", "M5", 0.008)
    doc.FeatureManager.CreateDefinition.return_value.InitializeHole.assert_called_once_with(1, 8, 140, "M5", 0)
    d = made.GetDefinition.return_value
    assert d.HoleDepth == 0.008  # SolidWorks' default blind depth is 100 mm (live)
    made.ModifyDefinition.assert_called_once_with(d, doc, None)
    doc.SketchManager.CreatePoint.assert_not_called()


def test_a_blind_tapped_wizard_hole_is_a_tap_drill_with_a_cosmetic_thread():
    from jarvis.cad.geometry import FaceInfo
    doc, made, _, _ = wizard_part()
    p = solidworks.SwPart(doc)
    hole = FaceInfo(handle=object(), planar=False, normal=None, box_min=(0.00835, 0.002, -0.00165),
                    box_max=(0.01165, 0.01, 0.00165), cyl_origin=(0.01, 0.0, 0.0), cyl_axis=(0.0, 1.0, 0.0),
                    cyl_radius=0.00165, cyl_inward=True, cyl_span_deg=360.0)
    other = FaceInfo(handle=object(), planar=False, normal=None, box_min=(-0.03, 0.0, -0.0025),
                     box_max=(-0.025, 0.01, 0.0025), cyl_origin=(-0.0275, 0.0, 0.0), cyl_axis=(0.0, 1.0, 0.0),
                     cyl_radius=0.0025, cyl_inward=True, cyl_span_deg=360.0)
    p.round_faces = lambda: [other, hole]
    marked = []
    p.cosmetic_thread = lambda face, near, t, length, inside: marked.append((face, t.name, length, inside))
    p.hole_wizard("top", None, [(0.01, 0.0)], "tapped", "M4", 0.008)
    doc.FeatureManager.CreateDefinition.return_value.InitializeHole.assert_called_once_with(2, 8, 145, "M4", 0)
    assert marked == [(hole, "M4", pytest.approx(0.008 - 2 * 0.0007), True)]


def test_a_through_tapped_wizard_hole_is_solidworks_own_tapped_hole():
    doc, _, _, _ = wizard_part()
    solidworks.SwPart(doc).hole_wizard("top", None, [(0.0, 0.0)], "tapped", "M6", None)
    doc.FeatureManager.CreateDefinition.return_value.InitializeHole.assert_called_once_with(4, 8, 147, "M6", 1)


def test_a_hole_wizard_solidworks_refuses_leaves_nothing():
    doc, _, _, _ = wizard_part()
    doc.FeatureManager.CreateFeature.return_value = None
    with pytest.raises(CadError, match="wouldn't make those M4 clearance holes"):
        solidworks.SwPart(doc).hole_wizard("top", None, [(0.0, 0.0)], "clearance", "M4", None)


def test_a_blind_tapped_hole_reads_the_faces_again_for_each_thread_and_cleans_up_on_failure():
    from jarvis.cad.geometry import FaceInfo
    doc, _, _, _ = wizard_part()
    p = solidworks.SwPart(doc)

    def hole(x):
        return FaceInfo(handle=object(), planar=False, normal=None, box_min=(x - 0.00165, 0.002, -0.00165),
                        box_max=(x + 0.00165, 0.01, 0.00165), cyl_origin=(x, 0.0, 0.0), cyl_axis=(0.0, 1.0, 0.0),
                        cyl_radius=0.00165, cyl_inward=True, cyl_span_deg=360.0)
    reads = []
    p.round_faces = lambda: reads.append(1) or [hole(0.0), hole(0.01)]
    marked = []
    p.cosmetic_thread = lambda face, near, t, length, inside: marked.append(face.cyl_origin[0])
    p.hole_wizard("top", None, [(0.0, 0.0), (0.01, 0.0)], "tapped", "M4", 0.008)
    assert marked == [0.0, 0.01] and len(reads) == 2  # live: a face read before a new feature is a dead handle
    dropped = []
    p._drop_new = lambda before: dropped.append(before)

    def dies(*_):
        raise RuntimeError("The object invoked has disconnected from its clients.")
    p.cosmetic_thread = dies
    with pytest.raises(CadError, match="wouldn't mark the thread"):
        p.hole_wizard("top", None, [(0.0, 0.0)], "tapped", "M4", 0.008)
    assert dropped  # the holes it made go too: a failed step leaves nothing behind


# --- rib, draft, dome, text (2026-12-09) --------------------------------------------------------------------------
def box_part(*features, box=((-0.02, 0.0, -0.02), (0.02, 0.02, 0.02))):
    """A part whose solid is a box, with planar faces from fake_cad.block, and a feature chain `features`."""
    from fake_cad import block
    doc, objs = part_with(*features)
    p = solidworks.SwPart(doc)
    p.bounding_box = lambda: box
    p.faces = lambda: block(*box)[1]
    return doc, objs, p


def test_a_rib_from_a_named_sketch():
    doc, objs, p = box_part(("Sketch2", "ProfileFeature"))
    doc.FeatureManager.InsertRib.side_effect = growing(doc, objs, ("Rib1", "Rib"))
    p.rib("Sketch2", 0.003, True, False)
    objs[0].Select2.assert_called_with(False, 0)
    doc.FeatureManager.InsertRib.assert_called_once_with(True, False, 0.003, 0, False, False, False, 0.0, False, False)


def test_a_rib_is_tried_each_way_until_solidworks_takes_it():
    # live 2026-12-09: a line sketched on the open top of a shelled box makes a rib only normal to the sketch
    doc, objs, p = box_part(("Sketch2", "ProfileFeature"))
    tries = []
    grow = growing(doc, objs, ("Rib1", "Rib"))

    def rib(*args):
        tries.append((args[8], args[4]))  # (IsNormToSketch, ReverseMaterialDir)
        if args[8] and args[4]:
            grow()
    doc.FeatureManager.InsertRib.side_effect = rib
    p.rib("Sketch2", 0.003, True, False)
    assert tries == [(False, False), (False, True), (True, False), (True, True)]


def test_a_rib_solidworks_refuses_says_so():
    doc, objs, p = box_part(("Sketch2", "ProfileFeature"))
    with pytest.raises(CadError, match="wouldn't make a rib from Sketch2") as e:
        p.rib("Sketch2", 0.003, True, False)
    # live 2026-12-10: Claude sketched the line on the top plane, the box's floor, and tried again there
    assert "at the top of the walls" in str(e.value) and "top face" in str(e.value)
    assert doc.FeatureManager.InsertRib.call_count == 4


def test_a_draft_selects_the_neutral_face_then_the_faces_by_their_middles():
    doc, objs, p = box_part()
    doc.FeatureManager.InsertMultiFaceDraft.return_value.Name = "Draft1"
    p.draft(["front face", "left face"], "bottom face", 0.0349, None)
    # each face hit by a ray fired at it from 1 mm outside: SelectByID2 picks what the view shows, and live
    # 2026-12-09 missed the back and left faces in a trimetric view
    sel = [c.args for c in doc.Extension.SelectByRay.call_args_list]
    assert sel[0] == pytest.approx((0.0, -0.001, 0.0, 0, 1, 0, 0.0002, 2, False, 1, 0))  # neutral, mark 1
    assert sel[1] == pytest.approx((0.0, 0.01, 0.021, 0, 0, -1, 0.0002, 2, True, 2, 0))  # to draft, mark 2
    assert sel[2] == pytest.approx((-0.021, 0.01, 0.0, 1, 0, 0, 0.0002, 2, True, 2, 0))
    # FlipDir True: the sides lean in, away from the neutral face (live: False flared them out)
    doc.FeatureManager.InsertMultiFaceDraft.assert_called_once_with(0.0349, True, False, 0, False, False)


def test_a_draft_selects_each_face_inside_its_largest_triangle_not_in_an_engraving():
    # live 2026-12-09: "JARVIS" engraved on the front face's middle made a point there miss the face
    from dataclasses import replace
    doc, objs, p = box_part()
    faces = p.faces()
    handle = MagicMock()
    handle.GetTessTriangles.return_value = (0.0, 0.0, 0.02, 0.001, 0.0, 0.02, 0.0, 0.001, 0.02,  # small
                                            -0.02, 0.0, 0.02, 0.01, 0.0, 0.02, -0.02, 0.02, 0.02)  # large
    p.faces = lambda: [replace(f, handle=handle) if f.normal == (0, 0, 1) else f for f in faces]
    doc.FeatureManager.InsertMultiFaceDraft.return_value.Name = "Draft1"
    p.draft(["front face"], "bottom face", 0.0349, None)
    handle.GetTessTriangles.assert_called_once_with(True)
    x, y, z = doc.Extension.SelectByRay.call_args_list[1].args[:3]
    assert (x, y, z) == (pytest.approx(-0.01), pytest.approx(0.02 / 3), pytest.approx(0.021))


def test_a_draft_of_the_sides_takes_every_face_not_parallel_to_the_neutral_one_round_ones_too():
    # live 2026-12-10: "a revolved boss with a draft" asked for faces 'sides', and a revolve has no front face
    from dataclasses import replace
    doc, objs, p = box_part()
    faces = p.faces()
    cone = MagicMock()
    cone.GetTessTriangles.return_value = (0.01, 0.0, 0.0, 0.0, 0.0, 0.01, 0.01, 0.01, 0.0)
    cone.GetTessNorms.return_value = (1.0, 0.1, 0.0, 0.0, 0.1, 1.0, 1.0, 0.1, 0.0)
    round_face = replace(faces[0], handle=cone, planar=False, normal=None)
    p.faces = lambda: faces + [round_face]
    doc.FeatureManager.InsertMultiFaceDraft.return_value.Name = "Draft1"
    assert p.draft(["sides"], "bottom face", 0.0349, None) == 5  # 4 sides and the round one, not top or bottom
    sel = [c.args for c in doc.Extension.SelectByRay.call_args_list]
    assert len(sel) == 6 and sel[0][3:6] == pytest.approx((0, 1, 0))  # the neutral face first
    assert sorted(tuple(round(v) for v in a[3:6]) for a in sel[1:5]) == [(-1, 0, 0), (0, 0, -1), (0, 0, 1),
                                                                          (1, 0, 0)]
    n = (2 / 3, 0.1, 1 / 3)  # the round face: the ray runs against its tessellation's normal there
    size = sum(v * v for v in n) ** 0.5
    assert sel[5][3:6] == pytest.approx(tuple(-v / size for v in n))
    assert sel[5][:3] == pytest.approx(tuple(c + v / size * 0.001 for c, v in zip((0.02 / 3, 0.01 / 3, 0.01 / 3), n)))
    assert p.draft(["front face"], "bottom face", 0.0349, None) == 1


def test_a_draft_solidworks_refuses_says_so():
    doc, _, p = box_part()
    doc.FeatureManager.InsertMultiFaceDraft.return_value = None
    with pytest.raises(CadError, match="wouldn't draft"):
        p.draft(["front face"], "bottom face", 0.0349, None)


def test_a_dome_on_a_face():
    doc, objs, p = box_part(("Boss-Extrude1", "Extrusion"))
    seen = []
    p._select_marked = lambda entity, append, mark: seen.append((entity, append, mark)) or True
    doc.InsertDome.side_effect = growing(doc, objs, ("Dome1", "Dome"))
    p.dome("top face", 0.005, None)
    assert seen[0][0] == ("face", (0, 1, 0)) and seen[0][1:] == (False, 1)
    doc.InsertDome.assert_called_once_with(0.005, False, False)


def test_a_dome_solidworks_refuses_says_so():
    doc, _, p = box_part()
    p._select_marked = lambda *a: True
    with pytest.raises(CadError, match="wouldn't dome"):
        p.dome("top face", 0.005, None)


def text_part(edge_points):
    """A box whose front face takes sketch text; the text's edges start at `edge_points` (model, metres)."""
    doc, objs, p = box_part(("Front Plane", "RefPlane"))
    sketch = feature("Sketch2", "ProfileFeature")
    doc.SketchManager.ActiveSketch.ModelToSketchTransform.ArrayData = FRONT
    text = doc.InsertSketchText.return_value
    edges = []
    for q in edge_points:
        e = MagicMock()
        e.GetStartVertex.GetPoint = q
        edges.append(e)
    text.GetEdges = tuple(edges)
    seen = []
    p._select_target = lambda on, near=None: seen.append((on, near))

    def finish():
        objs[-1].GetNextFeature = m(sketch)
        return "Sketch2"
    p._finish_sketch = finish
    cuts = []
    p.cut = lambda depth, reverse=False: cuts.append(("cut", depth))
    p.extrude = lambda depth, both=False, reverse=False: cuts.append(("extrude", depth))
    return doc, p, text, seen, cuts


def test_text_is_centred_on_its_point_then_engraved():
    # as first placed, the text runs from x 0.5 to 35.5 mm and y 9.8 to 18.2 mm: its middle is (18, 14)
    doc, p, text, seen, cuts = text_part([(0.0005, 0.0098, 0.02), (0.0355, 0.0182, 0.02)])
    p.text("front face", "JARVIS", 0.008, (0.0, 0.01), 0.0, 0.001, False, None)
    assert seen == [("front face", None)]
    doc.InsertSketchText.assert_called_once_with(0.0, 0.01, 0.0, "JARVIS", 0, 0, 0, 100, 100)  # 100 % spacing
    fmt = text.GetTextFormat.return_value
    assert (fmt.CharHeight, fmt.Escapement) == (0.008, 0.0)
    text.SetTextFormat.assert_called_once_with(False, fmt)
    x, y, z = text.SetCoordinates.call_args.args
    assert (x, y, z) == (pytest.approx(-0.018), pytest.approx(0.006), 0.0)  # moved so its middle is the point
    assert cuts == [("cut", 0.001)]


def test_embossed_text_is_extruded():
    _, p, _, _, cuts = text_part([(0.0, 0.0, 0.02), (0.01, 0.005, 0.02)])
    p.text("front face", "A", 0.005, (0.0, 0.0), 0.0, 0.0005, True, None)
    assert cuts == [("extrude", 0.0005)]


def test_text_solidworks_wont_write_leaves_no_sketch():
    doc, p, _, _, _ = text_part([])
    doc.InsertSketchText.return_value = None
    dropped = []
    p._drop_new = lambda before: dropped.append(before)
    with pytest.raises(CadError, match="wouldn't write that text"):
        p.text("front face", "JARVIS", 0.008, (0.0, 0.01), 0.0, 0.001, False, None)
    assert dropped


# --- what cad_api needs from the part (2026-12-10) ---------------------------------------------------------------
def test_api_roots_are_the_documents_own_managers():
    doc, _ = part_with()
    r = solidworks.SwPart(doc).api_roots()
    assert r == {"doc": doc, "features": doc.FeatureManager, "sketches": doc.SketchManager,
                 "selection": doc.SelectionManager, "extension": doc.Extension}


def test_leave_sketch_closes_only_an_open_one():
    doc, _ = part_with()
    doc.SketchManager.ActiveSketch = None
    solidworks.SwPart(doc).leave_sketch()
    doc.SketchManager.InsertSketch.assert_not_called()
    doc.SketchManager.ActiveSketch = MagicMock()
    solidworks.SwPart(doc).leave_sketch()
    doc.SketchManager.InsertSketch.assert_called_once_with(True)


def test_pick_a_face_edges_a_plane_or_a_feature_with_append_and_mark():
    from fake_cad import block
    doc, objs, p = box_part(("Sketch2", "ProfileFeature"))
    marked = []
    p._select_marked = lambda entity, append, mark: marked.append((entity, append, mark)) or True
    p.edges = lambda: block(*((-0.02, 0.0, -0.02), (0.02, 0.02, 0.02)))[0]
    p.pick("top face", True, 1, None)
    assert marked == [(("face", (0, 1, 0)), True, 1)]
    marked.clear()
    doc.ClearSelection2.reset_mock()
    p.pick("vertical edges", False, 0, None)
    doc.ClearSelection2.assert_called_once_with(True)
    assert len(marked) == 4 and [a for _, a, _ in marked] == [False, True, True, True]
    doc.Extension.SelectByID2.return_value = True
    p.pick("front", True, 2, None)
    assert doc.Extension.SelectByID2.call_args.args[:7] == ("Front Plane", "PLANE", 0.0, 0.0, 0.0, True, 2)
    p.pick("Sketch2", False, 4, None)
    objs[0].Select2.assert_called_with(False, 4)


def test_feature_errors_rebuild_first_and_skip_warnings():
    doc, objs = part_with(("Rib1", "Rib"), ("Fillet1", "Fillet"), ("Boss-Extrude1", "Extrusion"))

    def code(c, warning):
        def get(flag):
            flag.value = warning
            return c
        return get
    objs[0].GetErrorCode2 = code(31, False)
    objs[1].GetErrorCode2 = code(42, True)  # only a warning
    objs[2].GetErrorCode2 = code(9, False)  # not the batch's
    assert solidworks.SwPart(doc).feature_errors(["Rib1", "Fillet1"]) == [("Rib1", 31)]
    doc.ForceRebuild3.assert_called_once_with(False)


def test_undo_once_is_one_edit_undo():
    doc, _ = part_with()
    solidworks.SwPart(doc).undo_once()
    doc.EditUndo2.assert_called_once_with(1)


def test_redo_once_is_one_edit_redo():
    # final review: a guarded undo that went past a cad_api batch puts the user's feature straight back
    doc, _, p = box_part()
    p.redo_once()
    doc.EditRedo2.assert_called_once_with(1)


def test_a_shell_opens_a_curved_top_when_there_is_no_flat_one():
    # live 2026-12-10: a lofted hull with a deck rising to the bow gave "There is no flat top face"
    from dataclasses import replace
    doc, objs, p = box_part(("Loft1", "Blend"))
    faces = [f for f in p.faces() if f.normal != (0, 1, 0)]  # no flat top
    deck = MagicMock()
    deck.GetTessTriangles.return_value = (0.0, 0.02, 0.0, 0.01, 0.02, 0.0, 0.0, 0.02, 0.01)
    deck.GetTessNorms.return_value = (0.1, 1.0, 0.0, 0.1, 1.0, 0.0, 0.1, 1.0, 0.0)
    deck.Select4.return_value = True
    curved_top = replace(faces[0], handle=deck, planar=False, normal=None, box_min=(-0.02, 0.015, -0.02),
                         box_max=(0.02, 0.02, 0.02))
    p.faces = lambda: faces + [curved_top]
    doc.InsertFeatureShell.side_effect = growing(doc, objs, ("Shell1", "Shell"))
    p.shell(0.015, "top", None)
    deck.Select4.assert_called_once()
    doc.InsertFeatureShell.assert_called_once_with(0.015, False)


def test_view_is_the_isometric_picture_as_jpeg(tmp_path, monkeypatch):
    import base64
    import io
    from PIL import Image
    monkeypatch.setattr(solidworks.tempfile, "gettempdir", lambda: str(tmp_path))
    doc, _, p = box_part()

    def save_bmp(path, w, h):
        Image.new("RGB", (w, h), (200, 200, 200)).save(path, "BMP")
        return True
    doc.SaveBMP.side_effect = save_bmp
    data = p.view()
    doc.ShowNamedView2.assert_called_once_with("*Isometric", 7)
    doc.ViewZoomtofit2.assert_called_once_with()
    image = Image.open(io.BytesIO(base64.b64decode(data)))
    assert image.format == "JPEG" and image.size == (1400, 900)
    assert list(tmp_path.iterdir()) == []  # the picture file is gone again


def test_a_view_solidworks_cant_save_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(solidworks.tempfile, "gettempdir", lambda: str(tmp_path))
    doc, _, p = box_part()
    doc.SaveBMP.return_value = False
    with pytest.raises(solidworks.CadError, match="couldn't take a picture of the part"):
        p.view()


def test_a_picture_file_windows_wont_delete_still_gives_the_picture(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(solidworks.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(solidworks.os, "remove", lambda path: (_ for _ in ()).throw(PermissionError("in use")))
    doc, _, p = box_part()
    doc.SaveBMP.side_effect = lambda path, w, h: Image.new("RGB", (w, h)).save(path, "BMP") or True
    assert p.view()


def test_open_import_loads_a_step_file_as_a_new_part_and_shows_it_whole():
    app, doc = MagicMock(), MagicMock()
    app.LoadFile4.return_value = doc
    part = solidworks.SwApp(app).open_import("C:/data/cad_parts/Plate/Plate.step")
    assert app.LoadFile4.call_args.args[:2] == ("C:/data/cad_parts/Plate/Plate.step", "")
    app.OpenDoc6.assert_not_called()
    doc.ShowNamedView2.assert_called_once_with("*Isometric", 7)
    doc.ViewZoomtofit2.assert_called_once_with()
    assert isinstance(part, solidworks.SwPart)


def test_open_import_falls_back_to_opendoc6_and_says_when_neither_opens_it():
    app, doc = MagicMock(), MagicMock()
    app.LoadFile4.return_value = None
    app.OpenDoc6.return_value = doc
    solidworks.SwApp(app).open_import("C:/p/Plate.step")
    assert app.OpenDoc6.call_args.args[:3] == ("C:/p/Plate.step", 1, 1)
    app.OpenDoc6.return_value = None
    with pytest.raises(CadError, match="wouldn't open Plate.step"):
        solidworks.SwApp(app).open_import("C:/p/Plate.step")


# --- saving a part Jarvis opened before opening the next (live 2026-12-17: SolidWorks crashed importing a STEP and
# an unsaved boat it had open was lost) ------------------------------------------------------------------------------

def test_save_if_dirty_saves_only_a_document_with_unsaved_changes():
    app, doc = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = doc
    doc.GetSaveFlag = True
    doc.Extension.SaveAs3.return_value = True
    sw = solidworks.SwApp(app)
    assert sw.save_if_dirty("Boat.SLDPRT", "C:/parts/Boat/Boat.SLDPRT") == "saved"
    assert app.GetOpenDocumentByName.call_args.args == ("Boat.SLDPRT",)
    assert doc.Extension.SaveAs3.call_args.args[:3] == ("C:/parts/Boat/Boat.SLDPRT", 0, 1)
    doc.GetSaveFlag = False
    doc.Extension.SaveAs3.reset_mock()
    assert sw.save_if_dirty("Boat.SLDPRT", "C:/parts/Boat/Boat.SLDPRT") == "clean"
    doc.Extension.SaveAs3.assert_not_called()
    app.GetOpenDocumentByName.return_value = None
    app.GetDocuments = ()
    assert sw.save_if_dirty("Boat.SLDPRT", "C:/parts/Boat/Boat.SLDPRT") == "gone"


def test_save_if_dirty_finds_an_imported_part_by_its_title_among_the_open_documents():
    """Live 2026-12-17 (SolidWorks 2026): a part imported from STEP (LoadFile4), unsaved and with no path, is titled
    'Boat.SLDPRT' but GetOpenDocumentByName finds it by no name; GetDocuments lists it."""
    app, other, doc = MagicMock(), MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = None
    other.GetTitle, other.GetSaveFlag = "Part3", True
    doc.GetTitle, doc.GetSaveFlag = "boat.SLDPRT", True
    app.GetDocuments = (other, doc)
    doc.Extension.SaveAs3.return_value = True
    assert solidworks.SwApp(app).save_if_dirty("Boat.SLDPRT", "C:/parts/Boat/Boat.SLDPRT") == "saved"
    assert doc.Extension.SaveAs3.call_args.args[:3] == ("C:/parts/Boat/Boat.SLDPRT", 0, 1)
    other.Extension.SaveAs3.assert_not_called()


def test_save_if_dirty_says_when_solidworks_wont_save():
    app, doc = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = doc
    doc.GetSaveFlag = True
    doc.Extension.SaveAs3.return_value = False
    with pytest.raises(CadError, match="couldn't save Boat.SLDPRT"):
        solidworks.SwApp(app).save_if_dirty("Boat.SLDPRT", "C:/parts/Boat/Boat.SLDPRT")


def test_document_finds_an_open_document_by_name_or_title_and_never_activates():
    app, doc = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = doc
    found = solidworks.SwApp(app).document("Plate.SLDPRT")
    assert found is not None and found._doc is doc
    app.ActivateDoc3.assert_not_called()
    other, shown = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = None
    other.GetTitle, shown.GetTitle = "Part3", "plate"  # shown without its extension
    app.GetDocuments = (other, shown)
    assert solidworks.SwApp(app).document("Plate.SLDPRT")._doc is shown
    app.GetDocuments = None
    assert solidworks.SwApp(app).document("Plate.SLDPRT") is None
    app.ActivateDoc3.assert_not_called()


def test_unsaved_titles_lists_the_open_documents_with_unsaved_changes():
    app = MagicMock()
    dirty, clean = MagicMock(), MagicMock()
    dirty.GetTitle, dirty.GetSaveFlag = "Bracket.SLDPRT", True
    clean.GetTitle, clean.GetSaveFlag = "Plate.SLDPRT", False
    app.GetDocuments = [dirty, clean]
    assert solidworks.SwApp(app).unsaved_titles() == ["Bracket.SLDPRT"]
    app.GetDocuments = None
    assert solidworks.SwApp(app).unsaved_titles() == []


def test_open_titles_lists_every_open_document():
    app = MagicMock()
    a, b = MagicMock(), MagicMock()
    a.GetTitle, b.GetTitle = "Boat.SLDPRT", "Part1"
    app.GetDocuments = [a, b]
    assert solidworks.SwApp(app).open_titles() == ["Boat.SLDPRT", "Part1"]
    app.GetDocuments = None
    assert solidworks.SwApp(app).open_titles() == []


def test_ready_reads_whether_solidworks_has_finished_starting_up():
    app = MagicMock()
    app.StartupProcessCompleted = False
    assert solidworks.SwApp(app).ready() is False
    app.StartupProcessCompleted = True
    assert solidworks.SwApp(app).ready() is True

    class Old:  # a SolidWorks without the property: taken as ready
        pass
    assert solidworks.SwApp(Old()).ready() is True


def test_open_import_logs_how_long_each_step_took(caplog):
    import logging
    app = MagicMock()
    doc = MagicMock()
    app.LoadFile4.return_value = doc
    doc.GetTitle = "Boat.SLDPRT"
    with caplog.at_level(logging.INFO, logger="jarvis.cad.solidworks"):
        solidworks.SwApp(app).open_import("C:/parts/Boat/Boat.step")
    text = caplog.text
    assert "LoadFile4" in text and "ShowNamedView2" in text and "ViewZoomtofit2" in text



@pytest.mark.parametrize("desk, live", [("Default", True), ("Winlogon", False), (None, False)])
def test_the_desktop_is_live_only_when_the_users_desktop_takes_input(monkeypatch, desk, live):
    # live 2026-12-17: with the session disconnected (lock screen up) an import never returned
    monkeypatch.setattr(solidworks, "_input_desktop", lambda: desk)
    assert solidworks.desktop_live() is live


def test_the_desktop_counts_as_live_when_it_cant_tell(monkeypatch):
    def broken():
        raise OSError("no user32")
    monkeypatch.setattr(solidworks, "_input_desktop", broken)
    assert solidworks.desktop_live() is True


# --- the Store-Python redirect (live 2026-12-20): Jarvis writes %LOCALAPPDATA%\Jarvis\cad_parts\Boat\Boat.step, but
# the file really lives under %LOCALAPPDATA%\Packages\PythonSoftwareFoundation...\LocalCache\Local\Jarvis; SolidWorks
# isn't redirected, so the plain path found nothing ("LoadFile4 ...Boat.step: 0.0 s, nothing"). Every path handed to
# SolidWorks is the real one. %LOCALAPPDATA%\Temp isn't redirected, so the redirect is emulated with realpath as it
# measured on this PC: an existing thing inside the data folder resolves into Packages; the data folder itself and
# a child that doesn't exist yet resolve to the plain path. -------------------------------------------------------

@pytest.fixture
def redirected(tmp_path, monkeypatch):
    """(plain data folder, its real folder): realpath patched to resolve like the Store-Python redirect."""
    import os
    plain = tmp_path / "Local" / "Jarvis"
    real = tmp_path / "Local" / "Packages" / "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0" / "LocalCache" \
        / "Local" / "Jarvis"
    (plain / "cad_parts" / "Boat").mkdir(parents=True)
    (plain / "cad_parts" / "Boat" / "Boat.step").write_text("step")
    (plain / "cad_parts" / "Boat" / "Boat.SLDPRT").write_text("part")
    top = os.path.normcase(str(plain))

    def fake_realpath(p, *a, **k):
        p = os.path.abspath(str(p))
        n = os.path.normcase(p)
        if n.startswith(top + os.sep) and os.path.exists(p):
            return str(real) + p[len(top):]
        return p
    monkeypatch.setattr(solidworks, "_realpath", fake_realpath, raising=False)
    return plain, real


def test_open_import_hands_solidworks_the_real_path_of_a_redirected_step(redirected):
    plain, real = redirected
    app, doc = MagicMock(), MagicMock()
    app.LoadFile4.return_value = None
    app.OpenDoc6.return_value = doc
    solidworks.SwApp(app).open_import(str(plain / "cad_parts" / "Boat" / "Boat.step"))
    want = str(real / "cad_parts" / "Boat" / "Boat.step")
    assert app.LoadFile4.call_args.args[0] == want
    assert app.OpenDoc6.call_args.args[0] == want


def test_open_part_and_insert_hand_solidworks_the_real_path(redirected):
    plain, real = redirected
    want = str(real / "cad_parts" / "Boat" / "Boat.SLDPRT")
    app, doc = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = None
    app.OpenDoc6.return_value = doc
    doc.GetTitle = "Boat.SLDPRT"
    solidworks.SwApp(app).open_part(str(plain / "cad_parts" / "Boat" / "Boat.SLDPRT"))
    assert app.GetOpenDocumentByName.call_args.args[0] == want
    assert app.OpenDoc6.call_args.args[0] == want
    asm_doc, comp = MagicMock(), MagicMock()
    asm_doc.GetTitle = "Asm.SLDASM"
    asm_doc.AddComponent5.return_value = comp
    comp.Name2 = "Boat-1"
    app.reset_mock()
    app.GetOpenDocumentByName.return_value = None
    try:
        solidworks.SwAssembly(asm_doc, app).insert(str(plain / "cad_parts" / "Boat" / "Boat.SLDPRT"), (0, 0, 0))
    except CadError:
        pass  # only the paths handed over matter here
    assert app.GetOpenDocumentByName.call_args.args[0] == want
    assert app.OpenDoc6.call_args.args[0] == want
    assert asm_doc.AddComponent5.call_args.args[0] == want


def test_saves_to_a_new_file_in_a_redirected_folder_go_to_the_real_folder(redirected):
    plain, real = redirected
    new = str(plain / "cad_parts" / "Boat" / "Boat (2).SLDPRT")  # doesn't exist yet: its folder does
    want = str(real / "cad_parts" / "Boat" / "Boat (2).SLDPRT")
    app, doc = MagicMock(), MagicMock()
    app.GetOpenDocumentByName.return_value = doc
    doc.GetSaveFlag = True
    doc.Extension.SaveAs3.return_value = True
    assert solidworks.SwApp(app).save_if_dirty("Boat.SLDPRT", new) == "saved"
    assert doc.Extension.SaveAs3.call_args.args[0] == want
    part = solidworks.SwPart(doc, app)
    part.save_as(new)
    assert doc.Extension.SaveAs3.call_args.args[0] == want
    part.export(str(plain / "cad_parts" / "Boat" / "Boat-export.step"))
    assert doc.Extension.SaveAs3.call_args.args[0] == str(real / "cad_parts" / "Boat" / "Boat-export.step")
    # a new folder in a redirected folder: resolved from the nearest folder that exists
    part.save_as(str(plain / "cad_parts" / "Ship" / "Ship.SLDPRT"))
    assert doc.Extension.SaveAs3.call_args.args[0] == str(real / "cad_parts" / "Ship" / "Ship.SLDPRT")


def test_a_path_that_is_not_redirected_reaches_solidworks_as_given(tmp_path):
    (tmp_path / "Plate.step").write_text("step")
    app, doc = MagicMock(), MagicMock()
    app.LoadFile4.return_value = doc
    given = str(tmp_path / "Plate.step").replace("\\", "/")
    solidworks.SwApp(app).open_import(given)
    assert app.LoadFile4.call_args.args[0] == given
