"""Anthropic: a JSON listing at ``/listing/<section>/default/<page>``."""

from typing import Any

from app.domain.blog import BlogListing, ListingPage, parse_blog_date
from app.infrastructure.blog_sources.base import ApiBlogSource

BASE_URL = "https://www.anthropic.com"


class AnthropicSource(ApiBlogSource):
    """One section of anthropic.com ("research", "news")."""

    name = "Anthropic"
    article_selector = "article"

    def __init__(self, browser, extractor, section: str = "research"):
        super().__init__(browser, extractor)
        self.section = section
        self.key = f"anthropic-{section}"

    def listing_url(self, page: int) -> str:
        return f"{BASE_URL}/listing/{self.section}/default/{page}"

    def parse_listing(self, payload: Any) -> ListingPage:
        items = []
        for post in payload["posts"]:
            slug = (post.get("slug") or {}).get("current")
            url = post.get("linkedUrl") or (
                f"{BASE_URL}/{self.section}/{slug}" if slug else None
            )
            if not url or not post.get("title"):
                continue
            items.append(
                BlogListing(
                    external_id=post.get("_id") or url,
                    url=url if url.startswith("http") else f"{BASE_URL}{url}",
                    title=post["title"].strip(),
                    published_at=parse_blog_date(post.get("publishedOn")),
                    category=(post.get("topicTag") or {}).get("name"),
                    excerpt=post.get("summary") or post.get("seoDescription"),
                )
            )
        return ListingPage(items=items, has_next=bool(payload.get("hasNextPage")))
