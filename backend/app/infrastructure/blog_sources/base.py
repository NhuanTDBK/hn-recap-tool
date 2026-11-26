"""Base classes for site crawlers.

A site subclasses one of two bases and writes only ``listing_url`` and
``parse_listing``:

- :class:`ApiBlogSource` for sites with a JSON listing
- :class:`BrowserBlogSource` for sites read with headless Chrome

``parse_listing`` stays pure (data in, :class:`ListingPage` out) so it can be tested
against a saved fixture.
"""

import json
from abc import ABC, abstractmethod
from typing import Any

import httpx
import trafilatura
from bs4 import BeautifulSoup

from app.domain.blog import ArticleContent, ListingPage, parse_blog_date
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser

MIN_ARTICLE_CHARS = 200  # shorter than this is an error page or a bot check, not a post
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
        return self.parse_article(html)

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


class ApiBlogSource(BaseBlogSource):
    """A site whose listing is a JSON endpoint; post pages are plain HTTP."""

    @abstractmethod
    def listing_url(self, page: int) -> str:
        """URL of the JSON listing page."""

    @abstractmethod
    def parse_listing(self, payload: Any) -> ListingPage:
        """Turn the decoded JSON into posts."""

    async def fetch_listing(self, page: int = 1) -> ListingPage:
        url = self.listing_url(page)
        await self._ensure_allowed(url)
        async with httpx.AsyncClient(
            timeout=30, follow_redirects=True, headers=HTTP_HEADERS
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return self.parse_listing(response.json())

    async def fetch_article_html(self, url: str) -> str:
        _, html, _ = await self.extractor.extract_content(
            url
        )  # robots.txt, retries and delays
        if not html:
            raise BlogFetchError(f"Could not download {url}")
        return html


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
