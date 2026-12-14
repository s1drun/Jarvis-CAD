from datetime import date

import pytest

from jarvis.config import Config
from jarvis.prices import (LONG_PRICES, LONG_PROMPT, PRICES, PRICES_CHECKED, PRICES_SOURCE, WEB_SEARCH_PER_1000,
                           cost)
from jarvis.usage import Row

MILLION = 1_000_000


def _row(model="claude-haiku-5-5", **kw):
    return Row(day="2026-12-13", model=model, long=kw.pop("long", False), **kw)


def test_default_models_have_prices():
    assert Config().model_default in PRICES
    assert Config().model_smart in PRICES


def test_cost_of_a_haiku_row():
    row = _row(requests=1, input=MILLION, output=MILLION, cache_read=MILLION, cache_write_5m=MILLION,
               cache_write_1h=MILLION, web_searches=1000)
    assert cost(row) == pytest.approx(0.10 + 0.50 + 0.01 + 0.125 + 0.20 + 10.0)


def test_long_haiku_row_uses_the_long_prices():
    assert cost(_row(long=True, input=MILLION)) == pytest.approx(0.50)
    assert cost(_row(long=False, input=MILLION)) == pytest.approx(0.10)


def test_long_flag_elsewhere_uses_base_prices():
    assert cost(_row("claude-sonnet-5-5", long=True, input=MILLION)) == pytest.approx(2.0)


def test_unknown_model_has_no_cost():
    assert cost(_row("claude-imaginary-9", input=MILLION)) is None


def test_a_row_with_nothing_costs_nothing():
    assert cost(_row()) == 0.0


def test_only_haiku_5_5_has_a_long_tier():
    assert set(LONG_PRICES) == {"claude-haiku-5-5"}
    assert LONG_PROMPT == 100_000 and WEB_SEARCH_PER_1000 == 10.0


def test_write_prices_follow_the_multipliers():
    for table in (PRICES, LONG_PRICES):
        for model, p in table.items():
            assert p.cache_write_5m == pytest.approx(1.25 * p.input), model
            assert p.cache_write_1h == pytest.approx(2 * p.input), model
            assert p.cache_read < p.input, model


def test_price_table_is_dated_and_sourced():
    assert PRICES_CHECKED == date(2026, 12, 12)
    assert "platform.claude.com" in PRICES_SOURCE


def test_every_spec_model_is_listed_with_its_input_and_output_price():
    expected = {
        "claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2, 10), "claude-sonnet-5": (2, 10),
        "claude-sonnet-4-6": (3, 15), "claude-opus-5-5": (4, 20), "claude-opus-5": (5, 25),
        "claude-opus-4-8": (5, 25), "claude-opus-4-7": (5, 25), "claude-opus-4-6": (5, 25),
        "claude-fable-5-2": (8, 40), "claude-mythos-5-2": (8, 40), "claude-fable-5-1": (10, 50),
        "claude-mythos-5-1": (10, 50), "claude-fable-5": (10, 50), "claude-mythos-5": (10, 50),
        "claude-haiku-4-5": (1, 5),
    }
    assert {m: (p.input, p.output) for m, p in PRICES.items()} == expected
    assert PRICES["claude-fable-5"].cache_read == 1 and PRICES["claude-fable-5-2"].cache_read == 0.20
    assert PRICES["claude-mythos-5"] == PRICES["claude-fable-5"]  # the page's Mythos 5 row: 10, 12.50, 20, 1, 50
