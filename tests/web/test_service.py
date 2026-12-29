import dataclasses
import shutil
import threading
import time
from unittest.mock import MagicMock, call

import pytest

from jarvis.config import Config, load_config
from jarvis.projects import Projects
from jarvis.tools.spotify import UNKNOWN
from jarvis.web.service import UNKNOWN_LIMIT, VOICES, JarvisService


class RecHub:
    def __init__(self):
        self.calls, self.events = [], []
        self.done = threading.Event()

    def user(self, text, source, picture=False):
        self.calls.append(("user", text, source, "picture") if picture else ("user", text, source))
        return "u"

    def reply(self, text, links, done, reply_id=None, question=None):
        self.calls.append(("reply", text, links, done))
        if done:
            self.done.set()
        return "r"

    def state(self, name):
        self.calls.append(("state", name))

    def publish(self, event):
        self.events.append(event)


class Brain:
    def __init__(self, reply=("Four, sir.",), exc=None):
        self.reply, self.exc = reply, exc
        self.last_links, self.last_silent_text = [], None
        self.config = Config()
        self.ctx = MagicMock(config=self.config)
        self.reset = MagicMock()

    def respond(self, text, stop=None, result=None, picture=None, asked_in=None):
        self.asked = (text, picture)
        if self.exc:
            raise self.exc
        yield from self.reply
        if result is not None:
            result.update(links=list(self.last_links), silent_text=self.last_silent_text)


def make(tmp_path, brain=None, config=None, **kw):
    hub, brain = RecHub(), brain or Brain()
    spotify, speaker, wake, assistant = MagicMock(), MagicMock(), MagicMock(threshold=0.5), MagicMock()
    svc = JarvisService(hub, brain, spotify, config or Config(), tmp_path / "config.toml", assistant=assistant,
                        speaker=speaker, wake=wake, **kw)
    return svc, hub, brain, spotify, speaker, wake, assistant


def test_typed_question_answers_as_text_only(tmp_path):
    svc, hub, _, spotify, speaker, _, assistant = make(tmp_path)
    assistant.state = "idle"
    svc.ask("what's 2+2")
    assert hub.done.wait(2)
    assert ("user", "what's 2+2", "typed") in hub.calls
    assert hub.calls[-2][:2] == ("reply", "Four, sir.") and hub.calls[-2][3] is True
    assert hub.calls[-1] == ("state", "idle") and ("state", "thinking") in hub.calls
    speaker.speak.assert_not_called()
    spotify.duck.assert_not_called()
    assert assistant.state == "idle"


def test_new_chat_typed_switches_and_nothing_is_logged_or_answered(tmp_path):
    from jarvis.chats import Chats
    chats = Chats(tmp_path)
    svc, hub, brain, _, _, _, assistant = make(tmp_path, chats=chats)
    assistant.state = "idle"
    chats.before_user("hello")
    first = chats.current().id
    svc.ask("new chat")
    for _ in range(100):
        if chats.current().id != first:
            break
        time.sleep(0.02)
    time.sleep(0.1)
    assert chats.current().id != first and not chats.current().saved
    assert not hasattr(brain, "asked") and not [c for c in hub.calls if c[0] in ("user", "reply")]


def test_a_typed_question_three_hours_later_goes_into_a_new_chat(tmp_path):
    from jarvis.chats import QUIET_NEW_CHAT_S, Chats
    now = [1_800_000_000.0]
    chats = Chats(tmp_path, clock=lambda: now[0])
    svc, hub, brain, _, _, _, assistant = make(tmp_path, chats=chats)
    assistant.state = "idle"
    chats.before_user("one")
    chats.add_exchange(chats.current().id, "one", "1.")
    first = chats.current().id
    now[0] += QUIET_NEW_CHAT_S + 5
    svc.ask("two")
    assert hub.done.wait(2)
    assert chats.current().id != first


def test_new_general_log_starts_a_general_chat_when_a_project_chat_is_open(tmp_path):
    from jarvis.chats import Chats
    store = Projects(tmp_path)
    store.open("boat")
    chats = Chats(tmp_path, projects=store)
    chats.start_new("boat")
    svc, *_ = make(tmp_path, chats=chats, projects=store)
    path = svc.new_general_log()
    assert chats.current().project is None and path == chats.history_path(chats.current().id)


def test_typed_silent_music_shows_what_it_did(tmp_path):
    brain = Brain(reply=())
    brain.last_silent_text = "Paused"
    svc, hub, *_ = make(tmp_path, brain=brain)
    svc.ask("pause")
    assert hub.done.wait(2)
    assert [c for c in hub.calls if c[0] == "reply"][-1][1] == "Paused"


def test_typed_error_gives_apology(tmp_path):
    svc, hub, *_ = make(tmp_path, brain=Brain(exc=RuntimeError("boom")))
    svc.ask("x")
    assert hub.done.wait(2)
    assert [c for c in hub.calls if c[0] == "reply"][-1][1] == "Sorry sir, something went wrong."


def test_blank_typed_ignored(tmp_path):
    svc, hub, *_ = make(tmp_path)
    svc.ask("   ")
    time.sleep(0.1)
    assert hub.calls == []


def test_typed_picture_reaches_the_brain(tmp_path):
    svc, hub, brain, *_ = make(tmp_path)
    pic = object()
    svc.ask("what plant is this?", picture=pic)
    assert hub.done.wait(2)
    assert brain.asked == ("what plant is this?", pic)
    assert ("user", "what plant is this?", "typed", "picture") in hub.calls


def test_picture_with_blank_text_is_asked(tmp_path):
    svc, hub, brain, *_ = make(tmp_path)
    pic = object()
    svc.ask("  ", picture=pic)
    assert hub.done.wait(2)
    assert brain.asked == ("", pic)  # the brain asks "What's in this picture?" itself
    assert ("user", "What's in this picture?", "typed", "picture") in hub.calls


def test_update_settings_applies_live_and_saves(tmp_path):
    svc, hub, brain, _, speaker, wake, assistant = make(tmp_path)
    out = svc.update_settings({"wake_threshold": 0.7, "tts_voice": "bm_george", "home_city": "Tallinn"})
    assert wake.threshold == 0.7
    assert speaker.set_voice.call_args.args == ("bm_george",)
    assert brain.config.home_city == "Tallinn" and brain.ctx.config.home_city == "Tallinn"
    assert not brain.reset.called and assistant.config.home_city == "Tallinn"  # the brain resets itself
    assert load_config(tmp_path / "config.toml").wake_threshold == 0.7
    assert out["home_city"] == "Tallinn" and hub.events[-1]["type"] == "settings"


def test_bad_setting_changes_nothing(tmp_path):
    svc, _, brain, _, speaker, wake, _ = make(tmp_path)
    with pytest.raises(ValueError):
        svc.update_settings({"wake_threshold": 5})
    assert not (tmp_path / "config.toml").exists() and wake.threshold == 0.5
    speaker.set_voice.assert_not_called()


def test_settings_lists_british_voices(tmp_path):
    svc, *_ = make(tmp_path)
    s = svc.settings()
    assert s["voices"][0] == "bm_daniel" and all(v[:2] in ("bm", "bf") for v in VOICES)
    assert s["tts_voice"] == "bm_daniel" and "model_default" not in s


def test_unknown_spotify_action_rejected(tmp_path):
    svc, *_ = make(tmp_path)
    with pytest.raises(ValueError):
        svc.spotify_action("launch")


def test_spotify_action_then_refresh(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = {"title": "x"}
    svc.spotify_action("next")
    spotify.next.assert_called_once()
    assert hub.events[-1] == {"type": "nowplaying", "track": {"title": "x"}}


def test_could_not_find_out_publishes_nothing(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = UNKNOWN
    svc.refresh_now_playing()
    assert hub.events == []  # the page keeps showing the last track


def test_nothing_playing_still_publishes_none(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = None
    svc.refresh_now_playing()
    assert hub.events == [{"type": "nowplaying", "track": None}]


def test_long_unreachable_spotify_finally_clears_the_bar_once(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = UNKNOWN
    for _ in range(UNKNOWN_LIMIT - 1):
        svc.refresh_now_playing()
    assert hub.events == []
    svc.refresh_now_playing()
    svc.refresh_now_playing()
    assert hub.events == [{"type": "nowplaying", "track": None}]


def test_two_refreshes_at_the_edge_clear_the_bar_exactly_once(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    for _ in range(UNKNOWN_LIMIT - 1):
        spotify.now_playing_info.return_value = UNKNOWN
        svc.refresh_now_playing()
    barrier = threading.Barrier(2)

    def answer():  # both callers are inside the Spotify call at the same time, then both get "unknown"
        barrier.wait(5)
        return UNKNOWN
    spotify.now_playing_info.side_effect = answer
    threads = [threading.Thread(target=svc.refresh_now_playing) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert hub.events == [{"type": "nowplaying", "track": None}]


def test_a_count_that_skipped_past_the_limit_still_clears_the_bar(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = UNKNOWN
    svc._unknown_run = UNKNOWN_LIMIT  # an interleaved pair of calls once stepped over the exact limit
    svc.refresh_now_playing()
    svc.refresh_now_playing()
    assert hub.events == [{"type": "nowplaying", "track": None}]


def test_a_good_answer_restarts_the_unreachable_count(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path)
    spotify.now_playing_info.return_value = UNKNOWN
    for _ in range(UNKNOWN_LIMIT - 1):
        svc.refresh_now_playing()
    spotify.now_playing_info.return_value = {"title": "x"}
    svc.refresh_now_playing()
    spotify.now_playing_info.return_value = UNKNOWN
    for _ in range(UNKNOWN_LIMIT - 1):
        svc.refresh_now_playing()
    assert hub.events == [{"type": "nowplaying", "track": {"title": "x"}}]


def test_volume_goes_through_controller(tmp_path):
    svc, _, _, spotify, *_ = make(tmp_path)
    svc.set_volume(40)
    spotify.volume.assert_called_once_with(level=40)


def test_preview_voice(tmp_path):
    svc, _, _, _, speaker, _, _ = make(tmp_path)
    with pytest.raises(ValueError):
        svc.preview_voice("am_adam")
    svc.preview_voice("bf_emma")
    for _ in range(100):
        if speaker.set_voice.call_count >= 2:
            break
        time.sleep(0.01)
    assert [c.args[0] for c in speaker.set_voice.call_args_list] == ["bf_emma", "bm_daniel"]
    assert speaker.speak.call_args.args[0] == ["At your service, sir."]


def test_polls_only_while_clients_connected(tmp_path):
    svc, hub, _, spotify, *_ = make(tmp_path, poll_s=0.02)
    spotify.now_playing_info.return_value = None
    svc.start_polling()
    time.sleep(0.1)
    assert spotify.now_playing_info.call_count == 0
    svc.client_connected()
    time.sleep(0.1)
    assert spotify.now_playing_info.call_count >= 2
    svc.client_disconnected()
    svc.stop_polling()


# --- switching brains -----------------------------------------------------------------------
def test_settings_include_brain_and_installed_models(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = ["qwen3:14b", "mistral-small:24b"]
    s = make(tmp_path, ollama=ollama)[0].settings()
    assert (s["brain_mode"], s["local_model"]) == ("api", "qwen3:14b")
    assert s["local_models"] == ["qwen3:14b", "mistral-small:24b"]
    assert make(tmp_path)[0].settings()["local_models"] == []


def test_switch_to_local(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = []
    svc, hub, brain, _, _, _, assistant = make(tmp_path, ollama=ollama)
    assert svc.switch_brain("local") == "Local mode, sir."
    assert load_config(tmp_path / "config.toml").brain_mode == "local"
    assert brain.config.brain_mode == "local" and brain.ctx.config.brain_mode == "local"
    assert assistant.config.brain_mode == "local"
    assert hub.events[-1]["type"] == "settings" and hub.events[-1]["brain_mode"] == "local"
    ollama.ensure.assert_called_once_with("qwen3:14b")
    ollama.release.assert_not_called()
    brain.reset.assert_not_called()


def test_switch_back_to_api_unloads(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = []
    svc, *_ = make(tmp_path, ollama=ollama, config=Config(brain_mode="local"))
    assert svc.switch_brain("api") == "Back on Claude, sir."
    ollama.release.assert_called_once_with()
    ollama.ensure.assert_not_called()
    assert load_config(tmp_path / "config.toml").brain_mode == "api"


def test_already_local_reloads_quietly(tmp_path):
    ollama = MagicMock()
    svc, hub, *_ = make(tmp_path, ollama=ollama, config=Config(brain_mode="local"))
    assert svc.switch_brain("local") == "Already in local mode, sir."
    ollama.ensure.assert_called_once_with("qwen3:14b")
    assert hub.events == [] and not (tmp_path / "config.toml").exists()


def test_already_on_claude(tmp_path):
    ollama = MagicMock()
    svc, hub, *_ = make(tmp_path, ollama=ollama)
    assert svc.switch_brain("api") == "Already on Claude, sir."
    assert ollama.method_calls == [] and hub.events == []


def test_changing_local_model_while_local_swaps_models(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = []
    svc, *_ = make(tmp_path, ollama=ollama, config=Config(brain_mode="local"))
    svc.update_settings({"local_model": "mistral-small:24b"})
    assert ollama.method_calls[:2] == [call.release("qwen3:14b"), call.ensure("mistral-small:24b")]


def test_changing_local_model_on_claude_loads_nothing(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = []
    svc, *_ = make(tmp_path, ollama=ollama)
    svc.update_settings({"local_model": "mistral-small:24b"})
    ollama.ensure.assert_not_called()
    ollama.release.assert_not_called()


def test_drawer_brain_switch_uses_same_path(tmp_path):
    ollama = MagicMock()
    ollama.installed.return_value = []
    svc, hub, *_ = make(tmp_path, ollama=ollama)
    out = svc.update_settings({"brain_mode": "local", "local_model": "mistral-small:24b"})
    ollama.ensure.assert_called_once_with("mistral-small:24b")
    assert out["brain_mode"] == "local" and hub.events[-1]["brain_mode"] == "local"


# --- timers and reminders ----------------------------------------------------------------------
from jarvis.reminders import Reminders  # noqa: E402


def test_reminder_changes_reach_every_page_and_can_be_cancelled(tmp_path):
    r = Reminders(tmp_path / "r.json", clock=lambda: 1000.0)
    svc, hub, *_ = make(tmp_path, reminders=r)
    t = r.add_timer(60, "tea")
    assert hub.events[-1] == {"type": "reminders", "now": 1000.0, "items": [t.to_dict()]}
    assert svc.reminders() == {"now": 1000.0, "items": [t.to_dict()]}
    svc.cancel_reminder(t.id)
    assert r.items() == [] and hub.events[-1]["items"] == []
    with pytest.raises(ValueError, match="already gone"):
        svc.cancel_reminder(t.id)


def test_without_reminders(tmp_path):
    svc, *_ = make(tmp_path)
    assert svc.reminders()["items"] == []
    with pytest.raises(ValueError, match="already gone"):
        svc.cancel_reminder("abc")


# --- memory ------------------------------------------------------------------------------------
from jarvis.memory import Memory  # noqa: E402


def test_memory_changes_reach_every_page_and_can_be_forgotten(tmp_path):
    m = Memory(tmp_path / "m.json", clock=lambda: 1000.0)
    svc, hub, *_ = make(tmp_path, memory=m)
    fact = m.add("my sister is called Anna")
    assert hub.events[-1] == {"type": "memories", "items": [fact.to_dict()]}
    assert svc.memories() == {"items": [fact.to_dict()]}
    svc.forget_memory(fact.id)
    assert m.items() == [] and hub.events[-1] == {"type": "memories", "items": []}
    with pytest.raises(ValueError, match="already gone"):
        svc.forget_memory(fact.id)
    m.add("I take my coffee black")
    svc.clear_memories()
    assert m.items() == [] and hub.events[-1]["items"] == []


def test_without_memory(tmp_path):
    svc, *_ = make(tmp_path)
    assert svc.memories() == {"items": []}
    with pytest.raises(ValueError, match="already gone"):
        svc.forget_memory("abc")
    svc.clear_memories()  # nothing to do


def test_show_window_uses_what_the_assistant_was_given(tmp_path):
    svc, *_, assistant = make(tmp_path)
    shown = []
    assistant.show_ui = lambda: shown.append(True)
    assert svc.show_window() is True and shown == [True]


def test_show_window_without_a_window_is_false(tmp_path):
    svc, *_, assistant = make(tmp_path)
    assistant.show_ui = None
    assert svc.show_window() is False


# --- the llama.cpp engine ---------------------------------------------------------------------
def test_llama_engine_lists_its_label_and_follows_the_brain_switches(tmp_path):
    import httpx
    from jarvis.llama import LlamaServer
    up = httpx.MockTransport(lambda request: httpx.Response(200, json={"status": "ok"}))
    engine = LlamaServer(r"C:\llama\llama-server.exe", "-c 32768", "http://127.0.0.1:8081", "qwen3:14b",
                         http=httpx.Client(base_url="http://127.0.0.1:8081", transport=up), popen=MagicMock(),
                         inline=True)
    svc, *_ = make(tmp_path, ollama=engine)
    assert svc.settings()["local_models"] == ["qwen3:14b"]
    assert svc.switch_brain("local") == "Local mode, sir."
    assert svc.update_settings({"local_model": "other:1b"})["local_models"] == ["qwen3:14b"]  # a label only
    assert svc.switch_brain("api") == "Back on Claude, sir."
    engine._popen.assert_not_called()  # one answering on the port was never Jarvis's to start or stop


def test_temporary_switch_changes_the_brain_but_not_config_toml(tmp_path):
    ollama = MagicMock()
    (tmp_path / "config.toml").write_text('brain_mode = "local"\n', encoding="utf-8")
    svc, *_ = make(tmp_path, config=Config(brain_mode="local"), ollama=ollama)
    svc.switch_brain("api", temporary=True)
    assert svc.config.brain_mode == "api"
    assert 'brain_mode = "local"' in (tmp_path / "config.toml").read_text(encoding="utf-8")
    ollama.release.assert_called_once()
    svc.switch_brain("local", temporary=True)
    assert svc.config.brain_mode == "local"
    ollama.ensure.assert_called_once()


def test_an_owner_switch_tells_game_mode_but_a_temporary_one_does_not(tmp_path):
    svc, *_ = make(tmp_path, config=Config(brain_mode="local"), ollama=MagicMock())
    heard = []
    svc.on_owner_switch = lambda: heard.append(1)
    svc.switch_brain("api", temporary=True)
    assert heard == []
    svc.switch_brain("api")  # already Claude: still the owner's word
    svc.update_settings({"brain_mode": "local"})
    assert heard == [1, 1]
    svc.update_settings({"units": "imperial"})
    assert heard == [1, 1]


# --- the speech model follows the brain: processor while the local model fills the graphics card ---
def test_speech_model_moves_with_every_brain_change(tmp_path):
    cfg = Config(stt_device="cuda", stt_device_local="cpu")
    svc, _, _, _, _, _, assistant = make(tmp_path, config=cfg)
    svc.switch_brain("local")
    assistant.transcriber.move_to.assert_called_with("cpu", model="small.en")
    svc.switch_brain("api")
    assistant.transcriber.move_to.assert_called_with("cuda", model="small.en")
    assert assistant.transcriber.move_to.call_count == 2


def test_local_mode_gets_its_own_speech_model(tmp_path):
    cfg = Config(stt_model="large-v3-turbo", stt_model_local="medium.en", stt_device="cuda", stt_device_local="cpu")
    svc, _, _, _, _, _, assistant = make(tmp_path, config=cfg)
    svc.switch_brain("local")
    assistant.transcriber.move_to.assert_called_with("cpu", model="medium.en")
    svc.switch_brain("api")
    assistant.transcriber.move_to.assert_called_with("cuda", model="large-v3-turbo")


def test_a_model_change_alone_is_ordered_before_the_engine_loads(tmp_path):
    events = []
    cfg = Config(stt_model="large-v3-turbo", stt_model_local="medium.en", stt_device="cpu")
    svc, _, _, _, _, _, assistant = make(tmp_path, config=cfg, ollama=OrderEngine(events))
    assistant.transcriber = OrderTranscriber(events)
    svc.switch_brain("local")
    svc.wait_idle(5)
    assert events == [("move", "cpu", "medium.en"), ("moved",), ("ensure", "qwen3:14b")]


def test_a_temporary_switch_to_claude_keeps_whisper_off_the_card_while_a_game_runs(tmp_path):
    svc, events = _ordered(tmp_path, "local")
    svc.switch_brain("api", temporary=True)
    svc.wait_idle(5)
    assert ("move", "cuda", "small.en") not in events and svc.config.brain_mode == "api"
    svc.switch_brain("local", temporary=True)  # the game is over: nothing needs moving
    svc.wait_idle(5)
    assert ("move", "cuda", "small.en") not in events and events[-1] == ("ensure", "qwen3:14b")


def test_a_temporary_switch_without_an_engine_keeps_whisper_put_too(tmp_path):
    cfg = Config(stt_device="cuda", stt_device_local="cpu", brain_mode="local")
    svc, _, _, _, _, _, assistant = make(tmp_path, config=cfg)
    svc.switch_brain("api", temporary=True)
    assert all(c.args == ("cpu",) and c.kwargs == {"model": "small.en"} for c in assistant.transcriber.move_to.call_args_list)


def test_an_owner_switch_to_claude_during_a_game_moves_whisper_back(tmp_path):
    svc, events = _ordered(tmp_path, "local")
    svc.switch_brain("api", temporary=True)
    svc.update_settings({"brain_mode": "api"})  # same mode, but now it is the owner's word
    svc.wait_idle(5)
    assert events[-1] == ("move", "cuda", "small.en")


def test_speech_model_stays_put_when_no_local_device_is_set(tmp_path):
    svc, _, _, _, _, _, assistant = make(tmp_path, config=Config(stt_device="cuda"))
    svc.switch_brain("local")
    assistant.transcriber.move_to.assert_called_with("cuda", model="small.en")  # same device: Transcriber does nothing


# --- the speech model and the local engine never compete for graphics memory ---------------------
class OrderEngine:
    """Records what the service asks of the local engine, and in what order relative to the speech model."""

    def __init__(self, events):
        self.events = events

    def installed(self):
        return []

    def ensure(self, model):
        self.events.append(("ensure", model))

    def release(self, model=None):
        self.events.append(("release", model))

    def wait_idle(self, timeout=None):
        self.events.append(("released",))


class OrderTranscriber:
    def __init__(self, events, gate=None):
        self.events, self.gate = events, gate

    def move_to(self, device, model=None):
        self.events.append(("move", device, model))

    def wait_moved(self, timeout=None):
        if self.gate is not None:
            self.gate.wait(5)
        self.events.append(("moved",))


def _ordered(tmp_path, mode, gate=None):
    events = []
    cfg = Config(stt_device="cuda", stt_device_local="cpu", brain_mode=mode)
    svc, _, _, _, _, _, assistant = make(tmp_path, config=cfg, ollama=OrderEngine(events))
    assistant.transcriber = OrderTranscriber(events, gate)
    return svc, events


def test_entering_local_moves_whisper_off_the_card_before_the_engine_loads(tmp_path):
    gate = threading.Event()
    svc, events = _ordered(tmp_path, "api", gate)
    svc.switch_brain("local")  # returns at once: the move and the engine start happen in the background
    assert ("ensure", "qwen3:14b") not in events
    gate.set()
    svc.wait_idle(5)
    assert events == [("move", "cpu", "small.en"), ("moved",), ("ensure", "qwen3:14b")]


def test_leaving_local_stops_the_engine_before_whisper_goes_back_on_the_card(tmp_path):
    svc, events = _ordered(tmp_path, "local")
    svc.switch_brain("api")
    svc.wait_idle(5)
    assert events == [("release", None), ("released",), ("move", "cuda", "small.en")]


def test_quick_back_and_forth_keeps_the_order(tmp_path):
    svc, events = _ordered(tmp_path, "api")
    svc.switch_brain("local")
    svc.switch_brain("api")
    svc.wait_idle(5)
    assert events == [("move", "cpu", "small.en"), ("moved",), ("ensure", "qwen3:14b"),
                      ("release", None), ("released",), ("move", "cuda", "small.en")]


def test_back_to_claude_during_a_game_is_saved_as_the_owners_choice(tmp_path):
    (tmp_path / "config.toml").write_text('brain_mode = "local"\n', encoding="utf-8")
    svc, *_ = make(tmp_path, config=Config(brain_mode="local"), ollama=MagicMock())
    svc.switch_brain("api", temporary=True)  # game mode
    assert 'brain_mode = "local"' in (tmp_path / "config.toml").read_text(encoding="utf-8")
    assert svc.switch_brain("api") == "Back on Claude, sir."  # the owner says it: a restart must keep it
    assert 'brain_mode = "api"' in (tmp_path / "config.toml").read_text(encoding="utf-8")


def test_already_on_claude_without_a_game_still_saves_nothing(tmp_path):
    svc, *_ = make(tmp_path, ollama=MagicMock())
    assert svc.switch_brain("api") == "Already on Claude, sir."
    assert not (tmp_path / "config.toml").exists()


def test_game_mode_returning_to_local_forgets_the_override(tmp_path):
    svc, *_ = make(tmp_path, config=Config(brain_mode="local"), ollama=MagicMock())
    svc.switch_brain("api", temporary=True)
    svc.switch_brain("local", temporary=True)
    assert svc.switch_brain("api") == "Back on Claude, sir."  # a real switch now


def test_settings_carry_the_version(tmp_path):
    import jarvis
    assert make(tmp_path)[0].settings()["version"] == jarvis.__version__


def test_projects_are_published_on_every_change(tmp_path):
    store, hub = Projects(tmp_path), MagicMock()
    svc = JarvisService(hub, None, None, Config(data_dir=tmp_path), tmp_path / "config.toml", projects=store)
    assert svc.projects() == {"open": None, "items": []}
    store.open("boat")
    hub.publish.assert_called_with({"type": "projects", **svc.projects()})


def test_open_and_close_go_to_the_project_tools(tmp_path):
    tools = MagicMock(); tools.open.return_value = "Opened the project boat, sir."
    svc = JarvisService(MagicMock(), None, None, Config(data_dir=tmp_path), tmp_path / "config.toml",
                        project_tools=tools)
    assert svc.open_project("boat") == "Opened the project boat, sir."
    tools.open.assert_called_once_with("boat")
    svc.close_project(); tools.close.assert_called_once_with()


def test_open_project_without_projects(tmp_path):
    svc = JarvisService(MagicMock(), None, None, Config(data_dir=tmp_path), tmp_path / "config.toml")
    with pytest.raises(ValueError, match="Projects aren't available right now."):
        svc.open_project("boat")


# --- asking while Jarvis is still starting: the brain is built after the window is up ----------------------------

def starting(tmp_path, **kw):
    hub = RecHub()
    assistant = MagicMock(state="idle")
    svc = JarvisService(hub, None, None, Config(), tmp_path / "config.toml", assistant=assistant, starting=True, **kw)
    return svc, hub


def test_a_typed_question_before_the_brain_exists_gets_a_plain_sentence(tmp_path):
    from jarvis.web.service import STILL_STARTING
    svc, hub = starting(tmp_path)
    svc.ask("what's 2+2")
    assert hub.done.wait(2)
    assert ("user", "what's 2+2", "typed") in hub.calls
    assert ("reply", STILL_STARTING, [], True) in hub.calls
    assert "start" in STILL_STARTING.lower() and hub.calls[-1] == ("state", "idle")


def test_a_typed_picture_before_the_brain_exists_gets_the_same_sentence(tmp_path):
    from jarvis.web.service import STILL_STARTING
    svc, hub = starting(tmp_path)
    svc.ask("", picture=object())
    assert hub.done.wait(2)
    assert ("reply", STILL_STARTING, [], True) in hub.calls


def test_spotify_buttons_before_the_brain_exists_say_it_is_starting(tmp_path):
    from jarvis.web.service import STILL_STARTING
    svc, _ = starting(tmp_path)
    with pytest.raises(ValueError, match=STILL_STARTING):
        svc.spotify_action("pause")
    with pytest.raises(ValueError, match=STILL_STARTING):
        svc.set_volume(30)


def test_settings_saved_while_starting_do_not_need_a_brain(tmp_path):
    svc, hub = starting(tmp_path)
    svc.update_settings({"tts_voice": "bm_george"})
    assert svc.config.tts_voice == "bm_george"


def test_once_the_brain_is_attached_questions_are_answered_and_the_wiring_is_done(tmp_path):
    svc, hub = starting(tmp_path)
    brain, spotify = Brain(), MagicMock()
    brain.ollama, brain.on_switch = MagicMock(), None
    brain.ctx = MagicMock(config=brain.config, reminders=MagicMock(), memory=MagicMock())
    svc.attach(brain, spotify)
    assert svc.brain is brain and svc.spotify is spotify and svc.ollama is brain.ollama
    assert brain.on_switch == svc.switch_brain
    brain.ctx.reminders.add_listener.assert_called_once()
    brain.ctx.memory.add_listener.assert_called_once()
    svc.ask("what's 2+2")
    assert hub.done.wait(2)
    assert ("reply", "Four, sir.", [], True) in hub.calls
    svc.spotify_action("pause")
    spotify.pause.assert_called_once()


def test_the_brain_attached_late_gets_the_settings_changed_meanwhile(tmp_path):
    svc, _ = starting(tmp_path)
    svc.update_settings({"tts_voice": "bm_george"})
    brain = Brain()
    brain.ollama, brain.on_switch = None, None
    brain.ctx = MagicMock(reminders=None, memory=None)
    svc.attach(brain, None)
    assert brain.config is svc.config and brain.ctx.config is svc.config


# --- projects while Jarvis is still starting -----------------------------------------------------------------------

def test_the_open_project_is_shown_while_starting_and_open_close_say_it_is_starting(tmp_path):
    from jarvis.web.service import STILL_STARTING
    store = Projects(tmp_path); store.open("boat")
    svc, hub = starting(tmp_path, projects=store)
    assert svc.projects()["open"] == "boat"
    with pytest.raises(ValueError, match=STILL_STARTING):
        svc.open_project("gearbox")
    with pytest.raises(ValueError, match=STILL_STARTING):
        svc.close_project()
    assert store.current() == "boat"


def test_attach_hands_over_the_project_tools_without_a_second_listener(tmp_path):
    from jarvis.tools.projects import ProjectTools
    store = Projects(tmp_path)
    svc, hub = starting(tmp_path, projects=store)
    brain = Brain()
    brain.ollama, brain.on_switch = None, None
    brain.ctx = MagicMock(reminders=None, memory=None, projects=store, project_tools=ProjectTools(store))
    svc.attach(brain, None)
    assert svc.project_tools is brain.ctx.project_tools
    store.open("boat"); store.close(); hub.events.clear()
    assert svc.open_project("boat") == "Opened the project boat, sir."
    assert [e for e in hub.events if e["type"] == "projects"] == [{"type": "projects", **svc.projects()}]


def test_attach_takes_the_store_from_the_brain_when_the_service_had_none(tmp_path):
    from jarvis.tools.projects import ProjectTools
    store = Projects(tmp_path)
    svc, hub = starting(tmp_path)
    brain = Brain()
    brain.ollama, brain.on_switch = None, None
    brain.ctx = MagicMock(reminders=None, memory=None, projects=store, project_tools=ProjectTools(store))
    svc.attach(brain, None)
    assert svc.project_store is store
    store.open("boat"); store.close()
    svc.open_project("boat")
    assert svc.projects()["open"] == "boat"


def test_a_project_picked_on_the_page_leaves_a_reply_in_progress_where_it_was_asked(tmp_path):
    from jarvis.tools.projects import ProjectTools
    from fakes import follow_projects
    from jarvis.web.hub import Hub
    store = Projects(tmp_path)
    store.open("boat"); store.open("gearbox")
    hub = Hub(store.history_path("gearbox"), project="gearbox")
    follow_projects(hub, store, tmp_path / "history.jsonl")
    svc = JarvisService(hub, None, None, Config(data_dir=tmp_path), tmp_path / "config.toml", projects=store,
                        project_tools=ProjectTools(store))
    hub.user("how fast does it turn", "typed")
    rid = hub.reply("About", [], done=False)
    svc.open_project("boat")  # a click on the list, while Jarvis is still answering
    assert hub.project == "boat" and hub.history() == []
    hub.reply("About ten turns a second, sir.", [], done=True, reply_id=rid)
    assert hub.history() == []
    assert [e["text"] for e in Hub(store.history_path("gearbox")).history()] == [
        "how fast does it turn", "About ten turns a second, sir."]


def test_attach_shows_what_the_brain_brought_to_pages_already_open(tmp_path):
    store = Projects(tmp_path)
    svc, hub = starting(tmp_path)  # no store of its own: it comes with the brain
    brain = Brain()
    brain.ollama, brain.on_switch = MagicMock(), None
    brain.ollama.installed.return_value = ["qwen3:14b"]
    brain.ctx = MagicMock(reminders=MagicMock(), memory=MagicMock(), projects=store, project_tools=None)
    brain.ctx.reminders.snapshot.return_value = {"now": 1.0, "items": [{"id": "r1"}]}
    brain.ctx.memory.snapshot.return_value = {"items": [{"id": "m1"}]}
    store.open("boat")
    hub.events.clear()
    svc.attach(brain, None)
    by_type = {e["type"]: e for e in hub.events}
    assert by_type["reminders"]["items"] == [{"id": "r1"}]
    assert by_type["memories"]["items"] == [{"id": "m1"}]
    assert by_type["settings"]["local_models"] == ["qwen3:14b"]
    assert by_type["projects"]["open"] == "boat"


def _late_brain(engine):
    brain = Brain()
    brain.ollama, brain.on_switch = engine, None
    brain.ctx = MagicMock(reminders=None, memory=None)
    return brain


def test_going_local_before_the_brain_exists_loads_the_model_when_it_arrives(tmp_path):
    svc, _ = starting(tmp_path)
    svc.update_settings({"brain_mode": "local"})  # before attach: no engine to tell yet
    engine = MagicMock(); engine.installed.return_value = []
    brain = _late_brain(engine)
    svc.attach(brain, None, built_with=Config())  # the brain was built while the mode was still Claude
    svc.wait_idle(5)
    engine.ensure.assert_called_once_with("qwen3:14b")
    engine.release.assert_not_called()
    assert brain.config.brain_mode == "local"


def test_going_back_to_claude_before_the_brain_exists_stops_the_engine_it_started(tmp_path):
    cfg = Config(brain_mode="local")
    hub = RecHub()
    svc = JarvisService(hub, None, None, cfg, tmp_path / "config.toml", assistant=MagicMock(state="idle"),
                        starting=True)
    svc.update_settings({"brain_mode": "api"})
    engine = MagicMock(); engine.installed.return_value = []
    svc.attach(_late_brain(engine), None, built_with=cfg)  # built local: build_brain started the model
    svc.wait_idle(5)
    engine.release.assert_called_once_with()
    engine.ensure.assert_not_called()


def test_a_brain_built_with_the_current_settings_is_left_alone(tmp_path):
    svc, _ = starting(tmp_path)
    svc.update_settings({"brain_mode": "local"})
    engine = MagicMock(); engine.installed.return_value = []
    svc.attach(_late_brain(engine), None, built_with=svc.config)
    svc.wait_idle(5)
    engine.ensure.assert_not_called()
    engine.release.assert_not_called()


def test_the_page_cannot_make_a_project_it_can_only_open_one_that_exists(tmp_path):
    from jarvis.tools.projects import ProjectTools
    from jarvis.web.service import NoSuchProject
    store = Projects(tmp_path)
    svc, hub = starting(tmp_path, projects=store)
    svc.project_tools = ProjectTools(store); svc.starting = False
    store.open("boat")
    store.close()
    shutil.rmtree(store.folder("boat"))  # its folder is gone, though the page still lists it
    hub.events.clear()
    with pytest.raises(NoSuchProject, match="There is no project called boat any more, sir."):
        svc.open_project("boat")
    assert store.names() == [] and store.current() is None  # nothing was made
    assert hub.events == [{"type": "projects", "open": None, "items": []}]  # a fresh list for the page
    with pytest.raises(ValueError) as bad:
        svc.open_project("no/such\\name")  # a bad name is still the 400 it was
    assert not isinstance(bad.value, NoSuchProject)


def test_a_brain_that_could_not_be_built_is_not_still_starting(tmp_path):
    from jarvis.web.service import STILL_STARTING
    svc, hub = starting(tmp_path, projects=Projects(tmp_path))
    sentence = "Jarvis couldn't load his brain, so he can't hear you yet. The details are in jarvis.log."
    svc.fail(sentence)
    assert svc.starting is False
    svc.ask("what's 2+2")
    assert hub.done.wait(2)
    assert ("reply", sentence, [], True) in hub.calls and ("reply", STILL_STARTING, [], True) not in hub.calls
    for act in (lambda: svc.spotify_action("pause"), lambda: svc.set_volume(30), lambda: svc.open_project("boat"),
                svc.close_project):
        with pytest.raises(ValueError, match="couldn't load his brain"):
            act()


# --- Claude usage ---------------------------------------------------------------------------------------------

def _usage_brain(tmp_path):
    from datetime import date

    from jarvis.usage import Usage
    brain = Brain()
    brain.ollama, brain.on_switch = None, None
    brain.ctx = MagicMock(reminders=None, memory=None, projects=None, project_tools=None)
    brain.usage = Usage(tmp_path / "usage.json", today=lambda: date(2026, 12, 13))
    return brain


def test_usage_is_empty_before_the_brain(tmp_path):
    svc, hub = starting(tmp_path)
    assert svc.usage() == {"lines": [], "note": ""}
    assert [e for e in hub.events if e["type"] == "usage"] == []


def test_attach_publishes_the_brains_usage(tmp_path):
    svc, hub = starting(tmp_path)
    brain = _usage_brain(tmp_path)
    svc.attach(brain, None)
    events = [e for e in hub.events if e["type"] == "usage"]
    assert len(events) == 1 and events[0]["lines"][0].startswith("Today:")
    assert svc.usage() == brain.usage.summary()


def test_a_recorded_request_is_published_live(tmp_path):
    from types import SimpleNamespace as NS

    from jarvis.usage import record_message
    svc, hub = starting(tmp_path)
    brain = _usage_brain(tmp_path)
    svc.attach(brain, None)
    record_message(brain.usage, "claude-haiku-5-5", NS(model="claude-haiku-5-5", usage=NS(input_tokens=10, output_tokens=5)))
    brain.usage.flush()  # published from the store's own thread
    newest = [e for e in hub.events if e["type"] == "usage"][-1]
    assert "(1 request)" in newest["lines"][0]


def test_a_mock_brain_has_no_usage(tmp_path):
    import json
    svc, hub = starting(tmp_path)
    brain = Brain()
    brain.ollama, brain.on_switch = None, None
    brain.usage = MagicMock()  # a MagicMock brain's attribute is a fake: only a real store counts
    svc.attach(brain, None)
    json.dumps(hub.events)
    assert svc.usage() == {"lines": [], "note": ""}
    assert [e for e in hub.events if e["type"] == "usage"] == []


def test_a_brain_given_at_the_start_shows_its_usage_too(tmp_path):
    brain = _usage_brain(tmp_path)
    svc, hub, *_ = make(tmp_path, brain=brain)
    assert svc.usage() == brain.usage.summary()


# --- the unrestricted local model -----------------------------------------------------------------
def engine(ready=True):
    e = MagicMock()
    e.installed.return_value = []
    e.can_unrestrict.return_value = ready
    return e


def test_go_unrestricted_from_claude_turns_local_mode_on_too(tmp_path):
    e = engine()
    svc, hub, brain, *_ = make(tmp_path, ollama=e)
    assert svc.switch_unrestricted(True) == "Unrestricted local mode, sir."
    saved = load_config(tmp_path / "config.toml")
    assert (saved.brain_mode, saved.unrestricted) == ("local", True)
    assert brain.config.unrestricted is True and hub.events[-1]["unrestricted"] is True
    names = [c[0] for c in e.method_calls if c[0] in ("set_unrestricted", "ensure")]
    assert names == ["set_unrestricted", "ensure"]  # the choice is known before the model loads


def test_back_to_normal_stays_local(tmp_path):
    e = engine()
    svc, *_ = make(tmp_path, ollama=e, config=Config(brain_mode="local", unrestricted=True))
    assert svc.switch_unrestricted(False) == "Back to the normal local model, sir."
    e.set_unrestricted.assert_called_once_with(False)
    e.release.assert_not_called()
    assert load_config(tmp_path / "config.toml").unrestricted is False


def test_unrestricted_when_nothing_changes(tmp_path):
    svc, *_ = make(tmp_path, ollama=engine(), config=Config(brain_mode="local", unrestricted=True))
    assert svc.switch_unrestricted(True) == "Already unrestricted, sir."
    svc, *_ = make(tmp_path, ollama=engine(), config=Config(brain_mode="local"))
    assert svc.switch_unrestricted(False) == "Already on the normal model, sir."


@pytest.mark.parametrize("e", [engine(ready=False), None])
def test_unrestricted_without_an_addon_changes_nothing(tmp_path, e):
    svc, *_ = make(tmp_path, ollama=e)
    assert "isn't set up" in svc.switch_unrestricted(True)
    with pytest.raises(ValueError, match="isn't set up"):
        svc.update_settings({"unrestricted": True})
    assert not (tmp_path / "config.toml").exists()
    assert svc.settings()["unrestricted_ready"] is False


def test_back_to_normal_reaches_the_engine_even_when_the_addon_is_gone(tmp_path):
    e = engine(ready=False)
    svc, *_ = make(tmp_path, ollama=e, config=Config(brain_mode="local", unrestricted=True))
    svc.switch_unrestricted(False)
    e.set_unrestricted.assert_called_once_with(False)


def test_the_page_switches_it_and_go_local_says_it_is_on(tmp_path):
    e = engine()
    svc, *_ = make(tmp_path, ollama=e)
    s = svc.update_settings({"unrestricted": True})
    assert (s["unrestricted"], s["unrestricted_ready"], s["brain_mode"]) == (True, True, "api")
    e.set_unrestricted.assert_called_once_with(True)
    assert svc.switch_brain("local") == "Unrestricted local mode, sir."


def test_attach_hands_over_the_switch_and_a_choice_saved_meanwhile(tmp_path):
    svc, _, brain, spotify, *_ = make(tmp_path)
    svc.config = Config(unrestricted=True)
    brain.ollama = engine()
    svc.attach(brain, spotify, built_with=Config())
    assert brain.on_unrestricted == svc.switch_unrestricted
    brain.ollama.set_unrestricted.assert_called_once_with(True)
