"""Anthropic's list prices for the models Jarvis can talk to, in US dollars per million tokens.

Source: PRICES_SOURCE, read 2026-12-12 (first-party API, standard speed and global inference, which is all Jarvis
asks for). Only exact model ids are listed: a model not here has no price and the page says "at an unknown price"
instead of guessing. Money is never stored; it is worked out from these tables when the page is drawn, so a
corrected price re-prices old days. Standard library only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .usage import Row

PRICES_CHECKED = date(2026, 12, 12)
PRICES_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
WEB_SEARCH_PER_1000 = 10.0  # dollars per 1,000 web searches
LONG_PROMPT = 100_000  # a prompt (input + cache write + cache read) over this many tokens takes the long tier


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write_5m: float
    cache_write_1h: float
    cache_read: float


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.125, 0.20, 0.01),
    "claude-sonnet-5-5": Price(2, 10, 2.50, 4, 0.10),
    "claude-sonnet-5": Price(2, 10, 2.50, 4, 0.20),
    "claude-sonnet-4-6": Price(3, 15, 3.75, 6, 0.30),
    "claude-opus-5-5": Price(4, 20, 5, 8, 0.20),
    "claude-opus-5": Price(5, 25, 6.25, 10, 0.50),
    "claude-opus-4-8": Price(5, 25, 6.25, 10, 0.50),
    "claude-opus-4-7": Price(5, 25, 6.25, 10, 0.50),
    "claude-opus-4-6": Price(5, 25, 6.25, 10, 0.50),
    "claude-fable-5-2": Price(8, 40, 10, 16, 0.20),
    "claude-mythos-5-2": Price(8, 40, 10, 16, 0.20),
    "claude-fable-5-1": Price(10, 50, 12.50, 20, 0.25),
    "claude-mythos-5-1": Price(10, 50, 12.50, 20, 0.25),
    "claude-fable-5": Price(10, 50, 12.50, 20, 1),
    "claude-mythos-5": Price(10, 50, 12.50, 20, 1),
    "claude-haiku-4-5": Price(1, 5, 1.25, 2, 0.10),
}

# Haiku 5.5 charges more for a request whose prompt is over LONG_PROMPT tokens; no other listed model has a tier.
LONG_PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.50, 2.50, 0.625, 1.00, 0.05),
}


def cost(row: "Row") -> float | None:
    """Dollars for one usage row, or None when the model is not on the list (never a guess)."""
    if row.model not in PRICES:
        return None
    p = (LONG_PRICES.get(row.model) if row.long else None) or PRICES[row.model]
    tokens = (row.input * p.input + row.output * p.output + row.cache_read * p.cache_read
              + row.cache_write_5m * p.cache_write_5m + row.cache_write_1h * p.cache_write_1h)
    return tokens / 1_000_000 + row.web_searches * WEB_SEARCH_PER_1000 / 1000
