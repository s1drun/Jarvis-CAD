"""The read-only list of built-in tools for the Tools & skills view."""

import logging

from jarvis import tool_areas
from jarvis.brain import _NOT_LOCAL
from jarvis.tools.registry import TOOLS


def all_listed():
    return [name for names in tool_areas.AREAS.values() for name in names]


def test_every_tool_and_web_search_is_in_exactly_one_area():
    listed = all_listed()
    assert len(listed) == len(set(listed)), "an area lists a name twice, or two areas share one"
    assert set(listed) == {t["name"] for t in TOOLS} | {"web_search"}
    assert len(listed) == 45


def test_the_two_draft_tools_have_their_own_area():
    assert tool_areas.AREAS["Drafting tools and skills"] == ("draft_tool", "draft_skill")


def test_builtin_follows_the_area_order_with_no_other_area():
    result = tool_areas.builtin()
    assert [a["area"] for a in result] == list(tool_areas.AREAS)
    for area in result:
        assert [t["name"] for t in area["tools"]] == list(tool_areas.AREAS[area["area"]])


def test_every_summary_is_short_and_not_empty():
    for area in tool_areas.builtin():
        for tool in area["tools"]:
            assert 0 < len(tool["summary"]) <= 160, tool["name"]
            assert set(tool) == {"name", "summary", "local"}


def test_summary_is_the_first_sentence():
    assert tool_areas.summary("Play a song. Then more.") == "Play a song."
    assert tool_areas.summary("  What now? Yes. ") == "What now?"
    assert tool_areas.summary("Loud! Quiet.") == "Loud!"
    assert tool_areas.summary("Version 1.5 is fine. Next.") == "Version 1.5 is fine."
    assert tool_areas.summary("No stop at all") == "No stop at all"
    assert tool_areas.summary("") == ""


def test_a_long_sentence_is_cut_to_160_ending_in_an_ellipsis():
    cut = tool_areas.summary("word " * 40 + ".")
    assert len(cut) == 160 and cut.endswith("…")
    assert cut[:159] == ("word " * 40)[:159]


def test_local_is_false_exactly_for_the_claude_only_tools():
    flags = {t["name"]: t["local"] for a in tool_areas.builtin() for t in a["tools"]}
    assert {n for n, local in flags.items() if not local} == {"escalate", "cad_view", "project_picture", "web_search"}
    assert {"escalate", "cad_view", "project_picture"} == set(_NOT_LOCAL)


def test_web_search_has_its_own_summary():
    tools = {t["name"]: t for a in tool_areas.builtin() for t in a["tools"]}
    assert tools["web_search"]["summary"] == tool_areas.WEB_SEARCH_SUMMARY


def test_an_unknown_name_is_skipped_and_an_unlisted_tool_goes_to_other(monkeypatch, caplog):
    areas = {k: tuple(v) for k, v in tool_areas.AREAS.items()}
    areas["Music"] = areas["Music"] + ("ghost_tool",)
    areas["Weather"] = ()
    monkeypatch.setattr(tool_areas, "AREAS", areas)
    monkeypatch.setattr(tool_areas, "_warned", set())
    with caplog.at_level(logging.WARNING):
        result = tool_areas.builtin()
        tool_areas.builtin()
    names = [t["name"] for a in result for t in a["tools"]]
    assert "ghost_tool" not in names
    assert result[-1]["area"] == "Other" and [t["name"] for t in result[-1]["tools"]] == ["get_weather"]
    assert sum("ghost_tool" in r.getMessage() for r in caplog.records) == 1  # logged once


def test_builtin_never_raises(monkeypatch):
    monkeypatch.setattr(tool_areas, "AREAS", {"Broken": None})
    assert isinstance(tool_areas.builtin(), list)


def test_cad_simulate_is_listed_with_solidworks_and_works_locally():
    area = next(a for a in tool_areas.builtin() if a["area"] == "SolidWorks")
    assert any(t["name"] == "cad_simulate" and t["local"] for t in area["tools"])
