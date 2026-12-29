"""A private chat on the page: the toggle, what the page is told, the ten minutes, and that nothing of it is written.

Every test builds the real service, hub, chat store and brain (a fake model) on `tmp_path`; "nothing written" is
checked by reading every file in that folder."""

import threading
import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from tailnet import tailnet_lookup

from fakes import FakeClient, Turn
from jarvis.brain import Brain
from jarvis.chat_passes import Passes
from jarvis.chats import PRIVATE_GONE, PRIVATE_IDLE_S, Chats
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.projects import Projects
from jarvis.reminders import Reminders
from jarvis.tools.projects import ProjectTools
from jarvis.tools.registry import ToolContext
from jarvis.web.hub import Hub, follow_chats
from jarvis.web.server import AllowedHosts, create_app
from jarvis.web.service import JarvisService

LOCAL = "http://127.0.0.1:8765"
SECRET = "zebra-umbrella-41"
ANSWER = "quokka-lantern-77"
LEAK = "osprey-kettle-93"  # a private answer's words, in the tests where an ordinary chat holds ANSWER


def everything_in(folder) -> str:
    out = []
    for path in sorted(folder.rglob("*")):
        out.append(str(path.relative_to(folder)))
        if path.is_file():
            out.append(path.read_bytes().decode("utf-8", "replace"))
    return "\n".join(out)


def files_in(folder) -> set[str]:
    return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}


class Stack:
    """Jarvis without sound or network: the real stores, hub, service, routes and brain; the model is a fake."""

    def __init__(self, tmp_path, *turns, assistant=None):
        self.data = tmp_path / "data"
        self.data.mkdir()
        self.now = [1_800_000_000.0]
        clock = lambda: self.now[0]  # noqa: E731
        self.projects = Projects(self.data)
        self.chats = Chats(self.data, clock=clock, projects=self.projects)
        current = self.chats.current()
        self.hub = Hub(self.chats.history_path(current.id), project=None, chat=current.id)
        follow_chats(self.hub, self.chats)
        self.chats.follow_projects(self.projects)
        self.model = FakeClient(*turns)
        self.config = Config(home_city="Tallinn", data_dir=self.data)
        self.memory = Memory(self.data / "memory.json")
        tools = ProjectTools(self.projects)
        ctx = ToolContext(spotify=MagicMock(), config=self.config, chats=self.chats, memory=self.memory,
                          projects=self.projects, project_tools=tools)
        self.brain = Brain(self.model, self.config, ctx, clock=lambda: 0.0, spawn=lambda job: job())
        self.service = JarvisService(self.hub, self.brain, None, self.config, tmp_path / "config.toml",
                                     chats=self.chats, assistant=assistant,
                                     reminders=Reminders(self.data / "reminders.json"), memory=self.memory,
                                     projects=self.projects, project_tools=tools,
                                     desktop=lambda: tmp_path / "Desktop", recycle=lambda path: None)
        self.passes = Passes(self.brain, self.chats, projects=self.projects, memory=self.memory, clock=clock)
        self.chats.add_listener(self.passes.on_switch)
        self.client = TestClient(create_app(self.service, self.hub, AllowedHosts(8765, lookup=tailnet_lookup())),
                                 base_url=LOCAL)
        self.got = []
        self.hub.add_client(self.got.append)

    def post(self, path, body=None):
        return self.client.post(path, json=body if body is not None else {}, headers={"origin": LOCAL})

    def last(self, kind):
        return [e for e in self.got if e["type"] == kind][-1]

    def ask(self, text, **body):
        """A typed question, waited for: the answer is finished (or the question dropped) when this returns."""
        r = self.post("/api/ask", {"text": text, **body})
        if r.status_code == 202:
            self.settle()
        return r

    def settle(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with self.service._lock:
                if not self.service._typed:
                    return
            time.sleep(0.01)
        raise AssertionError("the typed answer did not finish")

    def shown(self):
        return [e["text"] for e in self.hub.history()]


@pytest.fixture
def stack(tmp_path):
    return Stack(tmp_path, Turn([f"It is {ANSWER}, sir."]), Turn(["Second answer, sir."]), Turn(["Third, sir."]))


def test_the_toggle_starts_a_private_chat_and_the_page_is_told(stack):
    r = stack.post("/api/chats/private", {"on": True})
    assert r.status_code == 200 and r.json()["private"] is True
    current = stack.chats.current()
    assert current.private and r.json()["id"] == current.id
    history = stack.last("history")
    assert history["private"] is True and history["chat"] == current.id and history["items"] == []
    told = stack.last("private")
    assert told["on"] is True and told["chat"] == current.id and told["left"] == PRIVATE_IDLE_S
    assert stack.last("chats")["items"] == []  # it is never on the chat list


def test_what_is_said_in_a_private_chat_is_shown_and_never_written(stack):
    before = files_in(stack.data)
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    assert stack.ask(f"my code is {SECRET}", private=private).status_code == 202
    assert stack.shown() == [f"my code is {SECRET}", f"It is {ANSWER}, sir."]  # on the page: yes
    assert len(stack.chats.exchanges(private)) == 1
    stack.passes.catch_up()
    stack.passes.tick()
    assert stack.passes.run_pending() == 0 and len(stack.model.requests) == 1  # no memory pass read it
    text = everything_in(stack.data)
    assert SECRET not in text and ANSWER not in text and files_in(stack.data) == before
    assert stack.memory.items() == []


def test_after_ten_minutes_without_activity_it_is_gone_from_the_page_and_was_never_on_disk(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.ask(f"my code is {SECRET}", private=private)
    stack.now[0] += PRIVATE_IDLE_S - 1
    assert stack.service.check_private() is False and stack.chats.current().id == private
    stack.now[0] += 1
    stack.got.clear()
    assert stack.service.check_private() is True
    assert not stack.chats.current().private and stack.shown() == []
    history = stack.last("history")
    assert history["items"] == [] and "private" not in history and history["chat"] != private
    told = stack.last("private")
    assert told["on"] is False and told["ended"] == "expired"
    assert SECRET not in repr(stack.got) and ANSWER not in repr(stack.got)
    assert stack.chats.exchanges(private) == []
    stack.service.forgotten.wait(10)
    assert stack.brain.messages == [] and SECRET not in repr(vars(stack.brain._turn))
    assert SECRET not in everything_in(stack.data) and ANSWER not in everything_in(stack.data)
    assert stack.service.check_private() is False  # once


def test_activity_starts_the_ten_minutes_again(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.now[0] += 590
    stack.got.clear()
    assert stack.post("/api/chats/private/touch", {"id": private}).status_code == 204  # typing on the page
    assert stack.last("private")["left"] == PRIVATE_IDLE_S
    stack.now[0] += 590
    assert stack.service.check_private() is False
    stack.ask("still here", private=private)  # a question and its answer
    stack.now[0] += 599
    assert stack.service.check_private() is False and stack.chats.current().id == private
    stack.now[0] += 1
    assert stack.service.check_private() is True


def test_it_is_not_erased_in_the_middle_of_an_answer_or_while_jarvis_listens(tmp_path):
    assistant = MagicMock()
    assistant.state = "idle"
    assistant.muted = assistant.paused = False
    stack = Stack(tmp_path, assistant=assistant)
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.now[0] += PRIVATE_IDLE_S + 5
    assistant.state = "listening"  # "Hey Jarvis" was just said: what follows belongs to this chat
    assert stack.service.check_private() is False
    assistant.state = "idle"
    with stack.brain._lock:  # a turn is being answered
        assert stack.service.check_private() is False
    assert stack.chats.current().id == private
    assert stack.service.check_private() is True


def test_the_toggle_off_erases_it_at_once(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.ask(f"my code is {SECRET}", private=private)
    stack.got.clear()
    r = stack.post("/api/chats/private", {"on": False})
    assert r.status_code == 200 and r.json()["private"] is False and r.json()["id"] != private
    assert not stack.chats.current().private and stack.shown() == [] and stack.chats.exchanges(private) == []
    assert stack.last("private") == {"type": "private", "on": False, "chat": None, "left": None,
                                     "idle": PRIVATE_IDLE_S}
    assert SECRET not in everything_in(stack.data)
    assert stack.post("/api/chats/private", {"on": False}).json()["private"] is False  # off twice is still off


def test_a_question_for_a_private_chat_that_has_ended_is_refused_and_saved_nowhere(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.post("/api/chats/private", {"on": False})
    before = files_in(stack.data)
    stack.got.clear()
    r = stack.ask(SECRET, private=private)  # a page that still shows the private chat sends it
    assert r.status_code == 409 and r.json() == {"error": PRIVATE_GONE}
    assert stack.model.requests == [] and stack.shown() == [] and not stack.chats.current().saved
    assert files_in(stack.data) == before and SECRET not in everything_in(stack.data)
    assert SECRET not in repr(stack.got)


def test_a_question_overtaken_by_the_end_of_its_private_chat_is_dropped_not_saved(stack):
    """The private chat ends between the page's request being taken and the answering thread reaching it."""
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    real = stack.chats.touch_private

    def touch_then_end(chat_id):
        ok = real(chat_id)
        stack.chats.end_private()
        return ok

    stack.chats.touch_private = touch_then_end
    before = files_in(stack.data)
    assert stack.ask(SECRET, private=private).status_code == 202
    assert stack.model.requests == [] and SECRET not in everything_in(stack.data)
    assert files_in(stack.data) == before and SECRET not in stack.shown()


def test_the_brain_refuses_a_private_question_whose_chat_ended_while_it_waited(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    real = stack.brain.respond

    def late(text, **kw):
        stack.chats.end_private()  # the chat ends after the question was shown, before the brain starts
        return real(text, **kw)

    stack.brain.respond = late
    stack.ask(SECRET, private=private)
    assert stack.model.requests == [] and stack.shown() == []  # said aloud to a voice turn; a page shows nothing
    assert SECRET not in everything_in(stack.data)


def test_opening_another_chat_ends_the_private_one_and_its_unfinished_reply_goes_nowhere(stack):
    stack.ask("an ordinary chat")
    kept = stack.chats.current().id
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.chats.before_user(SECRET)
    stack.hub.user(SECRET, "typed")
    reply = stack.hub.reply(f"Half of {ANSWER}", [], done=False)
    assert stack.post("/api/chats/open", {"id": kept}).status_code == 200
    stack.hub.reply(f"All of {ANSWER}", [], done=True, reply_id=reply)  # the answer finishes after the switch
    assert not stack.chats.current().private and stack.chats.exchanges(private) == []
    assert stack.shown() == ["an ordinary chat", f"It is {ANSWER}, sir."]  # only what that chat held before
    text = everything_in(stack.data)
    assert SECRET not in text and f"Half of {ANSWER}" not in text and f"All of {ANSWER}" not in text


def test_a_reply_left_over_from_one_private_chat_never_shows_in_the_next(stack):
    stack.post("/api/chats/private", {"on": True})
    stack.hub.user(SECRET, "typed")
    reply = stack.hub.reply("Half", [], done=False)
    stack.post("/api/chats/private", {"on": False})
    stack.post("/api/chats/private", {"on": True})
    stack.hub.reply(f"All of {ANSWER}", [], done=True, reply_id=reply)
    assert stack.shown() == []


def test_a_new_page_is_told_the_chat_is_private_and_how_long_is_left(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.now[0] += 100
    with stack.client.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL}) as ws:
        first = ws.receive_json()
    assert first["type"] == "history" and first["chat"] == private
    assert first["private"] is True and first["private_left"] == 500.0


def test_an_ordinary_chat_tells_the_page_it_is_not_private(stack):
    with stack.client.websocket_connect("/ws", headers={"host": "127.0.0.1:8765", "origin": LOCAL}) as ws:
        first = ws.receive_json()
    assert first["type"] == "history" and "private" not in first and "private_left" not in first


def test_starting_a_private_chat_closes_the_open_project(stack):
    stack.projects.open("boat")
    assert stack.chats.current().project == "boat"
    r = stack.post("/api/chats/private", {"on": True})
    assert r.status_code == 200 and stack.projects.current() is None
    assert stack.chats.current().private and stack.chats.current().project is None
    assert "project" not in stack.last("history")


def test_opening_a_project_from_the_page_ends_the_private_chat(stack):
    stack.projects.open("boat")
    stack.projects.close()
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.ask(SECRET, private=private)
    assert stack.post("/api/projects/open", {"name": "boat"}).status_code == 200
    assert stack.chats.current().project == "boat" and stack.chats.exchanges(private) == []
    assert SECRET not in everything_in(stack.data)


def test_deleting_another_chat_while_a_private_one_is_open_works(stack):
    stack.ask("an ordinary chat")
    kept = stack.chats.current().id
    stack.post("/api/chats/private", {"on": True})
    assert stack.post("/api/chats/delete", {"id": kept}).status_code == 204
    assert stack.chats.current().private


def test_the_private_chat_itself_cannot_be_opened_renamed_or_deleted_by_id(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    for path, body in (("/api/chats/open", {"id": private}), ("/api/chats/delete", {"id": private}),
                       ("/api/chats/rename", {"id": private, "title": "kept"})):
        assert stack.post(path, body).status_code == 404
    assert stack.client.get(f"/api/chats/{private}/history", headers={"origin": LOCAL}).json() == {
        "items": [], "more": False}


def test_bad_requests_change_nothing(stack):
    assert stack.post("/api/chats/private", {"on": "yes"}).status_code == 400
    assert stack.post("/api/chats/private/touch", {"id": "../x"}).status_code == 400
    assert stack.post("/api/ask", {"text": "hi", "private": 5}).status_code == 400
    assert stack.post("/api/ask", {"text": "hi", "private": "..\\\\x"}).status_code == 400
    assert not stack.chats.current().private and stack.model.requests == []
    gone = stack.post("/api/chats/private/touch", {"id": "20260101-000000-abcd"})
    assert gone.status_code == 409 and gone.json() == {"error": PRIVATE_GONE}


def test_after_a_restart_nothing_of_it_is_found(tmp_path):
    first = Stack(tmp_path, Turn([f"It is {ANSWER}, sir."]))
    private = first.post("/api/chats/private", {"on": True}).json()["id"]
    first.ask(f"my code is {SECRET}", private=private)
    data = first.data
    del first  # Jarvis closed, or crashed: nothing is tidied up
    chats = Chats(data)
    hub = Hub(chats.history_path(chats.current().id), chat=chats.current().id)
    assert hub.history() == [] and chats.listing()["items"] == [] and chats.exchanges(private) == []
    assert not chats.current().private
    text = everything_in(data)
    assert SECRET not in text and ANSWER not in text and private not in text


def test_ordinary_chats_are_saved_exactly_as_before(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.ask(f"my code is {SECRET}", private=private)
    stack.post("/api/chats/private", {"on": False})
    stack.ask("an ordinary question")
    chat = stack.chats.current()
    assert chat.saved and not chat.private and "private" not in stack.last("history")
    folder = stack.chats.folder(chat.id)
    assert {p.name for p in folder.iterdir()} == {"chat.json", "exchanges.jsonl", "history.jsonl"}
    text = everything_in(stack.data)
    assert "an ordinary question" in text and "Second answer, sir." in text and SECRET not in text
    assert [r["title"] for r in stack.last("chats")["items"]] == ["an ordinary question"]


def test_the_watch_erases_it_without_being_asked(tmp_path):
    stack = Stack(tmp_path)
    stack.post("/api/chats/private", {"on": True})
    stack.now[0] += PRIVATE_IDLE_S
    stop = threading.Event()
    watch = stack.service.start_private_watch(every_s=0.01, stop=stop)
    try:
        deadline = time.monotonic() + 10
        while stack.chats.current().private and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not stack.chats.current().private
    finally:
        stop.set()
        watch.join(5)


# --- what the review found: a reply is bound to its private chat, whatever was asked or opened since -------------


def private_question_waiting(stack):
    """A saved chat B, then a private chat with a question shown and not yet answered. (private id, B's id)."""
    stack.ask("an ordinary chat")
    kept = stack.chats.current().id
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.chats.before_user(SECRET, private=private)
    assert stack.hub.user(SECRET, "typed", chat=private) is not None
    return private, kept


def test_a_private_answer_never_lands_in_a_chat_opened_and_typed_in_meanwhile(stack):
    private, kept = private_question_waiting(stack)
    stack.post("/api/chats/open", {"id": kept})
    stack.hub.user("typed in the other chat", "typed")  # the question asked last is now the other chat's
    reply = stack.hub.reply(f"Half of {LEAK}", [], done=False, chat=private)  # the private answer's first words
    stack.hub.reply(f"All of {LEAK}", [], done=True, reply_id=reply, chat=private)
    assert LEAK not in " ".join(stack.shown()) and LEAK not in everything_in(stack.data)
    assert SECRET not in everything_in(stack.data)


def test_a_reminder_said_meanwhile_does_not_send_the_private_answer_to_the_chat_on_show(stack):
    private, kept = private_question_waiting(stack)
    stack.post("/api/chats/open", {"id": kept})
    stack.hub.reply("Sir, your pasta timer is done.", [], done=True)  # nobody asked: it belongs to the chat on show
    stack.hub.reply(f"All of {LEAK}", [], done=True, chat=private)
    assert stack.shown()[-1] == "Sir, your pasta timer is done." and LEAK not in everything_in(stack.data)
    assert "pasta timer" in everything_in(stack.data)  # the reminder is an ordinary line of that chat


def test_the_second_of_two_private_answers_goes_nowhere_either(stack):
    private, kept = private_question_waiting(stack)
    stack.hub.user("a second private question", "typed", chat=private)
    stack.post("/api/chats/open", {"id": kept})
    stack.hub.reply("First answer", [], done=True, chat=private)
    stack.hub.reply(f"Second: {LEAK}", [], done=True, chat=private)
    text = everything_in(stack.data)
    assert "First answer" not in text and LEAK not in text and "a second private question" not in text
    assert stack.shown() == ["an ordinary chat", f"It is {ANSWER}, sir."]  # only what that chat held before


def test_an_answer_already_being_thought_when_its_private_chat_is_left_is_saved_nowhere(tmp_path):
    stack = Stack(tmp_path, Turn(["Ordinary answer, sir."]), Turn([f"It is {ANSWER}, sir."]))
    stack.ask("an ordinary chat")
    kept = stack.chats.current().id
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    real = stack.brain._stream

    def switched_while_thinking(model):
        # the turn has started in the private chat; before its first word another chat is opened and typed in
        stack.post("/api/chats/open", {"id": kept})
        stack.hub.user("typed in the other chat", "typed")
        return real(model)

    stack.brain._stream = switched_while_thinking
    stack.ask(SECRET, private=private)
    text = everything_in(stack.data)
    assert len(stack.model.requests) == 2  # it was answered: the model was asked
    assert ANSWER not in " ".join(stack.shown()[2:]) and SECRET not in text
    assert text.count(ANSWER) == 0 or f"It is {ANSWER}" not in text
    assert stack.chats.exchanges(kept) == stack.chats.exchanges(kept)[:1]  # the other chat kept only its own exchange


def test_a_private_question_whose_chat_ends_before_it_is_shown_starts_no_turn_and_saves_no_chat(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    real = stack.hub.user

    def ended_first(text, source, **kw):
        stack.chats.end_private()
        return real(text, source, **kw)

    stack.hub.user = ended_first
    before = files_in(stack.data)
    stack.ask(SECRET, private=private)
    assert stack.model.requests == [] and stack.shown() == [] and files_in(stack.data) == before
    assert stack.chats.listing()["items"] == [] and not stack.chats.current().saved


def test_a_question_sent_without_naming_its_private_chat_is_bound_to_it_all_the_same(stack):
    """A page that has not heard yet that the chat is private sends a plain question."""
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    seen = {}
    real = stack.brain.respond

    def noting(text, **kw):
        seen.update(kw)
        stack.chats.end_private()  # and the chat ends before the brain starts
        return real(text, **kw)

    stack.brain.respond = noting
    stack.ask(SECRET)
    assert seen.get("private") == private and stack.model.requests == []
    assert SECRET not in everything_in(stack.data) and not stack.chats.current().saved


def test_an_error_in_a_private_turn_is_logged_without_its_text_even_after_the_chat_was_left(stack, tmp_path):
    import logging

    from jarvis import private as privacy
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    handler = logging.FileHandler(tmp_path / "log.txt", encoding="utf-8")
    handler.addFilter(privacy.Scrub([stack.chats.private_open]))
    logger = logging.getLogger("jarvis.web.service")
    logger.addHandler(handler)

    def failing(text, **kw):
        stack.chats.end_private()  # left while the turn runs: the store no longer says "private"
        raise ValueError(f"could not make sense of {SECRET}")
        yield  # pragma: no cover

    stack.brain.respond = failing
    try:
        stack.ask(SECRET, private=private)
    finally:
        logger.removeHandler(handler)
        handler.close()
    log_text = (tmp_path / "log.txt").read_text("utf-8")
    assert "typed question failed" in log_text and "ValueError" in log_text and SECRET not in log_text
    assert not privacy.held()


def test_the_new_chats_context_is_shown_after_an_expiry(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.ask("hello", private=private)
    stack.now[0] += PRIVATE_IDLE_S
    stack.got.clear()
    assert stack.service.check_private() is True
    context = [e for e in stack.got if e["type"] == "context"]
    assert context and context[-1]["chat"] == stack.chats.current().id


def test_an_ordinary_answer_never_shows_in_a_private_chat_opened_and_asked_in_meanwhile(stack):
    """The other way round: a question waits in an ordinary chat, a private chat is opened and asked in, and the
    ordinary answer's first words arrive. They belong to the ordinary chat's log, not to the private chat."""
    stack.chats.before_user("an ordinary question")
    stack.hub.user("an ordinary question", "typed")
    ordinary = stack.chats.current().id
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    stack.chats.before_user(SECRET, private=private)
    stack.hub.user(SECRET, "typed", chat=private)
    stack.hub.reply("The ordinary answer.", [], done=True)  # the ordinary turn does not name a chat
    assert stack.shown() == [SECRET]  # the private chat shows only its own
    log = (stack.chats.folder(ordinary) / "history.jsonl").read_text("utf-8")
    assert "The ordinary answer." in log and SECRET not in everything_in(stack.data)


# --- ordinary answers beside a private chat, End now, and a long private chat -------------------------------------


def test_a_reminder_does_not_send_an_ordinary_answer_into_the_private_chat(stack):
    stack.chats.before_user("a slow question")
    asked = stack.hub.user("a slow question", "typed")
    kept = stack.chats.current().id
    stack.post("/api/chats/private", {"on": True})
    stack.hub.reply("Sir, your tea is ready.", [], done=True, unasked=True)
    stack.hub.reply("The ordinary answer.", [], done=True, question=asked)
    assert stack.shown() == ["Sir, your tea is ready."]
    log = (stack.chats.folder(kept) / "history.jsonl").read_text("utf-8")
    assert "The ordinary answer." in log and "tea is ready" not in log


def test_two_ordinary_questions_waiting_are_both_answered_in_their_own_chat(stack):
    stack.chats.before_user("first")
    kept = stack.chats.current().id
    asked = [stack.hub.user(text, "typed") for text in ("first", "second")]
    stack.post("/api/chats/private", {"on": True})
    for n, question in enumerate(asked):
        stack.hub.reply(f"Answer {n}", [], done=True, question=question)
    assert stack.shown() == []
    log = (stack.chats.folder(kept) / "history.jsonl").read_text("utf-8")
    assert "Answer 0" in log and "Answer 1" in log


def waiting_question(stack, text):
    """`text` typed and shown, its answer held back at the brain. (the event that lets it go on)"""
    go, real = threading.Event(), stack.brain.respond

    def held(asked, **kw):
        assert go.wait(10)
        yield from real(asked, **kw)

    stack.brain.respond = held
    assert stack.post("/api/ask", {"text": text}).status_code == 202
    deadline = time.monotonic() + 10
    while text not in stack.shown() and time.monotonic() < deadline:
        time.sleep(0.01)
    return go


def test_ending_a_private_chat_leaves_an_ordinary_answer_running(stack):
    go = waiting_question(stack, "a long guide, please")
    kept = stack.chats.current().id
    stack.post("/api/chats/private", {"on": True})
    stack.post("/api/chats/private", {"on": False})
    go.set()
    stack.settle()
    assert [e["user"] for e in stack.chats.exchanges(kept)] == ["a long guide, please"]
    assert ANSWER in (stack.chats.folder(kept) / "history.jsonl").read_text("utf-8")


def test_ending_a_private_chat_still_stops_its_own_answer(stack):
    stack.post("/api/chats/private", {"on": True})
    go = waiting_question(stack, SECRET)  # the page did not name the chat: it is the private chat's all the same
    stack.post("/api/chats/private", {"on": False})
    with stack.service._lock:
        assert all(t.stop.is_set() for t in stack.service._typed)
    go.set()
    stack.settle()
    assert stack.model.requests == []


def test_a_waiting_ordinary_question_is_answered_in_its_chat_though_a_private_one_was_opened(stack):
    go = waiting_question(stack, "an ordinary question")
    kept = stack.chats.current().id
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    go.set()
    stack.settle()
    assert stack.shown() == [] and stack.chats.exchanges(private) == []
    assert len(stack.chats.exchanges(kept)) == 1


def test_the_older_lines_of_a_long_private_chat_can_be_loaded(stack):
    private = stack.post("/api/chats/private", {"on": True}).json()["id"]
    for n in range(260):
        stack.hub.user(f"line {n}", "typed", chat=private)
    event = stack.hub._history_event()
    assert event["more"] is True
    seen, more = [e["text"] for e in event["items"]], True
    first = event["items"][0]["id"]
    while more:
        got = stack.client.get(f"/api/chats/{private}/history?before={first}", headers={"origin": LOCAL}).json()
        assert got["items"]
        seen, more, first = [e["text"] for e in got["items"]] + seen, got["more"], got["items"][0]["id"]
    assert seen == [f"line {n}" for n in range(260)]
