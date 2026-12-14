"""The hub shows the open chat's page log: never trimmed, the page gets the last 100 exchanges, follows Chats."""
import json

from jarvis.chats import Chats, from_page
from jarvis.web.hub import Hub, follow_chats


def read_lines(path):
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def texts(path):
    return [e["text"] for e in read_lines(path)] if path.exists() else []


def wired(tmp_path):
    chats = Chats(tmp_path)
    current = chats.current()
    hub = Hub(chats.history_path(current.id), chat=current.id)
    follow_chats(hub, chats)
    return chats, hub


def test_the_page_log_is_never_trimmed_and_the_page_gets_the_last_100_exchanges(tmp_path):
    hub = Hub(tmp_path / "h.jsonl", chat="c1")
    for n in range(150):
        hub.user(f"q{n}", "typed")
        hub.reply(f"a{n}", [], done=True)
    assert len(read_lines(tmp_path / "h.jsonl")) == 300 and len(hub.history()) == 200 and hub.more()
    event = hub._history_event()
    assert event["chat"] == "c1" and event["more"] is True and len(event["items"]) == 200


def test_a_reply_being_written_stays_in_its_chat_when_new_chat_is_clicked(tmp_path):
    chats, hub = wired(tmp_path)
    chats.before_user("slow question")
    hub.user("slow question", "typed")
    rid = hub.reply("Half", [], done=False)
    first = chats.current().id
    with from_page():
        chats.start_new(None)
    hub.reply("Half and done.", [], done=True, reply_id=rid)
    assert texts(chats.history_path(first)) == ["slow question", "Half and done."] and hub.history() == []


def test_a_turn_that_opens_a_chat_carries_its_question_there(tmp_path):
    chats, hub = wired(tmp_path)
    chats.before_user("open boat")
    hub.user("open boat", "voice")
    first = chats.current().id
    chats.start_new(None, by_turn=True)
    hub.reply("Opened, sir.", [], done=True)
    assert texts(chats.history_path(chats.current().id)) == ["open boat", "Opened, sir."]
    assert texts(chats.history_path(first)) == [] and chats.landed(first) == chats.current().id


def test_the_history_event_names_the_chat_its_title_and_whether_there_is_more(tmp_path):
    chats, hub = wired(tmp_path)
    hub.title_of = lambda chat_id: chats.meta(chat_id)["title"]
    new = hub._history_event()
    assert new["chat"] == chats.current().id and new["title"] == "" and new["more"] is False
    chats.before_user("my first words")
    assert hub._history_event()["title"] == "my first words"


def test_a_page_click_on_another_chat_shows_its_log(tmp_path):
    chats, hub = wired(tmp_path)
    first = chats.current().id
    chats.before_user("one")
    hub.user("one", "typed")
    hub.reply("1.", [], done=True)
    chats.start_new(None)
    assert hub.history() == [] and hub.chat == chats.current().id
    chats.open(first)
    assert [h["text"] for h in hub.history()] == ["one", "1."] and hub.chat == first
