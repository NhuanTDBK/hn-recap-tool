"""Nish Tahir parsing, from a trimmed copy of the author's RSS feed."""

from datetime import datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.nish_tahir import NishTahirSource

FIXTURE = Path(__file__).parents[2] / "fixtures/blog_sources/nish-tahir/feed.xml"
BASE = "https://nishtahir.com/"


def parse():
    return NishTahirSource(None, None).parse_listing(FIXTURE.read_bytes())


def test_posts_with_titles_urls_and_dates_in_utc():
    items = parse().items

    assert [(item.title, item.url, item.published_at) for item in items] == [
        (
            "Running a Language Model on a $35 FPGA",
            BASE + "running-a-language-model-on-an-fpga/",
            datetime(2026, 11, 8, 17, 48, 56, tzinfo=timezone.utc),
        ),
        (
            "Generating balanced cubes for Magic the Gathering",
            BASE + "generating-balanced-cubes-for-magic-the-gathering/",
            datetime(2026, 10, 25, 15, 58, 35, tzinfo=timezone.utc),
        ),
        (
            "Build your own decision model",
            BASE + "build-your-own-decision-model/",
            datetime(2026, 10, 10, 21, 24, 15, tzinfo=timezone.utc),
        ),
    ]


def test_the_guid_identifies_a_post_and_the_author_is_read():
    first = parse().items[0]

    assert first.external_id == "6ae63390ed95ed0001ee359f"
    assert first.author == "Nish Tahir"
    assert first.excerpt.startswith("I recently took on a project")


def test_the_feed_has_one_page():
    source = NishTahirSource(None, None)

    assert source.listing_url(1) == BASE + "author/nish/rss/"
    assert source.listing_url(2) is None
    assert parse().has_next is False
