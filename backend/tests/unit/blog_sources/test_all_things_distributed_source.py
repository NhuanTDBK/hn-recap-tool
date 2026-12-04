"""All Things Distributed parsing, from a trimmed copy of its RSS feed."""

from datetime import datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.all_things_distributed import (
    AllThingsDistributedSource,
)

FIXTURE = (
    Path(__file__).parents[2] / "fixtures/blog_sources/all-things-distributed/feed.xml"
)
BASE = "https://www.allthingsdistributed.com/"


def parse():
    return AllThingsDistributedSource(None, None).parse_listing(FIXTURE.read_bytes())


def test_posts_with_titles_and_dates_in_utc():
    items = parse().items

    assert [(item.title, item.published_at) for item in items] == [
        (
            "Tech predictions for 2027 and beyond",
            datetime(2026, 11, 24, 13, 30, tzinfo=timezone.utc),
        ),
        (
            "AWS Emulator and the engineer's job when agents write the code",
            datetime(2026, 11, 11, 14, 30, tzinfo=timezone.utc),
        ),
        (
            "The oldest architecture in computing",
            datetime(2026, 9, 8, 14, 0, tzinfo=timezone.utc),
        ),
    ]


def test_links_lose_the_tracking_query_and_the_guid_identifies_a_post():
    first = parse().items[0]

    assert first.url == BASE + "2026/11/tech-predictions-for-2027-and-beyond.html"
    assert first.external_id == first.url


def test_author_and_plain_text_excerpt():
    first = parse().items[0]

    assert first.author == "Werner Vogels"
    assert first.category is None
    assert first.excerpt.startswith("Robotics, space, biotech")


def test_the_feed_has_one_page():
    source = AllThingsDistributedSource(None, None)

    assert source.listing_url(1) == BASE + "atom.xml"
    assert source.listing_url(2) is None
    assert parse().has_next is False
