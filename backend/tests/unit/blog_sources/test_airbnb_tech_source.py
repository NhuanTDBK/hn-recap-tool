"""Airbnb Tech parsing, from a trimmed copy of its RSS feed and post pages."""

from datetime import datetime, timezone
from pathlib import Path

from app.infrastructure.blog_sources.sites.airbnb_tech import (
    AirbnbTechSource,
    text_version_url,
)

FIXTURES = Path(__file__).parents[2] / "fixtures/blog_sources/airbnb-tech"
BASE = "https://airbnb.tech/"
INTERACTIVE_URL = BASE + "ai-ml/how-airbnb-evaluates-coding-models/"

REGULAR_POST = """
<html><head>
<script type="application/ld+json">{"@type":"BlogPosting","datePublished":"2026-11-17T18:01:03Z"}</script>
</head><body><main id="main">
<article class="article" data-article>
  <h1>De-identifying text at scale</h1>
  <p>{body}</p>
</article>
<article class="post post--card"><a href="/ai-ml/castle/">CASTLE: a related post card</a></article>
</main></body></html>
"""


def parse():
    return AirbnbTechSource(None, None).parse_listing(
        (FIXTURES / "feed.xml").read_bytes()
    )


def test_posts_with_titles_links_and_dates():
    items = parse().items

    assert [(item.title, item.published_at) for item in items] == [
        (
            "How Airbnb evaluates coding models",
            datetime(2026, 12, 2, 17, 0, 0, tzinfo=timezone.utc),
        ),
        (
            "De-identifying text at scale: how Airbnb protects personal data in AI training",
            datetime(2026, 11, 17, 18, 1, 3, tzinfo=timezone.utc),
        ),
        (
            "Skipper, Airbnb’s embedded workflow engine, is now open source",
            datetime(2026, 11, 10, 18, 8, 34, tzinfo=timezone.utc),
        ),
    ]
    assert items[0].url == INTERACTIVE_URL
    assert items[0].external_id == INTERACTIVE_URL  # the guid is the permalink


def test_author_first_category_and_excerpt():
    first = parse().items[0]

    assert first.author == "Alan Yao"
    assert first.category == "AI/ML"
    assert first.excerpt.startswith("We build benchmarks from our engineers")


def test_the_feed_has_one_page():
    source = AirbnbTechSource(None, None)

    assert source.listing_url(1) == BASE + "feed.xml"
    assert source.listing_url(2) is None
    assert parse().has_next is False


def test_interactive_post_points_to_its_markdown_copy():
    html = (FIXTURES / "interactive_post.html").read_text()

    assert (
        text_version_url(html, INTERACTIVE_URL)
        == BASE + "ai-ml/how-airbnb-evaluates-coding-models.md"
    )
    assert AirbnbTechSource(None, None).article_date(html) == datetime(
        2026, 12, 2, 17, 0, tzinfo=timezone.utc
    )


def test_markdown_links_off_the_site_are_ignored():
    html = '<main><noscript><a href="https://evil.example/post.md">text</a></noscript></main>'

    assert text_version_url(html, INTERACTIVE_URL) is None


def test_regular_post_reads_the_article_body_only():
    html = REGULAR_POST.replace("{body}", "Airbnb is built on trust. " * 20)
    source = AirbnbTechSource(None, None)

    article = source.parse_article(html)

    assert text_version_url(html, BASE + "ai-ml/de-identifying-text-at-scale/") is None
    assert "Airbnb is built on trust." in article.markdown
    assert "related post card" not in article.markdown
    assert article.published_at == datetime(2026, 11, 17, 18, 1, 3, tzinfo=timezone.utc)
