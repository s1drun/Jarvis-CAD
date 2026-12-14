from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis.briefing import Mornings, compose, today
from jarvis.config import Config
from jarvis.reminders import Item

NOW = datetime(2026, 12, 5, 7, 42)  # a Saturday
TARTU = {"location": "Tartu, Estonia", "when": "today", "temperature": -3.4, "feels_like": -8.0,
         "condition": "overcast", "high": 1.2, "low": -5.0, "precip_chance": 80, "wind_kmh": 12,
         "rain_starts": "14:00"}


def at(hour, minute=0, day=5):
    return datetime(2026, 12, day, hour, minute).timestamp()


def reminder(text, due, kind="reminder"):
    return Item(id=text[:4], kind=kind, text=text, due=due, seconds=600 if kind == "timer" else 0)


def test_a_full_morning():
    items = [reminder("pay rent", at(21)), reminder("call mum", at(18)), reminder("pasta", at(8), kind="timer"),
             reminder("dentist", at(9, day=6)), reminder("feed the cat", at(7))]  # tomorrow; already past
    assert compose(NOW, TARTU, items) == [
        "Good morning, sir.",
        "It's Saturday, the 5th of December.",
        "In Tartu it's minus 3 and overcast, with a high of 1 today.",
        "Snow or rain is likely from 2 pm.",
        "On your list today: call mum at 6 pm, and pay rent at 9 pm.",
    ]


def test_a_quiet_warm_day():
    warm = {**TARTU, "temperature": 18.6, "condition": "clear sky", "high": 22.0, "rain_starts": "16:30"}
    yesterday = datetime(2026, 5, 31, 18).timestamp()
    lines = compose(datetime(2026, 6, 1, 13, 5), warm, [reminder("call mum", yesterday)])
    assert lines == ["Good afternoon, sir.", "It's Monday, the 1st of June.",
                     "In Tartu it's 19 and clear sky, with a high of 22 today.", "Rain is likely from 4:30 pm.",
                     "Nothing on your list for today."]


@pytest.mark.parametrize("day, said", [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th"),
                                       (13, "13th"), (21, "21st"), (22, "22nd"), (23, "23rd"), (31, "31st")])
def test_dates_are_said_like_a_person(day, said):
    assert compose(datetime(2026, 12, day, 8), None, [])[1].endswith(f"the {said} of December.")


def test_no_weather_and_an_evening():
    lines = compose(datetime(2026, 12, 5, 20, 0), {"error": "I couldn't reach the weather service"}, [])
    assert lines == ["Good evening, sir.", "It's Saturday, the 5th of December.",
                     "The weather service isn't answering.", "Nothing on your list for today."]
    assert compose(NOW, None, [])[2] == "Nothing on your list for today."  # no home city: no weather line


def test_a_long_list_is_cut_short():
    items = [reminder(f"thing {n}", at(9 + n)) for n in range(6)]
    assert compose(NOW, None, items)[-1] == \
        "On your list today: thing 0 at 9 am, thing 1 at 10 am, thing 2 at 11 am, thing 3 at 12 pm, and 2 more."


def test_today_fetches_the_home_weather():
    asked = []

    def weather(city, when, units):
        asked.append((city, when, units))
        return TARTU

    reminders = SimpleNamespace(items=lambda: [reminder("call mum", at(18))])
    lines = today(Config(home_city="Tartu", units="metric"), reminders, now=NOW, weather=weather)
    assert asked == [("Tartu", "today", "metric")] and lines[-1] == "On your list today: call mum at 6 pm."
    assert today(Config(), None, now=NOW, weather=weather)[2] == "Nothing on your list for today."
    assert len(asked) == 1  # no home city: no lookup


# --- the automatic one --------------------------------------------------------------------------
class FakeAssistant:
    def __init__(self, on=True):
        self.config = Config(morning_briefing=on)
        self.paused = False
        self.announced = []

    def announce(self, lines):
        self.announced.append(lines)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def mornings(tmp_path, clock, idle=5.0, on=True):
    assistant = FakeAssistant(on)
    idle_now = [idle]
    m = Mornings(tmp_path / "briefing.json", assistant, compose_now=lambda: ["Good morning, sir."],
                 idle_seconds=lambda: idle_now[0], clock=clock)
    return m, assistant, idle_now


def test_once_the_first_time_you_are_at_the_pc_in_the_morning(tmp_path):
    clock = Clock(datetime(2026, 12, 5, 7, 0))
    m, assistant, idle = mornings(tmp_path, clock, idle=3600.0)  # away
    assert m.tick() is False
    idle[0] = 4.0  # a key or the mouse, just now
    assert m.tick() is True and assistant.announced == [["Good morning, sir."]]
    clock.t = datetime(2026, 12, 5, 9, 0)
    assert m.tick() is False  # once a day
    again, assistant2, _ = mornings(tmp_path, Clock(datetime(2026, 12, 5, 10, 0)))
    assert again.tick() is False and assistant2.announced == []  # a restart remembers
    clock.t = datetime(2026, 12, 6, 6, 30)
    assert m.tick() is True  # the next morning


@pytest.mark.parametrize("hour", [4, 12, 23])
def test_only_in_the_morning(tmp_path, hour):
    m, assistant, _ = mornings(tmp_path, Clock(datetime(2026, 12, 5, hour, 59)))
    assert m.tick() is False and assistant.announced == []


def test_not_when_turned_off_paused_or_off_windows(tmp_path):
    m, assistant, _ = mornings(tmp_path, Clock(NOW), on=False)
    assert m.tick() is False
    m, assistant, _ = mornings(tmp_path, Clock(NOW))
    assistant.paused = True
    assert m.tick() is False
    m, assistant, idle = mornings(tmp_path, Clock(NOW))
    idle[0] = None  # not Windows: no idle time
    assert m.tick() is False and assistant.announced == []


def test_a_failing_briefing_is_not_retried_all_morning(tmp_path):
    assistant = FakeAssistant()

    def broken():
        raise RuntimeError("weather exploded")

    m = Mornings(tmp_path / "briefing.json", assistant, compose_now=broken, idle_seconds=lambda: 1.0,
                 clock=Clock(NOW))
    assert m.tick() is False and m.tick() is False and assistant.announced == []


def test_a_damaged_file_is_a_fresh_start(tmp_path):
    (tmp_path / "briefing.json").write_text("{nope", encoding="utf-8")
    m, assistant, _ = mornings(tmp_path, Clock(NOW))
    assert m.tick() is True


# --- review fixes: arriving, and a briefing that was asked for ---------------------------------
def test_a_night_of_gaming_past_five_doesnt_use_it_up(tmp_path):
    clock = Clock(datetime(2026, 12, 4, 23, 0))
    m, assistant, idle = mornings(tmp_path, clock, idle=2.0)  # playing
    to_bed = datetime(2026, 12, 5, 5, 40)
    while clock.t < datetime(2026, 12, 5, 10, 0):
        if clock.t >= to_bed:
            idle[0] = (clock.t - to_bed).total_seconds()
        assert m.tick() is False, clock.t
        clock.t += timedelta(seconds=30)
    idle[0] = 3.0  # up at ten, a touch of the mouse
    assert m.tick() is True and assistant.announced == [["Good morning, sir."]]


def test_waking_the_pc_in_the_morning_counts_as_arriving(tmp_path):
    clock = Clock(datetime(2026, 12, 4, 23, 30))
    m, assistant, _ = mornings(tmp_path, clock, idle=2.0)
    assert m.tick() is False  # at the PC late at night
    clock.t = datetime(2026, 12, 5, 8, 15)  # the PC slept: no checks ran; a key woke it
    assert m.tick() is True


def test_a_short_break_is_not_being_away(tmp_path):
    start = datetime(2026, 12, 5, 4, 30)
    clock = Clock(start)
    m, assistant, idle = mornings(tmp_path, clock, idle=1.0)
    for minute in range(120):  # up early and working; a ten-minute coffee at 5:30
        clock.t = start + timedelta(minutes=minute)
        idle[0] = 600.0 if 60 <= minute < 70 else 1.0
        assert m.tick() is False, clock.t


def test_an_asked_briefing_counts_as_todays(tmp_path):
    m, assistant, _ = mornings(tmp_path, Clock(datetime(2026, 12, 5, 8, 0)))
    m.given()
    assert m.tick() is False and assistant.announced == []
    again, _, _ = mornings(tmp_path, Clock(datetime(2026, 12, 5, 9, 0)))
    assert again.tick() is False  # remembered across a restart


def test_a_briefing_asked_for_in_the_night_doesnt_count_for_the_morning(tmp_path):
    clock = Clock(datetime(2026, 12, 5, 3, 0))
    m, _, _ = mornings(tmp_path, clock)
    m.given()
    clock.t = datetime(2026, 12, 5, 8, 0)
    assert m.tick() is True


def test_given_today(tmp_path):
    clock = Clock(datetime(2026, 12, 5, 8, 0))
    m, _, _ = mornings(tmp_path, clock)
    assert m.given_today() is False
    m.given()
    assert m.given_today() is True
    clock.t = datetime(2026, 12, 6, 8, 0)
    assert m.given_today() is False  # a new day


# --- today's calendar events ---------------------------------------------------------------------
from jarvis.gcal import Event  # noqa: E402


def cal_event(title, hour=None):
    if hour is None:
        start = datetime(2026, 12, 5).astimezone()
        return Event(title, title, start, start + timedelta(days=1), True, False)
    start = datetime(2026, 12, 5, hour).astimezone()
    return Event(title, title, start, start + timedelta(hours=1), False, False)


def test_briefing_says_todays_events_after_the_weather():
    lines = compose(NOW, TARTU, [], events=[cal_event("presentation", 18), cal_event("gym", 9)])
    assert lines[4] == "In your calendar today: gym at 9 am, and presentation at 6 pm."
    assert lines[5] == "Nothing on your list for today."


def test_briefing_all_day_event():
    assert "In your calendar today: dentist, all day." in compose(NOW, None, [], events=[cal_event("dentist")])


def test_briefing_many_events_says_how_many_more():
    events = [cal_event(f"thing {i}", 9 + i) for i in range(6)]
    line = [x for x in compose(NOW, None, [], events=events) if x.startswith("In your calendar")][0]
    assert line.endswith("and 2 more.") and "thing 3" in line and "thing 4" not in line


@pytest.mark.parametrize("events", [None, []])
def test_briefing_without_events_says_nothing_about_the_calendar(events):
    assert not any("calendar" in x for x in compose(NOW, TARTU, [], events=events))


class FakeCalendar:
    def __init__(self, events):
        self.events = events

    def today_events(self):
        return self.events


def test_today_asks_the_calendar():
    lines = today(Config(), None, now=NOW, weather=None, calendar=FakeCalendar([cal_event("presentation", 18)]))
    assert "In your calendar today: presentation at 6 pm." in lines


def test_today_with_the_calendar_down_leaves_events_out():
    lines = today(Config(), None, now=NOW, weather=None, calendar=FakeCalendar(None))
    assert lines[-1] == "Nothing on your list for today." and not any("calendar" in x for x in lines)


def test_briefing_uses_the_precipitation_kind_and_day_from_the_weather():
    now = datetime(2026, 6, 1, 13, 5)
    snow = {**TARTU, "temperature": 18.6, "condition": "clear sky", "high": 22.0, "rain_starts": "16:30",
            "precip_kind": "snow"}
    assert "Snow is likely from 4:30 pm." in compose(now, snow, [])
    rain = {**snow, "precip_kind": "rain", "high": -5.0, "rain_starts": "01:00", "rain_starts_day": "tomorrow"}
    assert "Rain is likely from 1 am tomorrow." in compose(now, rain, [])


# --- the first lesson and its bus ----------------------------------------------------------------------
LESSON = "First up is Thermodynamics in room 214. Take the 31R at 10:02 am from Raeplats; leave home by 9:57 am."


def test_the_lesson_sentence_follows_the_calendar_line():
    lines = compose(NOW, None, [], events=[cal_event("Thermodynamics", 10)], lesson=LESSON)
    assert lines[2:] == ["In your calendar today: Thermodynamics at 10 am.", LESSON, "Nothing on your list for today."]


def test_no_lesson_sentence_changes_nothing():
    events = [cal_event("Thermodynamics", 10)]
    assert compose(NOW, TARTU, [], events=events, lesson=None) == compose(NOW, TARTU, [], events=events)


class LessonCalendar(FakeCalendar):
    def __init__(self, events, line=LESSON, raises=None):
        super().__init__(events)
        self.line, self.raises, self.asked = line, raises, []

    def lesson_line(self, events, now):
        self.asked.append((events, now))
        if self.raises:
            raise self.raises
        return self.line


def test_today_adds_the_lesson_sentence():
    cal = LessonCalendar([cal_event("Thermodynamics", 10)])
    lines = today(Config(), None, now=NOW, weather=None, calendar=cal)
    assert LESSON in lines and lines.index(LESSON) == lines.index("In your calendar today: Thermodynamics at 10 am.") + 1
    assert cal.asked == [(cal.events, NOW.timestamp())]


@pytest.mark.parametrize("calendar", [LessonCalendar([cal_event("x", 10)], line=None),
                                      LessonCalendar([cal_event("x", 10)], raises=RuntimeError("boom")),
                                      FakeCalendar([cal_event("x", 10)])])
def test_today_without_a_lesson_sentence_just_leaves_it_out(calendar):
    lines = today(Config(), None, now=NOW, weather=None, calendar=calendar)
    assert "In your calendar today: x at 10 am." in lines and not any("First up" in x for x in lines)


def test_the_briefing_keeps_working_when_the_bus_timetable_is_down():
    from jarvis.tools.calendar import Calendar

    class Client:
        def events(self, start, end):
            return [Event("Thermodynamics", "Thermodynamics", datetime(2026, 12, 5, 10).astimezone(),
                          datetime(2026, 12, 5, 11).astimezone(), False, False, False, "room 214")]

    class Down:
        def plan(self, *args):
            return None

    config = Config(bus_from="Raeplats", bus_to="Tartu Näitused")
    cal = Calendar(Client(), clock=lambda: NOW.timestamp(), config=config, buses=Down())
    lines = today(config, None, now=NOW, weather=None, calendar=cal)
    assert lines[-2:] == ["In your calendar today: Thermodynamics at 10 am.", "Nothing on your list for today."]
