"""Engineering at Meta: a WordPress site with an RSS feed."""

from app.infrastructure.blog_sources.base import FeedBlogSource


class MetaEngineeringSource(FeedBlogSource):
    """https://engineering.fb.com/"""

    key = "meta-engineering"
    name = "Engineering at Meta"
    feed_url = "https://engineering.fb.com/feed/"
    article_selector = ".entry-content"
