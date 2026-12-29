import pytest

from jarvis.sim.study import (ASK_ANY_NUMBER, ASK_GAP, ASK_HEAT, ASK_KIND, ASK_LOAD, ASK_NUMBER, ASK_SUPPORT, Ask,
                              FaceRef, analysis_of, free_to_grow, parse_study)


@pytest.mark.parametrize("args, question", [
    ({"kind": "bend"}, ASK_KIND),
    ({"kind": "strength", "loads": [{"face": "top", "force_n": 100}]}, ASK_SUPPORT),
    ({"kind": "strength", "supports": [{"face": "bottom"}]}, ASK_LOAD),
    ({"kind": "buckling", "supports": [{"face": "bottom"}]}, ASK_LOAD),
    ({"kind": "vibration"}, ASK_SUPPORT),
    ({"kind": "heat", "supports": [{"face": "bottom"}]}, ASK_HEAT),
    ({"kind": "heat", "loads": [{"face": "top", "temp_c": 60}], "gap_mm": 0.5}, ASK_GAP),
    ({"kind": "heat", "loads": [{"face": "top", "temp_c": 60}], "gap_face": {"face": "right"}}, ASK_GAP),
])
def test_nothing_missing_is_ever_guessed(args, question):
    with pytest.raises(Ask) as e:
        parse_study(args)
    assert str(e.value) == question


def test_a_load_without_an_amount_or_with_an_unknown_direction_is_asked_about():
    with pytest.raises(Ask, match=r"How big is the load on the top face, sir\?"):
        parse_study({"kind": "strength", "supports": [{"face": "bottom"}], "loads": [{"face": "top"}]})
    with pytest.raises(Ask, match="Which way does the load on the top face push"):
        parse_study({"kind": "strength", "supports": [{"face": "bottom"}],
                     "loads": [{"face": "top", "force_n": 100, "direction": "sideways"}]})


def test_the_direction_defaults_to_into_the_face_and_says_it_was_not_said():
    s = parse_study({"kind": "strength", "supports": [{"face": "bottom"}], "loads": [{"face": "top", "force_n": 100}]})
    assert s.loads[0].direction == "into" and s.loads[0].direction_said is False
    s = parse_study({"kind": "strength", "supports": [{"face": "bottom"}],
                     "loads": [{"face": "top", "force_n": 100, "direction": "Down"}]})
    assert s.loads[0].direction == "down" and s.loads[0].direction_said is True


def test_vibration_needs_no_load_and_heat_needs_no_support():
    assert parse_study({"kind": "vibration", "supports": [{"face": "left"}], "motor_rpm": 5000}).motor_rpm == 5000
    s = parse_study({"kind": "heat", "loads": [{"face": "top", "heat_w": 5}]})
    assert free_to_grow(s) and s.air == "still" and s.air_c == 20.0


def test_heat_loads_in_a_strength_test_are_refused():
    with pytest.raises(Ask, match="For a strength test I need forces or pressures"):
        parse_study({"kind": "strength", "supports": [{"face": "bottom"}], "loads": [{"face": "top", "temp_c": 60}]})
    with pytest.raises(Ask, match="temperatures and watts go with a heat test"):
        parse_study({"kind": "heat", "loads": [{"face": "top", "force_n": 5}]})


def test_the_local_models_nothing_words_are_missing():
    s = parse_study({"kind": "strength", "supports": [{"face": "bottom", "near": "null", "hole_d": ""}],
                     "loads": [{"face": "top", "force_n": 100, "direction": "none"}], "material": "none", "part": ""})
    assert s.material is None and s.part is None and s.supports[0].near is None


def test_a_hole_is_a_face_ref():
    s = parse_study({"kind": "strength", "supports": [{"hole_d": 5}], "loads": [{"face": "top", "pressure_mpa": 0.2}]})
    assert s.supports[0] == FaceRef(None, None, 5.0) and s.supports[0].words() == "the 5 mm holes"
    assert s.supports[0].spec() == {"face": None, "near": None, "hole_d": 5.0}


@pytest.mark.parametrize("bad", [{"force_n": -5}, {"force_n": 0}, {"pressure_mpa": "x"}, {"force_n": "nan"}])
def test_numbers_must_be_positive(bad):
    with pytest.raises(Ask, match="I need a positive number for"):
        parse_study({"kind": "strength", "supports": [{"face": "bottom"}], "loads": [{"face": "top", **bad}]})


@pytest.mark.parametrize("bad", ["x", "nan", float("nan"), -2, 0, float("inf")])
def test_a_bad_hole_size_is_a_question_not_a_crash(bad):
    with pytest.raises(Ask) as e:
        parse_study({"kind": "strength", "supports": [{"hole_d": bad}], "loads": [{"face": "top", "force_n": 1}]})
    assert str(e.value) == ASK_NUMBER.format(what="the hole size")


def test_an_unknown_face_word_is_a_question():
    with pytest.raises(Ask) as e:
        parse_study({"kind": "strength", "supports": [{"face": "banana"}], "loads": [{"face": "top", "force_n": 1}]})
    assert str(e.value) == ASK_SUPPORT
    with pytest.raises(Ask) as e:
        parse_study({"kind": "strength", "supports": [{"face": "top"}], "loads": [{"face": "mud", "force_n": 1}]})
    assert str(e.value) == ASK_LOAD


def test_heat_with_a_gap_and_a_fan():
    s = parse_study({"kind": "heat", "loads": [{"face": "top", "temp_c": -10}], "supports": [{"face": "left"}],
                     "gap_mm": 0.5, "gap_face": {"face": "right"}, "air": "fan", "air_c": 30})
    assert s.gap_mm == 0.5 and s.gap_face == FaceRef("right", None, None) and s.air == "fan" and s.air_c == 30.0
    assert not free_to_grow(s) and s.loads[0].temp_c == -10.0
    with pytest.raises(Ask):
        parse_study({"kind": "heat", "loads": [{"face": "top", "temp_c": 5}], "air": "wind"})


def test_near_is_three_numbers():
    s = parse_study({"kind": "vibration", "supports": [{"face": "left", "near": [1, 2, 3]}]})
    assert s.supports[0].near == (1.0, 2.0, 3.0)
    with pytest.raises(Ask, match="positive number|a point"):
        parse_study({"kind": "vibration", "supports": [{"face": "left", "near": [1, 2]}]})


def test_analysis_of():
    assert [analysis_of(k, True) for k in ("strength", "buckling", "vibration", "heat")] == [
        "static", "buckling", "frequency", "thermomech"]
    with pytest.raises(ValueError):
        analysis_of("bend", True)


@pytest.mark.parametrize("args, what", [
    ({"kind": "heat", "loads": [{"face": "top", "temp_c": "hot"}]}, "the temperature"),
    ({"kind": "heat", "loads": [{"face": "top", "temp_c": 60}], "air_c": "warm"}, "the air temperature"),
])
def test_a_temperature_may_be_below_zero_so_the_question_does_not_say_positive(args, what):
    with pytest.raises(Ask) as e:
        parse_study(args)
    assert str(e.value) == ASK_ANY_NUMBER.format(what=what) and "positive" not in str(e.value)
