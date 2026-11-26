"""Google Research blog: read from its RSS feed."""

from app.infrastructure.blog_sources.base import FeedBlogSource


class GoogleResearchSource(FeedBlogSource):
    """https://research.google/blog/"""

    key = "google-research"
    name = "Google Research"
    feed_url = "https://research.google/blog/rss/"
    article_selector = ".blog-detail-wrapper"
