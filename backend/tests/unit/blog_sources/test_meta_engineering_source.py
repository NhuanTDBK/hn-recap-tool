"""Engineering at Meta parsing, from a trimmed copy of its RSS feed."""

from datetime import datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.meta_engineering import (
    MetaEngineeringSource,
)

FIXTURE = Path(__file__).parents[2] / "fixtures/blog_sources/meta-engineering/feed.xml"
BASE = "https://engineering.fb.com/"


def parse():
    return MetaEngineeringSource(None, None).parse_listing(FIXTURE.read_bytes())


def test_posts_with_titles_links_and_dates():
    items = parse().items

    assert [(item.title, item.published_at) for item in items] == [
        (
            "How Meta Uses AI Agents to Scale ML Innovations Across Ads Ranking Models",
            datetime(2026, 11, 18, 17, 0, 0, tzinfo=timezone.utc),
        ),
        (
            "Cuttlefish on Mac: Running Android’s Virtual Device Framework Natively on Apple Silicon",
            datetime(2026, 11, 13, 17, 0, 39, tzinfo=timezone.utc),
        ),
        (
            "Intelligent Delivery: Making Every Unit of Compute Serve Better Ads",
            datetime(2026, 11, 11, 17, 0, 38, tzinfo=timezone.utc),
        ),
    ]
    assert items[1].url == BASE + "2026/11/13/android/cuttlefish-on-mac/"


def test_the_wordpress_guid_identifies_a_post():
    items = parse().items

    assert items[0].external_id == BASE + "?p=25068"


def test_category_and_plain_text_excerpt():
    first = parse().items[0]

    assert first.category == "DevInfra"
    assert first.author is None  # the feed leaves it empty
    assert first.excerpt.startswith("Our previous post in this series")
    assert "<" not in first.excerpt


def test_the_feed_has_one_page():
    source = MetaEngineeringSource(None, None)

    assert source.listing_url(1) == BASE + "feed/"
    assert source.listing_url(2) is None
    assert parse().has_next is False
