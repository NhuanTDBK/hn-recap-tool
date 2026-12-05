"""Pinterest Engineering parsing, from a trimmed copy of its Medium RSS feed."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.infrastructure.blog_sources.base import BlogFetchError
from app.infrastructure.blog_sources.sites.pinterest_engineering import (
    PinterestEngineeringSource,
)

FIXTURE = (
    Path(__file__).parents[2] / "fixtures/blog_sources/pinterest-engineering/feed.xml"
)
BASE = "https://medium.com/pinterest-engineering/"


@pytest.fixture
def source() -> PinterestEngineeringSource:
    return PinterestEngineeringSource(None, None)


def test_posts_with_titles_clean_links_and_dates(source):
    items = source.parse_listing(FIXTURE.read_bytes()).items

    assert [item.title for item in items] == [
        "Shared Pools, Individual Limits: How Pinterest Budgets AI Tools",
        "Rebuilding Guardian: How Pinterest Upgraded Its Real-Time Abuse Platform to Modern Infrastructure…",
        "Introducing ModuleLens: Zooming into PyTorch Modules for Human and Agentic Engineering",
    ]
    # The feed's ?source=rss... is disallowed by robots.txt, so it must be gone.
    assert [item.url for item in items] == [
        BASE
        + "shared-pools-individual-limits-how-pinterest-budgets-ai-tools-d2d35f4390ae",
        BASE
        + "rebuilding-guardian-how-pinterest-upgraded-its-real-time-abuse-platform"
        + "-to-modern-infrastructure-56e45ee8f471",
        BASE
        + "introducing-modulelens-zooming-into-pytorch-modules-for-human-and-agentic-engineering-b7e9be9d29f8",
    ]
    assert [item.external_id for item in items] == [
        "https://medium.com/p/d2d35f4390ae",
        "https://medium.com/p/56e45ee8f471",
        "https://medium.com/p/b7e9be9d29f8",
    ]
    assert items[0].published_at == datetime(
        2026, 12, 1, 20, 31, 1, tzinfo=timezone.utc
    )


def test_post_text_comes_from_the_feed_without_medium_footer(source):
    pages = source.parse_articles(FIXTURE.read_bytes())
    url = (
        BASE
        + "introducing-modulelens-zooming-into-pytorch-modules-for-human-and-agentic-engineering-b7e9be9d29f8"
    )

    article = source.parse_article(pages[url])

    assert "Lida Li" in article.markdown
    assert "Introduction" in article.markdown
    assert "originally published" not in article.markdown
    assert "/_/stat" not in pages[url]
    assert article.published_at == datetime(2026, 10, 19, 15, 1, 4, tzinfo=timezone.utc)


async def test_article_is_served_from_the_feed_not_downloaded(source):
    source._articles = source.parse_articles(FIXTURE.read_bytes())
    url = (
        BASE
        + "shared-pools-individual-limits-how-pinterest-budgets-ai-tools-d2d35f4390ae"
    )

    article = await source.fetch_article(url + "?source=rss----4c5a5f6279b6---4")

    assert len(article.markdown) > 1000
    assert article.image_url and article.image_url.startswith(
        "https://cdn-images-1.medium.com/"
    )


async def test_a_post_that_left_the_feed_is_an_error(source, monkeypatch):
    async def empty_feed(page: int = 1):
        return None

    monkeypatch.setattr(source, "fetch_listing", empty_feed)

    with pytest.raises(BlogFetchError):
        await source.fetch_article_html(BASE + "gone-123")
