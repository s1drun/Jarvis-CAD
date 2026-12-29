"""The result of a finished simulation: page, phone, the chat it came from, the next question."""
from jarvis.assistant import SIM_DONE_USER, sim_announcer


class FakeAssistant:
    def __init__(self, fail=False):
        self.lines, self.fail = [], fail

    def announce(self, lines):
        if self.fail:
            raise RuntimeError("page gone")
        self.lines.append(lines)


class FakeBrain:
    def __init__(self):
        self.said, self.exchanges = [], []

    def note_said(self, text):
        self.said.append(text)

    def note_exchange(self, chat_id, user, jarvis, said=False):
        self.exchanges.append((chat_id, user, jarvis, said))
        if said:
            self.said.append(jarvis)


class FakeChats:
    def __init__(self, current, fail=False):
        self._current, self.fail, self.added = current, fail, []

    def current(self):
        if self.fail:
            raise RuntimeError("store gone")
        return type("Info", (), {"id": self._current})()

    def add_exchange(self, chat_id, user, jarvis):
        if self.fail:
            raise RuntimeError("store gone")
        self.added.append((chat_id, user, jarvis))
        return 1


class FakeNotifier:
    def __init__(self):
        self.texts = []

    def notify(self, text):
        self.texts.append(text)


def test_the_result_goes_to_the_page_the_phone_the_chat_and_the_next_question():
    a, brain, chats, notifier = FakeAssistant(), FakeBrain(), FakeChats(current="c1"), FakeNotifier()
    sim_announcer(a, brain, chats, notifier)("It peaks at 18 MPa.", "c1")
    assert a.lines == [["It peaks at 18 MPa."]] and notifier.texts == ["It peaks at 18 MPa."]
    assert chats.added == [("c1", SIM_DONE_USER, "It peaks at 18 MPa.")] and brain.said == ["It peaks at 18 MPa."]
    assert SIM_DONE_USER == "(the test finished)"


def test_a_result_for_another_chat_is_kept_there_and_not_fed_to_this_one():
    a, brain, chats = FakeAssistant(), FakeBrain(), FakeChats(current="c2")
    sim_announcer(a, brain, chats, None)("x", "c1")
    assert chats.added == [("c1", SIM_DONE_USER, "x")] and brain.said == []


def test_a_failing_chat_store_still_announces():
    a = FakeAssistant()
    chats = FakeChats(current="c1", fail=True)
    sim_announcer(a, FakeBrain(), chats, None)("x", "c1")
    assert a.lines == [["x"]]


def test_a_failing_page_still_reaches_the_phone_and_the_chat():
    brain, chats, notifier = FakeBrain(), FakeChats(current="c1"), FakeNotifier()
    sim_announcer(FakeAssistant(fail=True), brain, chats, notifier)("x", "c1")
    assert notifier.texts == ["x"] and chats.added == [("c1", SIM_DONE_USER, "x")] and brain.said == ["x"]


def test_without_chats_the_brain_still_hears_it():
    brain = FakeBrain()
    sim_announcer(FakeAssistant(), brain, None, None)("x", None)
    assert brain.said == ["x"]


def test_a_result_with_no_chat_id_is_not_added_to_any_chat():
    chats = FakeChats(current="c1")
    sim_announcer(FakeAssistant(), FakeBrain(), chats, None)("x", None)
    assert chats.added == []


def test_a_result_for_another_chat_is_not_noted_when_the_real_assistant_says_it():
    from tests.test_assistant import make
    a, _, _, _ = make()
    sim_announcer(a, a.brain, FakeChats(current="c2"), None)("It peaks at 18 MPa.", "c1")
    a.run_announcement()
    assert a.speaker.spoken and a.brain.said == []  # said aloud, but c2's brain never hears it


def test_a_result_for_this_chat_is_noted_once_through_the_real_assistant():
    from tests.test_assistant import make
    a, _, _, _ = make()
    sim_announcer(a, a.brain, FakeChats(current="c1"), None)("It peaks at 18 MPa.", "c1")
    a.run_announcement()
    assert a.brain.said == ["It peaks at 18 MPa."]


def test_the_asking_chats_conversation_keeps_the_result_current_or_not():
    for current in ("c1", "c2"):
        brain, chats = FakeBrain(), FakeChats(current=current)
        sim_announcer(FakeAssistant(), brain, chats, None)("It peaks at 18 MPa.", "c1")
        assert brain.exchanges == [("c1", SIM_DONE_USER, "It peaks at 18 MPa.", current == "c1")]


def test_a_result_the_chat_store_couldnt_keep_is_not_put_in_the_conversation_either():
    brain = FakeBrain()
    sim_announcer(FakeAssistant(), brain, FakeChats(current="c1", fail=True), None)("x", "c1")
    assert brain.exchanges == []


def test_the_current_chats_result_is_noted_and_said_in_one_call():
    # post-final review minor 1: two calls left a window where a starting turn took one and not the other
    brain = FakeBrain()
    sim_announcer(FakeAssistant(), brain, FakeChats(current="c1"), None)("x", "c1")
    assert brain.exchanges == [("c1", SIM_DONE_USER, "x", True)] and brain.said == ["x"]
    other = FakeBrain()
    sim_announcer(FakeAssistant(), other, FakeChats(current="c2"), None)("x", "c1")
    assert other.exchanges == [("c1", SIM_DONE_USER, "x", False)] and other.said == []
