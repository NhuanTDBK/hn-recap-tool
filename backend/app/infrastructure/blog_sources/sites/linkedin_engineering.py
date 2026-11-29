"""LinkedIn Engineering posts, discovered and read from public HTML."""

import re
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from markitdown import MarkItDown, StreamInfo

from app.domain.blog import ArticleContent, BlogListing, ListingPage, parse_blog_date
from app.infrastructure.blog_sources.base import (
    HTTP_HEADERS,
    MIN_ARTICLE_CHARS,
    BlogFetchError,
    HttpBlogSource,
)

LISTING_URL = "https://www.linkedin.com/blog/engineering"
_ARTICLE_PATH = re.compile(r"/blog/engineering/[a-z0-9-]+/[a-z0-9-]+/?")


class LinkedInEngineeringSource(HttpBlogSource):
    """Read LinkedIn's engineering index and its linked articles."""

    key = "linkedin-engineering"
    name = "LinkedIn Engineering"

    def listing_url(self, page: int) -> str | None:
        return LISTING_URL if page == 1 else None

    async def fetch_listing(self, page: int = 1) -> ListingPage:
        url = self.listing_url(page)
        return self.parse_listing(await _fetch_html(url)) if url else ListingPage()

    def parse_listing(self, data: str) -> ListingPage:
        items: dict[str, BlogListing] = {}
        soup = BeautifulSoup(data, "html.parser")
        for card in soup.select("section[data-post-list] li.post-list__item"):
            link = card.select_one(".grid-post__title a[href]")
            date = card.select_one(".grid-post__date")
            if link is None or date is None:
                continue
            url = _article_url(link["href"])
            published = parse_blog_date(date.get_text(" ", strip=True))
            title = link.get_text(" ", strip=True)
            if url is None or published is None or not title or url in items:
                continue

            author = card.select_one(".grid-post__author")
            topic = card.select_one(".grid-post__topic a")
            items[url] = BlogListing(
                external_id=url,
                url=url,
                title=title,
                published_at=published,
                author=author.get_text(" ", strip=True) if author else None,
                category=topic.get_text(" ", strip=True) if topic else None,
            )

        return ListingPage(
            items=sorted(
                items.values(), key=lambda item: item.published_at, reverse=True
            )
        )

    async def fetch_article_html(self, url: str) -> str:
        article = _article_url(url)
        if article is None:
            raise BlogFetchError(f"URL is outside LinkedIn Engineering: {url}")
        return await _fetch_html(article)

    def parse_article(self, html: str) -> ArticleContent:
        soup = BeautifulSoup(html, "html.parser")
        headline = soup.select_one("main h1[data-article-title]")
        body = soup.select_one("main [data-component-type='richText'] .rich-text")
        if headline is None or body is None:
            raise BlogFetchError("LinkedIn Engineering article body was missing")

        sections = soup.select(
            "main [data-component-type='richText'] .rich-text, "
            "main [data-component-type='standaloneImage'] figcaption"
        )
        body_html = "\n\n".join(str(section) for section in sections)
        # The body is already isolated. Convert directly so headings and captions survive.
        markdown = (
            MarkItDown(enable_plugins=False)
            .convert_stream(
                BytesIO(f"<html><body>{body_html}</body></html>".encode()),
                stream_info=StreamInfo(extension=".html", charset="utf-8"),
            )
            .text_content.strip()
        )
        if len(markdown) < MIN_ARTICLE_CHARS:
            raise BlogFetchError(
                f"Only {len(markdown)} characters of LinkedIn article text found"
            )

        date = soup.select_one("main [data-published-date]")
        return ArticleContent(
            markdown=markdown,
            published_at=parse_blog_date(date["data-published-date"]) if date else None,
            title=headline.get_text(" ", strip=True) or None,
        )


def _article_url(href: str) -> str | None:
    """Normalize article links and limit the exception to this blog's HTTPS URLs."""
    try:
        url = urlsplit(urljoin(LISTING_URL, href))
    except ValueError:
        return None
    if (
        url.scheme == "https"
        and url.netloc == "www.linkedin.com"
        and _ARTICLE_PATH.fullmatch(url.path)
    ):
        return f"https://www.linkedin.com{url.path.rstrip('/')}"
    return None


async def _fetch_html(url: str) -> str:
    """Fetch a scoped LinkedIn URL with the source-specific robots exception."""
    # Redirect destinations are outside the exception.
    async with httpx.AsyncClient(
        timeout=30, headers=HTTP_HEADERS, follow_redirects=False
    ) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text
