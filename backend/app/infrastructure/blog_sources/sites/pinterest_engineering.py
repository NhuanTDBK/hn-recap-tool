"""Pinterest Engineering Blog on Medium: read from its RSS feed.

Medium answers post pages from scripts with a Cloudflare check (HTTP 403), so the post
text comes from the feed's ``content:encoded`` and post pages are never downloaded.
Feed links carry ``?source=rss...``, which robots.txt disallows (``/*/*source=``),
so the query string is dropped.
"""

from dataclasses import replace
from html import escape
from typing import Any

import httpx
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from app.domain.blog import ListingPage
from app.infrastructure.blog_sources.base import (
    BlogFetchError,
    FeedBlogSource,
    _feed_date,
)
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser

_CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"


def _strip_query(url: str) -> str:
    return url.split("#", 1)[0].split("?", 1)[0]


def _post_html(body: str, published: str | None) -> str:
    """Wrap a feed body as a page: the hero image as ``og:image``, Medium's footer removed."""
    soup = BeautifulSoup(body, "html.parser")
    for img in soup.find_all("img"):
        if "/_/stat" in (img.get("src") or ""):
            img.decompose()  # view-tracking pixel
    for paragraph in soup.find_all("p"):
        if "was originally published in" in paragraph.get_text():
            previous = paragraph.find_previous_sibling()
            if previous is not None and previous.name == "hr":
                previous.decompose()
            paragraph.decompose()
    head = ""
    image = soup.find("img", src=True)
    if image is not None:
        head += f'<meta property="og:image" content="{escape(image["src"])}">'
    if published:
        head += (
            f'<meta property="article:published_time" content="{escape(published)}">'
        )
    return f"<html><head>{head}</head><body><article>{soup}</article></body></html>"


class PinterestEngineeringSource(FeedBlogSource):
    """https://medium.com/pinterest-engineering"""

    key = "pinterest-engineering"
    name = "Pinterest Engineering"
    feed_url = "https://medium.com/feed/pinterest-engineering"
    article_selector = "article"

    def __init__(self, browser: HeadlessBrowser, extractor: EnhancedContentExtractor):
        super().__init__(browser, extractor)
        self._articles: dict[str, str] = {}

    def parse_listing(self, data: bytes | str) -> ListingPage:
        page = super().parse_listing(data)
        page.items = [replace(item, url=_strip_query(item.url)) for item in page.items]
        return page

    def parse_articles(self, data: bytes | str) -> dict[str, str]:
        """Post page HTML per post URL, built from the feed. Pure."""
        articles = {}
        for entry in ElementTree.fromstring(data).findall("./channel/item"):
            url = _strip_query((entry.findtext("link") or "").strip())
            body = entry.findtext(_CONTENT) or ""
            if url and body.strip():
                published = _feed_date(entry.findtext("pubDate"))
                articles[url] = _post_html(
                    body, published.isoformat() if published else None
                )
        return articles

    def decode_listing(self, response: httpx.Response) -> Any:
        self._articles.update(self.parse_articles(response.content))
        return super().decode_listing(response)

    async def fetch_article_html(self, url: str) -> str:
        url = _strip_query(url)
        if url not in self._articles:
            await self.fetch_listing(1)  # a retry in a later run, or a direct call
        if url not in self._articles:
            raise BlogFetchError(f"{url} is no longer in the feed")
        return self._articles[url]
