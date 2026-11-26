"""Meta AI blog parsing, from rendered HTML."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.infrastructure.blog_sources.base import BlogFetchError
from app.infrastructure.blog_sources.sites.meta_ai import MetaAIBlogSource

FIXTURE = Path(__file__).parents[2] / "fixtures/blog_sources/meta-ai-blog/listing.html"
BASE = "https://ai.meta.com/blog/"


@pytest.fixture
def source() -> MetaAIBlogSource:
    return MetaAIBlogSource(None, None)


def test_one_entry_per_post_with_its_title(source):
    items = source.parse_listing(FIXTURE.read_text()).items

    assert [(item.url, item.title) for item in items] == [
        (BASE + "introducing-muse-spark-meta-model-api/", "Introducing Muse Spark 1.1"),
        (BASE + "assistive-robotics/", "Reimagining Independence"),
        (BASE + "undated-post/", "A card without a date"),
    ]
    assert all(item.external_id == item.url for item in items)


def test_both_date_formats_and_no_date_borrowed_from_a_neighbour(source):
    items = source.parse_listing(FIXTURE.read_text()).items

    assert [item.published_at for item in items] == [
        datetime(2026, 7, 9, tzinfo=timezone.utc),
        datetime(2026, 7, 27, tzinfo=timezone.utc),
        None,
    ]


def test_there_is_only_one_listing_page(source):
    assert source.listing_url(1) == BASE
    assert source.listing_url(2) is None


def test_post_page_date_is_read_from_the_text_after_the_title(source):
    body = "<p>" + "Today we are releasing a model. " * 20 + "</p>"
    article = source.parse_article(
        f"<html><body><article><h1>Title</h1><div>July 9, 2026 • 10 minute read</div>{body}</article></body></html>"
    )

    assert article.published_at == datetime(2026, 7, 9, tzinfo=timezone.utc)
    assert "releasing a model" in article.markdown


def test_a_page_with_no_real_text_is_an_error(source):
    with pytest.raises(BlogFetchError):
        source.parse_article(
            "<html><body><p>Please enable JavaScript.</p></body></html>"
        )
