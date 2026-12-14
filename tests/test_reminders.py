from datetime import datetime

import pytest

from jarvis.reminders import resolve_due, say_clock, say_duration, say_when


def ts(*args) -> float:
    """Local wall-clock time -> epoch seconds (as the store keeps them)."""
    return datetime(*args).timestamp()


NOW = ts(2026, 12, 4, 15, 0)  # Friday 4 December 2026, 3 pm


# --- working out when -----------------------------------------------------------------------
def test_in_minutes_is_exact():
    assert resolve_due(NOW, in_minutes=20) == NOW + 20 * 60
    assert resolve_due(NOW, in_minutes=0.5) == NOW + 30


@pytest.mark.parametrize("at, period, due", [
    ("7:00", None, ts(2026, 12, 4, 19, 0)),  # "at 7" at 3 pm: this evening
    ("19:00", None, ts(2026, 12, 4, 19, 0)),
    ("7:30", "pm", ts(2026, 12, 4, 19, 30)),
    ("7", "am", ts(2026, 12, 5, 7, 0)),  # already past today: tomorrow
    ("16:15", None, ts(2026, 12, 4, 16, 15)),
    ("3:00", None, ts(2026, 12, 5, 3, 0)),  # 3 pm is exactly now, not the future: 3 am tomorrow
])
def test_at_next_time_it_comes_round(at, period, due):
    assert resolve_due(NOW, at=at, period=period) == due


def test_at_with_hour_past_both_halves_rolls_to_tomorrow():
    late = ts(2026, 12, 4, 20, 0)
    assert resolve_due(late, at="7:00") == ts(2026, 12, 5, 7, 0)
    assert resolve_due(late, at="12:00") == ts(2026, 12, 5, 0, 0)


@pytest.mark.parametrize("at, period, due", [
    ("9:00", None, ts(2026, 12, 7, 9, 0)),  # "Monday at 9": morning
    ("3", None, ts(2026, 12, 7, 15, 0)),  # "Monday at 3": afternoon, not 3 am
    ("12", None, ts(2026, 12, 7, 12, 0)),  # noon
    ("9", "pm", ts(2026, 12, 7, 21, 0)),
    ("0:30", None, ts(2026, 12, 7, 0, 30)),
])
def test_at_on_a_date(at, period, due):
    assert resolve_due(NOW, at=at, period=period, date="2026-12-07") == due


def test_at_stays_on_the_hour_across_a_clock_change():
    # Clocks go forward overnight here (Estonia, 28 March 2027); on a PC without summer time this is plain arithmetic.
    assert resolve_due(ts(2027, 3, 27, 20, 0), at="7:00") == ts(2027, 3, 28, 7, 0)


@pytest.mark.parametrize("at, period, date, due", [
    ("7pm", None, None, ts(2026, 12, 4, 19, 0)),  # small models write times their own way
    ("7:30 PM", None, None, ts(2026, 12, 4, 19, 30)),
    ("7 a.m.", None, None, ts(2026, 12, 5, 7, 0)),
    ("19:00:00", None, None, ts(2026, 12, 4, 19, 0)),
    ("19.30", None, None, ts(2026, 12, 4, 19, 30)),
    ("7:00", "PM", None, ts(2026, 12, 4, 19, 0)),
    ("9:00", None, "tomorrow", ts(2026, 12, 5, 9, 0)),
    ("18:00", None, "today", ts(2026, 12, 4, 18, 0)),
    ("9:00", None, "2026-12-07T00:00:00", ts(2026, 12, 7, 9, 0)),
])
def test_lenient_with_how_times_are_written(at, period, date, due):
    assert resolve_due(NOW, at=at, period=period, date=date) == due


def test_in_minutes_wins_over_at():
    assert resolve_due(NOW, in_minutes=5, at="7:00") == NOW + 300


@pytest.mark.parametrize("kwargs, words", [
    ({}, "ask the user when"),
    ({"at": "seven"}, "H:MM"),
    ({"at": "25:00"}, "H:MM"),
    ({"at": "7:00", "date": "Friday"}, "YYYY-MM-DD"),
    ({"at": "9:00", "date": "2026-12-01"}, "already passed"),
    ({"at": "14:00", "date": "2026-12-04"}, "already passed"),
    ({"at": "9:00", "date": "2028-01-01"}, "more than a year"),
    ({"in_minutes": 0}, "in the future"),
    ({"in_minutes": -5}, "in the future"),
])
def test_bad_times_explain_themselves(kwargs, words):
    with pytest.raises(ValueError, match=words):
        resolve_due(NOW, **kwargs)


def test_date_today_with_time_later_today():
    assert resolve_due(NOW, at="18:00", date="2026-12-04") == ts(2026, 12, 4, 18, 0)


@pytest.mark.parametrize("date", ["today", "2026-12-04"])
def test_today_at_an_hour_without_am_or_pm_is_the_one_still_ahead(date):
    assert resolve_due(NOW, at="7", date=date) == ts(2026, 12, 4, 19, 0)  # at 3 pm: this evening
    assert resolve_due(ts(2026, 12, 4, 6, 0), at="7", date=date) == ts(2026, 12, 4, 7, 0)  # at 6 am: soon
    with pytest.raises(ValueError, match="already passed"):
        resolve_due(ts(2026, 12, 4, 20, 0), at="7", date=date)
    assert resolve_due(NOW, at="7", date="tomorrow") == ts(2026, 12, 5, 7, 0)  # another day: still the morning


# --- saying it ------------------------------------------------------------------------------
@pytest.mark.parametrize("when, said", [
    (ts(2026, 12, 4, 19, 0), "7 pm"),
    (ts(2026, 12, 4, 7, 30), "7:30 am"),
    (ts(2026, 12, 4, 12, 0), "12 pm"),
    (ts(2026, 12, 4, 0, 5), "12:05 am"),
])
def test_say_clock(when, said):
    assert say_clock(when) == said


@pytest.mark.parametrize("when, said", [
    (ts(2026, 12, 4, 19, 0), "7 pm today"),
    (ts(2026, 12, 5, 9, 0), "9 am tomorrow"),
    (ts(2026, 12, 9, 9, 0), "9 am on Wednesday"),
    (ts(2026, 12, 12, 9, 0), "9 am on 12 December"),
    (ts(2026, 12, 3, 19, 0), "7 pm yesterday"),
])
def test_say_when(when, said):
    assert say_when(when, NOW) == said


@pytest.mark.parametrize("seconds, said", [
    (45, "45 seconds"), (1, "1 second"), (60, "1 minute"), (600, "10 minutes"), (90, "1 minute and 30 seconds"),
    (3600, "1 hour"), (4500, "1 hour and 15 minutes"), (7200, "2 hours"), (5410, "1 hour and 30 minutes"),
    (272.4, "4 minutes and 32 seconds"), (86400, "1 day"), (2 * 86400 + 18 * 3600, "2 days and 18 hours"),
    (86400 + 1800, "1 day"),
])
def test_say_duration(seconds, said):
    assert say_duration(seconds) == said


# --- the store ------------------------------------------------------------------------------
import json  # noqa: E402
import threading  # noqa: E402

from jarvis.reminders import Reminders, announcement  # noqa: E402


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def store(tmp_path, clock=None):
    return Reminders(tmp_path / "reminders.json", clock=clock or Clock())


def test_timers_and_reminders_are_kept_in_due_order_and_saved(tmp_path):
    r = store(tmp_path)
    r.add_reminder("call mum", NOW + 3600)
    pasta = r.add_timer(600, "pasta")
    assert [(i.kind, i.text) for i in r.items()] == [("timer", "pasta"), ("reminder", "call mum")]
    assert pasta.due == NOW + 600 and pasta.seconds == 600
    again = store(tmp_path)
    assert [(i.id, i.kind, i.text, i.due) for i in again.items()] == [(i.id, i.kind, i.text, i.due) for i in r.items()]


@pytest.mark.parametrize("seconds", [0.4, 86401])
def test_timer_length_limits(tmp_path, seconds):
    with pytest.raises(ValueError, match="one second to 24 hours"):
        store(tmp_path).add_timer(seconds)


def test_at_most_50_at_once(tmp_path):
    r = store(tmp_path)
    for i in range(50):
        r.add_timer(60 + i)
    with pytest.raises(ValueError, match="cancel some first"):
        r.add_reminder("one too many", NOW + 60)


def test_reminder_needs_words(tmp_path):
    with pytest.raises(ValueError, match="remind"):
        store(tmp_path).add_reminder("  ", NOW + 60)


def test_due_items_are_taken_out_and_saved_before_they_are_said(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(60, "tea")
    r.add_reminder("call mum", NOW + 3600)
    assert r.pop_due() == []
    clock.t = NOW + 61
    assert [i.text for i in r.pop_due()] == ["tea"]
    assert r.pop_due() == []  # never twice
    assert [i.text for i in store(tmp_path, clock).items()] == ["call mum"]  # and not after a restart either


def test_check_hands_due_items_on_once_and_survives_a_failing_handler(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(60, "tea")
    got = []
    clock.t = NOW + 60
    r.check(lambda items: got.append([i.text for i in items]))
    r.check(lambda items: got.append("again"))
    assert got == [["tea"]]
    r.add_timer(1)
    clock.t += 1
    r.check(lambda items: 1 / 0)  # logged, not raised
    assert r.items() == []


def test_nothing_is_taken_out_while_not_ready(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(60, "tea")
    clock.t = NOW + 60
    got = []
    r.check(got.append, ready=lambda: False)  # Jarvis is paused: it stays saved until it can be said
    assert got == [] and [i.text for i in store(tmp_path, clock).items()] == ["tea"]
    r.check(lambda items: got.append([i.text for i in items]), ready=lambda: True)
    assert got == [["tea"]]


@pytest.mark.parametrize("content", ["not json {", '{"items": "nope"}', "[]", ""])
def test_damaged_file_starts_empty(tmp_path, content):
    (tmp_path / "reminders.json").write_text(content, encoding="utf-8")
    assert store(tmp_path).items() == []


def test_bad_entries_are_skipped(tmp_path):
    good = {"id": "a1", "kind": "timer", "text": "tea", "due": NOW + 60, "seconds": 60}
    bad = [{"id": "b", "kind": "alarm", "text": "x", "due": NOW}, {"kind": "timer"}, "junk",
           {"id": "c", "kind": "reminder", "text": "x", "due": "soon", "seconds": 0}]
    (tmp_path / "reminders.json").write_text(json.dumps({"items": [good, *bad]}), encoding="utf-8")
    assert [i.id for i in store(tmp_path).items()] == ["a1"]


def test_snooze_brings_back_what_just_went_off(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_reminder("call mum", NOW + 60)
    assert r.snooze() == []  # nothing has gone off
    clock.t = NOW + 60
    r.pop_due()
    clock.t = NOW + 90
    again = r.snooze(5)
    assert [(i.text, i.due) for i in again] == [("call mum", NOW + 90 + 300)]
    assert r.snooze() == []  # once per going off


def test_snooze_only_soon_after(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(60)
    clock.t = NOW + 60
    r.pop_due()
    clock.t += 31 * 60
    assert r.snooze() == []


def test_snooze_brings_back_everything_that_went_off_seconds_apart(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(600, "pasta")
    clock.t += 5
    r.add_timer(600, "sauce")
    clock.t = NOW + 600
    assert [i.text for i in r.pop_due()] == ["pasta"]
    clock.t += 5
    assert [i.text for i in r.pop_due()] == ["sauce"]  # while the pasta timer is still being said or answered
    clock.t += 4
    assert [i.text for i in r.snooze(5)] == ["pasta", "sauce"]
    assert [(i.text, i.due) for i in r.items()] == [("pasta", clock.t + 300), ("sauce", clock.t + 300)]
    assert r.snooze() == []  # once per going off


def test_snooze_leaves_what_went_off_minutes_before(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(60, "pasta")
    r.add_timer(600, "tea")
    clock.t = NOW + 60
    r.pop_due()
    clock.t = NOW + 600
    r.pop_due()
    assert [i.text for i in r.snooze()] == ["tea"]  # the pasta timer was said and done with long ago


def make_three(tmp_path):
    r = store(tmp_path)
    r.add_timer(600, "pasta")
    r.add_timer(300)
    r.add_reminder("call mum", NOW + 3600)
    return r


@pytest.mark.parametrize("which, found, everything", [
    ("pasta", ["pasta"], False),
    ("the pasta timer", ["pasta"], False),
    ("call mum", ["call mum"], False),
    ("the reminder", ["call mum"], False),
    ("timer", ["", "pasta"], False),  # two timers: which one?
    ("all", ["", "pasta", "call mum"], True),
    ("all timers", ["", "pasta"], True),
    ("everything", ["", "pasta", "call mum"], True),
    ("dentist", [], False),
    ("", ["", "pasta", "call mum"], False),
])
def test_find(tmp_path, which, found, everything):
    items, all_of_them = make_three(tmp_path).find(which)
    assert [i.text for i in items] == found and all_of_them is everything


@pytest.mark.parametrize("which, found", [
    ("the 45 minute timer", [45]),
    ("the 30 minute timer", []),  # "minute" alone names nothing, and "30 minutes" is not "1 hour and 30 minutes"
    ("minute", []),
    ("the hour timer", []),
    ("the 1 hour timer", []),
    ("an hour and thirty minutes", [90]),  # said another way; not the timer for 30 minutes, were there one
    ("the 90 minute timer", [90]),  # the same length, said another way
    ("timer for 1 hour and 30 minutes", [90]),
    ("1.5 hours", [90]),
    ("the 45 minute and 90 minute timers", [45, 90]),
])
def test_find_a_timer_by_its_length(tmp_path, which, found):
    r = store(tmp_path)
    r.add_timer(45 * 60)
    r.add_timer(90 * 60)
    assert [i.seconds / 60 for i in r.find(which)[0]] == found


def test_a_length_with_and_in_it_is_one_timer_when_there_is_one(tmp_path):
    r = store(tmp_path)
    for minutes in (30, 60, 90):
        r.add_timer(minutes * 60)
    assert [i.seconds / 60 for i in r.find("the 1 hour and 30 minute timer")[0]] == [90]
    r.cancel(r.items()[2].id)
    assert [i.seconds / 60 for i in r.find("the 1 hour and 30 minute timers")[0]] == [60, 30]  # each part a timer


@pytest.mark.parametrize("which, found", [
    ("the 7 pm reminder", ["call mum"]),
    ("7pm", ["call mum"]),
    ("the 7:00 PM one", ["call mum"]),
    ("the 7 p.m. reminder", ["call mum"]),
    ("the 7 a.m. reminder", []),
    ("the 7 o'clock reminder", ["call mum"]),
    ("the 7 am reminder", []),  # "7" is only half of the time said
    ("the 8 pm reminder", []),  # and so is "pm"
    ("pm", []),
    ("the 9:30 reminder", ["pay rent"]),
    ("9:30 am", ["pay rent"]),
    ("the 9 am reminder", []),
    ("pay rent at 9:30", ["pay rent"]),
])
def test_find_a_reminder_by_its_time(tmp_path, which, found):
    r = store(tmp_path)
    r.add_reminder("call mum", ts(2026, 12, 4, 19, 0))
    r.add_reminder("pay rent", ts(2026, 12, 5, 9, 30))
    assert [i.text for i in r.find(which)[0]] == found


def test_cancel(tmp_path):
    r = make_three(tmp_path)
    pasta = r.find("pasta")[0][0]
    assert r.cancel(pasta.id) == pasta and r.cancel(pasta.id) is None
    assert [i.text for i in store(tmp_path).items()] == ["", "call mum"]


def test_listeners_hear_every_change(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    calls = []
    r.add_listener(lambda: calls.append(len(r.items())))
    t = r.add_timer(60)
    r.cancel(t.id)
    r.add_timer(60)
    clock.t += 60
    r.pop_due()
    r.snooze()
    assert calls == [1, 0, 1, 0, 1]


def test_snapshot_for_the_interface(tmp_path):
    r = store(tmp_path)
    t = r.add_timer(600, "pasta")
    assert r.snapshot() == {"now": NOW, "items": [
        {"id": t.id, "kind": "timer", "text": "pasta", "due": NOW + 600, "seconds": 600}]}


def test_scheduler_thread_calls_back_when_due(tmp_path):
    clock = Clock()
    r = store(tmp_path, clock)
    r.add_timer(1, "tea")
    got = threading.Event()
    r.start(lambda items: got.set(), every_s=0.01)
    try:
        clock.t += 2
        assert got.wait(2)
    finally:
        r.stop()


# --- what Jarvis says when they go off ----------------------------------------------------------
def item(kind, text, due, seconds=0):
    from jarvis.reminders import Item
    return Item(id="x", kind=kind, text=text, due=due, seconds=seconds)


@pytest.mark.parametrize("items, now, said", [
    ([item("timer", "pasta", NOW, 600)], NOW, ["Sir, your pasta timer is done."]),
    ([item("timer", "pasta timer", NOW, 600)], NOW, ["Sir, your pasta timer is done."]),
    ([item("timer", "", NOW, 600)], NOW, ["Sir, your timer for 10 minutes is done."]),
    ([item("reminder", "call mum.", NOW)], NOW + 30, ["Sir, a reminder: call mum."]),
    ([item("reminder", "call mum", NOW)], NOW + 3 * 3600, ["Sir, a reminder from 3 pm: call mum."]),
    ([item("timer", "pasta", NOW, 600)], NOW + 86400, ["Sir, your pasta timer went off at 3 pm yesterday."]),
    ([item("timer", "", NOW, 60), item("reminder", "call mum", NOW + 1)], NOW + 1,
     ["Sir, your timer for 1 minute is done.", "And a reminder: call mum."]),
])
def test_announcement(items, now, said):
    assert announcement(items, now) == said


@pytest.mark.parametrize("which, found", [
    ("the hour timer", [60]),
    ("an hour timer", [60]),
    ("a minute timer", []),  # there is no 1-minute timer
    ("the 20 minute timer", []),  # not the 10-minute one
    ("the minute", []),
    ("hour", []),
])
def test_find_a_timer_by_a_bare_article_and_unit(tmp_path, which, found):
    r = store(tmp_path)
    r.add_timer(10 * 60)
    r.add_timer(60 * 60)
    assert [i.seconds / 60 for i in r.find(which)[0]] == found


def test_a_number_word_before_am_pm_is_a_time(tmp_path):
    r = store(tmp_path)
    r.add_reminder("call mum", ts(2026, 12, 4, 19, 0))
    r.add_reminder("pay rent", ts(2026, 12, 5, 9, 30))
    assert [i.text for i in r.find("cancel the seven pm reminder")[0]] == ["call mum"]
    assert [i.text for i in r.find("the seven am reminder")[0]] == []


# --- while held back ---------------------------------------------------------------------------
def test_check_tells_on_held_what_is_due_while_not_ready_and_keeps_it_saved(tmp_path):
    from jarvis.reminders import Reminders
    clock = [1000.0]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    r.add_timer(3600, "later")
    clock[0] += 61
    due, held = [], []
    r.check(due.append, ready=lambda: False, on_held=held.append)
    assert due == [] and [i.text for i in held[0]] == ["pasta"]
    assert len(r.items()) == 2  # untouched: said when Jarvis is back
    r.check(due.append, ready=lambda: True, on_held=held.append)
    assert [i.text for i in due[0]] == ["pasta"] and len(held) == 1


def test_a_failing_on_held_changes_nothing(tmp_path):
    from jarvis.reminders import Reminders
    clock = [1000.0]
    r = Reminders(tmp_path / "r.json", clock=lambda: clock[0])
    r.add_timer(60, "pasta")
    clock[0] += 61
    r.check(lambda items: None, ready=lambda: False, on_held=lambda items: 1 / 0)
    assert len(r.items()) == 1
