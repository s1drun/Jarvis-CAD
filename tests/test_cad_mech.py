import math

import pytest

from jarvis.cad.geometry import CadError
from jarvis.cad.mech import PrintSettings, bearing, fit, gear, gear_pair, gear_train, motor, printable, screw

S = PrintSettings()


def test_fits_for_printing():
    assert fit("loose", 5, S)["hole_mm"] == 5.6
    assert fit("sliding", 5, S)["hole_mm"] == 5.3
    assert fit("press", 5, S)["hole_mm"] == 5.1


def test_unknown_fit_is_a_sentence():
    with pytest.raises(CadError, match="press"):
        fit("tight", 5, S)


def test_bearing_625_seat_and_shaft():
    b = bearing("625", S)
    assert (b["bore_mm"], b["outside_mm"], b["width_mm"]) == (5, 16, 5)
    assert b["seat_mm"] == 16.1 and b["shaft_mm"] == 5


def test_screw_m3():
    m3 = screw("M3", S)
    assert m3["clearance_mm"] == 3.4 and m3["insert_hole_mm"] == 4.0 and m3["nut_pocket_across_flats_mm"] == 5.8


def test_unknown_names_list_the_known_ones():
    with pytest.raises(CadError, match="625"):
        bearing("699", S)
    with pytest.raises(CadError, match="M3"):
        screw("M7", S)
    with pytest.raises(CadError, match="NEMA 17"):
        motor("NEMA 23")


def test_motor_names_are_forgiving():
    assert motor("nema17")["shaft_mm"] == 5 and motor("28byj48")["shaft_offset_mm"] == 8
    assert motor("N20 motor")["name"] == "N20" and bearing("608 bearing", S)["bore_mm"] == 8


def test_settings_follow_a_smaller_gap():
    s = PrintSettings(gap=0.2)
    assert fit("loose", 5, s)["hole_mm"] == 5.4 and screw("m3", s)["nut_pocket_across_flats_mm"] == 5.7


def test_gear_15_module_1_5():
    g = gear(15, 1.5)
    assert (g["pitch_mm"], g["outside_mm"], g["root_mm"]) == (22.5, 25.5, 18.75)
    assert g["base_mm"] == pytest.approx(21.1431, abs=1e-4)


def test_gear_pair_15_45():
    p = gear_pair(15, 45, 1.5)
    assert p["centre_distance_mm"] == 45.0 and p["ratio"] == 3.0
    assert p["contact_ratio"] == pytest.approx(1.6086, abs=1e-3)
    assert p["phase_b_deg"] == 0.0
    assert p["warnings"] == ["15 teeth is below 17: the tooth roots are undercut and weaker."]
    assert gear_pair(17, 51, 1.5)["warnings"] == []


def test_phase_puts_a_gap_opposite_a_tooth():
    assert gear_pair(15, 44, 1.5)["phase_b_deg"] == pytest.approx(4.0909, abs=1e-4)


def test_phase_follows_the_direction_and_a_turned_driver():
    # b at 96 deg from a, where a (pitch 24 deg) has a tooth: b's gap must face a, at 276 deg
    p = gear_pair(15, 45, 1.5, direction=96.0)
    pitch_b = 8.0
    gap = (276 - p["phase_b_deg"]) % pitch_b
    assert gap == pytest.approx(pitch_b / 2, abs=1e-6)
    # a turned by half its pitch puts a gap of a towards b, so b must show a tooth towards a
    q = gear_pair(15, 45, 1.5, phase_a=12.0)
    assert (180 - q["phase_b_deg"]) % pitch_b == pytest.approx(0, abs=1e-6)


def test_few_teeth_warn_about_undercut():
    assert any("17" in w for w in gear_pair(12, 36, 1.5)["warnings"])


def test_train_9_is_two_stages_of_15_45():
    t = gear_train(9, 1.5)
    assert t["stages"] == [(15, 45), (15, 45)] and t["error_pct"] == 0.0 and t["centre_distances_mm"] == [45.0, 45.0]


def test_train_10_is_exact_and_each_stage_at_most_5():
    t = gear_train(10, 1.5)
    assert math.prod(b / a for a, b in t["stages"]) == pytest.approx(10) and all(b / a <= 5 for a, b in t["stages"])


def test_train_3_is_one_stage():
    assert gear_train(3, 1.5)["stages"] == [(15, 45)]


def test_too_small_module_is_refused_for_the_nozzle():
    with pytest.raises(CadError, match="1.0"):
        gear_pair(15, 45, 0.5)  # nozzle 0.4 -> smallest module 1.0


def test_bad_teeth_and_ratios_are_sentences():
    with pytest.raises(CadError, match="8"):
        gear_pair(5, 45, 1.5)
    with pytest.raises(CadError, match="more than 1"):
        gear_train(1, 1.5)


def test_printable_says_the_smallest():
    assert printable(S, module=0.8) == {"ok": False, "smallest": {"module": 1.0, "wall_mm": 0.8},
                                        "reason": "A module of 0.8 is below the smallest that prints with a 0.4 mm "
                                                  "nozzle, 1.0."}
    assert printable(S, wall=1.2)["ok"] is True


def test_phase_turns_the_driven_gear_the_other_way():
    # a's tooth 6 deg past the line of centres: b, turning the other way at 1/3 speed, sits 2 deg back
    assert gear_pair(15, 45, 1.5, phase_a=6.0)["phase_b_deg"] == pytest.approx(6.0, abs=1e-6)


def test_every_motor_has_its_shaft():
    for name in ("N20", "28BYJ-48", "NEMA 17"):
        m = motor(name)
        assert m["shaft_mm"] > m["shaft_flat_mm"] > 0 and m["shaft_length_mm"] > 0


@pytest.mark.parametrize("name,flats", [("NEMA 17", 1), ("28BYJ-48", 2), ("N20", 1)])
def test_motor_stand_in_shaft_has_its_flat(name, flats):
    from jarvis.cad.shapes import to_prims
    from jarvis.cad.standard import motor_steps
    _, steps = motor_steps(name)
    shaft = steps[-2]
    (shape,) = shaft["shapes"]
    m = motor(name)
    assert shape["type"] == "d_hole" and shape["diameter"] == m["shaft_mm"] and shape["flat"] == m["shaft_flat_mm"]
    assert shape.get("flats", 1) == flats and to_prims(shaft["shapes"])
    assert steps[-1] == {"action": "extrude", "depth": m["shaft_length_mm"]}
