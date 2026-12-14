from datetime import datetime

import pytest

from jarvis.config import Config
from jarvis.reminders import Reminders
from jarvis.tools.registry import ToolContext, dispatch

NOW = datetime(2026, 12, 4, 15, 0).timestamp()  # Friday, 3 pm


class Clock:
    def __init__(self):
        self.t = NOW

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def ctx(tmp_path, clock):
    return ToolContext(spotify=None, config=Config(), reminders=Reminders(tmp_path / "r.json", clock=clock))


def run(ctx, name, **args):
    return dispatch(name, args, ctx)


def test_set_timer(ctx):
    assert run(ctx, "set_timer", minutes=10, label=None) == "Timer set for 10 minutes"
    assert run(ctx, "set_timer", minutes=0.5, label="Tea") == "Tea timer set for 30 seconds"
    assert [(i.text, i.seconds) for i in ctx.reminders.items()] == [("Tea", 30), ("", 600)]


def test_set_timer_too_long(ctx):
    assert run(ctx, "set_timer", minutes=60 * 25, label=None) == "A timer can run from one second to 24 hours."


def test_set_reminder_at_a_time(ctx):
    out = run(ctx, "set_reminder", text="call mum", in_minutes=None, at="7:00", period=None, date=None)
    assert out == "Reminder set for 7 pm today, in 4 hours: call mum"
    assert ctx.reminders.items()[0].due == datetime(2026, 12, 4, 19, 0).timestamp()


def test_set_reminder_in_minutes(ctx):
    out = run(ctx, "set_reminder", text="check the oven", in_minutes=20, at=None, period=None, date=None)
    assert out == "Reminder set for 3:20 pm today, in 20 minutes: check the oven"


def test_set_reminder_another_day(ctx):
    out = run(ctx, "set_reminder", text="pay rent", in_minutes=None, at="9:00", period=None, date="2026-12-07")
    assert out == "Reminder set for 9 am on Monday, in 2 days and 18 hours: pay rent"


def test_set_reminder_explains_what_is_wrong(ctx):
    assert run(ctx, "set_reminder", text="x", in_minutes=None, at=None, period=None, date=None) == \
        "No time given: ask the user when."
    assert ctx.reminders.items() == []


def test_list_reminders(ctx, clock):
    assert run(ctx, "list_reminders") == "No timers or reminders are running. It's 3 pm."
    run(ctx, "set_timer", minutes=10, label="pasta")
    run(ctx, "set_timer", minutes=5, label=None)
    run(ctx, "set_reminder", text="call mum", in_minutes=None, at="7:00", period=None, date=None)
    clock.t += 90
    assert run(ctx, "list_reminders") == (
        "It's 3:01 pm. Timer for 5 minutes: 3 minutes and 30 seconds left. "
        "Pasta timer: 8 minutes and 30 seconds left. Reminder at 7 pm today to call mum.")


def test_cancel_one(ctx):
    run(ctx, "set_timer", minutes=10, label="pasta")
    run(ctx, "set_reminder", text="call mum", in_minutes=None, at="7:00", period=None, date=None)
    assert run(ctx, "cancel_reminder", which="pasta") == "Cancelled the pasta timer"
    assert run(ctx, "cancel_reminder", which="the reminder") == "Cancelled the reminder to call mum"
    assert run(ctx, "cancel_reminder", which="the timer") == "There's nothing to cancel"


def test_cancel_asks_which_one(ctx):
    run(ctx, "set_timer", minutes=10, label="pasta")
    run(ctx, "set_timer", minutes=5, label=None)
    assert run(ctx, "cancel_reminder", which="timer") == \
        "Which one: the timer for 5 minutes, or the pasta timer?"
    assert len(ctx.reminders.items()) == 2


def test_cancel_all_and_no_match(ctx):
    run(ctx, "set_timer", minutes=10, label="pasta")
    run(ctx, "set_timer", minutes=5, label=None)
    assert run(ctx, "cancel_reminder", which="dentist") == \
        "There's no timer or reminder like that. Running: the timer for 5 minutes, and the pasta timer."
    assert run(ctx, "cancel_reminder", which="all") == "Cancelled 2 timers"
    assert ctx.reminders.items() == []


def test_snooze(ctx, clock):
    assert run(ctx, "snooze_reminder", minutes=None) == "There's nothing to snooze"
    run(ctx, "set_timer", minutes=1, label="tea")
    clock.t += 60
    ctx.reminders.pop_due()
    assert run(ctx, "snooze_reminder", minutes=None) == "Snoozed for 10 minutes"
    assert ctx.reminders.items()[0].due == clock.t + 600


def test_without_a_store():
    plain = ToolContext(spotify=None, config=Config())
    assert dispatch("set_timer", {"minutes": 5, "label": None}, plain) == "Timers aren't available right now."


# --- what a small local model sends: Ollama doesn't hold it to the schema --------------------------
def test_missing_optional_arguments_are_fine(ctx):
    assert dispatch("set_timer", {"minutes": 10}, ctx) == "Timer set for 10 minutes"
    assert dispatch("set_reminder", {"text": "call mum", "in_minutes": 20}, ctx).startswith("Reminder set for 3:20 pm")


def test_extra_arguments_are_ignored(ctx):
    assert dispatch("set_timer", {"minutes": 5, "label": None, "seconds": 0, "kind": "timer"}, ctx) == \
        "Timer set for 5 minutes"
    assert dispatch("list_reminders", {"which": "all"}, ctx).startswith("It's 3 pm. Timer for 5 minutes")


def test_numbers_written_as_text(ctx):
    assert dispatch("set_timer", {"minutes": "10"}, ctx) == "Timer set for 10 minutes"
    assert dispatch("set_timer", {"minutes": "10 minutes"}, ctx) == "Timer set for 10 minutes"
    assert dispatch("set_timer", {"minutes": "90 seconds"}, ctx) == "Timer set for 1 minute and 30 seconds"
    assert dispatch("set_reminder", {"text": "stretch", "in_minutes": "2 hours"}, ctx).startswith(
        "Reminder set for 5 pm today")


def test_a_zero_or_empty_in_minutes_next_to_a_time_is_left_out(ctx):
    for empty in (0, "", "0"):
        assert dispatch("set_reminder", {"text": "call mum", "in_minutes": empty, "at": "7:00", "period": "pm"},
                        ctx).startswith("Reminder set for 7 pm today")


def test_arguments_that_cant_be_read_get_a_sentence(ctx):
    assert dispatch("set_timer", {"minutes": "soon"}, ctx) == \
        "Couldn't read the minutes 'soon': pass a number."
    assert dispatch("set_timer", {}, ctx) == "How long should the timer run? Ask the user."
    assert dispatch("set_reminder", {"text": "call mum", "in_minutes": "later"}, ctx) == \
        "Couldn't read the minutes 'later': pass a number."
    assert ctx.reminders.items() == []


def test_cancel_with_no_target(ctx):
    assert dispatch("cancel_reminder", {}, ctx) == "There's nothing to cancel"
    dispatch("set_timer", {"minutes": 5}, ctx)
    dispatch("set_timer", {"minutes": 10, "label": "pasta"}, ctx)
    assert dispatch("cancel_reminder", {}, ctx).startswith("Which one:")


# --- cancelling by voice ----------------------------------------------------------------------------
def test_stop_the_timer_right_after_it_went_off_leaves_the_others(ctx, clock):
    run(ctx, "set_timer", minutes=1, label="pasta")
    run(ctx, "set_timer", minutes=10, label="rice")
    clock.t += 60
    ctx.reminders.pop_due()
    assert run(ctx, "cancel_reminder", which="timer") == \
        "The pasta timer has already gone off. The rice timer is still running"
    assert run(ctx, "cancel_reminder", which="the rice timer") == "Cancelled the rice timer"  # named: as asked


def test_stop_the_timer_right_after_the_only_one_went_off(ctx, clock):
    run(ctx, "set_timer", minutes=1, label=None)
    clock.t += 60
    ctx.reminders.pop_due()
    assert run(ctx, "cancel_reminder", which="the timer") == "The timer for 1 minute has already gone off"


def test_a_minute_later_cancel_the_timer_means_the_running_one(ctx, clock):
    run(ctx, "set_timer", minutes=1, label="pasta")
    run(ctx, "set_timer", minutes=10, label="rice")
    clock.t += 60
    ctx.reminders.pop_due()
    clock.t += 61
    assert run(ctx, "cancel_reminder", which="timer") == "Cancelled the rice timer"


@pytest.mark.parametrize("which", ["10 minute timer", "timer for 10 minutes", "the ten minute one", "10 minutes"])
def test_cancel_an_unlabelled_timer_by_its_length(ctx, which):
    run(ctx, "set_timer", minutes=10, label=None)
    run(ctx, "set_timer", minutes=5, label=None)
    assert run(ctx, "cancel_reminder", which=which) == "Cancelled the timer for 10 minutes"
    assert [i.seconds for i in ctx.reminders.items()] == [300]


def test_cancel_a_reminder_by_its_time(ctx):
    run(ctx, "set_reminder", text="call mum", at="7", period="pm")
    run(ctx, "set_reminder", text="take the bins out", at="9", period="pm")
    assert run(ctx, "cancel_reminder", which="the 7 pm reminder") == "Cancelled the reminder to call mum"


def test_cancel_by_a_length_no_timer_has_cancels_nothing(ctx):
    run(ctx, "set_timer", minutes=10, label=None)
    run(ctx, "set_timer", minutes=60, label=None)
    assert run(ctx, "cancel_reminder", which="the 20 minute timer") == \
        "There's no timer or reminder like that. Running: the timer for 10 minutes, and the timer for 1 hour."
    assert len(ctx.reminders.items()) == 2


def test_the_30_minute_timer_is_not_the_one_for_1_hour_and_30_minutes(ctx, clock):
    run(ctx, "set_timer", minutes=30, label=None)
    run(ctx, "set_timer", minutes=90, label=None)
    clock.t += 30 * 60
    ctx.reminders.pop_due()
    clock.t += 120
    assert run(ctx, "cancel_reminder", which="the 30 minute timer") == \
        "There's no timer or reminder like that. Running: the timer for 1 hour and 30 minutes."
    assert [i.seconds for i in ctx.reminders.items()] == [5400]
    assert run(ctx, "cancel_reminder", which="the 90 minute timer") == "Cancelled the timer for 1 hour and 30 minutes"


def test_cancel_by_a_time_no_reminder_has_cancels_nothing(ctx):
    run(ctx, "set_reminder", text="call mum", at="7", period="pm")
    run(ctx, "set_reminder", text="pay rent", at="9", period="am")
    assert run(ctx, "cancel_reminder", which="the 8 pm reminder") == \
        "There's no timer or reminder like that. Running: the reminder to call mum, and the reminder to pay rent."
    assert run(ctx, "cancel_reminder", which="the 7 am reminder").startswith("There's no timer or reminder like that")
    assert len(ctx.reminders.items()) == 2


@pytest.mark.parametrize("which", ["both", "both timers", "all of them", "them all", "timers"])
def test_cancel_both(ctx, which):
    run(ctx, "set_timer", minutes=10, label=None)
    run(ctx, "set_timer", minutes=5, label=None)
    assert run(ctx, "cancel_reminder", which=which) == "Cancelled 2 timers"


def test_cancel_two_by_name(ctx):
    for label in ("pasta", "rice", "tea"):
        run(ctx, "set_timer", minutes=10, label=label)
    assert run(ctx, "cancel_reminder", which="pasta and rice") == "Cancelled 2 timers"
    assert [i.text for i in ctx.reminders.items()] == ["tea"]


def test_and_inside_a_reminder_still_finds_just_it(ctx):
    run(ctx, "set_reminder", text="call mum and dad", in_minutes=30)
    run(ctx, "set_reminder", text="call dad", in_minutes=60)
    run(ctx, "set_reminder", text="call them back", in_minutes=90)
    run(ctx, "set_reminder", text="call the bank back", in_minutes=120)
    assert run(ctx, "cancel_reminder", which="call mum and dad") == "Cancelled the reminder to call mum and dad"
    assert run(ctx, "cancel_reminder", which="call them back") == "Cancelled the reminder to call them back"
    assert [i.text for i in ctx.reminders.items()] == ["call dad", "call the bank back"]


@pytest.mark.parametrize("label, said, kept", [
    ("timer", "Timer set for 10 minutes", ""),  # what qwen3:14b sends for a plain "set a timer for 10 minutes"
    ("Timer", "Timer set for 10 minutes", ""),
    ("pasta timer", "Pasta timer set for 10 minutes", "pasta"),
    ("pasta", "Pasta timer set for 10 minutes", "pasta"),
])
def test_the_word_timer_is_not_part_of_a_label(ctx, label, said, kept):
    assert run(ctx, "set_timer", minutes=10, label=label) == said
    assert [i.text for i in ctx.reminders.items()] == [kept]
    assert run(ctx, "list_reminders").endswith("10 minutes left.") and "timer timer" not in \
        run(ctx, "list_reminders").lower()
