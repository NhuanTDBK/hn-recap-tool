"""LinkedIn Engineering listing, article extraction, and request scope."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.infrastructure.blog_sources import registry
from app.infrastructure.blog_sources.base import BlogFetchError
from app.infrastructure.blog_sources.sites import linkedin_engineering as linkedin

FIXTURE = (
    Path(__file__).parents[2]
    / "fixtures/blog_sources/linkedin-engineering/listing.html"
)
ARTICLE_URL = (
    linkedin.LISTING_URL
    + "/ai/where-agents-meet-the-browser-building-a-browser-native-agent"
)


def test_listing_normalizes_deduplicates_and_sorts_dated_articles() -> None:
    source = registry.get_sources(["linkedin-engineering"], None, None)[0]
    html = FIXTURE.read_text()
    duplicate = html.replace(ARTICLE_URL, f"{ARTICLE_URL}/?tracking=1#link")
    page = source.parse_listing(html + duplicate)

    assert [item.published_at for item in page.items] == [
        datetime(2026, 11, day, tzinfo=timezone.utc) for day in (26, 24, 20)
    ]
    article = page.items[1]
    assert (
        article.title
        == "Where Agents Meet the Browser: Building a Browser-Native Agent"
    )
    assert article.author == "Chenjie Yu"
    assert article.category == "AI"
    assert article.url == article.external_id == ARTICLE_URL
    assert article.excerpt is None
    assert not page.has_next


def test_extracts_multiple_article_sections_and_excludes_related_posts() -> None:
    source = linkedin.LinkedInEngineeringSource(None, None)
    intro = (
        "The engineering team moved payment traffic gradually across data centers, "
        "checking the consistency of reads and writes as replication caught up. "
        "They held the test window open while watching query latency and retry counts."
    )
    rollout = (
        "The rollout started with shadow reads. The team compared responses from both "
        "databases and increased exposure once the comparisons showed that the system "
        "could sustain the expected load without changing its error rate."
    )
    article = source.parse_article(f"""
        <main><h1 data-article-title>Full article headline</h1>
        <p data-published-date="2026-11-26">November 26, 2026</p>
        <div data-component-type="richText"><div class="rich-text"><p>{intro}</p></div></div>
        <div data-component-type="standaloneImage"><figcaption>Migration diagram caption</figcaption></div>
        <div data-component-type="richText"><div class="rich-text"><h2>Rollout plan</h2><p>{rollout}</p></div></div>
        <section data-component-type="postList"><p>Related article to exclude.</p></section>
        </main>
        """)

    assert article.title == "Full article headline"
    assert article.published_at == datetime(2026, 11, 26, tzinfo=timezone.utc)
    assert intro in article.markdown and rollout in article.markdown
    assert "Rollout plan" in article.markdown
    assert "Migration diagram caption" in article.markdown
    assert "Related article" not in article.markdown
    with pytest.raises(BlogFetchError, match="body was missing"):
        source.parse_article("<main><h1>Sign in</h1></main>")


async def test_exception_is_limited_to_index_and_engineering_articles(
    monkeypatch,
) -> None:
    extractor = AsyncMock()
    source = linkedin.LinkedInEngineeringSource(None, extractor)
    fetch = AsyncMock(return_value=FIXTURE.read_text())
    monkeypatch.setattr(linkedin, "_fetch_html", fetch)

    await source.fetch_listing()
    fetch.assert_awaited_once_with(linkedin.LISTING_URL)
    assert not (await source.fetch_listing(2)).items
    for url in (
        linkedin.LISTING_URL,
        linkedin.LISTING_URL + "/ai",
        ARTICLE_URL.replace("www.linkedin.com", "example.test"),
        ARTICLE_URL.replace("/engineering/", "/marketing/"),
    ):
        with pytest.raises(BlogFetchError, match="outside LinkedIn Engineering"):
            await source.fetch_article(url)
    fetch.assert_awaited_once()
    await source.fetch_article_html(ARTICLE_URL + "?tracking=1")
    fetch.assert_awaited_with(ARTICLE_URL)
    assert not extractor.mock_calls


async def test_redirects_are_rejected(monkeypatch) -> None:
    def redirect(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == ARTICLE_URL
        return httpx.Response(302, headers={"Location": "https://example.test/"})

    client_factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_factory(
            transport=httpx.MockTransport(redirect), **kwargs
        ),
    )
    with pytest.raises(httpx.HTTPStatusError, match="302"):
        await linkedin.LinkedInEngineeringSource(None, None).fetch_article(ARTICLE_URL)
