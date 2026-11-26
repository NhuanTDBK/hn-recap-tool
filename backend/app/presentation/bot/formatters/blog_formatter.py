"""Telegram HTML message for one blog post."""

import html
from urllib.parse import urlparse

from app.domain.blog import BlogPostRecord

MAX_MESSAGE_LENGTH = 4096
MAX_TITLE_LENGTH = 300


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"


def format_blog_post_message(post: BlogPostRecord, source_name: str) -> str:
    """Build the message: where it is from, linked title, summary, read link.

    Every value is escaped (the bot sends HTML). A long summary is shortened before
    escaping, so the cut never lands inside a tag or an entity.
    """
    header = [f"📰 <b>{html.escape(source_name, quote=False)}</b>"]
    if post.category:
        header.append(html.escape(post.category, quote=False))
    if post.published_at:
        date = post.published_at
        header.append(f"{date:%b} {date.day}, {date.year}")

    url = html.escape(post.url, quote=True)
    title = html.escape(_shorten(post.title, MAX_TITLE_LENGTH), quote=False)
    summary = _shorten((post.summary or "").strip(), MAX_MESSAGE_LENGTH)

    while True:
        message = "\n\n".join(
            [
                " · ".join(header),
                f'<b><a href="{url}">{title}</a></b>',
                html.escape(summary, quote=False),
                f'<a href="{url}">Read on {html.escape(_domain(post.url), quote=False)}</a>',
            ]
        )
        excess = len(message) - MAX_MESSAGE_LENGTH
        if excess <= 0 or not summary:
            return message
        # One character escapes to at most five, so this never cuts more than needed.
        summary = _shorten(summary, len(summary) - max(excess // 5, 2))
