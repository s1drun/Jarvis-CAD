"""The service's add-on methods and the `addons` event (spec 12.3), with a real store in tmp_path and fakes for the
runner, the folder opener and the brain. Nothing runs, nothing opens."""

import hashlib
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from jarvis.addons.files import NOT_AVAILABLE, SKILL_TEMPLATE, TOOL_TEMPLATE
from jarvis.addons.runner import RunResult
from jarvis.addons.store import Addons
from jarvis.config import Config
from jarvis.web.errors import PC_ONLY, PcOnly
from jarvis.web.hub import Hub
from jarvis.web.service import FEATURE_OFF, STILL_STARTING, JarvisService

EMPTY_EVENT = {"type": "addons", "version": 0, "waiting": 0, "tools": [], "skills": [], "notice": None,
               "feature_off": None}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FakeRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, tool, args, **kw):
        self.calls.append((tool.name, args, tool.source))
        return RunResult("3/8 inch is 9.53 mm.", True, "", None, None, 0.01)


def fake_brain(store, mode="api"):
    config = Config(brain_mode=mode)
    return SimpleNamespace(ctx=SimpleNamespace(addons=store, config=config), config=config, ollama=None,
                           warm_up_soon=MagicMock(), on_switch=None)


@pytest.fixture
def setup(tmp_path):
    def make(mode="api", phone_access="owner", attach=True):
        runner, opened = FakeRunner(), []
        store = Addons(tmp_path / "data", runner=runner, opener=opened.append)
        hub = Hub(None)
        events = []
        hub.add_client(events.append)
        config = Config(data_dir=tmp_path, brain_mode=mode, phone_access=phone_access)
        service = JarvisService(hub, None, None, config, tmp_path / "config.toml", starting=True)
        brain = fake_brain(store, mode)
        if attach:
            service.attach(brain, None)
        return SimpleNamespace(service=service, store=store, brain=brain, events=events, runner=runner,
                               opened=opened, hub=hub)
    return make


def addons_events(events):
    return [e for e in events if e.get("type") == "addons"]


def saved_tool(s, name="inches_to_mm", here=True):
    return s.service.addons_save("tools", name, {"text": TOOL_TEMPLATE, "new": True, "sha256_before": None},
                                 here=here)


# --- what only the window may do ----------------------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda svc: svc.addons_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), here=False),
    lambda svc: svc.addons_test("inches_to_mm", sha(TOOL_TEMPLATE), {"inches": "3/8"}, here=False),
    lambda svc: svc.addons_open("tools", here=False),
], ids=["switch a tool on", "test run", "open the folder"])
def test_pc_only_methods_refuse_without_here(setup, call):
    s = setup()
    saved_tool(s)
    with pytest.raises(PcOnly) as caught:
        call(s.service)
    assert str(caught.value) == PC_ONLY
    assert s.runner.calls == [] and s.opened == []
    assert s.store.view()["tools"][0]["state"] == "off"


def test_pc_only_is_refused_even_before_the_brain_is_there(setup):
    s = setup(attach=False)
    with pytest.raises(PcOnly):
        s.service.addons_on("tools", "x_y", "0" * 64, here=False)
    with pytest.raises(PcOnly):
        s.service.addons_open("tools", here=False)


def test_the_window_can_do_them(setup):
    s = setup()
    saved_tool(s)
    row = s.service.addons_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), here=True)
    assert row["state"] == "on" and row["origin"] == "owner"
    result = s.service.addons_test("inches_to_mm", sha(TOOL_TEMPLATE), {"inches": "3/8"}, here=True)
    assert result["ok"] is True and result["text"] == "3/8 inch is 9.53 mm."
    assert s.runner.calls == [("inches_to_mm", {"inches": "3/8"}, TOOL_TEMPLATE)]
    assert s.service.addons_open("removed", here=True) is None
    assert len(s.opened) == 1 and s.opened[0].name == "addons_removed"


def test_a_skill_is_switched_on_from_any_owner_device(setup):
    s = setup()
    s.service.addons_save("skills", "exam_revision", {"text": SKILL_TEMPLATE, "new": True, "sha256_before": None},
                          here=False)
    row = s.service.addons_on("skills", "exam_revision", sha(SKILL_TEMPLATE), here=False)
    assert row["state"] == "on"
    assert row["origin"] == "found"  # not written in the window, and switched on outside it: never the owner's


def test_in_window_follows_here(setup):
    s = setup()
    assert saved_tool(s, "from_phone", here=False)["state"] == "found"
    assert saved_tool(s, "from_window", here=True)["state"] == "off"


def test_switch_on_sends_the_hash_of_what_was_shown(setup):
    from jarvis.addons.store import Conflict
    s = setup()
    saved_tool(s)
    with pytest.raises(Conflict):
        s.service.addons_on("tools", "inches_to_mm", sha("something else"), here=True)
    with pytest.raises(Conflict):
        s.service.addons_test("inches_to_mm", sha("something else"), {}, here=True)
    assert s.runner.calls == []


@pytest.mark.parametrize("body,sentence", [
    ({"text": 3, "new": True, "sha256_before": None}, "text must be a string"),
    ({"new": True, "sha256_before": None}, "text must be a string"),
    ({"text": "x", "new": "yes", "sha256_before": None}, "new must be true or false"),
    ({"text": "x", "sha256_before": None}, "new must be true or false"),
    ({"text": "x", "new": False, "sha256_before": 5}, "sha256_before must be a string or null"),
])
def test_save_checks_its_body(setup, body, sentence):
    s = setup()
    with pytest.raises(ValueError) as caught:
        s.service.addons_save("tools", "abc", body, here=True)
    assert str(caught.value) == sentence


def test_switch_on_and_test_check_their_values(setup):
    s = setup()
    saved_tool(s)
    with pytest.raises(ValueError, match="sha256 must be a string"):
        s.service.addons_on("tools", "inches_to_mm", None, here=True)
    with pytest.raises(ValueError, match="sha256 must be a string"):
        s.service.addons_test("inches_to_mm", 5, {}, here=True)
    with pytest.raises(ValueError, match="args must be an object"):
        s.service.addons_test("inches_to_mm", sha(TOOL_TEMPLATE), ["3/8"], here=True)
    assert s.runner.calls == []


def test_the_rest_goes_to_the_store(setup):
    s = setup()
    saved_tool(s)
    item = s.service.addons_item("tools", "inches_to_mm")
    assert item["text"] == TOOL_TEMPLATE and item["kind"] == "tools"
    s.service.addons_on("tools", "inches_to_mm", item["sha256"], here=True)
    assert s.service.addons_off("tools", "inches_to_mm")["state"] == "off"
    moved = s.service.addons_delete("tools", "inches_to_mm")
    assert set(moved) == {"moved_to"} and moved["moved_to"].endswith(" inches_to_mm.py")
    view = s.service.addons_reload()
    assert view["tools"] == [] and "here" not in view


# --- the event ----------------------------------------------------------------------------------------------------

def test_an_event_after_each_change(setup):
    s = setup()
    s.events.clear()
    saved_tool(s)
    s.service.addons_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), here=True)
    s.service.addons_off("tools", "inches_to_mm")
    (s.store.root / "tools" / "dropped.py").write_text(TOOL_TEMPLATE, encoding="utf-8")
    s.service.addons_reload()
    s.service.addons_delete("tools", "dropped")
    got = addons_events(s.events)
    assert len(got) == 5
    versions = [e["version"] for e in got]
    assert versions == sorted(versions) and len(set(versions)) == 5
    for event in got:
        assert set(event) == {"type", "version", "waiting", "tools", "skills", "notice", "feature_off"}
    assert [r["state"] for r in got[1]["tools"]] == ["on"]
    assert got[3]["waiting"] == 1  # the dropped file is found
    assert got[-1] == s.service.addons_event()


def test_attach_publishes_once(setup):
    s = setup(attach=False)
    s.service.attach(s.brain, None)
    assert len(addons_events(s.events)) == 1
    saved_tool(s)
    assert len(addons_events(s.events)) == 2  # one listener, not two


def test_addons_event_never_raises_before_attach(setup):
    s = setup(attach=False)
    assert s.service.addons_event() == EMPTY_EVENT
    s.service.addons_store = MagicMock(view=MagicMock(side_effect=RuntimeError("boom")))
    assert s.service.addons_event() == EMPTY_EVENT


def test_the_event_reads_no_disk(setup, monkeypatch):
    s = setup()
    saved_tool(s)
    monkeypatch.setattr(s.store, "reload", MagicMock(side_effect=AssertionError("no disk")))
    monkeypatch.setattr(s.store, "item", MagicMock(side_effect=AssertionError("no disk")))
    event = s.service.addons_event()
    assert [r["name"] for r in event["tools"]] == ["inches_to_mm"]


def test_warm_up_after_a_live_set_change_in_local_mode(setup):
    s = setup(mode="local")
    saved_tool(s)
    s.store.draft_tool("from_jarvis", TOOL_TEMPLATE, asked="make me a tool")
    assert s.brain.warm_up_soon.call_count == 0  # a save and a draft change nothing live
    s.service.addons_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), here=True)
    assert s.brain.warm_up_soon.call_count == 1
    s.service.addons_off("tools", "inches_to_mm")
    assert s.brain.warm_up_soon.call_count == 2


def test_no_warm_up_in_api_mode(setup):
    s = setup(mode="api")
    saved_tool(s)
    s.service.addons_on("tools", "inches_to_mm", sha(TOOL_TEMPLATE), here=True)
    s.service.addons_off("tools", "inches_to_mm")
    assert s.brain.warm_up_soon.call_count == 0


def test_feature_off_in_tailnet_mode(setup):
    s = setup(phone_access="tailnet")
    view = s.service.addons_view(False, False)
    assert view["feature_off"] == FEATURE_OFF == 'Own tools and skills are off while phone_access is "tailnet".'
    assert s.service.addons_event()["feature_off"] == FEATURE_OFF
    assert addons_events(s.events)[-1]["feature_off"] == FEATURE_OFF
    assert setup().service.addons_view(True, True)["feature_off"] is None


def test_the_view_carries_the_flags(setup):
    s = setup()
    view = s.service.addons_view(True, False)
    assert view["here"] is True and view["owner_device"] is False
    assert {"version", "tools", "skills", "waiting", "folders", "templates", "limits"} <= set(view)


# --- before the brain, and without a store -------------------------------------------------------------------------

ALL_CALLS = [
    lambda svc: svc.addons_view(True, True),
    lambda svc: svc.addons_item("tools", "abc"),
    lambda svc: svc.addons_reload(),
    lambda svc: svc.addons_save("tools", "abc", {"text": "x", "new": True, "sha256_before": None}, here=True),
    lambda svc: svc.addons_on("skills", "abc", "0" * 64, here=True),
    lambda svc: svc.addons_on("tools", "abc", "0" * 64, here=True),
    lambda svc: svc.addons_off("tools", "abc"),
    lambda svc: svc.addons_delete("tools", "abc"),
    lambda svc: svc.addons_test("abc", "0" * 64, {}, here=True),
    lambda svc: svc.addons_open("tools", here=True),
]


@pytest.mark.parametrize("call", ALL_CALLS)
def test_before_attach_and_without_a_store(setup, tmp_path, call):
    s = setup(attach=False)
    with pytest.raises(ValueError) as caught:
        call(s.service)
    assert str(caught.value) == STILL_STARTING
    s.service.attach(fake_brain(None), None)
    assert s.service.addons_store is None
    with pytest.raises(ValueError) as caught:
        call(s.service)
    assert str(caught.value) == NOT_AVAILABLE
    assert s.service.addons_event() == EMPTY_EVENT


def test_a_mock_ctx_is_not_taken_as_a_store(tmp_path):
    service = JarvisService(Hub(None), MagicMock(), None, Config(data_dir=tmp_path), tmp_path / "config.toml")
    assert service.addons_store is None
    service.attach(MagicMock(), None)
    assert service.addons_store is None
    assert service.addons_event() == EMPTY_EVENT
