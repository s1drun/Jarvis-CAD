from datetime import datetime, timedelta

import pytest

from jarvis.config import Config
from jarvis.gcal import CalendarError, Event
from jarvis.tools.calendar import GONE_MSG, NOT_CONNECTED_MSG, NOT_OWN_MSG, SHARED_MSG, Calendar
from jarvis.tools.registry import TOOLS, ToolContext, dispatch

NOW = datetime(2026, 12, 5, 20, 0).astimezone()  # Saturday, 8 pm


def at(day, hour=0, minute=0):
    return datetime(2026, 12, day, hour, minute).astimezone()


def event(title, day, hour=None, *, id=None, shared=False, minutes=60, own=True):
    if hour is None:
        start = at(day)
        return Event(id or title, title, start, start + timedelta(days=1), True, shared, own)
    start = at(day, hour)
    return Event(id or title, title, start, start + timedelta(minutes=minutes), False, shared, own)


class Clock:
    def __init__(self):
        self.t = NOW.timestamp()

    def __call__(self):
        return self.t


class FakeClient:
    def __init__(self, events=(), fail=None):
        self.stored = list(events)
        self.fail = fail
        self.gone = False  # True: Google says the event to delete is no longer there
        self.asked, self.added, self.deleted = [], [], []

    def events(self, start, end):
        if self.fail:
            raise CalendarError(self.fail)
        self.asked.append((start, end))
        return [e for e in self.stored if e.end > start and e.start < end]

    def add(self, title, start, end, all_day):
        if self.fail:
            raise CalendarError(self.fail)
        e = Event("new", title, start, end, all_day, False)
        self.added.append(e)
        return e

    def delete(self, event_id):
        if self.fail:
            raise CalendarError(self.fail)
        if self.gone:
            return False
        self.deleted.append(event_id)
        return True


@pytest.fixture
def clock():
    return Clock()


def make(clock, *events, fail=None):
    client = FakeClient(events, fail)
    return Calendar(client, clock=clock), client


def run(cal, name, **args):
    return dispatch(name, args, ToolContext(spotify=None, config=Config(), calendar=cal))


# --- listing -----------------------------------------------------------------------------------
def test_list_today_says_each_event_with_its_time(clock):
    cal, client = make(clock, event("presentation", 5, 21), event("gym", 6, 9))
    said = run(cal, "calendar_events", date=None, days=None)
    assert "presentation at 9 pm today" in said and "gym" not in said
    assert client.asked[0][0] == NOW  # today: from now on, so what's over isn't read out


def test_list_several_days(clock):
    cal, client = make(clock, event("presentation", 7, 18), event("dentist", 11))
    said = run(cal, "calendar_events", date="2026-12-07", days=7)
    assert "presentation at 6 pm on Monday" in said and "dentist, all day on Friday" in said
    assert client.asked[0] == (at(7), at(14))


def test_list_caps_at_six_and_says_how_many_more(clock):
    cal, _ = make(clock, *[event(f"thing {i}", 7, 8 + i) for i in range(8)])
    said = run(cal, "calendar_events", date="2026-12-07", days=1)
    assert "thing 5" in said and "thing 6" not in said and said.endswith("and 2 more.")


def test_list_days_capped_at_14(clock):
    cal, client = make(clock)
    run(cal, "calendar_events", date="2026-12-07", days=40)
    start, end = client.asked[0]
    assert end - start == timedelta(days=14)


def test_list_cut_to_14_days_says_how_far_it_looked(clock):
    cal, _ = make(clock, event("gym", 6, 9), event("exam", 24, 9))  # the exam is 19 days ahead
    said = run(cal, "calendar_events", date=None, days=30)
    assert "gym at 9 am tomorrow" in said and "exam" not in said
    assert "Only the next 14 days are covered" in said
    cal, _ = make(clock, event("exam", 24, 9))
    said = run(cal, "calendar_events", date=None, days=30)
    assert said.startswith("Nothing in your calendar then.") and "Only the next 14 days are covered" in said
    assert "Only the first 14 days are covered" in run(cal, "calendar_events", date="2026-12-07", days=40)


def test_list_within_14_days_does_not_mention_the_limit(clock):
    cal, _ = make(clock, event("gym", 6, 9))
    assert "covered" not in run(cal, "calendar_events", date=None, days=14)


@pytest.mark.parametrize("days, expected", [("7 days", 7), ("7", 7), (" 3 days ", 3), ("2 weeks", 14),
                                            ("seven", 1), ("a week", 1), ("inf", 1), (None, 1)])
def test_list_reads_a_day_count_written_as_text(clock, days, expected):
    cal, client = make(clock)
    run(cal, "calendar_events", date="2026-12-07", days=days)
    start, end = client.asked[0]
    assert end - start == timedelta(days=expected)  # one it can't read is the default, one day


def test_a_multi_day_event_still_running_is_said_with_its_end(clock):
    cal, _ = make(clock, Event("trip", "Trip", at(4), at(8), True, False))  # 4 to 7 December; today is the 5th
    assert run(cal, "calendar_events", date=None, days=None) == "In your calendar: Trip, all day until Monday."
    assert run(cal, "calendar_events", date="2026-12-06", days=1) == "In your calendar: Trip, all day until Monday."
    run(cal, "calendar_remove", which="trip", date=None)
    assert cal.question() == "Remove Trip, all day until Monday, sir?"


def test_a_multi_day_event_on_its_last_day_is_all_day_today(clock):
    cal, _ = make(clock, Event("conference", "Conference", at(3), at(6), True, False))  # 3 to 5 December
    assert run(cal, "calendar_events", date=None, days=None) == "In your calendar: Conference, all day today."


def test_a_multi_day_event_still_to_come_is_said_by_its_first_day(clock):
    cal, _ = make(clock, Event("fair", "Fair", at(7), at(10), True, False))
    assert run(cal, "calendar_events", date=None, days=7) == "In your calendar: Fair, all day on Monday."


def test_list_nothing(clock):
    cal, _ = make(clock)
    assert run(cal, "calendar_events", date="2026-12-07", days=1) == "Nothing in your calendar then."


def test_list_takes_what_a_small_model_sends(clock):
    cal, client = make(clock)
    run(cal, "calendar_events", date="tomorrow", days="3")
    assert client.asked[0] == (at(6), at(9))


# --- adding ------------------------------------------------------------------------------------
def test_add_with_a_time_uses_the_reminders_parser(clock):
    cal, client = make(clock)
    said = run(cal, "calendar_add", title="presentation", date="2026-12-07", at="6", period=None,
               duration_minutes=None, all_day=None)
    e = client.added[0]
    assert e.start == at(7, 18) and not e.all_day
    assert said == "Added presentation at 6 pm on Monday."


def test_add_defaults_to_an_hour(clock):
    cal, client = make(clock)
    run(cal, "calendar_add", title="call", date="2026-12-07", at="10:30", period="am", duration_minutes=None,
        all_day=None)
    assert client.added[0].end - client.added[0].start == timedelta(minutes=60)


def test_add_takes_a_length(clock):
    cal, client = make(clock)
    run(cal, "calendar_add", title="exam", date="2026-12-07", at="9", period="am", duration_minutes=180,
        all_day=None)
    assert client.added[0].end - client.added[0].start == timedelta(hours=3)


def test_add_with_no_time_is_all_day(clock):
    cal, client = make(clock)
    said = run(cal, "calendar_add", title="dentist", date="2026-12-11", at=None, period=None,
               duration_minutes=None, all_day=None)
    e = client.added[0]
    assert e.all_day and e.start == at(11) and e.end == at(12)
    assert said == "Added dentist, all day on Friday."


def test_add_all_day_with_no_date_is_today(clock):
    cal, client = make(clock)
    said = run(cal, "calendar_add", title="day off", date=None, at=None, period=None, duration_minutes=None,
               all_day=True)
    e = client.added[0]
    assert e.all_day and e.start == at(5) and e.end == at(6)
    assert said == "Added day off, all day today."


def test_add_with_no_date_or_time_asks(clock):
    cal, client = make(clock)
    said = run(cal, "calendar_add", title="dentist", date=None, at=None, period=None, duration_minutes=None,
               all_day=None)
    assert "When" in said and client.added == []


def test_add_without_a_title_asks(clock):
    cal, client = make(clock)
    said = run(cal, "calendar_add", title=" ", date="2026-12-07", at="6", period="pm", duration_minutes=None,
               all_day=None)
    assert "called" in said and client.added == []


# --- removing ----------------------------------------------------------------------------------
def test_remove_one_own_event_makes_it_pending(clock):
    cal, client = make(clock, event("presentation", 7, 18), event("gym", 8, 9))
    said = run(cal, "calendar_remove", which="the presentation", date=None)
    assert cal.pending.title == "presentation"
    assert cal.question() == "Remove presentation at 6 pm on Monday, sir?"
    assert said.startswith("Asked the user") and client.deleted == []


def test_remove_looks_30_days_ahead(clock):
    cal, client = make(clock)
    run(cal, "calendar_remove", which="presentation", date=None)
    start, end = client.asked[0]
    assert start == NOW and end - start == timedelta(days=30)


def test_remove_on_a_date(clock):
    cal, client = make(clock, event("gym", 7, 9), event("gym", 8, 9, id="gym2"))
    run(cal, "calendar_remove", which="gym", date="2026-12-08")
    assert cal.pending.id == "gym2"


def test_remove_several_matches_asks_which(clock):
    cal, _ = make(clock, event("gym", 7, 9), event("gym", 8, 9, id="gym2"))
    said = run(cal, "calendar_remove", which="gym", date=None)
    assert cal.pending is None
    assert "9 am on Monday" in said and "9 am on Tuesday" in said and "which" in said


def test_of_two_identical_events_one_is_asked_about(clock):
    cal, client = make(clock, event("presentation", 7, 18, id="a"), event("presentation", 7, 18, id="b"))
    said = run(cal, "calendar_remove", which="presentation", date="2026-12-07", at="6", period="pm")
    assert said == "Asked the user: Remove presentation at 6 pm on Monday, sir?"
    assert cal.confirm() == "Removed, sir." and client.deleted == ["a"]  # one of the two, not both
    client.stored = [e for e in client.stored if e.id != "a"]
    assert run(cal, "calendar_remove", which="presentation", date=None).startswith("Asked the user")
    assert cal.pending.id == "b"


def test_identical_events_with_other_people_are_still_refused(clock):
    cal, client = make(clock, event("meeting", 7, 10, id="a", shared=True),
                       event("meeting", 7, 10, id="b", shared=True))
    assert run(cal, "calendar_remove", which="meeting", date=None) == SHARED_MSG
    assert cal.pending is None and client.deleted == []


def test_a_second_removal_while_one_waits_keeps_the_first(clock):
    cal, client = make(clock, event("presentation", 7, 18), event("gym", 8, 9))
    first = run(cal, "calendar_remove", which="the presentation", date=None)
    second = run(cal, "calendar_remove", which="the gym", date=None)  # two in one reply from the AI
    assert first.startswith("Asked the user") and not second.startswith("Asked the user")
    assert "already waiting for the user's answer" in second and "the gym was not asked about" in second
    assert cal.question() == "Remove presentation at 6 pm on Monday, sir?"  # the one a yes removes
    assert cal.confirm() == "Removed, sir." and client.deleted == ["presentation"]
    assert run(cal, "calendar_remove", which="the gym", date=None).startswith("Asked the user")  # afterwards
    assert cal.pending.title == "gym"


def test_a_removal_that_lapsed_does_not_block_the_next(clock):
    cal, _ = make(clock, event("presentation", 7, 18), event("gym", 8, 9))
    run(cal, "calendar_remove", which="presentation", date=None)
    clock.t += 121
    assert run(cal, "calendar_remove", which="gym", date=None).startswith("Asked the user")
    assert cal.pending.title == "gym"


def test_remove_a_shared_event_is_refused(clock):
    cal, client = make(clock, event("team meeting", 7, 10, shared=True))
    assert run(cal, "calendar_remove", which="team meeting", date=None) == SHARED_MSG
    assert SHARED_MSG == "That one has other people on it, sir. Better remove it in Google Calendar."
    assert cal.pending is None and client.deleted == []


def test_remove_no_match(clock):
    cal, _ = make(clock, event("gym", 7, 9))
    said = run(cal, "calendar_remove", which="dentist", date=None)
    assert "dentist" in said and cal.pending is None


def test_confirm_deletes_and_clears(clock):
    cal, client = make(clock, event("presentation", 7, 18, id="abc"))
    run(cal, "calendar_remove", which="presentation", date=None)
    assert cal.confirm() == "Removed, sir."
    assert client.deleted == ["abc"] and cal.pending is None


def test_confirm_when_google_fails_says_so_and_clears(clock):
    cal, client = make(clock, event("presentation", 7, 18))
    run(cal, "calendar_remove", which="presentation", date=None)
    client.fail = "I can't reach your calendar right now, sir."
    assert cal.confirm() == "I can't reach your calendar right now, sir."
    assert cal.pending is None


def test_confirm_when_it_was_already_gone_says_so(clock):
    cal, client = make(clock, event("presentation", 7, 18))
    run(cal, "calendar_remove", which="presentation", date=None)
    client.gone = True  # removed on the phone since Jarvis asked
    assert cal.confirm() == "That one was already gone, sir."
    assert GONE_MSG == "That one was already gone, sir." and cal.pending is None


def test_pending_expires_after_two_minutes(clock):
    cal, client = make(clock, event("presentation", 7, 18))
    run(cal, "calendar_remove", which="presentation", date=None)
    clock.t += 121
    assert cal.pending is None
    cal.confirm()
    assert client.deleted == []


def test_drop_clears(clock):
    cal, client = make(clock, event("presentation", 7, 18))
    run(cal, "calendar_remove", which="presentation", date=None)
    assert cal.drop() is True and cal.pending is None and cal.drop() is False
    assert client.deleted == []


# --- not set up, or Google down ----------------------------------------------------------------
@pytest.mark.parametrize("name", ["calendar_events", "calendar_add", "calendar_remove", "calendar_next"])
def test_not_connected_says_so(clock, name):
    assert run(Calendar(None, clock=clock), name, which="x", title="x", date="2026-12-07", at="6") \
        == NOT_CONNECTED_MSG
    assert NOT_CONNECTED_MSG == "Your calendar isn't connected yet, sir. Run Jarvis setup."


def test_no_calendar_at_all_says_not_connected():
    assert dispatch("calendar_events", {}, ToolContext(spotify=None, config=Config())) == NOT_CONNECTED_MSG


def test_google_down_says_so(clock):
    cal, _ = make(clock, fail="I can't reach your calendar right now, sir.")
    assert run(cal, "calendar_events", date=None, days=None) == "I can't reach your calendar right now, sir."


def test_calendar_tools_are_offered():
    names = {t["name"] for t in TOOLS}
    assert {"calendar_events", "calendar_add", "calendar_remove"} <= names


# --- for the briefing --------------------------------------------------------------------------
def test_today_events_from_now_to_midnight(clock):
    cal, client = make(clock, event("presentation", 5, 21), event("gym", 6, 9))
    assert [e.title for e in cal.today_events()] == ["presentation"]
    assert client.asked[0] == (NOW, at(6))


def test_today_events_when_down_or_not_connected(clock):
    cal, _ = make(clock, fail="I can't reach your calendar right now, sir.")
    assert cal.today_events() is None
    assert Calendar(None, clock=clock).today_events() is None


# --- final review fixes ------------------------------------------------------------------------
def test_a_loose_match_is_never_made_pending(clock):
    # "with" alone must not pick "Lunch with Anna" for "the call with the bank"
    cal, _ = make(clock, event("Lunch with Anna", 6, 13))
    said = run(cal, "calendar_remove", which="the call with the bank", date=None)
    assert cal.pending is None and "Lunch with Anna" not in said


def test_a_partial_match_is_offered_not_made_pending(clock):
    cal, _ = make(clock, event("dentist appointment Dr Tamm", 7, 10))
    said = run(cal, "calendar_remove", which="dentist checkup", date=None)
    assert cal.pending is None
    assert "dentist appointment Dr Tamm" in said and "exact title" in said
    run(cal, "calendar_remove", which="dentist appointment Dr Tamm", date=None)
    assert cal.pending is not None


def test_remove_by_time_on_a_day_with_two(clock):
    cal, _ = make(clock, event("standup", 6, 9, id="morning"), event("standup", 6, 15, id="afternoon"))
    said = run(cal, "calendar_remove", which="standup", date="2026-12-06", at=None, period=None)
    assert "9 am tomorrow" in said and "3 pm tomorrow" in said and "time" in said
    run(cal, "calendar_remove", which="standup", date="2026-12-06", at="3", period=None)
    assert cal.pending.id == "afternoon"


def test_remove_an_event_whose_title_is_only_everyday_words(clock):
    cal, _ = make(clock, event("Appointment", 7, 10), event("gym", 8, 9))
    run(cal, "calendar_remove", which="the appointment", date=None)
    assert cal.question() == "Remove Appointment at 10 am on Monday, sir?"


def test_remove_an_event_named_only_by_its_time(clock):
    cal, _ = make(clock, event("dentist", 7, 10), event("gym", 7, 15))
    run(cal, "calendar_remove", which="the event", date="2026-12-07", at="3", period="pm")
    assert cal.question() == "Remove gym at 3 pm on Monday, sir?"


def test_no_name_and_several_events_is_still_no_match(clock):
    cal, _ = make(clock, event("dentist", 7, 10), event("gym", 8, 9))
    said = run(cal, "calendar_remove", which="it", date=None)
    assert cal.pending is None and "Nothing called it" in said
    said = run(cal, "calendar_remove", which="the event", date=None)  # no title is just "event"
    assert cal.pending is None and "Nothing called the event" in said


def test_same_title_and_start_but_different_ends_are_not_identical(clock):
    cal, client = make(clock, event("presentation", 7, 18, id="a", minutes=30),
                       event("presentation", 7, 18, id="b", minutes=90))
    said = run(cal, "calendar_remove", which="presentation", date="2026-12-07")
    assert said.startswith("Several match") and cal.pending is None and client.deleted == []


def test_listing_includes_events_of_other_calendars(clock):
    cal, _ = make(clock, event("physics lesson", 7, 9, shared=True, own=False), event("dentist", 7, 15))
    out = run(cal, "calendar_events", date="2026-12-07")
    assert "physics lesson" in out and "dentist" in out


def test_remove_an_event_of_another_calendar_is_refused(clock):
    cal, client = make(clock, event("physics lesson", 7, 9, shared=True, own=False))
    assert run(cal, "calendar_remove", which="physics lesson", date=None) == NOT_OWN_MSG
    assert NOT_OWN_MSG == "That one isn't in your own calendar, sir. I can only remove your own events."
    assert cal.pending is None and client.deleted == []


def test_remove_a_loose_match_of_another_calendar_is_refused_too(clock):
    cal, _ = make(clock, event("physics lesson", 7, 9, own=False))
    assert run(cal, "calendar_remove", which="physics exam", date=None) == NOT_OWN_MSG
    assert cal.pending is None


def test_remove_when_own_and_not_own_both_match_only_the_own_is_asked_about(clock):
    cal, client = make(clock, event("meeting", 7, 10, id="school", own=False),
                       event("meeting", 8, 11, id="mine"))
    out = run(cal, "calendar_remove", which="meeting", date=None)
    assert out.startswith("Asked the user") and cal.pending.id == "mine"
    cal.confirm()
    assert client.deleted == ["mine"]


def test_remove_own_and_not_own_same_title_same_time_asks_about_the_own(clock):
    cal, _ = make(clock, event("meeting", 7, 10, id="school", own=False), event("meeting", 7, 10, id="mine"))
    run(cal, "calendar_remove", which="meeting", date=None)
    assert cal.pending.id == "mine"


def test_an_own_event_with_other_people_is_still_refused_as_shared(clock):
    cal, _ = make(clock, event("team meeting", 7, 10, shared=True))
    assert run(cal, "calendar_remove", which="team meeting", date=None) == SHARED_MSG


# --- the next lesson, and the bus to it -------------------------------------------------------------------
import time as _time  # noqa: E402

from jarvis.tools.buses import Plan, Ride  # noqa: E402

BUS_CONFIG = Config(bus_from="Raeplats", bus_to="Tartu Näitused", walk_minutes=5, arrive_early_minutes=5)


def stamp(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute).astimezone()


def ride(line, dep, arr, live=False):
    return Ride(line, stamp(8, *dep), stamp(8, *arr), live, "Raeplats")


class FakeBuses:
    def __init__(self, plan=None, raises=None):
        self.answer, self.raises, self.calls = plan, raises, []

    def plan(self, from_name, to_name, arrive_by, not_before=None):
        self.calls.append((from_name, to_name, arrive_by, not_before))
        if self.raises:
            raise self.raises
        return self.answer


def lesson(title="Thermodynamics", start=(8, 10, 15), minutes=90, location="room 214", **kw):
    day, hour, minute = start
    at_ = stamp(day, hour, minute)
    return Event(title, title, at_, at_ + timedelta(minutes=minutes), False, False, False, location)


def next_at(day, hour, minute, *events, config=BUS_CONFIG, buses=None, fail=None):
    client = FakeClient(events, fail)
    clock = lambda: stamp(day, hour, minute).timestamp()  # noqa: E731
    return Calendar(client, clock=clock, config=config, buses=buses), client


def ask_next(cal):
    return dispatch("calendar_next", {}, ToolContext(spotify=None, config=Config(), calendar=cal))


GOOD = Plan(ride("31R", (10, 2), (10, 8)), None)


def test_next_lesson_later_today_says_time_place_bus_and_when_to_leave():
    buses = FakeBuses(GOOD)
    cal, client = next_at(8, 9, 30, lesson(), buses=buses)
    assert ask_next(cal) == ("Next is Thermodynamics at 10:15 am in room 214, sir. "
                             "Take the 31R at 10:02 am from Raeplats; leave home by 9:57 am.")
    # the arrive-by time is the start less arrive_early_minutes; the first bus to catch is after the walk
    assert buses.calls == [("Raeplats", "Tartu Näitused", stamp(8, 10, 10), stamp(8, 9, 35))]
    assert client.asked[0][0] == stamp(8, 9, 30) and client.asked[0][1] == stamp(8, 9, 30) + timedelta(days=7)


def test_live_times_are_said():
    cal, _ = next_at(8, 9, 30, lesson(), buses=FakeBuses(Plan(ride("31R", (10, 5), (10, 11), live=True), None)))
    assert ask_next(cal).endswith("Take the 31R at 10:05 am from Raeplats, by live times; leave home by 10 am.")


def test_walk_and_arrive_early_settings_are_used():
    buses = FakeBuses(GOOD)
    cal, _ = next_at(8, 9, 30, lesson(), buses=buses, config=Config(bus_from="Raeplats", bus_to="X",
                                                                      walk_minutes=12, arrive_early_minutes=20))
    assert "leave home by 9:50 am." in ask_next(cal)
    assert buses.calls[0][2:] == (stamp(8, 9, 55), stamp(8, 9, 42))


def test_next_lesson_tomorrow_is_said_by_the_day():
    cal, _ = next_at(7, 20, 0, lesson(), buses=FakeBuses(GOOD))
    assert ask_next(cal).startswith("Next is Thermodynamics at 10:15 am tomorrow in room 214, sir. Take the 31R")


def test_next_lesson_in_a_few_days_is_said_by_the_weekday():
    cal, _ = next_at(5, 20, 0, lesson(start=(8, 10, 15)), buses=FakeBuses(GOOD))
    assert ask_next(cal).startswith("Next is Thermodynamics at 10:15 am on Tuesday in room 214, sir.")


def test_a_lesson_in_progress_is_said_without_a_bus():
    buses = FakeBuses(GOOD)
    cal, _ = next_at(8, 10, 30, lesson(), buses=buses)
    assert ask_next(cal) == "You're in Thermodynamics until 11:45 am, sir."
    assert buses.calls == []


def test_the_next_one_is_the_first_that_has_not_ended_timed_events_only():
    over = lesson("Matemaatika", (8, 8, 0), 60)
    all_day = Event("holiday", "holiday", stamp(8, 0), stamp(9, 0), True, False, False)
    later = lesson("Füüsika", (8, 12, 15))
    cal, _ = next_at(8, 9, 30, later, all_day, over, lesson(), buses=FakeBuses(GOOD))
    assert ask_next(cal).startswith("Next is Thermodynamics at 10:15 am")


def test_a_lesson_without_a_place_says_none():
    cal, _ = next_at(8, 9, 30, lesson(location=""), buses=FakeBuses(GOOD))
    assert ask_next(cal).startswith("Next is Thermodynamics at 10:15 am, sir. Take the 31R")


def test_no_bus_settings_means_time_and_place_only():
    for config in (Config(), Config(bus_from="Raeplats"), Config(bus_to="Tartu Näitused"), Config(bus_from="  ", bus_to="x")):
        buses = FakeBuses(GOOD)
        cal, _ = next_at(8, 9, 30, lesson(), buses=buses, config=config)
        assert ask_next(cal) == "Next is Thermodynamics at 10:15 am in room 214, sir."
        assert buses.calls == []
    cal, _ = next_at(8, 9, 30, lesson(), config=None)
    assert ask_next(cal) == "Next is Thermodynamics at 10:15 am in room 214, sir."


def test_a_bus_that_leaves_later_than_the_early_one_still_makes_it_but_tight():
    # nothing gets there 5 minutes early any more, but the next bus is still in time for the lesson itself
    cal, _ = next_at(8, 9, 56, lesson(), buses=FakeBuses(Plan(None, ride("31R", (10, 2), (10, 12)))))
    assert ask_next(cal).endswith("Take the 31R at 10:02 am from Raeplats and leave home by 9:57 am; "
                                  "it gets there at 10:12 am, cutting it fine.")


def test_no_bus_makes_it():
    cal, _ = next_at(8, 10, 0, lesson(), buses=FakeBuses(Plan(None, ride("6", (10, 19), (10, 27)))))
    assert ask_next(cal) == "Next is Thermodynamics at 10:15 am in room 214. You won't make it by bus now, sir; " \
                            "the next one gets there at 10:27 am."


def test_no_bus_at_all_found():
    cal, _ = next_at(8, 10, 0, lesson(), buses=FakeBuses(Plan(None, None)))
    assert ask_next(cal) == ("Next is Thermodynamics at 10:15 am in room 214. "
                             "I can't find a bus that gets you there in time, sir.")


def test_bus_api_down_still_says_the_lesson():
    cal, _ = next_at(8, 9, 30, lesson(), buses=FakeBuses(None))
    assert ask_next(cal) == "Next is Thermodynamics at 10:15 am in room 214. I can't reach the bus timetable, sir."


def test_a_bus_lookup_that_breaks_is_the_same_as_down():
    cal, _ = next_at(8, 9, 30, lesson(), buses=FakeBuses(raises=RuntimeError("boom")))
    assert ask_next(cal).endswith("I can't reach the bus timetable, sir.")


def test_nothing_in_the_next_week():
    far = lesson(start=(16, 10, 15))  # 8 days later
    cal, _ = next_at(8, 9, 30, far, lesson("Matemaatika", (8, 8, 0), 60), buses=FakeBuses(GOOD))
    assert ask_next(cal) == "Nothing in your calendar for the next week, sir."


def test_calendar_trouble_is_said_as_it_is():
    cal, _ = next_at(8, 9, 30, fail="I can't reach your calendar right now, sir.")
    assert ask_next(cal) == "I can't reach your calendar right now, sir."


def test_next_without_a_calendar_says_not_connected():
    assert ask_next(None) == NOT_CONNECTED_MSG


def test_the_tool_is_listed_and_takes_nothing():
    tool = next(t for t in TOOLS if t["name"] == "calendar_next")
    assert tool["input_schema"]["properties"] == {} and not tool.get("strict")
    assert "next lesson" in tool["description"]


# the whole way, on the real answers of the bus API
@pytest.mark.skipif(datetime(2026, 12, 8).astimezone().utcoffset() != timedelta(hours=2),
                    reason="the captured bus times are in Estonian winter time")
def test_next_lesson_with_the_real_bus_answers():
    import httpx  # noqa: F401
    from test_buses import Api
    from jarvis.tools.buses import Buses

    cal, _ = next_at(8, 9, 30, lesson(), buses=Buses())
    with Api():
        said = ask_next(cal)
    assert said == ("Next is Thermodynamics at 10:15 am in room 214, sir. "
                    "Take the 31R at 10:02 am from Raeplats; leave home by 9:57 am.")
    cal, _ = next_at(8, 9, 58, lesson(), buses=Buses())
    with Api():
        assert "You won't make it by bus now, sir; the next one gets there at 10:27 am." in ask_next(cal)


# --- the briefing's sentence -------------------------------------------------------------------------------
def test_the_briefing_sentence_for_the_first_timed_event_still_ahead():
    cal, _ = next_at(8, 9, 30, buses=FakeBuses(GOOD))
    events = [Event("holiday", "holiday", stamp(8, 0), stamp(9, 0), True, False, False),
              lesson("Füüsika", (8, 12, 15)), lesson(), lesson("Matemaatika", (8, 8, 0), 60)]
    assert cal.lesson_line(events, stamp(8, 9, 30).timestamp()) == (
        "First up is Thermodynamics in room 214. Take the 31R at 10:02 am from Raeplats; leave home by 9:57 am.")


def test_the_briefing_sentence_needs_a_timed_event_still_to_come_and_bus_settings():
    now = stamp(8, 9, 30).timestamp()
    cal, _ = next_at(8, 9, 30, buses=FakeBuses(GOOD))
    assert cal.lesson_line([], now) is None
    assert cal.lesson_line([lesson("Matemaatika", (8, 8, 0), 60)], now) is None  # over
    assert cal.lesson_line([lesson(start=(8, 9, 0))], now) is None  # already running
    assert cal.lesson_line([Event("x", "x", stamp(8, 0), stamp(9, 0), True, False, False)], now) is None
    plain, _ = next_at(8, 9, 30, config=Config())
    assert plain.lesson_line([lesson()], now) is None


def test_the_briefing_sentence_is_left_out_when_the_bus_api_is_down():
    cal, _ = next_at(8, 9, 30, buses=FakeBuses(None))
    assert cal.lesson_line([lesson()], stamp(8, 9, 30).timestamp()) is None
    cal, _ = next_at(8, 9, 30, buses=FakeBuses(raises=RuntimeError("boom")))
    assert cal.lesson_line([lesson()], stamp(8, 9, 30).timestamp()) is None


def test_the_briefing_sentence_when_no_bus_makes_it():
    cal, _ = next_at(8, 10, 0, buses=FakeBuses(Plan(None, ride("6", (10, 19), (10, 27)))))
    assert cal.lesson_line([lesson()], stamp(8, 10, 0).timestamp()) == (
        "First up is Thermodynamics in room 214. You won't make it by bus now, sir; the next one gets there at 10:27 am.")


# --- bus_places: advice only where the bus goes ----------------------------------------------------------
PLACES = Config(bus_from="Raeplats", bus_to="Tartu Näitused", bus_places=["Näitused", "Kampus"])


def test_bus_places_give_advice_for_a_matching_location_ignoring_case_and_accents():
    for where in ("Kampus 56 - A105", "tartu NAITUSED hall"):
        buses = FakeBuses(GOOD)
        cal, _ = next_at(8, 9, 30, lesson(location=where), buses=buses, config=PLACES)
        assert "Take the 31R" in ask_next(cal)
        assert len(buses.calls) == 1


def test_bus_places_other_location_gets_time_and_place_only():
    buses = FakeBuses(GOOD)
    cal, _ = next_at(8, 9, 30, lesson(location="Main St 18"), buses=buses, config=PLACES)
    assert ask_next(cal) == "Next is Thermodynamics at 10:15 am in Main St 18, sir."
    assert buses.calls == []


def test_bus_places_no_location_still_gets_advice():
    buses = FakeBuses(GOOD)
    cal, _ = next_at(8, 9, 30, lesson(location=""), buses=buses, config=PLACES)
    assert "Take the 31R" in ask_next(cal)


def test_bus_places_empty_means_advice_everywhere():
    cal, _ = next_at(8, 9, 30, lesson(location="Main St 18"), buses=FakeBuses(GOOD), config=BUS_CONFIG)
    assert "Take the 31R" in ask_next(cal)


def test_bus_places_apply_to_the_briefing_line_too():
    buses = FakeBuses(GOOD)
    cal, _ = next_at(8, 7, 0, buses=buses, config=PLACES)
    now = stamp(8, 7).timestamp()
    assert cal.lesson_line([lesson(location="Main St 18")], now) is None
    assert buses.calls == []
    assert "31R" in cal.lesson_line([lesson(location="Kampus 56 - A105")], now)


# --- an event in progress doesn't hide the next one ------------------------------------------------------
def test_in_progress_event_is_said_and_then_the_next_with_its_bus():
    buses = FakeBuses(GOOD)
    now = lesson("Thermodynamics", (8, 9, 0), 45, location="A105")
    nxt = lesson("Matemaatika", (8, 10, 15), location="Kampus 56 - A105")
    cal, _ = next_at(8, 9, 30, nxt, now, buses=buses)
    assert ask_next(cal) == ("You're in Thermodynamics until 9:45 am, sir. Next is Matemaatika at 10:15 am in "
                             "Kampus 56 - A105, sir. Take the 31R at 10:02 am from Raeplats; leave home by 9:57 am.")
    assert len(buses.calls) == 1 and buses.calls[0][2] == stamp(8, 10, 10)


def test_in_progress_with_nothing_after_it_is_as_before():
    cal, _ = next_at(8, 10, 30, lesson(), buses=FakeBuses(GOOD))
    assert ask_next(cal) == "You're in Thermodynamics until 11:45 am, sir."


def test_in_progress_skips_another_overlapping_event_that_already_started():
    a = lesson("A", (8, 9, 0), 60, location="")
    b = lesson("B", (8, 9, 10), 60, location="")
    c = lesson("C", (8, 12, 0), 60, location="")
    cal, _ = next_at(8, 9, 30, a, b, c, config=Config())
    out = ask_next(cal)
    assert out.startswith("You're in A until 10 am, sir. Next is C at 12 pm")


def test_a_stop_with_sir_in_its_name_does_not_drop_the_sir():
    plan = Plan(Ride("31R", stamp(8, 10, 2), stamp(8, 10, 8), False, "Kasirge"), None)
    cal, _ = next_at(8, 9, 30, lesson(), buses=FakeBuses(plan))
    assert ask_next(cal) == ("Next is Thermodynamics at 10:15 am in room 214, sir. "
                             "Take the 31R at 10:02 am from Kasirge; leave home by 9:57 am.")


def test_the_briefing_line_keeps_the_capital_of_i_cant():
    cal, _ = next_at(8, 7, 0, buses=FakeBuses(Plan(None, None)))
    assert cal.lesson_line([lesson()], stamp(8, 7).timestamp()) == (
        "First up is Thermodynamics in room 214. I can't find a bus that gets you there in time, sir.")
