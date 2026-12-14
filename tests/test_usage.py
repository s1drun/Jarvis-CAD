import json
import logging
import os
import threading
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from jarvis import usage
from jarvis.usage import NOTE, Row, Usage, counts, record_message, record_stream

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
DAY = date(2026, 12, 13)


def _u(input_tokens=0, output_tokens=0, cache_read=0, cache_write=0, searches=0, breakdown=None):
    return NS(input_tokens=input_tokens, output_tokens=output_tokens, cache_read_input_tokens=cache_read,
              cache_creation_input_tokens=cache_write, cache_creation=breakdown,
              server_tool_use=NS(web_search_requests=searches))


def _store(tmp_path, today=DAY):
    return Usage(tmp_path / "usage.json", today=lambda: today)


def _by(rows):
    return {(r.day, r.model, r.long): r for r in rows}


def _seed(path, rows):
    path.write_text(json.dumps({"version": 1, "rows": rows}), encoding="utf-8")


def _raw(day, model=SONNET, long=False, **kw):
    row = {"day": day, "model": model, "long": long, "requests": 0, "input": 0, "output": 0, "cache_read": 0,
           "cache_write_5m": 0, "cache_write_1h": 0, "web_searches": 0}
    row.update(kw)
    return row


# ---- counts ----

def test_counts_reads_every_field():
    u = _u(10, 20, 1000, 40, 2, breakdown=NS(ephemeral_5m_input_tokens=15, ephemeral_1h_input_tokens=25))
    assert counts(u) == {"input": 10, "output": 20, "cache_read": 1000, "cache_write_5m": 15,
                         "cache_write_1h": 25, "web_searches": 2}


def test_counts_reads_dicts_too():
    u = {"input_tokens": 3, "output_tokens": 4, "cache_read_input_tokens": 5, "cache_creation_input_tokens": 6,
         "cache_creation": {"ephemeral_1h_input_tokens": 2}, "server_tool_use": {"web_search_requests": 1}}
    assert counts(u) == {"input": 3, "output": 4, "cache_read": 5, "cache_write_5m": 4, "cache_write_1h": 2,
                         "web_searches": 1}


def test_counts_without_breakdown_are_5m_writes():
    c = counts(_u(cache_write=300))
    assert c["cache_write_5m"] == 300 and c["cache_write_1h"] == 0


def test_one_hour_writes_are_capped_at_the_total():
    c = counts(_u(cache_write=100, breakdown=NS(ephemeral_5m_input_tokens=0, ephemeral_1h_input_tokens=900)))
    assert c["cache_write_1h"] == 100 and c["cache_write_5m"] == 0


def test_counts_ignores_what_is_not_an_int():
    from unittest.mock import MagicMock
    zero = dict.fromkeys(("input", "output", "cache_read", "cache_write_5m", "cache_write_1h", "web_searches"), 0)
    assert counts(MagicMock()) == zero
    assert counts(None) == zero
    assert counts(NS(input_tokens=True, output_tokens=None, cache_read_input_tokens="5")) == zero
    assert counts(NS(input_tokens=-7, output_tokens=2.5)) == zero


# ---- recording ----

def test_cached_tokens_are_not_added_to_input(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(input_tokens=10, cache_read=1000))
    (row,) = s.rows()
    assert row.input == 10 and row.cache_read == 1000


def test_record_adds_to_todays_row(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(100, 20, 5000, 300, 1))
    s.record(HAIKU, _u(50, 5, 0, 0, 0))
    (row,) = s.rows()
    assert (row.day, row.model, row.long) == ("2026-12-13", HAIKU, False)
    assert (row.requests, row.input, row.output, row.cache_read, row.cache_write_5m, row.cache_write_1h,
            row.web_searches) == (2, 150, 25, 5000, 300, 0, 1)


def test_rows_split_by_day_model_and_long(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(input_tokens=usage.LONG_PROMPT))
    s.record(HAIKU, _u(input_tokens=usage.LONG_PROMPT + 1))
    s.record(SONNET, _u(input_tokens=1))
    rows = _by(s.rows())
    assert set(rows) == {("2026-12-13", HAIKU, False), ("2026-12-13", HAIKU, True), ("2026-12-13", SONNET, False)}
    assert rows[("2026-12-13", HAIKU, True)].input == usage.LONG_PROMPT + 1


def test_the_long_tier_counts_cache_tokens_in_the_prompt(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(input_tokens=10, cache_read=60_000, cache_write=40_000))  # 100,010 in all
    s.record(HAIKU, _u(input_tokens=10, cache_read=99_990))  # exactly 100,000
    rows = _by(s.rows())
    assert rows[("2026-12-13", HAIKU, True)].requests == 1
    assert rows[("2026-12-13", HAIKU, False)].requests == 1


def test_midnight(tmp_path):
    now = [date(2026, 12, 13)]
    s = Usage(tmp_path / "usage.json", today=lambda: now[0])
    s.record(HAIKU, _u(1))
    now[0] = date(2026, 12, 14)
    s.record(HAIKU, _u(1))
    assert sorted(r.day for r in s.rows()) == ["2026-12-13", "2026-12-14"]


def test_file_round_trip(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(100, 20, 5000, 300, 1))
    assert s.flush() is True
    data = json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))
    assert data["version"] == 1
    (raw,) = data["rows"]
    assert raw["long"] is False and raw["model"] == HAIKU and raw["day"] == "2026-12-13"
    for key in ("requests", "input", "output", "cache_read", "cache_write_5m", "cache_write_1h", "web_searches"):
        assert type(raw[key]) is int
    assert _store(tmp_path).rows() == s.rows()


def test_nothing_but_integers_are_stored_no_money(tmp_path):
    s = _store(tmp_path)
    s.record(SONNET, _u(100, 20))
    s.flush()
    text = (tmp_path / "usage.json").read_text(encoding="utf-8")
    assert "cost" not in text and "price" not in text and "$" not in text


def test_two_stores_on_one_file_add_up(tmp_path):
    for _ in range(2):
        s = _store(tmp_path)
        s.record(HAIKU, _u(1))
        s.flush()
    (row,) = _store(tmp_path).rows()
    assert row.requests == 2


def test_threads_recording_at_once_lose_nothing(tmp_path):
    s = _store(tmp_path)

    def work():
        for _ in range(25):
            s.record(HAIKU, _u(1, 1))
    threads = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    s.flush()
    (row,) = _store(tmp_path).rows()
    assert row.requests == 200 and row.input == 200 and row.output == 200


def test_a_missing_file_is_empty(tmp_path):
    assert _store(tmp_path).rows() == []
    assert not (tmp_path / "usage.json").exists()


def test_a_data_folder_that_does_not_exist_yet_is_made(tmp_path):
    s = Usage(tmp_path / "deep" / "er" / "usage.json", today=lambda: DAY)
    s.record(HAIKU, _u(1))
    s.flush()
    assert (tmp_path / "deep" / "er" / "usage.json").exists()


def test_damaged_file_is_moved_aside(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("{not json", encoding="utf-8")
    s = _store(tmp_path)
    assert s.rows() == []
    assert (tmp_path / "usage.json.bad").read_text(encoding="utf-8") == "{not json"
    s.record(HAIKU, _u(1))
    s.flush()
    assert _store(tmp_path).rows()[0].requests == 1


def _reads_fail(monkeypatch, times):
    """The next `times` reads of any file raise PermissionError (antivirus, another process holding it)."""
    real = type(Path()).read_text
    left = [times]

    def read_text(self, *a, **kw):
        if left[0] > 0:
            left[0] -= 1
            raise PermissionError("in use by another process")
        return real(self, *a, **kw)
    monkeypatch.setattr(type(Path()), "read_text", read_text)
    return left


def _on_disk(tmp_path):
    return sum(r["requests"] for r in json.loads((tmp_path / "usage.json").read_text(encoding="utf-8"))["rows"])


def test_one_failed_read_on_a_fresh_store_keeps_the_history(tmp_path, monkeypatch):
    _seed(tmp_path / "usage.json", [_raw("2026-12-10", requests=3, output=30)])
    s = _store(tmp_path)
    _reads_fail(monkeypatch, 1)
    s.record(HAIKU, _u(1))
    s.flush()
    assert _on_disk(tmp_path) == 3  # nothing written over a file that could not be read
    assert sum(r.requests for r in s.rows()) == 4  # the next read merges the pending count in
    assert _on_disk(tmp_path) == 4


def test_reads_that_fail_twice_then_succeed_lose_and_double_nothing(tmp_path, monkeypatch):
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", model=HAIKU, requests=3, input=30)])
    s = _store(tmp_path)
    left = _reads_fail(monkeypatch, 2)
    s.record(HAIKU, _u(1))
    s.flush()
    s.record(HAIKU, _u(1))
    s.flush()
    assert left[0] == 0 and _on_disk(tmp_path) == 3
    s.record(HAIKU, _u(1))
    s.flush()
    assert _on_disk(tmp_path) == 6
    (row,) = _store(tmp_path).rows()
    assert (row.requests, row.input) == (6, 33)
    assert s.rows() == [row]


def test_a_summary_while_the_disk_cannot_be_read(tmp_path, monkeypatch):
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", requests=12, output=4000)])
    fresh = _store(tmp_path)
    _reads_fail(monkeypatch, 1000)
    fresh.record(SONNET, _u(0, 4000))
    assert fresh.summary()["lines"][0] == "Today: about $0.04 (1 request)"  # nothing ever read: the pending count
    monkeypatch.undo()
    seen = _store(tmp_path)
    assert seen.summary()["lines"][0] == "Today: about $0.04 (12 requests)"
    _reads_fail(monkeypatch, 1000)
    seen.record(SONNET, _u(0, 4000))
    assert seen.summary()["lines"][0] == "Today: about $0.08 (13 requests)"  # last read plus pending
    monkeypatch.undo()
    assert _on_disk(tmp_path) == 12


def _moving_aside_fails(monkeypatch):
    for name in ("replace", "rename"):
        real = getattr(os, name)

        def move(src, dst, _real=real):
            if ".bad" in str(dst):
                raise PermissionError("in use")
            return _real(src, dst)
        monkeypatch.setattr(os, name, move)


def test_a_damaged_file_that_cannot_be_moved_is_never_overwritten(tmp_path, monkeypatch, caplog):
    path = tmp_path / "usage.json"
    path.write_bytes(b"{not json \xff")
    _moving_aside_fails(monkeypatch)
    s = _store(tmp_path)
    with caplog.at_level(logging.WARNING):
        s.record(HAIKU, _u(1))
        s.record(HAIKU, _u(1))
        assert s.rows()[0].requests == 2  # still counted, in memory
    assert path.read_bytes() == b"{not json \xff"
    assert not list(tmp_path.glob("*.bad*"))
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1
    monkeypatch.undo()
    assert s.rows()[0].requests == 2  # moved aside now, and the pending counts written
    assert _on_disk(tmp_path) == 2


def test_two_damaged_files_leave_two_aside_copies(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("{first", encoding="utf-8")
    assert _store(tmp_path).rows() == []
    path.write_text("{second", encoding="utf-8")
    assert _store(tmp_path).rows() == []
    copies = sorted(p.read_text(encoding="utf-8") for p in tmp_path.iterdir() if ".bad" in p.name)
    assert copies == ["{first", "{second"]
    assert (tmp_path / "usage.json.bad").read_text(encoding="utf-8") == "{first"


def test_wrong_shape_is_moved_aside(tmp_path):
    (tmp_path / "usage.json").write_text('{"version": 1, "rows": "no"}', encoding="utf-8")
    assert _store(tmp_path).rows() == []
    assert (tmp_path / "usage.json.bad").exists()


def test_an_empty_file_is_just_empty(tmp_path):
    (tmp_path / "usage.json").write_text("", encoding="utf-8")
    s = _store(tmp_path)
    s.record(HAIKU, _u(1))
    assert s.rows()[0].requests == 1


def test_a_file_with_a_byte_order_mark_is_read(tmp_path):
    (tmp_path / "usage.json").write_text(json.dumps({"version": 1, "rows": [_raw("2026-12-13", requests=4)]}),
                                         encoding="utf-8-sig")
    assert _store(tmp_path).rows()[0].requests == 4


def test_a_bad_row_is_skipped_not_the_file(tmp_path):
    _seed(tmp_path / "usage.json", [
        _raw("2026-12-13", requests=3),
        _raw("not-a-date", requests=1),
        _raw("2026-12-12", requests=-1),
        _raw("2026-12-11", input=1.5),
        _raw("2026-12-10", input=True),
        _raw("2026-12-09", model=""),
        _raw("2026-12-08", long="no"),
        "garbage",
    ])
    rows = _store(tmp_path).rows()
    assert [(r.day, r.requests) for r in rows] == [("2026-12-13", 3)]
    assert not (tmp_path / "usage.json.bad").exists()


def test_rows_older_than_13_months_are_dropped(tmp_path):
    _seed(tmp_path / "usage.json", [_raw("2025-12-01", requests=1), _raw("2025-11-30", requests=1)])
    s = _store(tmp_path)
    s.record(HAIKU, _u(1))
    assert sorted(r.day for r in s.rows()) == ["2025-12-01", "2026-12-13"]


def test_pruning_across_a_year_boundary(tmp_path):
    _seed(tmp_path / "usage.json", [_raw("2025-01-31", requests=1), _raw("2024-12-31", requests=1)])
    s = _store(tmp_path, today=date(2026, 1, 5))
    s.record(HAIKU, _u(1))
    assert sorted(r.day for r in s.rows()) == ["2025-01-31", "2026-01-05"]


def test_a_write_failure_never_raises_and_logs_once(tmp_path, monkeypatch, caplog):
    s = _store(tmp_path)

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with caplog.at_level(logging.WARNING):
        s.record(HAIKU, _u(1))
        s.record(HAIKU, _u(1))
        s.flush()
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1
    assert s.rows()[0].requests == 2
    assert not list(tmp_path.glob("*.tmp"))


def test_a_folder_in_the_place_of_the_file_never_raises(tmp_path):
    (tmp_path / "usage.json").mkdir()
    s = _store(tmp_path)
    s.record(HAIKU, _u(1))
    assert s.rows()[0].requests == 1


def test_writing_works_again_after_a_failure(tmp_path, monkeypatch):
    s = _store(tmp_path)
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("locked")))
    s.record(HAIKU, _u(1))
    s.flush()
    monkeypatch.setattr(os, "replace", real)
    s.record(HAIKU, _u(1))
    s.flush()
    assert _store(tmp_path).rows()[0].requests == 2


def test_an_unknown_model_is_recorded_under_its_own_id(tmp_path):
    s = _store(tmp_path)
    s.record("claude-imaginary-9", _u(5))
    assert s.rows()[0].model == "claude-imaginary-9"


# ---- record_message / record_stream ----

def test_record_message_uses_the_model_that_answered(tmp_path):
    s = _store(tmp_path)
    record_message(s, HAIKU, NS(model=SONNET, usage=_u(5, 1)))
    assert [r.model for r in s.rows()] == [SONNET]


def test_record_message_falls_back_to_the_requested_model(tmp_path):
    s = _store(tmp_path)
    record_message(s, HAIKU, NS(usage=_u(5, 1)))
    assert [r.model for r in s.rows()] == [HAIKU]


def test_record_message_splits_fallback_attempts(tmp_path):
    s = _store(tmp_path)
    u = _u(412, 264, searches=1)
    u.iterations = [NS(type="message", model=SONNET, input_tokens=535, output_tokens=0),
                    NS(type="fallback_message", model="claude-sonnet-5", input_tokens=412, output_tokens=264)]
    record_message(s, SONNET, NS(model="claude-sonnet-5", usage=u))
    rows = _by(s.rows())
    assert set(rows) == {("2026-12-13", SONNET, False), ("2026-12-13", "claude-sonnet-5", False)}
    first, second = rows[("2026-12-13", SONNET, False)], rows[("2026-12-13", "claude-sonnet-5", False)]
    assert first.requests == 1 and second.requests == 1
    assert first.web_searches == 0 and second.web_searches == 1
    assert first.input + second.input == 947
    assert first.output == 0 and second.output == 264


def test_iterations_without_a_fallback_use_top_level(tmp_path):
    s = _store(tmp_path)
    u = _u(300, 50, 7, 0, 1)
    u.iterations = [NS(type="message", model=SONNET, input_tokens=100, output_tokens=10),
                    NS(type="message", model=SONNET, input_tokens=200, output_tokens=40)]
    record_message(s, SONNET, NS(model=SONNET, usage=u))
    (row,) = s.rows()
    assert (row.requests, row.input, row.output, row.cache_read, row.web_searches) == (1, 300, 50, 7, 1)


def test_record_stream_reads_the_snapshot(tmp_path):
    s = _store(tmp_path)
    record_stream(s, HAIKU, NS(current_message_snapshot=NS(model=HAIKU, usage=_u(7, 3))))
    (row,) = s.rows()
    assert (row.requests, row.input, row.output) == (1, 7, 3)


def test_record_stream_without_snapshot_records_nothing(tmp_path):
    s = _store(tmp_path)

    class NoSnapshot:
        @property
        def current_message_snapshot(self):
            raise AssertionError("no message_start yet")
    record_stream(s, HAIKU, NoSnapshot())
    record_stream(s, HAIKU, object())
    record_stream(s, HAIKU, NS(current_message_snapshot=None))
    assert s.rows() == [] and not (tmp_path / "usage.json").exists()


def test_record_never_raises_on_garbage(tmp_path):
    s = _store(tmp_path)
    for junk in (object(), None, 5, "text"):
        record_message(s, HAIKU, junk)
        record_stream(s, HAIKU, junk)
    record_message(None, HAIKU, NS(usage=_u(1)))
    record_stream(None, HAIKU, NS(current_message_snapshot=NS(usage=_u(1))))


# ---- listeners ----

def test_listeners_are_told_after_a_record(tmp_path):
    s = _store(tmp_path)
    seen = []
    s.add_listener(lambda: seen.append(s.rows()[0].requests))
    s.record(HAIKU, _u(1))
    s.record(HAIKU, _u(1))
    s.flush()
    assert seen == [1, 2]


def test_a_listener_that_raises_is_logged_and_the_next_still_runs(tmp_path, caplog):
    s = _store(tmp_path)
    seen = []

    def bad():
        raise RuntimeError("nope")
    s.add_listener(bad)
    s.add_listener(lambda: seen.append(1))
    with caplog.at_level(logging.WARNING):
        s.record(HAIKU, _u(1))
        s.flush()
    assert seen == [1] and any("listener" in r.getMessage() for r in caplog.records)


def test_a_listener_can_read_the_store_without_deadlock(tmp_path):
    s = _store(tmp_path)
    got = []
    s.add_listener(lambda: got.append(s.summary()))
    s.record(HAIKU, _u(1))
    assert s.flush(5) is True
    assert got and got[0]["lines"][0].startswith("Today:")


# ---- summary ----

def _month_store(tmp_path, today=DAY):
    s = _store(tmp_path, today)
    _seed(tmp_path / "usage.json", [
        _raw("2026-12-13", requests=12, output=4000),
        _raw("2026-12-01", requests=3, output=1_000_000),  # $10
        _raw("2026-11-20", requests=290, output=240_000),  # $2.40
        _raw("2026-10-31", requests=9, output=9_000_000),  # not shown
    ])
    return s


def test_summary_lines(tmp_path):
    out = _month_store(tmp_path).summary()
    assert out["lines"] == ["Today: about $0.04 (12 requests)",
                            "This month: about $10.04 (15 requests)",
                            "Last month: about $2.40 (290 requests)"]


def test_summary_under_a_cent(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(10, 5))
    s.record(HAIKU, _u(10, 5))
    s.record(HAIKU, _u(10, 5))
    assert s.summary()["lines"][0] == "Today: under $0.01 (3 requests)"


def test_summary_one_request(tmp_path):
    s = _store(tmp_path)
    s.record(SONNET, _u(0, 4000))
    assert s.summary()["lines"][0] == "Today: about $0.04 (1 request)"


def test_summary_nothing(tmp_path):
    assert _store(tmp_path).summary()["lines"] == ["Today: no requests", "This month: no requests",
                                                  "Last month: no requests"]


def test_summary_unknown_model(tmp_path):
    s = _store(tmp_path)
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", requests=12, output=4000),
                                    _raw("2026-12-13", model="claude-imaginary-9", requests=3, output=999)])
    assert s.summary()["lines"][0] == "Today: about $0.04 (12 requests), plus 3 at an unknown price"
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", model="claude-imaginary-9", requests=3)])
    assert s.summary()["lines"][0] == "Today: 3 requests at an unknown price"
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", model="claude-imaginary-9", requests=1)])
    assert s.summary()["lines"][0] == "Today: 1 request at an unknown price"


def test_summary_long_haiku_uses_the_long_price(tmp_path):
    s = _store(tmp_path)
    s.record(HAIKU, _u(input_tokens=1_000_000))  # long: $0.50 not $0.10
    assert s.summary()["lines"][0] == "Today: about $0.50 (1 request)"


def test_summary_last_month_in_january(tmp_path):
    s = _store(tmp_path, today=date(2027, 1, 5))
    _seed(tmp_path / "usage.json", [_raw("2026-12-31", requests=7, output=1_000_000),
                                    _raw("2027-01-05", requests=1, output=1_000_000),
                                    _raw("2026-11-30", requests=99)])
    lines = s.summary()["lines"]
    assert lines[1] == "This month: about $10.00 (1 request)"
    assert lines[2] == "Last month: about $10.00 (7 requests)"


def test_summary_thousands_separator(tmp_path):
    s = _store(tmp_path)
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", requests=1, output=200_000_000)])
    assert s.summary()["lines"][0] == "Today: about $2,000.00 (1 request)"


def test_summary_follows_the_clock_across_midnight(tmp_path):
    now = [date(2026, 12, 13)]
    s = Usage(tmp_path / "usage.json", today=lambda: now[0])
    s.record(HAIKU, _u(1))
    now[0] = date(2026, 12, 14)
    assert s.summary()["lines"][0] == "Today: no requests"
    assert s.summary()["lines"][1].startswith("This month: ")


def test_summary_note(tmp_path):
    assert NOTE == "An estimate at Anthropic's list prices of 12 December 2026. Your Anthropic bill is the real figure."
    assert _store(tmp_path).summary()["note"] == NOTE


def test_a_row_is_a_plain_dataclass_with_zero_defaults():
    r = Row(day="2026-12-13", model=HAIKU, long=False)
    assert (r.requests, r.input, r.output, r.cache_read, r.cache_write_5m, r.cache_write_1h, r.web_searches) \
        == (0,) * 7


def test_file_version_and_months_constants():
    assert usage.FILE_VERSION == 1 and usage.KEEP_MONTHS == 13


def test_prices_and_usage_import_only_the_standard_library():
    import ast
    import pathlib
    import sys
    for name in ("prices", "usage"):
        tree = ast.parse((pathlib.Path(usage.__file__).parent / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            for m in mods:
                top = m.split(".")[0]
                assert top in sys.stdlib_module_names or top in ("jarvis", "__future__"), (name, m)


# ---- off the turn's thread ----

def _slow_disk(monkeypatch, s, gate, hold=3.0):
    """Every write of `s` waits for `gate` (at most `hold` seconds) first."""
    real = s._save

    def save(rows):
        gate.wait(hold)
        return real(rows)
    monkeypatch.setattr(s, "_save", save)


def test_record_does_not_wait_for_the_disk(tmp_path, monkeypatch):
    s = _store(tmp_path)
    gate = threading.Event()
    _slow_disk(monkeypatch, s, gate)
    start = time.perf_counter()
    s.record(HAIKU, _u(1))
    assert time.perf_counter() - start < 0.5
    assert not (tmp_path / "usage.json").exists()
    gate.set()
    assert s.flush(5) is True
    assert _on_disk(tmp_path) == 1


def test_listeners_run_off_the_callers_thread(tmp_path):
    s = _store(tmp_path)
    where = []
    s.add_listener(lambda: where.append(threading.current_thread()))
    s.record(HAIKU, _u(1))
    assert s.flush(5) is True
    assert len(where) == 1 and where[0] is not threading.current_thread()


def test_flush_is_bounded(tmp_path, monkeypatch):
    s = _store(tmp_path)
    gate = threading.Event()
    _slow_disk(monkeypatch, s, gate, hold=10)
    s.record(HAIKU, _u(1))
    start = time.perf_counter()
    assert s.flush(0.2) is False
    assert time.perf_counter() - start < 1.5
    gate.set()
    assert s.flush(5) is True and _on_disk(tmp_path) == 1


def test_drain_is_bounded_and_takes_any_store(tmp_path, monkeypatch):
    s = _store(tmp_path)
    gate = threading.Event()
    _slow_disk(monkeypatch, s, gate, hold=10)
    s.record(HAIKU, _u(1))
    start = time.perf_counter()
    usage.drain(s, timeout=0.2)
    assert time.perf_counter() - start < 1.5
    usage.drain(None)  # no store (local mode, a test's mock): nothing to do
    usage.drain(object())
    gate.set()
    usage.drain(s)
    assert _on_disk(tmp_path) == 1


def test_the_worker_survives_an_error_and_loses_nothing(tmp_path, monkeypatch, caplog):
    s = _store(tmp_path)
    real, calls = s._sync, []

    def sync():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("odd")
        return real()
    monkeypatch.setattr(s, "_sync", sync)
    with caplog.at_level(logging.WARNING):
        s.record(HAIKU, _u(1))
        assert s.flush(5) is True
    s.record(HAIKU, _u(1))
    assert s.flush(5) is True
    assert _on_disk(tmp_path) == 2


def test_one_worker_per_store(tmp_path):
    s = _store(tmp_path)
    before = threading.active_count()
    for _ in range(20):
        s.record(HAIKU, _u(1))
    assert s.flush(5) is True
    assert threading.active_count() - before <= 1
    assert s.rows()[0].requests == 20


def test_request_counts_have_a_thousands_separator(tmp_path):
    s = _store(tmp_path)
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", requests=10_000, output=1_000_000),
                                    _raw("2026-12-13", model="claude-imaginary-9", requests=1_234)])
    assert s.summary()["lines"][0] == "Today: about $10.00 (10,000 requests), plus 1,234 at an unknown price"
    _seed(tmp_path / "usage.json", [_raw("2026-12-13", model="claude-imaginary-9", requests=2_500)])
    assert s.summary()["lines"][0] == "Today: 2,500 requests at an unknown price"
