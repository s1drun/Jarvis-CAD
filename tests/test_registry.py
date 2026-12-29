import pytest
import json
from unittest.mock import MagicMock, patch

from jarvis.config import Config
from jarvis.tools.outcome import Changed
from jarvis.tools.registry import TOOLS, ToolContext, dispatch, web_search_tool


def ctx(city="Tallinn"):
    return ToolContext(spotify=MagicMock(), config=Config(home_city=city))


def test_tools_are_strict():
    names = {t["name"] for t in TOOLS}
    assert {"spotify_play", "spotify_play_liked", "spotify_pause", "spotify_resume", "spotify_next",
            "spotify_previous", "spotify_volume", "spotify_play_playlist", "spotify_now_playing", "spotify_device", "get_weather", "escalate",
            "set_timer", "set_reminder", "list_reminders", "cancel_reminder", "remember", "forget",
            "open_app", "close_app", "open_website", "pc_volume", "media_key", "lock_pc", "morning_briefing", "look_at_screen",
            "calendar_events", "calendar_add", "calendar_remove", "calendar_next", "cad_status", "cad_build",
            "cad_export", "cad_assembly", "cad_calc", "cad_api", "cad_lookup", "cad_view", "note", "project",
            "project_picture", "cad_simulate", "draft_tool", "draft_skill"} == names
    for t in TOOLS:
        wanted = bool(t["input_schema"]["properties"]) and not t["name"].startswith(("calendar_", "cad_", "note", "project", "draft_"))
        assert t.get("strict", False) is wanted
        assert t["input_schema"]["additionalProperties"] is False


def test_no_more_strict_tools_than_claude_allows():
    # Claude refuses the whole request with more than 20 strict tools ("Too many strict tools (25)").
    # A tool without arguments gains nothing from strict, so only tools with arguments are.
    assert sum(1 for t in TOOLS if t.get("strict")) <= 20


def _unions(tool):
    return sum(1 for p in tool["input_schema"]["properties"].values()
               if isinstance(p.get("type"), list) or "anyOf" in p)


def test_no_more_union_parameters_than_claude_allows():
    # Claude refuses the whole request when strict tools have more than 16 nullable or union-typed parameters
    # ("Schemas contains too many parameters with union types (22 ...)").
    assert sum(_unions(t) for t in TOOLS if t.get("strict")) <= 16


def test_calendar_tools_are_not_strict():
    # Their code takes whatever a model sends (small local models aren't held to schemas either).
    assert not any(t.get("strict") for t in TOOLS if t["name"].startswith("calendar_"))


def test_briefing_description_says_it_covers_todays_calendar():
    # The briefing reads out today's events itself. A model that isn't told so also calls calendar_events,
    # and the user hears them twice.
    description = next(t["description"] for t in TOOLS if t["name"] == "morning_briefing")
    assert "today's calendar events" in description
    assert "calendar_events" in description


def _walk(schema):
    yield schema
    for sub in schema.get("properties", {}).values():
        yield from _walk(sub)
    for sub in schema.get("anyOf", []):
        yield from _walk(sub)


def test_enum_values_match_declared_type():
    # The API rejects an enum value whose type isn't the declared one, e.g. None in an enum
    # under "type": ["string", "null"]. Nullable enums must use anyOf with a separate null branch.
    py_types = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}
    for t in TOOLS:
        for node in _walk(t["input_schema"]):
            if "enum" not in node:
                continue
            declared = node.get("type")
            assert isinstance(declared, str), f"{t['name']}: enum needs a single declared type, got {declared!r}"
            for value in node["enum"]:
                assert isinstance(value, py_types[declared]), f"{t['name']}: {value!r} is not {declared}"


def test_web_search_tool_is_the_fast_basic_one():
    # The dynamic-filtering version runs extra code steps: ~12 s vs ~5 s, too slow for speech.
    assert web_search_tool() == {"type": "web_search_20250305", "name": "web_search", "max_uses": 2}


def test_dispatch_defaults_home_city():
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 1}) as gw:
        out = dispatch("get_weather", {}, ctx())
    gw.assert_called_once_with("Tallinn", when="now", units="metric")
    assert json.loads(out) == {"temperature": 1}


def test_dispatch_no_home_city():
    assert "city" in dispatch("get_weather", {}, ctx(city=None)).lower()


def test_dispatch_spotify_play():
    c = ctx()
    c.spotify.play.return_value = "Playing X"
    assert dispatch("spotify_play", {"query": "x", "kind": None}, c) == "Playing X"
    c.spotify.play.assert_called_once_with("x", kind=None)


def test_dispatch_unknown_tool():
    assert "unknown tool" in dispatch("launch_missiles", {}, ctx()).lower()


def test_dispatch_spotify_play_playlist():
    c = ctx()
    c.spotify.play_playlist.return_value = "Playing your playlist Rave Slayer"
    assert dispatch("spotify_play_playlist", {"name": "revaslayer"}, c) == "Playing your playlist Rave Slayer"
    c.spotify.play_playlist.assert_called_once_with("revaslayer")


from jarvis.tools.registry import quiet_success  # noqa: E402


@pytest.mark.parametrize("name, args, ok, expected", [
    ("spotify_pause", {}, True, True),
    ("spotify_play", {"query": "x", "kind": None}, True, True),
    ("spotify_play_playlist", {"name": "x"}, True, True),
    ("spotify_volume", {"level": 50, "step": None}, True, True),
    ("spotify_volume", {"level": None, "step": None}, True, False),  # "what's the volume?" needs an answer
    ("spotify_now_playing", {}, True, False),
    ("spotify_pause", {}, False, False),
    ("get_weather", {"location": None, "when": "now"}, True, False),
])
def test_quiet_success(name, args, ok, expected):
    c = ctx()
    c.spotify.last_ok = ok
    assert quiet_success(name, args, c) is expected


def test_no_liked_songs_is_not_a_quiet_success():
    # "Play my liked songs" with none: nothing plays, so Jarvis has to say so.
    from jarvis.tools.spotify import SpotifyController
    sp = MagicMock()
    sp.current_user_saved_tracks.return_value = {"items": []}
    c = ToolContext(spotify=SpotifyController(sp), config=Config())
    assert "liked songs" in dispatch("spotify_play_liked", {}, c)
    assert quiet_success("spotify_play_liked", {}, c) is False
    sp.start_playback.assert_not_called()


def test_spotify_sign_in_failure_is_not_a_raw_tool_failure():
    from spotipy.oauth2 import SpotifyOauthError
    from jarvis.tools.spotify import SpotifyController
    sp = MagicMock()
    sp.devices.return_value = {"devices": [{"id": "pc", "type": "Computer", "is_active": True}]}
    sp.pause_playback.side_effect = SpotifyOauthError(
        "error: invalid_grant, error_description: Refresh token revoked", error="invalid_grant")
    c = ToolContext(spotify=SpotifyController(sp), config=Config())
    out = dispatch("spotify_pause", {}, c)
    assert "tool failed" not in out and "invalid_grant" not in out and "error:" not in out
    assert out.endswith(".") and "Spotify" in out
    assert quiet_success("spotify_pause", {}, c) is False


# --- a small local model isn't held to the schema: it writes "null", "none" or "" for "nothing" -----------

NOTHING = ["null", "None", " NULL ", "none", "", "  "]


def spotify_ctx(volume=60):
    """A real SpotifyController over a fake client: one active device, and a search that finds a track."""
    from jarvis.tools.spotify import SpotifyController
    sp = MagicMock()
    sp.devices.return_value = {"devices": [{"id": "pc", "type": "Computer", "is_active": True,
                                            "volume_percent": volume}]}
    sp.search.return_value = {"tracks": {"items": [{"name": "Around the World", "uri": "spotify:track:atw",
                                                    "artists": [{"name": "Daft Punk"}]}]}}
    sp.current_user_playlists.return_value = {"items": [{"name": "Gym", "uri": "spotify:playlist:0"}], "next": None}
    return ToolContext(spotify=SpotifyController(sp), config=Config(home_city="Tallinn")), sp


@pytest.mark.parametrize("nothing", NOTHING)
def test_weather_arguments_written_as_nothing_mean_home_and_now(nothing):
    with patch("jarvis.tools.registry.get_weather", return_value={"temperature": 1}) as gw:
        dispatch("get_weather", {"location": nothing, "when": nothing}, ctx())
    gw.assert_called_once_with("Tallinn", when="now", units="metric")


@pytest.mark.parametrize("nothing", NOTHING)
def test_spotify_play_kind_written_as_nothing_picks_the_best_match(nothing):
    c, sp = spotify_ctx()
    out = dispatch("spotify_play", {"query": "Daft Punk", "kind": nothing}, c)
    assert out == "Playing Around the World by Daft Punk"
    sp.search.assert_called_once_with(q="Daft Punk", type="track,artist,album,playlist", limit=1)
    sp.start_playback.assert_called_once_with(device_id="pc", uris=["spotify:track:atw"])


@pytest.mark.parametrize("nothing", NOTHING)
def test_spotify_volume_level_written_as_nothing_still_steps(nothing):
    c, sp = spotify_ctx(volume=60)
    args = {"level": nothing, "step": "up"}
    assert dispatch("spotify_volume", args, c) == "Volume set to 75 percent"
    sp.volume.assert_called_once_with(75, device_id="pc")
    assert quiet_success("spotify_volume", args, c) is True


@pytest.mark.parametrize("level, step", [(None, n) for n in NOTHING] + [(n, n) for n in NOTHING] + [(None, "louder")])
def test_asking_the_spotify_volume_with_nothing_written_out_gets_an_answer(level, step):
    c, sp = spotify_ctx(volume=60)
    args = {"level": level, "step": step}
    assert dispatch("spotify_volume", args, c) == "Volume is at 60 percent"
    sp.volume.assert_not_called()
    assert quiet_success("spotify_volume", args, c) is False  # nothing changed: the volume has to be said


def test_spotify_volume_level_written_as_text_is_a_number():
    c, sp = spotify_ctx(volume=60)
    assert dispatch("spotify_volume", {"level": "40", "step": "null"}, c) == "Volume set to 40 percent"
    sp.volume.assert_called_once_with(40, device_id="pc")


FREE_NOTHING = ["", "  ", None]  # in free text only an empty string is "nothing"; "None" may be a real title


@pytest.mark.parametrize("nothing", FREE_NOTHING)
def test_spotify_playlist_name_written_as_nothing_lists_the_playlists(nothing):
    c, sp = spotify_ctx()
    out = dispatch("spotify_play_playlist", {"name": nothing}, c)
    assert out == "I couldn't find a playlist called . The user's playlists are: Gym"
    sp.start_playback.assert_not_called()


@pytest.mark.parametrize("nothing", FREE_NOTHING)
def test_spotify_play_query_written_as_nothing_searches_for_nothing(nothing):
    c = ctx()
    dispatch("spotify_play", {"query": nothing, "kind": None}, c)
    c.spotify.play.assert_called_once_with("", kind=None)


def test_quiet_success_needs_spotify():
    c = ToolContext(spotify=None, config=Config())
    assert quiet_success("spotify_pause", {}, c) is False


@pytest.mark.parametrize("word, said", [("None", "None"), ("null", "null"), (" Null ", "Null")])
def test_a_song_or_playlist_called_none_or_null_is_searched_for(word, said):
    c = ctx()
    dispatch("spotify_play", {"query": word, "kind": "null"}, c)
    c.spotify.play.assert_called_once_with(said, kind=None)  # the option-like kind is still cleaned
    c, sp = spotify_ctx()
    out = dispatch("spotify_play_playlist", {"name": word}, c)
    assert out == f"I couldn't find a playlist called {said}. The user's playlists are: Gym"


# --- spotify_device ------------------------------------------------------------------------------------

def test_spotify_device_is_one_strict_tool_with_one_nullable_parameter():
    tool = next(t for t in TOOLS if t["name"] == "spotify_device")
    assert tool.get("strict") is True
    assert list(tool["input_schema"]["properties"]) == ["device"]
    assert tool["input_schema"]["properties"]["device"]["type"] == ["string", "null"]
    assert tool["input_schema"]["required"] == ["device"]
    assert len(tool["description"]) < 200  # local mode has a small context


def _devices(sp):
    sp.devices.return_value = {"devices": [
        {"id": "pc", "name": "Alex's PC", "type": "Computer", "is_active": True, "volume_percent": 60},
        {"id": "tv", "name": "Living Room TV", "type": "TV", "is_active": False, "volume_percent": 30}]}
    sp.current_playback.return_value = {"is_playing": True}


@pytest.mark.parametrize("nothing", [None] + NOTHING)
def test_spotify_device_written_as_nothing_lists_the_devices(nothing):
    c, sp = spotify_ctx()
    _devices(sp)
    assert dispatch("spotify_device", {"device": nothing}, c) == \
        "Spotify can play on Alex's PC (playing now) and Living Room TV, sir."
    sp.transfer_playback.assert_not_called()
    assert quiet_success("spotify_device", {"device": nothing}, c) is False


def test_spotify_device_with_a_name_moves_playback():
    c, sp = spotify_ctx()
    _devices(sp)
    args = {"device": "the TV"}
    assert dispatch("spotify_device", args, c) == "Moved to Living Room TV, sir."
    sp.transfer_playback.assert_called_once_with("tv", force_play=True)
    assert quiet_success("spotify_device", args, c) is False  # the move is spoken


def test_spotify_device_without_spotify_set_up():
    c = ToolContext(spotify=None, config=Config(home_city="Tallinn"))
    assert dispatch("spotify_device", {"device": "tv"}, c) == "Spotify isn't set up yet. Run Jarvis setup first."


def test_weather_when_offers_the_week_the_weekend_and_the_weekdays():
    tool = next(t for t in TOOLS if t["name"] == "get_weather")
    when = tool["input_schema"]["properties"]["when"]
    assert when["enum"] == ["now", "today", "tomorrow", "week", "weekend", "monday", "tuesday", "wednesday",
                            "thursday", "friday", "saturday", "sunday"]
    assert set(tool["input_schema"]["properties"]) == {"location", "when"}  # no new parameters
    assert "weekend" in tool["description"] and len(tool["description"]) < 200


@pytest.mark.parametrize("when", ["week", "weekend", "friday"])
def test_dispatch_passes_the_longer_forecasts_on(when):
    with patch("jarvis.tools.registry.get_weather", return_value={"days": []}) as gw:
        dispatch("get_weather", {"when": when}, ctx())
    gw.assert_called_once_with("Tallinn", when=when, units="metric")


def test_cad_tools_are_not_strict_and_build_takes_one_step_or_a_list():
    # The strict budget (20 tools, 16 union parameters) is spent; the CAD tools take a loose set of arguments.
    cad = {t["name"]: t for t in TOOLS if t["name"].startswith("cad_")}
    assert set(cad) == {"cad_status", "cad_build", "cad_export", "cad_assembly", "cad_calc", "cad_api",
                        "cad_lookup", "cad_view", "cad_simulate"}
    assert not any(t.get("strict") for t in cad.values())
    build = cad["cad_build"]["input_schema"]
    assert build["required"] == []  # either action or steps
    assert build["properties"]["action"]["enum"] == [
        "new_project", "new_part", "sketch", "sketch_rectangle", "sketch_circle", "extrude", "cut", "revolve", "hole", "fillet",
        "chamfer", "shell", "plane", "axis", "helix", "sweep", "loft", "thread", "cosmetic_thread", "hole_wizard", "rib", "draft", "dome", "text", "pattern",
        "mirror",
        "set_dimension", "material", "save", "undo", "delete"]
    assert build["properties"]["steps"]["items"] == {"type": "object"}
    for key in ("shapes", "near", "reverse", "angle", "cut", "offset", "name", "value", "features", "count",
                "around", "step"):
        assert key in build["properties"]
    # the one coordinate rule the model needs for every point
    assert "top/bottom [x, z], front/back [x, y], right/left [z, y]" in cad["cad_build"]["description"]
    assert cad["cad_export"]["input_schema"]["required"] == ["format"]


def test_strict_budget_is_unchanged_by_the_cad_tools():
    assert sum(1 for t in TOOLS if t.get("strict")) == 17
    assert sum(_unions(t) for t in TOOLS if t.get("strict")) == 13


def test_dispatch_cad_goes_to_the_cad_tools():
    c = ctx()
    c.cad = MagicMock()
    c.cad.run.return_value = Changed("Extruded 20 mm, sir.")  # as the real Cad marks it
    assert dispatch("cad_build", {"action": "extrude", "depth": 20}, c) == "Extruded 20 mm, sir."
    c.cad.run.assert_called_once_with("cad_build", {"action": "extrude", "depth": 20})


def test_dispatch_cad_without_a_cad_controller():
    assert dispatch("cad_status", {}, ctx()) == "SolidWorks control isn't available right now."


def test_cad_assembly_is_listed_non_strict_and_routed(monkeypatch):
    asm = next(t for t in TOOLS if t["name"] == "cad_assembly")
    assert not asm.get("strict") and asm["input_schema"]["required"] == []
    assert asm["input_schema"]["properties"]["action"]["enum"] == [
        "new_assembly", "place", "standard", "on_shaft", "mesh", "check", "save", "export_stl"]
    assert "first part placed must be the fixed frame" in asm["description"]


def test_cad_api_is_listed_non_strict_with_its_calls():
    api = next(t for t in TOOLS if t["name"] == "cad_api")
    assert not api.get("strict") and api["input_schema"]["required"] == ["calls"]
    assert api["input_schema"]["properties"]["calls"]["type"] == "array"
    for words in ("cad_lookup", "$n", "all or nothing", "refused", "outside my tested tools"):
        assert words in api["description"]


def test_cad_build_says_where_a_rib_line_goes():
    build = next(t for t in TOOLS if t["name"] == "cad_build")["description"]
    assert "at the top of the walls (an open box's top face), not on the floor" in build


def test_cad_lookup_takes_a_query():
    look = next(t for t in TOOLS if t["name"] == "cad_lookup")
    assert not look.get("strict") and look["input_schema"]["required"] == ["query"]
    assert "offline" in look["description"] and "cad_api" in look["description"]


def test_registry_descriptions_mention_axis_y_and_stand_ins():
    cad = {t["name"]: t["description"] for t in TOOLS if t["name"].startswith("cad_")}
    assert "Axis Y" in cad["cad_build"] and "centred on the origin" in cad["cad_build"]
    assert "stand-in" in cad["cad_assembly"] and "never exported" in cad["cad_assembly"]
    assert "never guess" in cad["cad_calc"]


def test_note_without_notes_says_so():
    from jarvis.config import Config
    from jarvis.tools.registry import ToolContext, dispatch
    assert dispatch("note", {"action": "new", "title": "a", "text": "b"},
                    ToolContext(spotify=None, config=Config())) == "Notes aren't available right now."


def test_note_errors_are_said_as_is():
    from unittest.mock import MagicMock
    from jarvis.config import Config
    from jarvis.tools.registry import ToolContext, dispatch
    notes = MagicMock()
    notes.run.side_effect = ValueError("Which note, sir? I haven't made one yet.")
    assert dispatch("note", {"action": "add"}, ToolContext(spotify=None, config=Config(), notes=notes)) == (
        "Which note, sir? I haven't made one yet.")


def test_loft_says_it_is_for_curved_shapes():
    build = next(t for t in TOOLS if t["name"] == "cad_build")
    assert ("loft: profiles (2+ closed sketches on different planes, in order), cut; the way to curved, tapering "
            "shapes (a hull: sections on planes along its length, each closed by a straight line across the "
            "top). ") in build["description"]


def test_cad_view_is_a_tool_without_arguments():
    view = next(t for t in TOOLS if t["name"] == "cad_view")
    assert view["input_schema"]["properties"] == {} and "picture" in view["description"]


# --- own tools and skills: the registry routes them to the store -------------------------------------------------

from jarvis.tools.registry import TurnExtras  # noqa: E402


def test_no_builtin_is_an_own_name():
    assert not any(t["name"].startswith("my_") or t["name"] == "use_skill" for t in TOOLS)


@pytest.mark.parametrize("name", ["my_x", "use_skill", "draft_tool", "draft_skill"])
def test_addon_names_without_a_store(name):
    assert dispatch(name, {}, ctx()) == "Own tools and skills aren't available right now."


def test_addon_names_go_to_the_store():
    c = ctx()
    c.addons = MagicMock()
    c.addons.call.return_value = "Done."
    assert dispatch("my_x", {"a": 1}, c, TurnExtras(asked="hi")) == "Done."
    c.addons.call.assert_called_once_with("my_x", {"a": 1}, TurnExtras(asked="hi"))
    c.addons.call.reset_mock()
    dispatch("my_x", {"a": 1}, c)
    c.addons.call.assert_called_once_with("my_x", {"a": 1}, TurnExtras())


def test_a_draft_refusal_is_said_as_is():
    c = ctx()
    c.addons = MagicMock()
    c.addons.call.side_effect = ValueError("Nothing was saved. Fix these ...")
    assert dispatch("draft_tool", {}, c) == "Nothing was saved. Fix these ..."
    assert dispatch("my_x", {}, c) == "The my_x tool failed: Nothing was saved. Fix these ..."


def test_turn_extras_defaults():
    assert TurnExtras() == TurnExtras(None, "", None, False, 45, None)


def test_the_draft_tools_say_software_first():
    assert [t["name"] for t in TOOLS][-3:] == ["draft_tool", "draft_skill", "escalate"]
    draft_tool, draft_skill = TOOLS[-3], TOOLS[-2]
    assert draft_tool["description"].startswith("Save a software tool for Jarvis (a Python function")
    assert draft_skill["description"].startswith("Save a skill for Jarvis (saved instructions")
    assert "strict" not in draft_tool and "strict" not in draft_skill
    assert len(json.dumps(draft_tool, ensure_ascii=False)) == 2227
    assert len(json.dumps(draft_skill, ensure_ascii=False)) == 1155


def test_cad_script_is_a_local_only_tool_dispatched_with_the_turns_failed_runs():
    from jarvis.tools.registry import LOCAL_ONLY_TOOLS, TurnExtras, run_tool
    assert [t["name"] for t in LOCAL_ONLY_TOOLS] == ["cad_script"]
    assert "cad_script" not in {t["name"] for t in TOOLS}
    cad = MagicMock()
    cad.script.return_value = Changed("Built Plate: 80 x 50 x 5 mm, one solid.")
    c = ctx()
    c.cad = cad
    out = run_tool("cad_script", {"name": "Plate"}, c, TurnExtras(cad_failed_runs=2))
    cad.script.assert_called_once_with({"name": "Plate"}, 2)
    assert out.changed is True and out.content.startswith("Built Plate")
    cad.script.return_value = "The script stopped with a NameError. Run 1 of 4."
    assert run_tool("cad_script", {}, c).changed is False
    c.cad = None
    assert "isn't available" in dispatch("cad_script", {}, c)


class _SimRecorder:
    def __init__(self, calls):
        self.calls = calls

    def run(self, args, last_part=None):
        self.calls.append((args, last_part))
        return Changed("ok")


def test_cad_simulate_goes_to_the_simulate_tool_with_the_last_part():
    from jarvis.tools.registry import TurnExtras, run_tool
    calls = []
    c = ToolContext(spotify=None, config=Config(), simulate=_SimRecorder(calls))
    out = run_tool("cad_simulate", {"action": "status"}, c, TurnExtras(cad_last_part="Bracket"))
    assert calls == [({"action": "status"}, "Bracket")]
    assert out.content == "ok" and out.changed is True
    run_tool("cad_simulate", {"action": "stop"}, c)
    assert calls[-1] == ({"action": "stop"}, None)


def test_without_the_simulate_tool_it_is_not_set_up():
    assert dispatch("cad_simulate", {"action": "start"}, ToolContext(spotify=None, config=Config())) == \
        "Simulations aren't set up on this PC, sir."


def test_a_simulate_value_error_is_said_as_is():
    class Bad:
        def run(self, args, last_part=None):
            raise ValueError("Which face, sir?")
    assert dispatch("cad_simulate", {}, ToolContext(spotify=None, config=Config(), simulate=Bad())) == "Which face, sir?"


def test_the_context_carries_an_announce_callback():
    assert ToolContext(spotify=None, config=Config()).announce is None
