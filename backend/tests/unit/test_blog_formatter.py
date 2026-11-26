"""Blog post Telegram message."""

import re
from datetime import datetime, timezone

from app.domain.blog import BlogPostRecord
from app.presentation.bot.formatters.blog_formatter import format_blog_post_message


def _post(**fields) -> BlogPostRecord:
    defaults = {
        "id": 1,
        "source": "anthropic-research",
        "url": "https://www.anthropic.com/research/x?a=1&b=2",
        "title": "Agents <script> & friends",
        "discovered_at": datetime(2026, 11, 26, tzinfo=timezone.utc),
        "published_at": datetime(2026, 11, 5, tzinfo=timezone.utc),
        "category": "Research",
        "summary": "Uses <div> & more.",
    }
    return BlogPostRecord(**(defaults | fields))


def test_message_shows_source_title_summary_and_link():
    message = format_blog_post_message(_post(), "Anthropic")

    assert message.startswith("📰 <b>Anthropic</b> · Research · Nov 5, 2026")
    assert '<a href="https://www.anthropic.com/research/x?a=1&amp;b=2">' in message
    assert "Agents &lt;script&gt; &amp; friends" in message
    assert "Uses &lt;div&gt; &amp; more." in message
    assert message.endswith("Read on anthropic.com</a>")


def test_missing_date_and_category_are_left_out():
    message = format_blog_post_message(
        _post(published_at=None, category=None), "Anthropic"
    )

    assert message.splitlines()[0] == "📰 <b>Anthropic</b>"


def test_a_huge_summary_is_cut_without_breaking_markup():
    message = format_blog_post_message(_post(summary="a & b " * 2000), "Anthropic")

    assert 3900 < len(message) <= 4096
    assert "…" in message
    assert message.endswith("Read on anthropic.com</a>")
    assert re.findall(r"&(?!amp;|lt;|gt;)", message) == []
