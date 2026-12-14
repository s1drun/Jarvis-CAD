"""cad_api: SolidWorks commands behind the gate. Fake COM objects, a fake type library, a fake part."""
import pythoncom
import pytest

from fake_cad import FakeApp, FakePart
from jarvis.cad.api_gate import MAX_CALLS, Gate, StepFailed
from jarvis.cad.geometry import CadError
from jarvis.cad.typelib import TypeInfo
from jarvis.tools.cad import Cad


def m(params=(), types=None, out=None, opt=0, returns="", kind="method"):
    params = list(params)
    return [kind, params, list(types or [5] * len(params)), list(out or [False] * len(params)), opt, returns]


RIB = ["Is2Sided", "ReverseThicknessDir", "Thickness", "ReferenceEdgeIndex", "ReverseMaterialDir", "IsDrafted",
       "DraftOutward", "DraftAngle", "IsNormToSketch", "IsDraftedFromWall"]
TYPES = TypeInfo({"interfaces": {
    "IModelDoc2": {"GetTitle": m(returns="value"), "Extension": m(kind="get", returns="IModelDocExtension"),
                   "FeatureByName": m(["Name"], [8], returns="object"), "InsertSketchText": m(["X", "Y", "Z", "Text"], [5, 5, 5, 8], returns="object")},
    "IPartDoc": {"GetPartBox": m(["Exact"], [11])},
    "IFeatureManager": {"InsertRib": m(RIB, [11, 11, 5, 3, 11, 11, 11, 5, 11, 11]),
                        "InsertMacroFeature3": m(["BaseName"], [8]),
                        "FeatureRevolve2": m(["SingleDir", "IsSolid", "IsThin"], [11, 11, 11], returns="IFeature")},
    "ISketchManager": {"CreateLine": m(["X1", "Y1", "Z1", "X2", "Y2", "Z2"], returns="ISketchSegment"),
                       "InsertSketch": m(["UpdateEditRebuild"], [11]),
                       "InsertSketchPicture": m(["FileName"], [8]),
                       "CreateSpline2": m(["PointData", "SimulateNaturalEnds"], [12, 11])},
    "ISelectionMgr": {"GetSelectedObject6": m(["Index", "Mark"], [3, 3], returns="object")},
    "IModelDocExtension": {
        "SelectByID2": m(["Name", "Type", "X", "Y", "Z", "Append", "Mark", "Callout", "SelectOption"],
                         [8, 8, 5, 5, 5, 11, 3, 9, 3]),
        "RunCommand": m(["CommandID", "NewTitle"], [3, 8]),
        "SaveAs3": m(["Name", "Version", "Options"], [8, 3, 3])},
    "IFeature": {"GetErrorCode2": m(["IsWarning"], [0x400B], [True]), "Name": m(kind="get"),
                 "SetSuppression2": m(["State", "Config", "Names"], [3, 3, 12], opt=2)},
    "IFace2": {"GetArea": m(kind="get")},
    "ISldWorks": {"NewDocument": m(["TemplateName", "PaperSize", "Width", "Height"], [8, 3, 5, 5], returns="object"),
                  "GetTitle": m(returns="value")},
}, "constants": {"swEndCondBlind": 0, "swSelFACES": 2}, "iids": {}})


class Com:
    """A fake SolidWorks object: its interface name and its members; every call lands in `log`."""

    def __init__(self, iface, log, **members):
        self.iface = iface
        for name, value in members.items():
            if callable(value):
                setattr(self, name, self._recording(name, value, log))
            else:
                setattr(self, name, value)

    def _recording(self, name, fn, log):
        def call(*args):
            log.append((self.iface, name, args))
            return fn(*args)
        return call


def interface_of(obj):
    return getattr(obj, "iface", "")


def roots(log, part=None, **over):
    """The five roots; InsertRib and CreateLine add features to `part` like SolidWorks would."""
    def rib(*a):
        if part is not None:
            part._features.append((f"Rib{1 + sum(n.startswith('Rib') for n in part.feature_names())}", "Rib"))
        return None  # InsertRib returns nothing in the real API either: it is a void
    face = Com("IFace2", log, GetArea=0.0016)
    feature = Com("IFeature", log, Name="Boss-Extrude1", GetErrorCode2=lambda w: (setattr(w, "value", True), 0)[1])
    ext = Com("IModelDocExtension", log, SelectByID2=lambda *a: True, RunCommand=lambda *a: True,
              SaveAs3=lambda *a: True)
    r = {"doc": Com("IPartDoc", log, GetTitle=lambda: "Part1", Extension=ext,
                    FeatureByName=lambda name: feature, GetPartBox=lambda e: (0, 0, 0, 1, 1, 1),
                    InsertSketchText=lambda *a: object()),
         "features": Com("IFeatureManager", log, InsertRib=over.get("InsertRib", rib),
                         InsertMacroFeature3=lambda *a: object(),
                         FeatureRevolve2=over.get("FeatureRevolve2", lambda *a: object())),
         "sketches": Com("ISketchManager", log, CreateLine=over.get("CreateLine", lambda *a: object()),
                         InsertSketch=lambda u: None, InsertSketchPicture=lambda f: object(),
                         CreateSpline2=lambda *a: object()),
         "selection": Com("ISelectionMgr", log, GetSelectedObject6=lambda i, mk: face),
         "extension": ext}
    return r


def gate(log, picks=None, **over):
    return Gate(roots(log, **over), TYPES, interface_of, pick=(picks.append if picks is not None else lambda s: None))


# --- the gate -----------------------------------------------------------------------------------------------------

def test_values_flow_between_steps_with_dollar_refs():
    log = []
    out = gate(log).run([
        {"on": "doc", "get": "Extension"},
        {"on": "$1", "method": "SelectByID2", "args": ["", "FACE", "10 mm", 0, "-5 mm", False, 0, None, 0]},
        {"on": "selection", "method": "GetSelectedObject6", "args": [1, -1]},
        {"on": "$3", "get": "GetArea"},
        {"on": "doc", "method": "FeatureByName", "args": ["Boss-Extrude1"]},
        {"on": "$5", "get": "Name"},
    ])
    assert [r["step"] for r in out] == [1, 2, 3, 4, 5, 6]
    name, typ, x, y, z, append, mark, callout, option = log[0][2]
    assert (log[0][0], log[0][1]) == ("IModelDocExtension", "SelectByID2")
    assert (x, y, z) == (pytest.approx(0.01), 0, pytest.approx(-0.005))  # "10 mm" is metres to the API
    assert callout.varianttype == pythoncom.VT_DISPATCH and callout.value is None  # null for an object: Nothing
    assert out[3]["value"] == 0.0016 and out[5]["value"] == "Boss-Extrude1"
    assert out[0]["value"] == "IModelDocExtension object"  # an object is named, never dumped


def test_lists_become_safearrays_and_constants_numbers():
    log = []
    gate(log).run([{"on": "sketches", "method": "CreateSpline2", "args": [[0, 0, 0, 0.01, 0.02, 0], True]},
                   {"on": "extension", "method": "SelectByID2",
                    "args": ["", "FACE", 0, 0, 0, False, "swEndCondBlind", None, 0]}])
    points = log[0][2][0]
    assert points.varianttype == pythoncom.VT_ARRAY | pythoncom.VT_R8 and list(points.value) == [0, 0, 0, 0.01, 0.02, 0]
    assert log[1][2][6] == 0


def test_select_steps_use_the_face_words():
    log, picks = [], []
    out = gate(log, picks).run([{"select": "top face", "append": True, "mark": 1, "near": [0, 10, 0]},
                                {"select": "Sketch2"}])
    assert picks == [{"select": "top face", "append": True, "mark": 1, "near": [0, 10, 0]}, {"select": "Sketch2"}]
    assert [r["value"] for r in out] == [None, None]


def test_an_unknown_method_is_refused_with_the_closest_names():
    log = []
    with pytest.raises(StepFailed) as e:
        gate(log).run([{"on": "features", "method": "InsertRibb", "args": []}])
    assert (e.value.step, e.value.what, e.value.refused) == (1, "InsertRibb", True)
    assert "IFeatureManager has no InsertRibb" in str(e.value) and "InsertRib" in str(e.value).split("closest")[1]
    with pytest.raises(StepFailed, match="InsertWidget.*closest"):  # on an object whose interface isn't known
        gate(log).run([{"on": "doc", "method": "InsertSketchText", "args": [0, 0, 0, "A"]},
                       {"on": "$1", "method": "InsertWidget"}])
    assert all(c[1] != "InsertWidget" for c in log)


def test_wrong_argument_counts_are_refused():
    log = []
    with pytest.raises(StepFailed, match="InsertRib takes 10 arguments, not 3"):
        gate(log).run([{"on": "features", "method": "InsertRib", "args": [True, False, 0.003]}])
    with pytest.raises(StepFailed, match="SetSuppression2 takes 1 to 3 arguments, not 0"):
        gate(log).run([{"on": "doc", "method": "FeatureByName", "args": ["Boss-Extrude1"]},
                       {"on": "$1", "method": "SetSuppression2", "args": []}])


def test_denied_names_are_refused_on_returned_objects_too():
    log = []
    for calls in ([{"on": "doc", "get": "Extension"}, {"on": "$1", "method": "SaveAs3", "args": ["a", 0, 0]}],
                  [{"on": "extension", "method": "RunCommand", "args": [1, ""]}],
                  [{"on": "doc", "method": "FeatureByName", "args": ["Boss-Extrude1"]},
                   {"on": "$1", "method": "RunMacro2", "args": []}],
                  [{"on": "features", "method": "InsertMacroFeature3", "args": ["x"]}]):
        with pytest.raises(StepFailed) as e:
            gate(log).run(calls)
        assert e.value.refused and "isn't allowed" in str(e.value)
    assert log == []  # refused before anything ran, even the harmless first steps


def test_path_parameters_and_path_strings_are_refused():
    log = []
    with pytest.raises(StepFailed, match="InsertSketchPicture takes a file or folder"):
        gate(log).run([{"on": "sketches", "method": "InsertSketchPicture", "args": ["logo"]}])
    with pytest.raises(StepFailed, match="looks like a file path"):
        gate(log).run([{"on": "extension", "method": "SelectByID2",
                        "args": ["C:\\parts\\x.sldprt", "FACE", 0, 0, 0, False, 0, None, 0]}])
    with pytest.raises(StepFailed, match="looks like a file path"):
        gate(log).run([{"on": "sketches", "method": "CreateSpline2", "args": [["../a/b.step"], True]}])
    assert log == []


def test_unknown_roots_and_refs_are_refused():
    log = []
    with pytest.raises(StepFailed, match="there is no app"):
        gate(log).run([{"on": "app", "method": "ExitApp"}])
    with pytest.raises(StepFailed, match=r"\$2"):
        gate(log).run([{"on": "$2", "get": "Name"}, {"on": "doc", "method": "GetTitle"}])


def test_out_arguments_come_back():
    log = []
    out = gate(log).run([{"on": "doc", "method": "FeatureByName", "args": ["Boss-Extrude1"]},
                         {"on": "$1", "method": "GetErrorCode2"}])
    assert out[1]["value"] == 0 and out[1]["out"] == [True]
    passed = log[1][2][0]
    assert passed.varianttype == pythoncom.VT_BYREF | pythoncom.VT_BOOL


def test_a_creating_call_that_returns_nothing_fails_and_a_raise_is_a_failure():
    log = []
    with pytest.raises(StepFailed, match="CreateLine made nothing") as e:
        gate(log, CreateLine=lambda *a: None).run([{"on": "sketches", "method": "CreateLine", "args": [0] * 6}])
    assert not e.value.refused

    def boom(*a):
        raise RuntimeError("The server threw an exception.")
    with pytest.raises(StepFailed, match="SolidWorks raised an error: The server threw an exception"):
        gate(log, CreateLine=boom).run([{"on": "sketches", "method": "CreateLine", "args": [0] * 6}])


def test_a_void_creating_call_that_adds_nothing_to_the_tree_fails():
    # live 2026-12-10: InsertRib returns nothing even when it works; on a used sketch it quietly made no rib
    log, count = [], [3]
    g = Gate(roots(log), TYPES, interface_of, pick=lambda s: None, tree=lambda: count[0])
    with pytest.raises(StepFailed, match="InsertRib made nothing"):
        g.run([{"on": "features", "method": "InsertRib", "args": [True, False, 0.003, 0, False, False, False, 0,
                                                                  True, False]}])
    grow = Gate(roots(log, InsertRib=lambda *a: count.__setitem__(0, count[0] + 1)), TYPES, interface_of,
                pick=lambda s: None, tree=lambda: count[0])
    grow.run([{"on": "features", "method": "InsertRib", "args": [True, False, 0.003, 0, False, False, False, 0,
                                                                 True, False]},
              {"on": "sketches", "method": "InsertSketch", "args": [True]}])  # a sketch toggle adds nothing


def test_a_feature_call_that_returns_something_but_adds_no_feature_fails():
    # live 2026-12-10: FeatureRevolve2 as a thin surface returned a value, the tree stayed the same, and the batch
    # said "Done, sir; nothing new in the tree"
    log, count = [], [3]
    g = Gate(roots(log), TYPES, interface_of, pick=lambda s: None, tree=lambda: count[0])
    with pytest.raises(StepFailed, match="FeatureRevolve2 made nothing"):
        g.run([{"on": "features", "method": "FeatureRevolve2", "args": [True, False, True]}])
    grow = Gate(roots(log, FeatureRevolve2=lambda *a: count.__setitem__(0, count[0] + 1) or object()), TYPES,
                interface_of, pick=lambda s: None, tree=lambda: count[0])
    grow.run([{"on": "features", "method": "FeatureRevolve2", "args": [True, True, False]},
              {"on": "sketches", "method": "CreateLine", "args": [0, 0, 0, 1, 1, 0]}])  # a sketch line adds none


def test_more_than_40_steps_is_refused():
    with pytest.raises(CadError, match=f"more than {MAX_CALLS}"):
        gate([]).run([{"on": "doc", "method": "GetTitle"}] * (MAX_CALLS + 1))


# --- the tool -----------------------------------------------------------------------------------------------------

USER = [("Sketch1", "ProfileFeature"), ("Boss-Extrude1", "Extrusion")]


def api_cad(part, **over):
    log = []
    part.roots = roots(log, part, **over)
    app = FakeApp(part)
    return Cad(connect=lambda: app, api_types=lambda: TYPES, interface_of=interface_of), log


RIB_CALLS = [{"select": "Sketch2"},
             {"on": "features", "method": "InsertRib", "args": [True, False, "3 mm", 0, False, False, False, 0,
                                                                 True, False]}]


def test_a_clean_batch_reports_what_it_made():
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    c, log = api_cad(part)
    said = c.run("cad_api", {"calls": RIB_CALLS + [{"on": "doc", "method": "FeatureByName", "args": ["Rib1"]},
                                                   {"on": "$3", "get": "Name"}]})
    assert said == "Done, sir: made Rib1. Values: step 4 = Boss-Extrude1."
    assert ("leave_sketch",) in part.calls and ("pick", "Sketch2", False, 0, None) in part.calls
    assert log[0][2][2] == pytest.approx(0.003)
    # its features count as Jarvis's: undo takes the whole batch back
    assert c.run("cad_build", {"action": "undo"}) == "Undid the commands, sir."
    assert part.feature_names() == ["Sketch1", "Boss-Extrude1", "Sketch2"]


def test_a_failed_batch_on_the_users_part_undoes_only_its_own_features():
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])

    def broken(*a):
        raise RuntimeError("The server threw an exception.")
    c, _ = api_cad(part, CreateLine=broken)
    said = c.run("cad_api", {"calls": RIB_CALLS + [{"on": "sketches", "method": "CreateLine", "args": [0] * 6}]})
    assert said == ("Step 3 (CreateLine) failed: SolidWorks raised an error: The server threw an exception. "
                    "I undid this batch, sir.")
    assert part.feature_names() == ["Sketch1", "Boss-Extrude1", "Sketch2"]  # the user's own stay
    # final review: EditUndo2 counts SolidWorks' internal steps and could reach the user's features, so the
    # batch's own features are deleted by name
    assert ("delete", ["Rib1"]) in part.calls and ("undo_once",) not in part.calls


def test_an_undo_that_takes_more_than_the_batch_never_reaches_the_users_features():
    # final review I1: a batch that removed a user feature needs SolidWorks' undo; it stops the moment an undo
    # takes one of the user's features
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    c, _ = api_cad(part, CreateLine=lambda *a: part._features.remove(("Sketch2", "ProfileFeature")) or object(),
                   InsertRib=lambda *a: (_ for _ in ()).throw(RuntimeError("no")))
    said = c.run("cad_api", {"calls": [{"on": "sketches", "method": "CreateLine", "args": [0] * 6},
                                       {"on": "features", "method": "InsertRib", "args": [True] * 2 + [0.003] + [0] +
                                        [False] * 4 + [True, False]}]})
    # the fake's undo takes the newest feature, the user's Boss-Extrude1, not the batch's change: it is redone
    assert part.feature_names() == ["Sketch1", "Boss-Extrude1"]
    assert [c for c in part.calls if c[0] in ("undo_once", "redo_once")] == [("undo_once",), ("redo_once",)]
    assert said.endswith("I couldn't undo all of it, sir: Sketch2 is gone.")


def test_an_error_that_isnt_a_step_failure_is_spoken_and_taken_back():
    # final review I2: a select that SolidWorks throws on, after a rib was made
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    c, _ = api_cad(part)
    calls = RIB_CALLS + [{"select": "top face", "mark": "x"}]
    said = c.run("cad_api", {"calls": calls})
    assert said.startswith("Step 3 (select) failed:") and said.endswith("I undid this batch, sir.")
    assert part.feature_names() == ["Sketch1", "Boss-Extrude1", "Sketch2"]

    def boom(*a):
        raise OSError("The RPC server is unavailable")
    part.pick = boom
    said = c.run("cad_api", {"calls": RIB_CALLS + [{"select": "top face"}]})
    assert said.startswith("Step 1 (select) failed: The RPC server is unavailable")


def test_a_take_back_that_fails_says_what_is_left():
    # final review I3
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    part.fail["delete"] = "SolidWorks wouldn't remove that step, sir."
    part.fail["undo"] = "The server threw an exception."
    c, _ = api_cad(part, CreateLine=lambda *a: (_ for _ in ()).throw(RuntimeError("no")))
    said = c.run("cad_api", {"calls": RIB_CALLS + [{"on": "sketches", "method": "CreateLine", "args": [0] * 6}]})
    assert said.endswith("I couldn't undo all of it, sir: Rib1 is still there.")


def test_a_refused_delete_falls_back_to_undo_after_closing_the_sketch():
    # live 2026-12-10: a batch failed with its sketch still open, and SolidWorks wouldn't delete it
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    part.fail["delete"] = "SolidWorks wouldn't remove that step, sir."
    c, _ = api_cad(part, CreateLine=lambda *a: (_ for _ in ()).throw(RuntimeError("no")))
    said = c.run("cad_api", {"calls": RIB_CALLS + [{"on": "sketches", "method": "CreateLine", "args": [0] * 6}]})
    assert said.endswith("I undid this batch, sir.") and part.feature_names() == ["Sketch1", "Boss-Extrude1", "Sketch2"]
    calls = [c[0] for c in part.calls if c[0] in ("leave_sketch", "delete", "undo_once")]
    assert calls[-3:] == ["leave_sketch", "delete", "undo_once"]


def test_a_batch_that_removes_a_feature_says_so():
    # final review I6: DeleteSelection2 and the like make nothing new but change the part
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    c, _ = api_cad(part, CreateLine=lambda *a: part._features.remove(("Sketch2", "ProfileFeature")) or object())
    said = c.run("cad_api", {"calls": [{"on": "sketches", "method": "CreateLine", "args": [0] * 6}]})
    assert said.startswith("Done, sir: removed Sketch2.")


def test_a_lookup_that_finds_nothing_is_a_value_not_a_failure():
    # final review I7: FeatureByName of a name that isn't there returns Nothing; that is an answer
    log = []
    g = Gate(roots(log), TYPES, interface_of, pick=lambda s: None, tree=lambda: 3)
    g._roots["doc"].FeatureByName = lambda name: None
    out = g.run([{"on": "doc", "method": "FeatureByName", "args": ["Rib9"]}])
    assert out[0]["value"] is None


def test_solidworks_itself_is_out_of_reach():
    # final review I4: an object that turns out to be the application, and a member only the application has
    log = []
    app = Com("ISldWorks", log, NewDocument=lambda *a: object(), GetTitle=lambda: "x")
    g = Gate(roots(log, InsertMacroFeature3=None), TYPES, interface_of, pick=lambda s: None)
    g._roots["selection"].GetSelectedObject6 = lambda i, mk: app
    with pytest.raises(StepFailed, match="SolidWorks itself") as e:
        g.run([{"on": "selection", "method": "GetSelectedObject6", "args": [1, -1]},
               {"on": "$1", "method": "GetTitle"}])
    assert e.value.refused and not any(c[1] == "GetTitle" for c in log)
    unknown = Gate(roots(log), TYPES, lambda obj: "", pick=lambda s: None)
    unknown._roots["selection"].GetSelectedObject6 = lambda i, mk: app
    with pytest.raises(StepFailed, match="NewDocument"):
        unknown.run([{"on": "selection", "method": "GetSelectedObject6", "args": [1, -1]},
                     {"on": "$1", "method": "NewDocument", "args": ["", 0, 0, 0]}])
    assert not any(c[1] == "NewDocument" for c in log)


def test_more_names_that_reach_files_or_code_are_denied():
    from jarvis.cad.api_rules import denied_name
    for name in ("ImportStepFile", "OpenURL", "InsertProgID", "RunScript", "LoadDll", "InsertPDMVault"):
        assert denied_name(name), name


def test_a_batch_that_fails_before_making_anything_undoes_nothing():
    part = FakePart(features=list(USER))
    c, _ = api_cad(part)
    said = c.run("cad_api", {"calls": [{"on": "features", "method": "InsertRibb"}]})
    assert said.startswith("Step 1 (InsertRibb) was refused: IFeatureManager has no InsertRibb")
    assert said.endswith("Nothing was changed, sir.")
    assert ("undo_once",) not in part.calls and part.feature_names() == ["Sketch1", "Boss-Extrude1"]


def test_a_feature_with_a_rebuild_error_fails_the_batch():
    part = FakePart(features=USER + [("Sketch2", "ProfileFeature")])
    part.errors = [("Rib1", 31)]
    c, _ = api_cad(part)
    said = c.run("cad_api", {"calls": RIB_CALLS})
    assert said == "After the last step, Rib1 has a rebuild error (code 31). I undid this batch, sir."
    assert ("feature_errors", ["Rib1"]) in part.calls
    assert part.feature_names() == ["Sketch1", "Boss-Extrude1", "Sketch2"]


def test_cad_api_only_works_in_a_part():
    c, _ = api_cad(FakePart(kind="drawing"))
    assert "only" in c.run("cad_api", {"calls": RIB_CALLS}) and "part" in c.run("cad_api", {"calls": RIB_CALLS})
    c, _ = api_cad(FakePart())
    assert "calls" in c.run("cad_api", {"calls": "InsertRib"})
