"""Google Research parsing, from a trimmed copy of its RSS feed."""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from defusedxml import DefusedXmlException

from app.infrastructure.blog_sources.sites.google_research import GoogleResearchSource

FIXTURE = Path(__file__).parents[2] / "fixtures/blog_sources/google-research/feed.xml"
BASE = "https://research.google/blog/"


@pytest.fixture
def source() -> GoogleResearchSource:
    return GoogleResearchSource(None, None)


def test_posts_with_titles_links_and_dates(source):
    items = source.parse_listing(FIXTURE.read_bytes()).items

    assert [item.url for item in items] == [
        BASE + "verifiable-social-reasoning-for-llm-assistants/",
        BASE + "supercharging-transformer-residual-connections/",
        BASE + "a-game-you-cannot-win-unless-you-have-a-quantum-computer/",
    ]
    assert all(item.external_id == item.url for item in items)
    assert items[0].published_at == datetime(
        2026, 11, 25, 17, 10, 27, tzinfo=timezone.utc
    )


def test_a_description_that_only_names_a_topic_is_not_an_excerpt(source):
    items = source.parse_listing(FIXTURE.read_bytes()).items

    assert [item.excerpt for item in items] == [None, None, None]


def test_entries_are_newest_first_and_unusable_ones_dropped(source):
    feed = """<rss version="2.0"><channel>
      <item><title>Older</title><link>https://example.com/older</link>
        <pubDate>Mon, 02 Nov 2026 10:00:00 +0200</pubDate></item>
      <item><title>Undated</title><link>https://example.com/undated</link></item>
      <item><title>No link</title></item>
      <item><link>https://example.com/no-title</link></item>
      <item><title>Newer</title><link>https://example.com/newer</link>
        <pubDate>Tue, 03 Nov 2026 10:00:00 GMT</pubDate></item>
    </channel></rss>"""

    items = source.parse_listing(feed).items

    assert [item.title for item in items] == ["Newer", "Older", "Undated"]
    assert items[1].published_at == datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc)
    assert items[2].published_at is None
    assert items[2].external_id == "https://example.com/undated"


def test_a_feed_that_declares_entities_is_refused(source):
    feed = """<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaa">]>
    <rss version="2.0"><channel><item><title>&a;</title>
    <link>https://example.com/a</link></item></channel></rss>"""

    with pytest.raises(DefusedXmlException):
        source.parse_listing(feed)
