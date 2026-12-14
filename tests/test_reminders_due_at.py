"""reminders.due_at, the page's strict date and time (spec PART 1, sections 7.2 and 10.5)."""

from datetime import datetime

import pytest

from jarvis import reminders as rem
from jarvis.reminders import MAX_AHEAD_S, due_at

NOW = datetime(2026, 12, 4, 15, 0).timestamp()


def ts(*args):
    return datetime(*args).timestamp()


def test_the_sentences():
    assert rem.NO_WHEN == "Pick a date and a time."
    assert rem.NOT_FUTURE == "Pick a time in the future."
    assert rem.TOO_FAR == "That's more than a year away."


@pytest.mark.parametrize("date, at, due", [
    ("2026-12-04", "15:01", ts(2026, 12, 4, 15, 1)),
    ("2026-12-05", "00:00", ts(2026, 12, 5, 0, 0)),
    ("2026-12-05", "23:59", ts(2026, 12, 5, 23, 59)),
    ("2026-12-24", "09:30", ts(2026, 12, 24, 9, 30)),
    ("2026-12-24", "09:30:00", ts(2026, 12, 24, 9, 30)),
    ("2026-12-24", "09:30:59", ts(2026, 12, 24, 9, 30)),  # seconds are dropped
])
def test_a_real_local_time(date, at, due):
    assert due_at(NOW, date, at) == due


@pytest.mark.parametrize("date, at", [
    ("2026-02-30", "09:30"), ("2026-12-05", "7pm"), ("2026-12-05", "7:30"), ("2026-12-05", "09:30:5"),
    ("2026-12-05", "24:00"), ("2026-12-05", "09:60"), ("2026-12-05", "09:30:"), ("2026-12-05", ""),
    ("", "09:30"), ("2026-12-5", "09:30"), ("tomorrow", "09:30"), ("2026-12-05 ", "09:30"),
    (" 2026-12-05", "09:30"), ("2026-12-05", "09:30 "), ("2026-12-05\n", "09:30"), ("2026-12-05", "09:30\n"),
    ("2026-12-05", "٠٩:٣٠"), ("٢٠٢٦-١٢-٠٥", "09:30"), (None, "09:30"), ("2026-12-05", None),
])
def test_anything_else_is_no_when(date, at):
    with pytest.raises(ValueError) as e:
        due_at(NOW, date, at)
    assert str(e.value) == rem.NO_WHEN


def test_now_and_the_past_are_not_the_future():
    for date, at in [("2026-12-04", "15:00"), ("2026-12-04", "14:59"), ("2025-01-01", "00:00")]:
        with pytest.raises(ValueError) as e:
            due_at(NOW, date, at)
        assert str(e.value) == rem.NOT_FUTURE


def test_more_than_a_year_ahead_is_too_far():
    ok = datetime.fromtimestamp(NOW + MAX_AHEAD_S - 120)
    assert due_at(NOW, ok.strftime("%Y-%m-%d"), ok.strftime("%H:%M")) > NOW
    for date in ("2027-12-06", "2030-01-01"):
        with pytest.raises(ValueError) as e:
            due_at(NOW, date, "15:00")
        assert str(e.value) == rem.TOO_FAR


def test_the_voice_resolver_is_unchanged():
    assert rem.resolve_due(NOW, at="7", period="pm") == ts(2026, 12, 4, 19, 0)
