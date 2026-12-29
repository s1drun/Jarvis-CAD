import pytest

from jarvis.sim.converge import Outcome, RunPoint
from jarvis.sim.materials import MATERIALS
from jarvis.sim.report import (Finding, failure, files_for, growth, held_words, loaded_words, report_text, risk,
                               safety_factor, say_number, say_rpm, spoken)
from jarvis.sim.study import FaceRef, Load, Study

TAIL = " Assuming solid material; real prints are weaker across layers and at low infill."


def strength_finding(sf=3.0, printed=True, **kw):
    mat = MATERIALS["pla" if printed else "al6061"]
    stress = mat.strength_mpa / sf
    base = dict(part="bracket", kind="strength", held="Fixed at the bottom", loaded="100 N down on the top face",
                material=mat, value=stress, stress_mpa=stress, stress_where="at the inside corner", disp_mm=0.3,
                disp_where="at the tip", mesh_mm=2.8, wall_mm=5.0)
    base.update(kw)
    return Finding(**base)


def test_file_names_never_overwrite_and_share_one_number(tmp_path):
    (tmp_path / "Bracket - strength report.txt").write_text("x")
    png, txt = files_for(tmp_path, "Bracket", "strength")
    assert (png.name, txt.name) == ("Bracket - strength (2).png", "Bracket - strength (2) report.txt")
    png.write_text("x")
    assert files_for(tmp_path, "Bracket", "strength")[0].name == "Bracket - strength (3).png"
    assert files_for(tmp_path, "Other", "heat")[1].name == "Other - heat report.txt"


@pytest.mark.parametrize("v, said", [(0.3, "0.3"), (0.047, "0.047"), (2.5, "2.5"), (18, "18"), (5100, "5,100"),
                                     (3.0, "3"), (0.0123, "0.012"), (630.0, "630")])
def test_numbers_are_said_short(v, said):
    assert say_number(v) == said


def test_rpm():
    assert [say_rpm(h) for h in (85, 240, 410)] == ["5,100", "14,400", "24,600"]


def test_no_risk_no_fix():
    assert risk(strength_finding(sf=3.0, printed=True)) == ""
    assert risk(strength_finding(sf=1.6, printed=False)) == ""


def test_the_strength_sentence_with_table_numbers():
    f = Finding(part="bracket", kind="strength", held="Fixed at the bottom", loaded="100 N down on the top face",
                material=MATERIALS["pla"], value=14.0, stress_mpa=14.0, stress_where="at the inside corner",
                disp_mm=0.3, disp_where="at the tip", mesh_mm=2.8, wall_mm=5.0)
    assert spoken(f) == ("Fixed at the bottom with 100 N down on the top face, the bracket moves 0.3 mm at the tip and "
                         "peaks at 14 MPa at the inside corner: a safety factor of about 2.5 for printed PLA. Assuming "
                         "solid material; real prints are weaker across layers and at low infill. Final mesh 2.8 mm.")


def test_risk_with_fillet_and_the_order_of_sentences():
    f = strength_finding(sf=1.9, peak_at_corner=True, artefact=True)
    assert risk(f) == ("That is a risk: a safety factor under 2 for a printed part. "
                       "A fillet of about 2 mm there would help.")
    text = spoken(f)
    assert text.index("Assuming solid") < text.index("Final mesh") < text.index("That is a risk") < text.index("sharp-corner")
    assert text.endswith("so the factor is from the rest of the part.")
    assert risk(strength_finding(sf=1.9, peak_at_corner=True, wall_mm=6.0)).endswith("A fillet of about 3 mm there would help.")


def test_risk_fix_by_material_or_wall():
    # PLA at 25 MPa: sf 1.4; nobody printed reaches 2 (35/25 = 1.4) -> thicker wall
    f = strength_finding(sf=1.4)
    assert risk(f).endswith(" A thicker wall there would help.")
    # PETG at 20 MPa: sf 1.5 < 2; PLA/PA12 35/20 = 1.75 < 2 -> thicker wall; at 17 MPa PLA 2.06 reaches 2
    f2 = strength_finding(sf=1.9, printed=True, stress_mpa=17.0, value=17.0, material=MATERIALS["petg"])
    assert "Printed PLA would reach about 2.1." in risk(f2)
    # metal: al6061 sf 1.2 -> steel yield 210 at stress 230: 0.9 no; none -> thicker wall
    f3 = strength_finding(sf=1.2, printed=False)
    assert risk(f3).startswith("That is a risk: a safety factor under 1.5 for a metal part.")
    assert risk(f3).endswith("A thicker wall there would help.")


def test_tpu_has_no_safety_factor():
    f = strength_finding(sf=3.0, material=MATERIALS["tpu"], stress_mpa=9.0, value=9.0)
    assert safety_factor(f) is None
    assert ("peaks at 9 MPa at the inside corner, against its 26 MPa tensile strength; for TPU this linear result "
            "is rough." + TAIL) in spoken(f)
    assert risk(f) == ""


def test_direction_assumed():
    f = strength_finding(sf=3.0, direction_assumed=True)
    assert "with 100 N down on the top face (pressing into the face, as you didn't say), the bracket" in spoken(f)


def test_vibration_sentence():
    f = Finding(part="fan mount", kind="vibration", held="Fixed at the bottom", loaded="", material=MATERIALS["al6061"],
                value=85, frequencies_hz=(85, 240, 410, 600, 900), motor_rpm=5000, mesh_mm=3.0)
    assert spoken(f).startswith("The first three natural frequencies are 85, 240 and 410 Hz (5,100, 14,400 and "
                                "24,600 rpm); your motor's 5,000 rpm is within 2 % of the first one, which is a risk.")
    assert risk(f).startswith("That is a risk:") and risk(f).endswith(" Stiffen it or change the speed.")
    g = Finding(part="fan mount", kind="vibration", held="", loaded="", material=MATERIALS["al6061"], value=85,
                frequencies_hz=(85, 240, 410), mesh_mm=3.0)
    assert spoken(g) == ("The first three natural frequencies are 85, 240 and 410 Hz (5,100, 14,400 and 24,600 rpm). "
                         "Final mesh 3 mm.")
    assert risk(g) == ""


def test_buckling_sentence():
    f = Finding(part="strut", kind="buckling", held="Fixed at the bottom", loaded="", material=MATERIALS["al6061"],
                value=6.3, buckling_factor=6.3, load_n=100.0, mesh_mm=2.0)
    assert spoken(f).startswith("It buckles at about 6.3 times your 100 N load, so at 630 N, fixed at the bottom.")
    low = Finding(part="strut", kind="buckling", held="Fixed at the bottom", loaded="", material=MATERIALS["pla"],
                  value=2.5, buckling_factor=2.5, load_n=100.0, mesh_mm=2.0)
    assert risk(low) == ("That is a risk: a buckling factor under 3 for a printed part. "
                         "A thicker wall or a rib along it would help.")


def heat_finding(**kw):
    base = dict(part="holder", kind="heat", held="", loaded="60 °C on the bottom face", material=MATERIALS["pla"],
                value=48.0, temp_c=48.0, temp_where="at the top", growth_mm=0.047, growth_axis="X", mesh_mm=2.0,
                free_to_grow=True)
    base.update(kw)
    return Finding(**base)


def test_heat_sentence_and_risk():
    f = heat_finding(gap_mm=0.2, gap_move_mm=0.3, gap_face="the top face")
    assert spoken(f) == ("With 60 °C on the bottom face and still room air at 20 °C, the holder reaches 48 °C at the top, "
                         "below its softening point of 55 °C (glass transition); it grows 0.047 mm; the 0.2 mm gap on "
                         "the top face closes. It is free to grow (not held)." + TAIL + " Final mesh 2 mm.")
    assert "stays open" in spoken(heat_finding(gap_mm=0.5, gap_move_mm=0.1, gap_face="the top face"))
    assert "a fan blowing 20 °C air" in spoken(heat_finding(air="fan"))
    assert risk(f) == ""
    hot = heat_finding(temp_c=60.0, value=60.0)
    assert "at or above" in spoken(hot)
    assert risk(hot) == "That is a risk: it reaches or passes its softening point. Printed ABS softens at 85 °C."
    metal = heat_finding(material=MATERIALS["al6061"], temp_c=160.0, value=160.0)
    assert risk(metal).endswith("More air (a fan) would help.")
    assert risk(heat_finding(temp_c=100.0, value=100.0)).endswith("More air (a fan) would help.")


def test_held_and_loaded_words_and_growth():
    assert held_words((FaceRef("bottom", None, None),)) == "Fixed at the bottom"
    assert held_words((FaceRef(None, None, 5.0),)) == "Fixed at the 5 mm holes"
    assert held_words((FaceRef("bottom", None, None), FaceRef(None, None, 5.0))) == "Fixed at the bottom and the 5 mm holes"
    assert loaded_words(Load(FaceRef("top", None, None), force_n=100.0, direction="down", direction_said=True)) \
        == "100 N down on the top face"
    assert loaded_words(Load(FaceRef("top", None, None), force_n=100.0, direction="into", direction_said=True)) \
        == "100 N on the top face"
    assert loaded_words(Load(FaceRef("top", None, None), force_n=100.0)) \
        == "100 N on the top face (pressing into the face, as you didn't say)"
    assert loaded_words(Load(FaceRef("top", None, None), pressure_mpa=0.5, direction="out", direction_said=True)) \
        == "0.5 MPa on the top face"
    assert loaded_words(Load(FaceRef("bottom", None, None), temp_c=60.0)) == "60 °C on the bottom face"
    assert growth([0.01, -0.09, 0.02]) == (pytest.approx(0.09), "Y")


@pytest.mark.parametrize("reason, last, start", [
    ("not_settled", None, "The result for the bracket didn't settle as the mesh got finer"),
    ("artefact_not_settled", None, "The stress in the bracket keeps rising at a sharp inside corner"),
    ("time", None, "The test of the bracket ran out of time before it settled, sir; no number."),
    ("failed", {"error": "mesh"}, "FreeCAD couldn't mesh the bracket, sir; no number."),
    ("failed", {"error": "solve"}, "The solver failed on the bracket, sir; no number."),
    ("failed", {"error": "step"}, "FreeCAD couldn't read the bracket's STEP file, sir."),
    ("failed", {"error": "faces", "message": "Which face, sir?"}, "Which face, sir?"),
    ("failed", {"error": "timeout"}, "One run of the bracket took too long and was stopped, sir; no number."),
    ("failed", {"error": "crashed"}, "FreeCAD stopped unexpectedly on the bracket, sir; no number."),
    ("failed", {"error": "internal"}, "FreeCAD stopped unexpectedly on the bracket, sir; no number."),
    ("failed", {"error": "setup"}, "Simulations aren't set up on this PC, sir."),
])
def test_failures(reason, last, start):
    assert failure(reason, "bracket", last).startswith(start)
    assert "number" not in failure("failed", "x", {"error": "step"})


def outcome_with_runs(rows):
    runs = [RunPoint(m, n, v, None, False, None, {}) for m, n, v in rows]
    return Outcome(True, rows[-1][2], False, runs, "", None)


def test_the_report_lists_each_run_and_the_version_note():
    finding = strength_finding(sf=2.5)
    study = Study("strength", part="bracket", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=100.0),), material="pla")
    faces = [{"words": "the top face", "area_mm2": 2400.0, "centre_mm": [30, 40, 0]}]
    text = report_text(finding, study, outcome_with_runs([(4.0, 1200, 17.1), (2.8, 3100, 18.0)]), faces, "26.3.0", None)
    assert "4.0 | 1200 | 17.1" in text and "2.8 | 3100 | 18" in text
    assert "(never validated)" in text and "ignoring its own weight" in text
    assert "No picture was drawn." in text and text.endswith("\n")
    ok = report_text(finding, study, outcome_with_runs([(4.0, 1200, 17.1)]), faces, "26.3.0", "26.3.0", picture="a.png")
    assert "validated on this version" in ok and "Picture: a.png" in ok
    old = report_text(None, study, outcome_with_runs([(4.0, 1200, 17.1)]), faces, "26.4.0", "26.3.0",
                      failure_text="No number, sir.")
    assert "(validated on 26.3.0)" in old and "No number, sir." in old
    assert Finding.__dataclass_fields__


def test_the_report_says_the_area_once_and_leaves_out_empty_lines():
    heat = Study("heat", part="bracket", loads=(Load(FaceRef("bottom", None, None), temp_c=60.0),), material="pla")
    faces = [{"words": "loaded: the bottom face (60 × 40 mm, 2361 mm²)", "area_mm2": 2361.0, "centre_mm": [30, 0, -20]}]
    text = report_text(None, heat, outcome_with_runs([(4.0, 1200, 60.0)]), faces, "26.3.0", None)
    assert text.count("2361 mm²") == 1 and "centre 30, 0, -20 mm" in text
    assert "Held:" not in text and "Loads: 60 °C on the bottom face" in text
    shake = Study("vibration", part="bracket", supports=(FaceRef("bottom", None, None),), material="pla")
    text = report_text(None, shake, outcome_with_runs([(4.0, 1200, 900.0)]), [], "26.3.0", None)
    assert "Loads:" not in text and "Held: Fixed at the bottom" in text


def test_a_held_face_temperature_is_not_reported_as_news():
    f = heat_finding(temp_c=50.0, value=50.0, held_temp_c=50.0, temp_min_c=24.0)
    text = spoken(f)
    assert "ranges from 24 to 50 °C across it, below its softening point" in text and "reaches" not in text
    assert "reaches 48 °C at the top" in spoken(heat_finding(held_temp_c=50.0, temp_min_c=24.0))
    assert "reaches 50 °C at the top" in spoken(heat_finding(temp_c=50.0, value=50.0, held_temp_c=50.0))


def test_the_mesh_table_labels_the_raw_peak_when_the_answer_is_the_zone_value():
    study = Study("strength", part="bracket", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=100.0),), material="pla")
    runs = [RunPoint(m, n, v, None, True, z, {}) for m, n, v, z in ((2.5, 13483, 0.32, 0.22), (1.8, 39359, 0.38, 0.23))]
    out = Outcome(True, 0.23, True, runs, "", None)
    text = report_text(strength_finding(sf=2.5, artefact=True), study, out, [], "26.3.0", None)
    assert "mesh mm | nodes | raw peak MPa | zone away from the edge MPa" in text
    assert "2.5 | 13483 | 0.32 | 0.22" in text and "answer below is the zone value" in text
    plain = report_text(strength_finding(sf=2.5), study, out, [], "26.3.0", None)
    assert "mesh mm | nodes | peak stress MPa" in plain and "raw peak" not in plain


def test_vibration_without_frequencies_does_not_crash():
    f = Finding(part="x", kind="vibration", held="", loaded="", material=MATERIALS["al6061"], value=0.0, mesh_mm=3.0)
    assert spoken(f).startswith("I found no natural frequencies.")


def test_an_unknown_failure_is_never_silence():
    crashed = "FreeCAD stopped unexpectedly on the bracket, sir; no number."
    assert failure("stopped", "bracket", None) == ""
    assert failure("something_new", "bracket", None) == crashed
    assert failure("failed", "bracket", {"error": "faces"}) == crashed
    assert failure("failed", "bracket", None) == crashed
    assert failure("failed", "bracket", {"error": "never_heard_of"}) == crashed


def test_a_failed_study_report_has_runs_but_no_result_numbers():
    study = Study("strength", part="bracket", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=100.0, direction_said=True),), material="pla")
    runs = [RunPoint(4.0, 1200, 17.1, None, False, None, {}), RunPoint(2.8, 3100, 25.0, None, False, None, {})]
    out = Outcome(False, None, False, runs, "not_settled", None)
    text = report_text(None, study, out, [], "26.3.0", "26.3.0", failure_text="It didn't settle, sir.")
    assert "did not settle and are not a result" in text
    assert "4.0 | 1200 | 17.1" in text and "2.8 | 3100 | 25" in text
    assert "It didn't settle, sir." in text
    for banned in ("Safety factor", "That is a risk", "Final mesh", "Mesh convergence"):
        assert banned not in text
    # even if a Finding were passed with a failed outcome, nothing is summarised
    again = report_text(strength_finding(sf=1.0), study, out, [], "26.3.0", "26.3.0")
    assert "Safety factor" not in again and "That is a risk" not in again


def test_the_first_mesh_rule_text_matches_fc_pure():
    from jarvis.sim.fc_pure import first_mesh_mm
    # the rule: min(diagonal / 20, half of min(smallest box side, smallest hole)), at least 0.2
    assert first_mesh_mm(((0, 0, 0), (60, 40, 10)), [5.0]) == pytest.approx(2.5)
    assert first_mesh_mm(((0, 0, 0), (1, 1, 0.1)), []) == 0.2
    study = Study("strength", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=1.0),), material="pla")
    text = report_text(strength_finding(sf=3.0), study, outcome_with_runs([(4.0, 10, 1.0)]), [], "1", None)
    assert ("a twentieth of the part's diagonal and half the smaller of its thinnest bounding-box side and its "
            "smallest hole diameter, but never under 0.2 mm") in text


def test_buckling_under_a_pressure_names_the_pressure():
    f = Finding(part="strut", kind="buckling", held="Fixed at the bottom", loaded="", material=MATERIALS["al6061"],
                value=6.4, buckling_factor=6.4, load_mpa=0.5, mesh_mm=2.0)
    assert spoken(f).startswith("It buckles at about 6.4 times your 0.5 MPa pressure, so at 3.2 MPa, "
                                "fixed at the bottom.")
    neither = Finding(part="strut", kind="buckling", held="Fixed at the bottom", loaded="",
                      material=MATERIALS["al6061"], value=6.3, buckling_factor=6.3, mesh_mm=2.0)
    assert spoken(neither).startswith("It buckles at about 6.3 times your loads, fixed at the bottom.")


def test_an_artefact_at_a_fixed_or_loaded_faces_edge_is_not_called_an_inside_corner():
    held = spoken(strength_finding(sf=3.0, artefact=True, artefact_edge="support", stress_where=""))
    assert "inside corner" not in held and "fillet" not in held.lower()
    assert ("The peak at the edge of the fixed face is an artefact of holding it perfectly rigid; the real stress "
            "there depends on how it is really held") in held
    assert held.endswith("so the factor is from the stress a short way in from the fixed face.")  # depth unknown
    measured = spoken(strength_finding(sf=3.0, artefact=True, artefact_edge="support", stress_where="", band_mm=5.0))
    assert measured.endswith("so the factor is from the stress 5 mm in from the fixed face.")
    assert "wall thickness" not in measured
    loaded = spoken(strength_finding(sf=3.0, artefact=True, artefact_edge="load", stress_where=""))
    assert "inside corner" not in loaded and "fillet" not in loaded.lower()
    assert "The peak at the edge of the loaded face" in loaded and "spreading the load" in loaded
    corner = spoken(strength_finding(sf=3.0, artefact=True, artefact_edge="corner", stress_where=""))
    assert "The peak at the inside corner is a sharp-corner artefact; a fillet there decides" in corner
    study = Study(kind="strength", part="bracket", supports=(FaceRef("bottom", None, None),),
                  loads=(Load(FaceRef("top", None, None), force_n=100.0, direction="down", direction_said=True),),
                  material="pla")
    f = strength_finding(sf=3.0, artefact=True, artefact_edge="support", stress_where="")
    out = Outcome(True, f.value, True, [RunPoint(2.8, 10, f.value, 0.3, True, f.value, {})], "", None)
    body = report_text(f, study, out, [], "26.3.0", "26.3.0")
    assert "edge of the fixed face" in body and "inside corner" not in body and "fillet" not in body.lower()


def test_a_rising_peak_that_never_settles_names_its_edge():
    held = failure("artefact_not_settled", "bracket", {"peak_edge": "support"})
    assert "keeps rising at the edge of the fixed face" in held and "fillet" not in held.lower()
    assert "how it is really held" in held and "no number" in held
    loaded = failure("artefact_not_settled", "bracket", {"peak_edge": "load"})
    assert "keeps rising at the edge of the loaded face" in loaded and "fillet" not in loaded.lower()
    corner = failure("artefact_not_settled", "bracket", {"peak_edge": "corner"})
    assert "sharp inside corner" in corner and "A fillet there" in corner


def test_a_rising_peak_with_nothing_to_measure_instead_says_why_there_is_no_number():
    """The band in from the fixed face (or the part away from the edges) held no node: the sentence says that, not
    that the rest didn't settle."""
    held = failure("artefact_not_settled", "bracket", {"peak_edge": "support", "zone_basis": "band",
                                                       "zone_empty": True})
    assert "keeps rising at the edge of the fixed face" in held and "no number" in held
    assert "didn't settle" not in held and "far enough in from the fixed face" in held
    corner = failure("artefact_not_settled", "bracket", {"peak_edge": "corner", "zone_basis": "edges",
                                                         "zone_empty": True})
    assert "sharp inside corner" in corner and "didn't settle" not in corner
    assert "far enough from its sharp edges" in corner and "A fillet there" in corner


def test_too_fine_is_a_plain_sentence_with_no_number():
    said = failure("too_fine", "bracket", {"nodes": 145_000})
    assert said == ("Testing the bracket any further would need a finer mesh than this PC can run, sir, so I have "
                    "no number.")
    assert not any(c.isdigit() for c in said)


def test_held_heat_without_a_settled_stress_says_there_is_no_safety_factor():
    f = Finding(part="bracket", kind="heat", held="Fixed at the left", loaded="100 °C on the right face",
                material=MATERIALS["petg"], value=100.0, temp_c=100.0, growth_mm=0.05, growth_axis="X",
                gap_mm=1.0, gap_move_mm=0.05, stress_open=True, mesh_mm=1.2)
    text = spoken(f)
    assert "reaches 100 °C" in text and "grows 0.05 mm" in text and "gap stays open" in text
    assert "Its thermal stress didn't settle as the mesh got finer" in text and "no safety factor" in text
    assert "safety factor of about" not in text
    rigid = spoken(Finding(**{**f.__dict__, "artefact_edge": "support"}))
    assert "edge of the fixed face" in rigid and "perfectly rigid" in rigid
