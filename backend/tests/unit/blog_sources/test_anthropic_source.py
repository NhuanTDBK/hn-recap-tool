"""Anthropic listing JSON parsing."""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.anthropic import AnthropicSource

FIXTURE = (
    Path(__file__).parents[2] / "fixtures/blog_sources/anthropic-research/listing.json"
)


def _page(section: str = "research"):
    return AnthropicSource(None, None, section=section).parse_listing(
        json.loads(FIXTURE.read_text())
    )


def test_posts_carry_id_url_date_and_category():
    first = _page().items[0]

    assert first.external_id == "article-1"
    assert first.url == "https://www.anthropic.com/research/migrating-api-to-rust"
    assert first.title == "Migrating the API to Rust"
    assert first.published_at == datetime(2026, 11, 25, tzinfo=timezone.utc)
    assert first.category == "Engineering"


def test_excerpt_falls_back_to_the_seo_description():
    items = _page().items

    assert [item.excerpt for item in items] == [
        "How the migration went.",
        "Only the SEO text.",
        None,
    ]


def test_linked_url_wins_and_a_post_without_any_link_is_dropped():
    items = _page().items

    assert items[2].url == "https://example.org/paper"
    assert len(items) == 3
    assert _page().has_next is True


def test_each_section_is_its_own_source():
    source = AnthropicSource(None, None, section="news")

    assert source.key == "anthropic-news"
    assert source.listing_url(2) == "https://www.anthropic.com/listing/news/default/2"
