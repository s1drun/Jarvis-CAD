"""A private chat: nothing from it is written anywhere, and it is gone after 10 minutes without activity, when it is
left, and when Jarvis is closed. The store, the brain, the background passes and the log.

Every test works on `tmp_path` with fakes; "nothing written" is checked by reading the folder, not the calls."""

import logging
from unittest.mock import MagicMock

import pytest

from fakes import FakeClient, Turn, tool_use
from jarvis import private
from jarvis.brain import CHAT_GONE_MSG, PRIVATE_ENDED_MSG, Brain
from jarvis.chat_passes import QUIET_S, Passes
from jarvis.chats import PRIVATE_IDLE_S, Chats
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.projects import Projects
from jarvis.tools.registry import PRIVATE_NO_MEMORY, ToolContext

SECRET = "zebra-umbrella-41"  # what is said in the private chat: must be found nowhere on disk
ANSWER = "quokka-lantern-77"  # what Jarvis answers there


def everything_in(folder) -> str:
    """Every file under `folder`, names and contents, as one text."""
    out = []
    for path in sorted(folder.rglob("*")):
        out.append(str(path.relative_to(folder)))
        if path.is_file():
            out.append(path.read_bytes().decode("utf-8", "replace"))
    return "\n".join(out)


def files_in(folder) -> set[str]:
    return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}


def make(tmp_path, *turns, mode="api", clock=None, memory=None, local=None, projects=None, **cfg):
    chats = Chats(tmp_path, clock=clock or (lambda: 1_800_000_000.0), projects=projects)
    if projects is not None:
        chats.follow_projects(projects)
    client = FakeClient(*turns)
    config = Config(home_city="Tallinn", brain_mode=mode, data_dir=tmp_path, **cfg)
    ctx = ToolContext(spotify=MagicMock(), config=config, chats=chats, memory=memory, projects=projects)
    b = Brain(client, config, ctx, clock=lambda: 0.0, local_client=local, spawn=lambda job: job())
    return b, client, chats


def say(b, chats, text, **kw):
    chats.before_user(text)
    return list(b.respond(text, **kw))


# --- the store ------------------------------------------------------------------------------------------------


def test_a_private_chat_writes_nothing(tmp_path):
    c = Chats(tmp_path)
    before = files_in(tmp_path)
    info = c.start_private()
    assert info.private and not info.saved and c.current().private
    assert c.before_user(f"my code is {SECRET}") is False
    assert c.add_exchange(info.id, f"my code is {SECRET}", f"Noted: {ANSWER}") == 1
    c.apply_summary(info.id, f"- the code {SECRET}", 1)
    c.mark(info.id, "memory_done_upto", 1)
    assert files_in(tmp_path) == before
    assert SECRET not in everything_in(tmp_path) and ANSWER not in everything_in(tmp_path)
    assert c.folder(info.id) is None and c.history_path(info.id) is None


def test_a_private_chat_reads_back_from_memory_like_any_chat(tmp_path):
    c = Chats(tmp_path)
    p = c.start_private().id
    c.before_user("u1")
    c.add_exchange(p, "u1", "j1")
    c.add_exchange(p, "u2", "j2")
    assert [(e["user"], e["jarvis"]) for e in c.exchanges(p)] == [("u1", "j1"), ("u2", "j2")]
    c.apply_summary(p, "- so far", 1)
    assert c.summary(p) == "- so far" and c.meta(p)["summary_done_upto"] == 1 and c.meta(p)["project"] is None
    assert c.info(p).private and not c.info(p).saved


def test_a_private_chat_is_never_listed_searched_or_archived(tmp_path):
    c = Chats(tmp_path)
    c.before_user("an ordinary chat")
    c.add_exchange(c.current().id, "an ordinary chat", "Yes.")
    p = c.start_private().id
    c.before_user(SECRET)
    c.add_exchange(p, SECRET, ANSWER)
    assert [r["title"] for r in c.listing()["items"]] == ["an ordinary chat"]
    assert c.search(SECRET) == [] and c.search(ANSWER) == [] and c.older() == {"months": []}
    assert p not in c.unprocessed(memory=True)
    with pytest.raises(LookupError):
        c.rename(p, "kept after all")
    with pytest.raises(LookupError):
        c.delete(p, lambda path: None)


def test_leaving_a_private_chat_erases_it(tmp_path):
    c = Chats(tmp_path)
    seen = []
    c.add_listener(lambda old, new, by_turn: seen.append((old.private, new.private, by_turn)))
    p = c.start_private().id
    c.before_user(SECRET)
    c.add_exchange(p, SECRET, ANSWER)
    new = c.start_new(None)
    assert not new.private and not c.current().private
    assert c.exchanges(p) == [] and c.summary(p) == "" and not c.info(p).private
    assert seen == [(False, True, False), (True, False, False)]
    with pytest.raises(LookupError):
        c.meta(p)
    assert c.add_exchange(p, "late", "too late") == 0  # an answer that finishes after the chat is gone is dropped
    assert SECRET not in everything_in(tmp_path) and "too late" not in everything_in(tmp_path)


def test_opening_another_chat_erases_the_private_one(tmp_path):
    c = Chats(tmp_path)
    c.before_user("kept chat")
    kept = c.current().id
    c.add_exchange(kept, "kept chat", "Yes.")
    p = c.start_private().id
    c.add_exchange(p, SECRET, ANSWER)
    c.open(kept)
    assert c.current().id == kept and c.exchanges(p) == []
    with pytest.raises(LookupError):
        c.open(p)  # there is no way back into it


def test_a_switch_made_by_a_turn_in_a_private_chat_takes_nothing_along(tmp_path):
    store = Projects(tmp_path)
    c = Chats(tmp_path, projects=store)
    c.follow_projects(store)
    seen = []
    c.add_listener(lambda old, new, by_turn: seen.append((old.private, new.project, by_turn)))
    p = c.start_private().id
    seen.clear()
    c.before_user("open the project boat")
    store.open("boat")  # as the turn's own tool call does: a turn's switch, outside from_page()
    assert seen == [(True, "boat", False)]  # not "by the turn": the question does not move into the project's chat
    assert c.landed(p) == p and c.current().project == "boat"


def test_new_chat_said_in_a_private_chat_starts_an_ordinary_one(tmp_path):
    c = Chats(tmp_path)
    p = c.start_private().id
    c.add_exchange(p, SECRET, ANSWER)
    assert c.before_user("new chat") is True
    assert not c.current().private and c.exchanges(p) == []


def test_starting_a_private_chat_twice_keeps_the_one_that_is_open(tmp_path):
    c = Chats(tmp_path)
    p = c.start_private().id
    c.add_exchange(p, "u", "j")
    assert c.start_private().id == p and len(c.exchanges(p)) == 1


def test_a_private_chat_is_a_general_chat_even_with_a_project_open(tmp_path):
    store = Projects(tmp_path)
    c = Chats(tmp_path, projects=store)
    c.follow_projects(store)
    store.open("boat")
    info = c.start_private()
    assert info.private and info.project is None


def test_ten_minutes_without_activity_erase_it_and_activity_starts_the_ten_minutes_again(tmp_path):
    now = [1_800_000_000.0]
    c = Chats(tmp_path, clock=lambda: now[0])
    p = c.start_private().id
    assert c.private_left() == PRIVATE_IDLE_S == 600
    now[0] += 599
    assert c.private_left() == 1 and c.expire_private() is False and c.current().id == p
    c.before_user("still here")  # a question is activity
    assert c.private_left() == 600
    now[0] += 599
    c.add_exchange(p, "still here", "Yes, sir.")  # so is the answer
    assert c.private_left() == 600
    now[0] += 300
    assert c.touch_private(p) is True and c.private_left() == 600  # and typing on the page
    now[0] += 600
    assert c.private_left() == 0 and c.expire_private() is True
    assert not c.current().private and c.exchanges(p) == [] and c.private_left() is None
    assert c.expire_private() is False and c.touch_private(p) is False


def test_the_page_is_told_when_the_time_left_changes(tmp_path):
    c = Chats(tmp_path, clock=lambda: 1_800_000_000.0)
    told = []
    c.on_private = lambda: told.append(c.private_left())
    p = c.start_private().id
    c.before_user("q")
    c.add_exchange(p, "q", "a")
    c.touch_private(p)
    c.start_new(None)
    assert told == [600, 600, 600, 600, None]


def test_a_question_sent_for_a_private_chat_that_is_gone_is_refused(tmp_path):
    c = Chats(tmp_path)
    p = c.start_private().id
    assert c.before_user("fine", private=p) is False
    c.start_new(None)
    before = files_in(tmp_path)
    with pytest.raises(LookupError):
        c.before_user(SECRET, private=p)  # it would otherwise be saved as the new chat's title
    assert files_in(tmp_path) == before and not c.current().saved


def test_closing_jarvis_or_a_crash_leaves_nothing_to_find(tmp_path):
    c = Chats(tmp_path)
    p = c.start_private().id
    c.before_user(SECRET)
    c.add_exchange(p, SECRET, ANSWER)
    del c  # no clean-up runs: as a crash or a power cut
    again = Chats(tmp_path)  # the next start
    assert not again.current().private and again.exchanges(p) == [] and again.listing()["items"] == []
    assert SECRET not in everything_in(tmp_path) and ANSWER not in everything_in(tmp_path)
    assert not any(p in name for name in files_in(tmp_path))


def test_ordinary_chats_are_saved_as_before(tmp_path):
    c = Chats(tmp_path)
    c.start_private()
    c.start_new(None)
    c.before_user("an ordinary question")
    i = c.current().id
    assert c.add_exchange(i, "an ordinary question", "An ordinary answer.") == 1
    assert c.current().saved and not c.current().private and c.history_path(i) == c.root / i / "history.jsonl"
    assert (c.root / i / "exchanges.jsonl").exists() and "An ordinary answer." in everything_in(tmp_path)
    assert c.private_left() is None and c.touch_private(i) is False


# --- the brain ------------------------------------------------------------------------------------------------


def test_a_private_turn_is_answered_with_the_chat_so_far_and_nothing_is_written(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    b, client, chats = make(tmp_path, Turn(["Noted, sir."]), Turn([f"It is {ANSWER}, sir."]), memory=memory)
    before = files_in(tmp_path)
    p = chats.start_private().id
    say(b, chats, f"my code is {SECRET}")
    assert say(b, chats, "what was my code?") == [f"It is {ANSWER}, sir."]
    sent = client.requests[1]["messages"]
    assert sent[0]["content"] == f"my code is {SECRET}" and "Noted, sir." in repr(sent[1])  # the chat so far
    assert len(chats.exchanges(p)) == 2
    assert files_in(tmp_path) == before and SECRET not in everything_in(tmp_path)


def test_remember_does_nothing_in_a_private_chat(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    b, client, chats = make(tmp_path, Turn(content=[tool_use("remember", {"fact": f"his code is {SECRET}"})],
                                           stop_reason="tool_use"), Turn(["I can't keep that here, sir."]),
                            memory=memory)
    chats.start_private()
    say(b, chats, f"my code is {SECRET}")
    result = client.requests[1]["messages"][-1]["content"][0]["content"]
    assert result == PRIVATE_NO_MEMORY and memory.items() == []
    assert SECRET not in everything_in(tmp_path)


def test_remember_that_as_a_command_is_refused_in_a_private_chat_and_works_in_an_ordinary_one(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    b, client, chats = make(tmp_path, memory=memory)
    chats.start_private()
    said = say(b, chats, f"remember that my code is {SECRET}")
    assert memory.items() == [] and client.requests == [] and "private" in " ".join(said).lower()
    chats.start_new(None)
    say(b, chats, "remember that my bike is blue")
    assert [f.text for f in memory.items()] == ["my bike is blue"]


def test_a_local_model_that_only_claims_to_remember_keeps_nothing_in_a_private_chat(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    local = FakeClient(Turn(["I'll remember that, sir."]))
    b, _, chats = make(tmp_path, mode="local", memory=memory, local=local)
    chats.start_private()
    say(b, chats, f"my sister is called {SECRET}")
    assert memory.items() == [] and SECRET not in everything_in(tmp_path)


def test_the_brain_forgets_a_private_chat_that_ended(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Noted, sir."]), Turn(["I don't know, sir."]))
    p = chats.start_private().id
    say(b, chats, f"my code is {SECRET}")
    b.note_exchange(p, "(the test finished)", f"It held: {SECRET}")
    chats.start_new(None)
    b.forget_chat(p)
    assert b.messages == [] and SECRET not in repr(b._noted) and SECRET not in repr(vars(b._turn))
    say(b, chats, "what was my code?")
    assert SECRET not in repr(client.requests[1])  # the next chat's request holds nothing of it


def test_a_turn_meant_for_a_private_chat_that_ended_is_not_answered_elsewhere(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Should never be asked."]))
    p = chats.start_private().id
    chats.before_user(SECRET, private=p)
    chats.start_new(None)  # the private chat ends before the brain gets to the question
    assert list(b.respond(SECRET, private=p)) == [PRIVATE_ENDED_MSG]
    assert client.requests == [] and b.messages == [] and SECRET not in everything_in(tmp_path)


def test_a_private_turn_that_opens_a_project_leaves_nothing_in_the_projects_chat(tmp_path):
    from jarvis.tools.projects import ProjectTools
    store = Projects(tmp_path)
    b, client, chats = make(tmp_path, Turn(content=[tool_use("project", {"action": "open", "name": "boat"})],
                                           stop_reason="tool_use"), Turn(["Opened boat, sir."]), projects=store)
    b.ctx.project_tools = ProjectTools(store)
    chats.start_private()
    said = say(b, chats, f"get my boat things ready, the code is {SECRET}")
    assert said == ["Opened boat, sir."] and chats.current().project == "boat"
    assert chats.exchanges(chats.current().id) == [] and SECRET not in everything_in(tmp_path)


def test_the_usage_meter_still_counts_a_private_request_and_keeps_only_numbers(tmp_path):
    from jarvis.usage import Usage, drain
    b, client, chats = make(tmp_path, Turn(["Noted, sir."]))
    b.usage = Usage(tmp_path / "usage.json")
    chats.start_private()
    say(b, chats, f"my code is {SECRET}")
    drain(b.usage, 5.0)
    assert sum(r.requests for r in b.usage.rows()) == 1
    text = everything_in(tmp_path)
    assert SECRET not in text and "Noted" not in text


def test_an_ordinary_turn_still_remembers_and_is_saved(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    b, client, chats = make(tmp_path, Turn(content=[tool_use("remember", {"fact": "his bike is blue"})],
                                           stop_reason="tool_use"), Turn(["I'll remember that, sir."]),
                            memory=memory)
    chats.start_private()
    chats.start_new(None)
    say(b, chats, "my bike is blue")
    assert [f.text for f in memory.items()] == ["his bike is blue"]
    assert len(chats.exchanges(chats.current().id)) == 1 and "my bike is blue" in everything_in(tmp_path)


# --- the background passes --------------------------------------------------------------------------------------


def test_the_memory_pass_never_reads_a_private_chat(tmp_path):
    now = [1_800_000_000.0]
    chats = Chats(tmp_path, clock=lambda: now[0])
    client = FakeClient(Turn(['{"ops": [{"op": "add", "text": "should never be asked"}]}']))
    config = Config(home_city="Tallinn")
    memory = Memory(tmp_path / "memory.json")
    brain = Brain(client, config, ToolContext(spotify=MagicMock(), config=config, chats=chats, memory=memory),
                  clock=lambda: now[0], spawn=lambda job: job())
    passes = Passes(brain, chats, memory=memory, clock=lambda: now[0])
    chats.add_listener(passes.on_switch)
    p = chats.start_private().id
    chats.before_user(SECRET)
    chats.add_exchange(p, SECRET, ANSWER)
    now[0] += QUIET_S + 1  # quiet long enough for a pass over an ordinary chat
    passes.tick()
    assert passes.run_pending() == 0
    chats.start_new(None)  # left: an ordinary chat would be mined now
    passes.tick()
    assert passes.run_pending() == 0
    passes.catch_up()
    assert passes.run_pending() == 0
    assert client.requests == [] and memory.items() == [] and SECRET not in everything_in(tmp_path)


# --- the log ----------------------------------------------------------------------------------------------------


def logged(tmp_path, is_private):
    """A logger writing to tmp_path/log.txt through the scrub, as jarvis.log is written."""
    logger = logging.getLogger(f"test-private-{id(tmp_path)}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.FileHandler(tmp_path / "log.txt", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.addFilter(private.Scrub([is_private]))
    logger.addHandler(handler)
    return logger, handler


def test_no_chat_text_reaches_the_log_while_a_private_chat_is_open(tmp_path):
    c = Chats(tmp_path)
    logger, handler = logged(tmp_path, c.private_open)
    try:
        logger.info("request: %s", "ordinary words")
        c.start_private()
        logger.info("request: %s", SECRET)
        logger.info("heard: %r -> %r", SECRET, ANSWER)
        logger.warning("took %.2f s and %d tries for %s", 1.5, 3, SECRET)
        logger.info("fields %(a)s", {"a": SECRET})
        try:
            raise ValueError(f"could not parse {SECRET}")
        except ValueError as e:
            logger.exception("tool %s failed: %s", "remember", e)
        c.start_new(None)
        logger.info("request: %s", "ordinary again")
    finally:
        handler.close()
        logger.removeHandler(handler)
    text = (tmp_path / "log.txt").read_text("utf-8")
    assert SECRET not in text and ANSWER not in text
    assert "request: ordinary words" in text and "request: ordinary again" in text
    assert "took 1.50 s and 3 tries for" in text  # numbers stay: a count or a time says nothing of the chat
    assert "ValueError" in text and "test_private_chat.py" in text  # what failed and where is still told


def test_the_scrub_leaves_the_record_as_it_was_for_other_handlers(tmp_path):
    scrub = private.Scrub([lambda: True])
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "request: %s", (SECRET,), None)
    out = scrub.filter(record)
    assert SECRET not in out.getMessage() and record.getMessage() == f"request: {SECRET}"


def test_a_private_turn_keeps_the_scrub_on_until_it_is_over_even_if_the_chat_was_left(tmp_path):
    assert not private.held()
    with private.hold():
        assert private.held() and private.Scrub([]).active()
    assert not private.held() and not private.Scrub([]).active()


def test_the_brain_holds_the_scrub_for_the_whole_of_a_private_turn(tmp_path):
    seen = []
    b, client, chats = make(tmp_path, Turn(["One."]), Turn(["Two."]))
    chats.start_private()
    chats.before_user("q")
    for _ in b.respond("q"):
        seen.append(private.held())
    assert seen == [True] and not private.held()
    chats.start_new(None)
    chats.before_user("q")
    for _ in b.respond("q"):
        seen.append(private.held())
    assert seen == [True, False]


# --- what the review found ----------------------------------------------------------------------------------------


def test_asking_whether_a_private_chat_is_open_never_waits_for_the_stores_lock(tmp_path):
    """The log's scrub asks for every line, from any thread: also one that holds another lock this store's lock
    waits for. So the question takes no lock."""
    import threading
    c = Chats(tmp_path)
    c.start_private()
    answered = []
    with c._lock:
        asker = threading.Thread(target=lambda: answered.append((c.private_open(), c.private_id())), daemon=True)
        asker.start()
        asker.join(5)
        assert not asker.is_alive(), "private_open waited for the store's lock"
    assert answered == [(True, c.current().id)]


def test_the_ten_minutes_do_not_follow_the_pcs_clock(tmp_path):
    wall, ticks = [1_800_000_000.0], [50.0]
    c = Chats(tmp_path, clock=lambda: wall[0], idle_clock=lambda: ticks[0])
    p = c.start_private().id
    wall[0] -= 3600  # the PC's clock is set back an hour
    ticks[0] += 600
    assert c.private_left() == 0 and c.expire_private() is True
    p = c.start_private().id
    wall[0] += 7200  # and forward two
    assert c.private_left() == 600 and c.expire_private() is False and c.current().id == p


def test_an_ended_private_chat_is_known_as_gone_by_its_id_only(tmp_path):
    c = Chats(tmp_path)
    c.before_user("ordinary")
    ordinary = c.current().id
    p = c.start_private().id
    assert not c.private_gone(p) and not c.private_gone(ordinary) and not c.private_gone(None)
    c.add_exchange(p, SECRET, ANSWER)
    c.start_new(None)
    assert c.private_gone(p) and not c.private_gone(ordinary)
    assert SECRET not in repr(vars(c)) and ANSWER not in repr(vars(c))  # nothing of it but the id stays


def test_the_brain_forgets_what_was_said_aloud_in_a_private_chat_that_ended(tmp_path):
    b, client, chats = make(tmp_path, Turn(["I don't know, sir."]))
    p = chats.start_private().id
    b.note_exchange(p, "(the test finished)", f"It held: {SECRET}", said=True)  # a result announced in that chat
    chats.start_new(None)
    b.forget_chat(p)
    say(b, chats, "what did you just say?")
    assert SECRET not in repr(client.requests[0])  # not handed on as "you just said, unprompted"


def test_a_private_turn_whose_chat_ended_asks_for_no_summary(tmp_path, caplog):
    b, client, chats = make(tmp_path, Turn(["Noted, sir."]))
    chats.start_private()
    chats.before_user("q")
    for _ in b.respond("q"):
        chats.end_private()  # left while the answer is being said
    assert "couldn't read the exchanges" not in caplog.text and "Traceback" not in caplog.text


class _Mic:
    def subscribe(self):
        import queue
        return queue.Queue()

    def unsubscribe(self, q):
        pass


class _Speaker:
    def __init__(self):
        self.spoken = []

    def speak(self, sentences, stop):
        for s in sentences:
            self.spoken.append(str(s))
        return True


def voice(tmp_path, *turns, heard="what is my boat called", while_recording=None):
    """The real voice loop, chat store, hub and brain; a stand-in microphone and a speaker that only records."""
    import numpy as np

    from jarvis.assistant import Assistant
    from jarvis.web.hub import Hub, follow_chats
    b, client, chats = make(tmp_path, *turns)
    hub = Hub(chats.history_path(chats.current().id), chat=chats.current().id)
    follow_chats(hub, chats)
    said = _Speaker()
    transcriber = MagicMock()
    transcriber.transcribe.return_value = heard

    def record(frames):
        if while_recording is not None:
            while_recording(chats)
        return np.ones(1600, np.int16)

    a = Assistant(b.config, _Mic(), MagicMock(), transcriber, said, b, None, recorder=record, sounds=MagicMock(),
                  stop_recorder=lambda frames: None, followup_recorder=lambda frames: None, hub=hub)
    a.chats = chats
    return a, chats, hub, client, said


def test_a_spoken_question_in_a_private_chat_is_answered_there_and_nothing_is_written(tmp_path):
    a, chats, hub, client, said = voice(tmp_path, Turn([f"It is {ANSWER}, sir."]), heard=f"my boat is {SECRET}")
    before = files_in(tmp_path)
    p = chats.start_private().id
    a.on_wake()
    a.run_turn()
    assert said.spoken == [f"It is {ANSWER}, sir."] and len(chats.exchanges(p)) == 1
    assert [e["text"] for e in hub.history()] == [f"my boat is {SECRET}", f"It is {ANSWER}, sir."]
    assert files_in(tmp_path) == before and SECRET not in everything_in(tmp_path)
    assert not private.held()


def test_words_spoken_into_a_private_chat_that_ends_meanwhile_are_dropped_not_saved_or_logged(tmp_path):
    a, chats, hub, client, said = voice(tmp_path, Turn(["Should never be asked."]), heard=f"my boat is {SECRET}",
                                        while_recording=lambda chats: chats.end_private())
    logger, handler = logged(tmp_path, chats.private_open)
    real = logging.getLogger("jarvis.assistant")
    level = real.level
    real.setLevel(logging.INFO)  # as in the running Jarvis: "request: ..." is an INFO line
    real.addHandler(handler)
    try:
        chats.start_private()
        before = files_in(tmp_path) - {"log.txt"}
        a.on_wake()
        a.run_turn()  # "End now" is pressed on the phone while he is still speaking
    finally:
        real.removeHandler(handler)
        real.setLevel(level)
        handler.close()
        logger.removeHandler(handler)
    assert client.requests == [] and said.spoken == [PRIVATE_ENDED_MSG] and hub.history() == []
    assert not chats.current().saved and files_in(tmp_path) - {"log.txt"} == before
    log_text = (tmp_path / "log.txt").read_text("utf-8")
    assert "request:" in log_text and SECRET not in log_text  # the line is there, its words are not
    assert SECRET not in everything_in(tmp_path) and not private.held()


def test_a_test_result_for_a_private_chat_that_has_ended_is_said_but_shown_and_kept_nowhere(tmp_path):
    from jarvis.assistant import sim_announcer
    a, chats, hub, client, said = voice(tmp_path)
    brain = MagicMock()
    chats.before_user("an ordinary chat")
    hub.user("an ordinary chat", "typed")
    p = chats.start_private().id
    chats.start_new(None)  # the private chat that asked for the test is gone when it finishes
    chats.before_user("another ordinary chat")
    hub.user("another ordinary chat", "typed")
    sim_announcer(a, brain, chats, None)(f"The bracket held: {SECRET}", p)
    assert [str(line) for line in a._due] == [f"The bracket held: {SECRET}"]  # said at the next quiet moment
    assert [e["text"] for e in hub.history()] == ["another ordinary chat"]
    assert SECRET not in everything_in(tmp_path)
    brain.note_exchange.assert_not_called()
    brain.note_said.assert_not_called()


def test_a_test_result_for_an_ordinary_chat_is_shown_and_kept_as_before(tmp_path):
    from jarvis.assistant import sim_announcer
    a, chats, hub, client, said = voice(tmp_path)
    brain = MagicMock()
    chats.before_user("test the bracket")
    hub.user("test the bracket", "typed")
    chat = chats.current().id
    sim_announcer(a, brain, chats, None)("The bracket held.", chat)
    assert [e["text"] for e in hub.history()] == ["test the bracket", "The bracket held."]
    assert chats.exchanges(chat)[-1]["jarvis"] == "The bracket held."
    brain.note_exchange.assert_called_once()


def test_what_is_asked_for_on_purpose_in_a_private_chat_is_still_made_and_kept(tmp_path):
    """A timer set in a private chat is a timer like any other: it is saved, so it still rings after a restart."""
    from jarvis.reminders import Reminders
    b, client, chats = make(tmp_path)
    b.ctx.reminders = Reminders(tmp_path / "reminders.json")
    p = chats.start_private().id
    said = say(b, chats, "set a timer for 10 minutes")
    assert said and client.requests == []  # a plain timer needs no model
    assert len(b.ctx.reminders.snapshot()["items"]) == 1
    assert len(Reminders(tmp_path / "reminders.json").snapshot()["items"]) == 1  # on disk: a restart still has it
    assert len(chats.exchanges(p)) == 1 and not (tmp_path / "chats" / p).exists()  # the chat itself: still nowhere


# --- a question, its answer and a test's result each stay with their own chat ------------------------------------


def test_a_private_chats_test_result_never_lands_in_an_ordinary_chat_whose_question_got_no_answer(tmp_path):
    from jarvis.assistant import sim_announcer
    a, chats, hub, client, said = voice(tmp_path)
    chats.before_user("stopped before its first word")
    hub.user("stopped before its first word", "typed")  # never answered: the hub still waits for its reply
    p = chats.start_private().id
    sim_announcer(a, MagicMock(), chats, None)(f"The bracket held: {SECRET}", p)
    assert [e["text"] for e in hub.history()] == [f"The bracket held: {SECRET}"]
    assert SECRET not in everything_in(tmp_path)


def test_a_private_chat_ending_as_its_test_result_is_announced_keeps_it_out_of_the_next_chat(tmp_path):
    from jarvis.assistant import sim_announcer
    a, chats, hub, client, said = voice(tmp_path)
    brain = MagicMock()
    p = chats.start_private().id
    real = a.announce

    def ends_first(*args, **kw):
        chats.end_private()
        chats.before_user("an ordinary chat")
        hub.user("an ordinary chat", "typed")
        return real(*args, **kw)

    a.announce = ends_first
    sim_announcer(a, brain, chats, None)(f"The bracket held: {SECRET}", p)
    assert [e["text"] for e in hub.history()] == ["an ordinary chat"]
    assert SECRET not in everything_in(tmp_path)
    brain.note_exchange.assert_not_called()


def typed(chats, text):
    """`text` taken and shown as the page does it, its answer still to come. (the chat it was asked in)"""
    from jarvis.web.hub import Hub, follow_chats
    now = chats.current()
    hub = Hub(chats.history_path(now.id), chat=now.id)
    follow_chats(hub, chats)
    chats.before_user(text)
    hub.user(text, "typed")
    return chats.asked_in()


def test_an_ordinary_question_that_waited_is_answered_in_its_own_chat_not_the_private_one(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Private answer."]), Turn(["Ordinary answer."]))
    kept = typed(chats, "an ordinary question")
    p = chats.start_private().id
    say(b, chats, f"my code is {SECRET}", private=p)  # the private question got to the brain first
    assert list(b.respond("an ordinary question", asked_in=kept)) == ["Ordinary answer."]
    assert SECRET not in repr(client.requests[1])
    assert [e["user"] for e in chats.exchanges(kept)] == ["an ordinary question"]
    assert len(chats.exchanges(p)) == 1 and SECRET not in everything_in(tmp_path)


def test_an_ordinary_question_that_waited_can_still_be_remembered_while_a_private_chat_is_open(tmp_path):
    memory = Memory(tmp_path / "memory.json")
    b, client, chats = make(tmp_path, memory=memory)
    kept = typed(chats, "remember that my bike is blue")
    chats.start_private()
    list(b.respond("remember that my bike is blue", asked_in=kept))
    assert [f.text for f in memory.items()] == ["my bike is blue"]


def test_a_waiting_question_whose_chat_is_gone_is_never_answered_in_the_private_chat(tmp_path):
    b, client, chats = make(tmp_path, Turn(["Should never be asked."]))
    kept = typed(chats, "an ordinary question")
    p = chats.start_private().id
    chats.delete(kept, lambda folder: __import__("shutil").rmtree(folder))
    assert list(b.respond("an ordinary question", asked_in=kept)) == [CHAT_GONE_MSG]
    assert client.requests == [] and chats.exchanges(p) == [] and b.messages == []


def test_a_question_that_waited_follows_the_turn_before_it_into_the_project_that_turn_opened(tmp_path):
    store = Projects(tmp_path)
    b, client, chats = make(tmp_path, Turn(["Yes, sir."]), projects=store)
    asked = typed(chats, "the next question")
    store.open("boat")  # by a turn: what waited goes along
    list(b.respond("the next question", asked_in=asked))
    assert [e["user"] for e in chats.exchanges(chats.current().id)] == ["the next question"]


def test_a_spoken_ordinary_question_keeps_its_chat_when_a_private_one_opens_before_it_is_answered(tmp_path):
    a, chats, hub, client, said = voice(tmp_path, Turn(["Boaty, sir."]))
    real = a._converse

    def private_first(text):
        chats.start_private()
        a.announce(["Sir, your tea is ready."])
        a._due.clear()
        return real(text)

    a._converse = private_first
    kept = chats.current().id
    a.on_wake()
    a.run_turn()
    assert [e["text"] for e in hub.history()] == ["Sir, your tea is ready."]
    assert "Boaty, sir." in (chats.folder(kept) / "history.jsonl").read_text("utf-8")
    assert [e["jarvis"] for e in chats.exchanges(kept)] == ["Boaty, sir."]


def test_ending_a_private_chat_stops_only_a_voice_answer_given_in_it(tmp_path):
    a, chats, hub, client, said = voice(tmp_path, Turn(["Boaty, sir."]))
    seen = []
    real = a.brain.respond

    def during(text, **kw):
        seen.append(a.stop_answer("20260101-000000-abcd"))
        yield from real(text, **kw)
        seen.append(a.stop_answer(chats.private_id()))

    a.brain.respond = during
    chats.start_private()
    a.on_wake()
    a.run_turn()
    assert seen == [False, True] and a.stop_answer(chats.private_id()) is False
