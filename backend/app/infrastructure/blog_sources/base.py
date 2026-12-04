"""Base classes for site crawlers.

A site subclasses one of these bases:

- :class:`FeedBlogSource` for sites with an RSS feed of their posts: set ``feed_url``
- :class:`ApiBlogSource` for sites with a JSON listing
- :class:`HttpBlogSource` for sites whose listing is complete in the plain HTML
- :class:`BrowserBlogSource` for sites read with headless Chrome

All but the first write ``listing_url`` and ``parse_listing``.

``parse_listing`` stays pure (data in, :class:`ListingPage` out) so it can be tested
against a saved fixture.
"""

import json
from abc import ABC, abstractmethod
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import trafilatura
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from app.domain.blog import ArticleContent, BlogListing, ListingPage, parse_blog_date
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser
from app.infrastructure.services.og_image import find_og_image

MIN_ARTICLE_CHARS = 200  # shorter than this is an error page or a bot check, not a post
MIN_EXCERPT_CHARS = 80  # a shorter feed description says too little to summarize from
_FEED_AUTHOR = "{http://purl.org/dc/elements/1.1/}creator"
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; HNDigestBot/1.0)",
    "Accept": "application/json, text/html",
}


class BlogFetchError(Exception):
    """A listing or post page could not be read."""


def extract_markdown(html: str, selector: str | None = None) -> str:
    """Return the main text of a page as markdown.

    Args:
        html: Page HTML
        selector: CSS selector of the post body; ignored if it matches nothing
    """
    if selector:
        node = BeautifulSoup(html, "html.parser").select_one(selector)
        if node is not None:
            html = f"<html><body>{node}</body></html>"
    text = trafilatura.extract(
        html, output_format="markdown", include_tables=True, include_comments=False
    )
    return (text or "").strip()


def _feed_date(value: str | None) -> datetime | None:
    """An RSS ``pubDate`` ("Wed, 18 Nov 2026 17:00:00 +0000") in UTC, or None."""
    try:
        parsed = parsedate_to_datetime(value or "")
    except (TypeError, ValueError):
        return parse_blog_date(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def find_page_date(html: str):
    """Publish date from a post page's metadata: ``<time datetime>``, meta tag or JSON-LD."""
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", property="article:published_time")
    if meta and parse_blog_date(meta.get("content")):
        return parse_blog_date(meta.get("content"))
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and parse_blog_date(
                str(node.get("datePublished") or "")
            ):
                return parse_blog_date(str(node["datePublished"]))
    time_tag = soup.find("time", attrs={"datetime": True})
    return parse_blog_date(time_tag["datetime"]) if time_tag else None


class BaseBlogSource(ABC):
    """One watched site.

    Attributes:
        key: Stable id stored with every post; renaming it makes every post look new
        name: Shown in the Telegram message
        article_selector: CSS selector of the post body on a post page
    """

    key: str
    name: str
    article_selector: str | None = None

    def __init__(self, browser: HeadlessBrowser, extractor: EnhancedContentExtractor):
        self.browser = browser
        self.extractor = extractor

    @abstractmethod
    async def fetch_listing(self, page: int = 1) -> ListingPage:
        """Read one listing page; page 1 holds the newest posts."""

    @abstractmethod
    async def fetch_article_html(self, url: str) -> str:
        """Download a post page."""

    async def fetch_article(self, url: str) -> ArticleContent:
        """Download a post page and extract its text.

        Raises:
            BlogFetchError: If the page cannot be read or holds no real text
        """
        html = await self.fetch_article_html(url)
        if html.lstrip().startswith("%PDF"):
            raise BlogFetchError(f"{url} is a PDF")
        # Read here, not in parse_article, so sites that override that get images too.
        return replace(self.parse_article(html), image_url=find_og_image(html, url))

    def parse_article(self, html: str) -> ArticleContent:
        """Extract the text and date from a post page."""
        markdown = extract_markdown(html, self.article_selector)
        if len(markdown) < MIN_ARTICLE_CHARS:
            raise BlogFetchError(f"Only {len(markdown)} characters of text found")
        return ArticleContent(markdown=markdown, published_at=self.article_date(html))

    def article_date(self, html: str):
        """Publish date on a post page; override for sites that only print it as text."""
        return find_page_date(html)

    async def _ensure_allowed(self, url: str) -> None:
        if not await self.extractor.is_allowed(url):
            raise BlogFetchError(f"robots.txt disallows {url}")


class HttpBlogSource(BaseBlogSource):
    """A site read over plain HTTP, both the listing and the post pages."""

    @abstractmethod
    def listing_url(self, page: int) -> str | None:
        """URL of a listing page, or None when the site has no such page."""

    @abstractmethod
    def parse_listing(self, data: Any) -> ListingPage:
        """Turn the downloaded listing into posts."""

    def decode_listing(self, response: httpx.Response) -> Any:
        """What :meth:`parse_listing` receives: the HTML text."""
        return response.text

    async def fetch_listing(self, page: int = 1) -> ListingPage:
        url = self.listing_url(page)
        if url is None:
            return ListingPage()
        await self._ensure_allowed(url)
        async with httpx.AsyncClient(
            timeout=30, follow_redirects=True, headers=HTTP_HEADERS
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return self.parse_listing(self.decode_listing(response))

    async def fetch_article_html(self, url: str) -> str:
        _, html, _ = await self.extractor.extract_content(
            url
        )  # robots.txt, retries and delays
        if not html:
            raise BlogFetchError(f"Could not download {url}")
        return html


class ApiBlogSource(HttpBlogSource):
    """A site whose listing is a JSON endpoint."""

    def decode_listing(self, response: httpx.Response) -> Any:
        return response.json()


class FeedBlogSource(HttpBlogSource):
    """A site with an RSS 2.0 feed of its posts.

    Attributes:
        feed_url: Address of the feed; it has a single page
    """

    feed_url: str

    def listing_url(self, page: int) -> str | None:
        return self.feed_url if page == 1 else None

    def decode_listing(self, response: httpx.Response) -> Any:
        return response.content  # bytes, so the XML declaration picks the encoding

    def parse_listing(self, data: bytes | str) -> ListingPage:
        items = []
        for entry in ElementTree.fromstring(data).findall("./channel/item"):
            title = (entry.findtext("title") or "").strip()
            url = (entry.findtext("link") or "").strip()
            if not title or not url.startswith("http"):
                continue
            description = BeautifulSoup(
                entry.findtext("description") or "", "html.parser"
            )
            excerpt = " ".join(description.get_text(" ").split())
            items.append(
                BlogListing(
                    external_id=(entry.findtext("guid") or "").strip() or url,
                    url=url,
                    title=title,
                    published_at=_feed_date(entry.findtext("pubDate")),
                    author=(entry.findtext(_FEED_AUTHOR) or "").strip() or None,
                    category=(entry.findtext("category") or "").strip() or None,
                    excerpt=excerpt if len(excerpt) >= MIN_EXCERPT_CHARS else None,
                )
            )
        # Newest first, whatever order the feed uses; undated entries go last.
        items.sort(
            key=lambda item: item.published_at.timestamp() if item.published_at else 0,
            reverse=True,
        )
        return ListingPage(items=items)


class BrowserBlogSource(BaseBlogSource):
    """A site read with headless Chrome.

    Attributes:
        wait_for: CSS selector that appears once the listing has rendered
        scroll: Scroll the listing first, for lazy lists
    """

    wait_for: str | None = None
    scroll: bool = False

    @abstractmethod
    def listing_url(self, page: int) -> str | None:
        """URL of a listing page, or None when the site has no such page."""

    @abstractmethod
    def parse_listing(self, html: str) -> ListingPage:
        """Turn the rendered HTML into posts."""

    async def fetch_listing(self, page: int = 1) -> ListingPage:
        url = self.listing_url(page)
        if url is None:
            return ListingPage()
        await self._ensure_allowed(url)
        html = await self.browser.get_html(
            url, wait_for=self.wait_for, scroll=self.scroll
        )
        return self.parse_listing(html)

    async def fetch_article_html(self, url: str) -> str:
        await self._ensure_allowed(url)
        return await self.browser.get_html(url)
