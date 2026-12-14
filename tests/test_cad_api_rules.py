import math

import pytest

from jarvis.cad.api_rules import closest, denied_name, is_creating, looks_like_path, path_param, to_api_value
from jarvis.cad.geometry import CadError


@pytest.mark.parametrize("member", ["RunMacro2", "runmacro", "SaveAs3", "Save3", "SetUserPreferenceToggle",
                                    "GetUserPreferenceDoubleValue", "CloseDoc", "ExitApp", "QuitDoc", "LoadAddIn",
                                    "RunCommand", "PrintOut2", "ExportToDWG2", "SaveToFile3", "LoadFile4",
                                    "OpenDoc6", "SendMsgToUser2", "SetSystemSetting"])
def test_denied_names(member):
    assert denied_name(member) is not None


@pytest.mark.parametrize("member", ["InsertSketch", "FeatureExtrusion3", "SelectByID2", "InsertRib", "Path",
                                    "CreateDefinition", "EditRebuild3", "ClearSelection2", "GetFeatureCount"])
def test_allowed_names(member):
    assert denied_name(member) is None


def test_path_params_and_path_strings():
    assert path_param(["Name", "Type", "X"]) is None
    assert path_param(["FileName", "Options"]) == "*filename*"
    assert path_param(["sPathName"]) == "*path*"
    assert path_param(["TargetFolder"]) == "*folder*"
    for s in [r"C:\x.sldprt", "c:", r"\\server\share", "//server/share", r"Parts\a", "a/b.step", "D:/x"]:
        assert looks_like_path(s), s
    for s in ["Sketch1", "Boss-Extrude1@Part1", "Top Plane", "Line1@Sketch2", "Ø8 M8", "1/2", "Plane1/2", ""]:
        assert not looks_like_path(s), s


def test_values_and_constants():
    consts = {"swEndCondThroughAll": 1, "swEndCondBlind": 0}
    assert to_api_value(0.025, consts) == 0.025
    assert to_api_value(True, consts) is True
    assert to_api_value("25 mm", consts) == pytest.approx(0.025)
    assert to_api_value("25mm", consts) == pytest.approx(0.025)
    assert to_api_value("-2.5 mm", consts) == pytest.approx(-0.0025)
    assert to_api_value("30 deg", consts) == pytest.approx(math.radians(30))
    assert to_api_value("30°", consts) == pytest.approx(math.radians(30))
    assert to_api_value("swEndCondThroughAll", consts) == 1
    assert to_api_value("Sketch1", consts) == "Sketch1"
    assert to_api_value(["10 mm", "swEndCondBlind", 3], consts) == [pytest.approx(0.01), 0, 3]
    assert to_api_value(None, consts) is None
    with pytest.raises(CadError, match="swFoo"):
        to_api_value("swFoo", consts)


def test_creating_calls():
    for m in ["InsertRib", "CreateDefinition", "FeatureCut4", "FeatureExtrusion3", "FeatureRevolve2",
              "InsertMultiFaceDraft", "CreateFeature", "SimpleHole2"]:
        assert is_creating(m) == (m != "SimpleHole2"), m
    for m in ["SelectByID2", "GetFeatureCount", "GetFeatures", "ClearSelection2", "EditRebuild3", "SelectFeature"]:
        assert not is_creating(m), m


def test_closest_names():
    names = ["InsertRib", "InsertRib2", "InsertRefPlane", "InsertSketch", "InsertDome", "FeatureCut4"]
    assert closest("InsertRibb", names)[:2] == ["InsertRib", "InsertRib2"]
    assert len(closest("x", names, n=3)) <= 3
    assert closest("Insertrib", names)[0] == "InsertRib"  # case doesn't hide the right one
