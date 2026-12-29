"""Nish Tahir's blog: a Ghost site, read from the author's RSS feed."""

from app.infrastructure.blog_sources.base import FeedBlogSource


class NishTahirSource(FeedBlogSource):
    """https://nishtahir.com/author/nish/"""

    key = "nish-tahir"
    name = "Nish Tahir"
    feed_url = "https://nishtahir.com/author/nish/rss/"
    article_selector = ".gh-content"
