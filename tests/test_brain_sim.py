"""cad_simulate in both modes: Claude gets the full description, the local model the short one."""

from jarvis.brain import LOCAL_TOOLS
from jarvis.tools.registry import LOCAL_DESCRIPTIONS, TOOLS
from jarvis.tools.simulate import DESCRIPTION, LOCAL_DESCRIPTION


def test_local_mode_gets_cad_simulate_with_the_short_description():
    tool = next(t for t in LOCAL_TOOLS if t["name"] == "cad_simulate")
    assert tool["description"] == LOCAL_DESCRIPTION
    assert next(t for t in TOOLS if t["name"] == "cad_simulate")["description"] == DESCRIPTION
    assert LOCAL_DESCRIPTIONS == {"cad_simulate": LOCAL_DESCRIPTION}


def test_the_shared_tool_dict_is_not_changed_for_local_mode():
    assert next(t for t in TOOLS if t["name"] == "cad_simulate")["description"] == DESCRIPTION
    local = next(t for t in LOCAL_TOOLS if t["name"] == "cad_simulate")
    assert local["input_schema"] == next(t for t in TOOLS if t["name"] == "cad_simulate")["input_schema"]


def test_cad_simulate_is_not_strict():
    assert not next(t for t in TOOLS if t["name"] == "cad_simulate").get("strict")
