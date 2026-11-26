"""OpenAI Developers blog parsing, from a trimmed copy of its listing."""

from datetime import date, datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.openai_developers import (
    OpenAIDevelopersSource,
)

FIXTURE = (
    Path(__file__).parents[2] / "fixtures/blog_sources/openai-developers/listing.html"
)
BASE = "https://developers.openai.com/blog/"


def source(today: date = date(2026, 11, 26)) -> OpenAIDevelopersSource:
    return OpenAIDevelopersSource(None, None, today=lambda: today)


def card(slug: str, shown: str) -> str:
    return f'<a href="/blog/{slug}"><div>{shown}</div><div>{slug}</div></a>'


def dates(html: str, today: date) -> list[date]:
    return [
        item.published_at.date() for item in source(today).parse_listing(html).items
    ]


def test_one_entry_per_card_and_menu_links_ignored():
    items = source().parse_listing(FIXTURE.read_text()).items

    assert [item.url.removeprefix(BASE) for item in items] == [
        "production-monitoring-with-codex",
        "mastering-codex-remote-for-engineering",
        "connect-private-mcp-servers-to-openai-products",
        "eval-skills",
        "openai-for-developers-2025",
        "what-makes-a-great-chatgpt-app",
    ]
    assert items[0].title == "Production monitoring with Codex"
    assert items[0].category == "Codex"
    assert items[0].excerpt.startswith("Investigate production failures")
    assert items[0].external_id == items[0].url


def test_the_missing_year_follows_the_order_of_the_cards():
    items = source().parse_listing(FIXTURE.read_text()).items

    assert [item.published_at for item in items] == [
        datetime(year, month, day, tzinfo=timezone.utc)
        for year, month, day in (
            (2026, 11, 24),
            (2026, 6, 23),
            (2026, 6, 26),  # slightly out of order, still the same year
            (2026, 1, 22),
            (2025, 12, 30),
            (2025, 11, 24),  # the same "Nov 24" as the top card, a year earlier
        )
    ]


def test_a_newest_card_from_last_december():
    html = card("new", "Dec 30")

    assert dates(html, date(2027, 1, 3)) == [date(2026, 12, 30)]


def test_a_card_dated_a_day_ahead_of_utc_is_this_year():
    assert dates(card("new", "Jan 1"), date(2026, 12, 31)) == [date(2027, 1, 1)]


def test_february_29_goes_back_to_a_leap_year():
    html = card("newer", "Mar 2") + card("leap", "Feb 29")

    assert dates(html, date(2029, 3, 5)) == [date(2029, 3, 2), date(2028, 2, 29)]


def test_there_is_only_one_listing_page():
    assert source().listing_url(1) == BASE.rstrip("/")
    assert source().listing_url(2) is None
