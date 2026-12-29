"""The demo server (tools/page_demo.py) and the screenshot tool (tools/shots.mjs)."""
import importlib.util
import json
import re
import shutil
import subprocess
import threading
import time
from argparse import Namespace
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo():
    spec = importlib.util.spec_from_file_location("page_demo_under_test", REPO / "tools" / "page_demo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _args(data, port=8797):
    return Namespace(src=str(REPO / "src"), port=port, data=str(data))


def test_data_folder_with_other_files_is_refused(demo, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    folder = tmp_path / "checkout"
    folder.mkdir()
    (folder / "config.toml").write_text("keep = 1\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        demo.build(_args(folder))
    assert e.value.code == 2
    assert (folder / "config.toml").read_text(encoding="utf-8") == "keep = 1\n"
    assert not (folder / "history.jsonl").exists()


def test_data_folder_is_reusable_after_first_use(demo, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    folder = tmp_path / "demo"
    built = demo.build(_args(folder))
    built[1].stop_polling() if hasattr(built[1], "stop_polling") else None
    assert (folder / ".jarvis_page_demo").exists()
    demo.build(_args(folder))  # a second run on the folder the demo made is fine


def test_pause_during_speak_ends_speaking(demo, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    app, service, hub, offline, data = demo.build(_args(tmp_path / "d2"))
    assistant = service.assistant
    client = TestClient(app, base_url="http://127.0.0.1:8797")
    assert client.get("/demo/speak?seconds=5").status_code == 200
    assert assistant.state == "speaking"
    assistant.set_paused(True)
    deadline = time.monotonic() + 3
    while assistant.state == "speaking" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert assistant.state == "idle"


def test_shots_goto_skips_load_wait_for_same_document_navigation():
    src = (REPO / "tools" / "shots.mjs").read_text(encoding="utf-8")
    block = src[src.index('if ("goto" in s)'):]
    block = block[:block.index('if ("wait" in s)')]
    assert re.search(r"if\s*\(\s*!nav\.loaderId\s*\)\s*return", block)
    assert block.index("loaderId") < block.index("Promise.race")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_shots_script_parses():
    assert subprocess.run(["node", "--check", str(REPO / "tools" / "shots.mjs")]).returncode == 0


LOCAL = {"origin": "http://127.0.0.1:8797"}


def _client(demo, tmp_path, monkeypatch, name="d"):
    from starlette.testclient import TestClient
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    app, service, hub, offline, data = demo.build(_args(tmp_path / name))
    return TestClient(app, base_url="http://127.0.0.1:8797"), service, hub, data


def test_brain_quiet_yields_true_with_no_answer_running(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    with service.brain.quiet() as still:
        assert still is True


def test_brain_quiet_yields_false_while_a_canned_answer_is_written(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    service.ask("a slow one")
    deadline = time.monotonic() + 2
    while service.assistant.state != "thinking" and time.monotonic() < deadline:
        time.sleep(0.02)
    with service.brain.quiet() as still:
        assert still is False
    r = client.post("/api/projects/rename", json={"name": "thesis", "to": "thesis two"}, headers=LOCAL)
    assert r.status_code == 409
    service.stop()
    deadline = time.monotonic() + 2
    while True:
        with service.brain.quiet() as still:
            if still or time.monotonic() > deadline:
                break
        time.sleep(0.02)
    assert still is True


def test_rename_and_delete_work_and_the_folder_lands_in_the_demo_bin(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    r = client.post("/api/projects/rename", json={"name": "thesis", "to": "thesis two"}, headers=LOCAL)
    assert r.status_code == 200, r.text
    assert r.json() == {"name": "thesis two"}
    r = client.post("/api/projects/delete", json={"name": "thesis two"}, headers=LOCAL)
    assert r.status_code == 204, r.text
    assert (data / "bin" / "thesis two").is_dir()
    assert not any(p["name"] == "thesis two" for p in service.projects()["items"])


def _wait_for(check, seconds=4.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.05)
    return check()


def _items(hub):
    return hub.history() if hasattr(hub, "history") else hub._items


def test_a_question_with_a_picture_keeps_the_picture_mark(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    service.ask("what is this", picture=object())
    user = _wait_for(lambda: next((e for e in hub._items if e.get("role") == "user" and e["text"] == "what is this"),
                                  None))
    assert user is not None and user.get("picture") is True
    service.ask("", picture=object())  # no text: the real service's default question
    from jarvis.picture import DEFAULT_QUESTION
    assert _wait_for(lambda: any(e.get("text") == DEFAULT_QUESTION and e.get("picture") for e in hub._items))


def test_a_question_without_a_picture_has_no_picture_mark(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    service.ask("plain question")
    user = _wait_for(lambda: next((e for e in hub._items if e.get("text") == "plain question"), None))
    assert user is not None and "picture" not in user


def test_a_question_about_links_streams_a_reply_with_a_web_and_a_spotify_link(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    service.ask("give me a link please")
    reply = _wait_for(lambda: next((e for e in hub._items if e.get("role") == "jarvis" and e.get("links")
                                    and e.get("time", 0) > time.time() - 30), None))
    assert reply is not None
    kinds = sorted(link["kind"] for link in reply["links"])
    assert kinds == ["spotify", "web"]
    assert all(link["url"].startswith("https://") for link in reply["links"])


def test_demo_heard_adds_a_voice_question_and_its_reply(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    r = client.get("/demo/heard?text=what%20time%20is%20it")
    assert r.status_code == 200
    user = _wait_for(lambda: next((e for e in hub._items if e.get("text") == "what time is it"), None))
    assert user is not None and user["source"] == "voice"
    idx = hub._items.index(user)
    assert _wait_for(lambda: any(e.get("role") == "jarvis" for e in hub._items[idx + 1:]))
    assert _wait_for(lambda: service.assistant.state == "idle")


def test_some_seeded_memories_are_older_and_a_few_over_a_year(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    now = time.time()
    created = [item["created"] for item in service.memories()["items"]]
    assert len(created) == len(demo.MEMORIES)
    assert sum(1 for c in created if now - c > 7 * 86400) >= 4
    assert sum(1 for c in created if now - c > 366 * 86400) >= 2
    assert any(now - c < 86400 for c in created)
    fact = service.memory_store.add("A new fact added in the demo.")
    assert abs(fact.created - time.time()) < 5  # facts added later are stamped now


def test_demo_timer_adds_a_short_timer(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    r = client.get("/demo/timer?seconds=45&label=Tea")
    assert r.status_code == 200
    items = service.reminders()["items"]
    tea = next(i for i in items if i["text"] == "Tea")
    assert 0 < tea["due"] - time.time() <= 45
    assert client.get("/demo/timer?seconds=0").status_code == 400


def test_demo_fail_tools_makes_the_builtin_list_fail_once(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    assert client.get("/demo/fail-tools").status_code == 200
    assert client.get("/api/tools/builtin").status_code == 503
    assert client.get("/api/tools/builtin").status_code == 200


def test_voice_preview_succeeds_in_the_demo(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    voice = service.settings()["voices"][0] if service.settings().get("voices") else "bm_daniel"
    r = client.post("/api/voice/preview", json={"voice": voice}, headers=LOCAL)
    assert r.status_code == 204, r.text
    assert client.post("/api/voice/preview", json={"voice": "../x"}, headers=LOCAL).status_code == 400


SHOTS_CHECK = r"""
import { pathToFileURL } from "node:url";
const m = await import(pathToFileURL(process.argv[2]).href);
const out = {};
const e = m.makeExpectations(["/api/memories/add"]);
e.arm("/api/reminders/timer", 400);
out.armed_status = e.take("http://127.0.0.1:8799/api/reminders/timer", 400);
out.armed_status_again = e.take("http://127.0.0.1:8799/api/reminders/timer", 400);
e.arm("/api/reminders");
out.armed_any = e.take("http://127.0.0.1:8799/api/reminders/reminder", 400);
out.wrong_status = (() => { const x = m.makeExpectations(); x.arm("/api/a", 400); return [x.take("http://h/api/a", 500), x.unmet()]; })();
out.allowed_twice = [e.take("http://h/api/memories/add", 400), e.take("http://h/api/memories/add", 400)];
out.unexpected = e.take("http://h/api/projects/rename", 500);
out.unmet = e.unmet();
const clean = { console_errors: [], exceptions: [], failed_requests: [], unmet_expect_fail: [] };
out.codes = [m.exitCode(clean, false), m.exitCode(clean, true),
  m.exitCode({ ...clean, console_errors: ["x"] }, false), m.exitCode({ ...clean, exceptions: ["x"] }, false),
  m.exitCode({ ...clean, failed_requests: ["500 x"] }, false), m.exitCode({ ...clean, unmet_expect_fail: ["x"] }, false)];
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_shots_expected_failures_and_exit_code(tmp_path):
    check = tmp_path / "check.mjs"
    check.write_text(SHOTS_CHECK, encoding="utf-8")
    run = subprocess.run(["node", str(check), str(REPO / "tools" / "shots.mjs")], capture_output=True, text=True,
                         timeout=60)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])  # importing shots.mjs printed and started nothing
    assert len(run.stdout.strip().splitlines()) == 1
    assert out["armed_status"] is True
    assert out["armed_status_again"] is False  # an armed expectation is used up
    assert out["armed_any"] is True  # no status: any failure of that address
    assert out["wrong_status"] == [False, ["400 /api/a"]]
    assert out["allowed_twice"] == [True, True]
    assert out["unexpected"] is False
    assert out["unmet"] == []
    assert out["codes"] == [0, 1, 1, 1, 1, 1]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_scenario_runner_parses_and_refuses_the_real_port():
    runner = str(REPO / "tools" / "run_scenarios.mjs")
    assert subprocess.run(["node", "--check", runner]).returncode == 0
    for port in ("8765", "9931"):
        run = subprocess.run(["node", runner, "--port", port], capture_output=True, text=True, timeout=60)
        assert run.returncode == 2 and "never used" in run.stderr


def test_every_scenario_is_json_with_steps():
    for path in sorted((REPO / "tools" / "scenarios").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data.get("steps"), list) and data["steps"], path.name


def test_demo_bin_lists_what_the_demo_recycled(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    assert client.get("/demo/bin").text == ""
    assert client.post("/api/projects/delete", json={"name": "gearbox"}, headers=LOCAL).status_code == 204
    assert client.get("/demo/bin").text.splitlines() == ["gearbox"]


# --- own tools and skills in the demo ---------------------------------------------------------------

def _addons(client, headers=None):
    return client.get("/api/addons", headers=headers or {}).json()


def _states(view):
    return {kind: {row["name"]: row["state"] for row in view[kind]} for kind in ("tools", "skills")}


def _window(client):
    answer = client.get("/demo/window", follow_redirects=False)
    assert answer.status_code == 307
    token = re.fullmatch(r"/#pc=([A-Za-z0-9_-]+)", answer.headers["location"]).group(1)
    return {**LOCAL, "X-Jarvis-PC": token}


def test_demo_seeds_every_addon_state_in_its_own_folder(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    view = _addons(client)
    assert _states(view) == {
        "tools": {"inches_to_mm": "on", "torque_convert": "on", "print_time": "off", "beam_load": "changed",
                  "bad_units": "broken", "countdown_words": "draft", "quick_calc": "found"},
        "skills": {"lab_report_style": "on", "morning_briefing": "off", "cad_part_planning": "draft"},
    }
    assert view["waiting"] == 4
    assert all(Path(folder).resolve().is_relative_to(Path(data).resolve()) for folder in view["folders"].values())
    found = next(row for row in view["tools"] if row["name"] == "quick_calc")
    assert found["warnings"] and found["warnings"][0].startswith("Hidden code: eval")
    assert view["here"] is False and view["owner_device"] is False  # a plain request is a browser tab on the PC


def test_demo_window_token_makes_the_page_jarvis_own_window(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    window = _window(client)
    view = _addons(client, window)
    assert view["here"] is True and view["owner_device"] is True
    assert client.post("/api/pc/addons/open", json={"kind": "tools"}, headers=LOCAL).status_code == 403
    assert client.get("/demo/opened").text == ""
    assert client.post("/api/pc/addons/open", json={"kind": "tools"}, headers=window).status_code == 204
    assert client.get("/demo/opened").text.strip() == view["folders"]["tools"]  # recorded, never opened


def test_demo_test_run_is_canned_and_runs_nothing(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    window = _window(client)
    item = client.get("/api/addons/tools/inches_to_mm").json()
    answer = client.post("/api/pc/addons/tools/inches_to_mm/test", json={"sha256": item["sha256"],
                         "args": {"inches": "3/8"}}, headers=window).json()
    assert answer["ok"] is True and answer["text"].startswith("(demo) my_inches_to_mm would answer here")
    failed = client.post("/api/pc/addons/tools/inches_to_mm/test", json={"sha256": item["sha256"],
                         "args": {"inches": "fail"}}, headers=window).json()
    assert failed["ok"] is False and failed["traceback"].startswith("Traceback")
    assert client.get("/demo/real-test?on=1").status_code == 200  # only asked for; the run itself is not tried here
    assert client.get("/demo/real-test?on=0").status_code == 200


def test_demo_phone_mode_is_an_owner_device_but_not_the_window(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    assert client.get("/demo/phone?on=1").status_code == 200
    view = _addons(client)
    assert view["here"] is False and view["owner_device"] is True
    morning = client.get("/api/addons/skills/morning_briefing").json()
    on = client.post("/api/addons/skills/morning_briefing/on", json={"sha256": morning["sha256"]}, headers=LOCAL)
    assert on.status_code == 200 and on.json()["state"] == "on"
    print_time = client.get("/api/addons/tools/print_time").json()
    refused = client.post("/api/pc/addons/tools/print_time/on", json={"sha256": print_time["sha256"]}, headers=LOCAL)
    assert refused.status_code == 403
    assert client.get("/demo/phone?on=0").status_code == 200
    assert _addons(client)["owner_device"] is False


def test_demo_changes_and_drops_files_on_disk(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    assert client.get("/demo/addon-edit?kind=tools&name=torque_convert").status_code == 200
    assert client.get("/demo/addon-drop?name=dropped_tool").status_code == 200
    states = _states(_addons(client))
    assert states["tools"]["torque_convert"] == "changed" and states["tools"]["dropped_tool"] == "found"
    assert client.get("/demo/addon-edit?kind=tools&name=../config").status_code == 404
    assert client.get("/demo/addon-drop?name=dropped_tool").status_code == 400


def test_demo_drops_a_file_jarvis_cant_show_and_one_with_text_far_right(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    assert client.get("/demo/addon-drop?name=old_latin&as=latin1").status_code == 200
    item = client.get("/api/addons/tools/old_latin").json()
    assert item["readonly"] is True and item["state"] == "broken" and "�" in item["text"]
    assert client.get("/demo/addon-drop?name=wide_line&as=wide").status_code == 200
    row = next(r for r in _addons(client)["tools"] if r["name"] == "wide_line")
    assert row["state"] == "found" and any(w.startswith("Text far to the right") for w in row["warnings"])
    assert client.get("/demo/addon-drop?name=other&as=nonsense").status_code == 400


def test_demo_touch_changes_a_file_on_disk_without_reading_the_folders_again(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    before = next(r for r in _addons(client)["tools"] if r["name"] == "inches_to_mm")
    assert client.get("/demo/addon-touch?kind=tools&name=inches_to_mm").status_code == 200
    after = next(r for r in _addons(client)["tools"] if r["name"] == "inches_to_mm")
    assert after == before  # no reload: the list still shows what was read last, as the real Jarvis does
    item = client.get("/api/addons/tools/inches_to_mm").json()
    assert item["sha256"] != before["sha256"] and item["text"].endswith("# changed on disk by /demo/addon-touch\n")
    assert client.get("/demo/addon-touch?kind=tools&name=../config").status_code == 404


def test_demo_chats_are_seeded_and_new_chat_switches(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    chats = service.chats
    rows = chats.listing()["items"]
    assert len(rows) == 50 and chats.current().title == "Earlier chat" and not chats.current().project
    subs = [r for r in rows if r["project"]]
    assert {r["project"] for r in subs} == set(demo.PROJECT_LOGS) and all(r["title"] == "Earlier chat" for r in subs)
    assert chats.older()["months"], "Older chats... needs months"
    long_chat = next(r for r in chats.search("Long planning") if r["title"] == demo.LONG_CHAT_TITLE)
    assert len(chats.exchanges(long_chat["id"])) == 300
    before = chats.current().id
    assert client.get("/demo/new-chat").status_code == 200
    assert chats.current().id != before and not chats.current().saved
    more = len(chats.older()["months"][0]["items"])
    assert client.get("/demo/chats?n=5").status_code == 200 and more >= 1


def test_demo_quiet_and_remembered(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    chats = service.chats
    first = chats.current()
    updated = chats.meta(first.id)["updated"]
    assert client.get("/demo/quiet?hours=5").status_code == 200
    assert chats.meta(first.id)["updated"] == pytest.approx(updated - 5 * 3600)
    r = client.get("/demo/remembered?text=The user likes oat milk")
    assert r.status_code == 200, r.text
    assert any(f["text"] == "The user likes oat milk" and f["source"] == "auto" for f in service.memories()["items"])
    notes = [e for e in _items(hub) if e.get("role") == "note"]
    assert notes and notes[-1]["text"] == "Remembered: The user likes oat milk"


def test_demo_private_chat_is_never_written_and_ages_away(demo, tmp_path, monkeypatch):
    client, service, hub, data = _client(demo, tmp_path, monkeypatch)
    try:
        assert client.get("/demo/private-age").status_code == 409  # none open
        private = client.post("/api/chats/private", json={"on": True}, headers=LOCAL).json()["id"]
        assert service.chats.current().private
        r = client.post("/api/ask", json={"text": "zebra-umbrella-41", "private": private}, headers=LOCAL)
        assert r.status_code == 202
        deadline = time.monotonic() + 10
        while len(service.chats.exchanges(private)) < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert [e["text"] for e in _items(hub)][0] == "zebra-umbrella-41"  # on the page
        for path in data.rglob("*"):
            if path.is_file():
                assert b"zebra-umbrella-41" not in path.read_bytes(), path  # and in no file
        assert client.get("/demo/private-age?seconds=600").status_code == 200
        deadline = time.monotonic() + 10
        while service.chats.current().private and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not service.chats.current().private and _items(hub) == []
        gone = client.post("/api/ask", json={"text": "more", "private": private}, headers=LOCAL)
        assert gone.status_code == 409
    finally:
        service.stop_polling()  # the watch ends with the demo
