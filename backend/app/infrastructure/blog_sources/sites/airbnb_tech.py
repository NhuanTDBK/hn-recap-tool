"""Airbnb Tech blog: an RSS feed, with a text version for interactive posts."""

from dataclasses import replace
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.domain.blog import ArticleContent
from app.infrastructure.blog_sources.base import (
    HTTP_HEADERS,
    MIN_ARTICLE_CHARS,
    BlogFetchError,
    FeedBlogSource,
)
from app.infrastructure.services.og_image import find_og_image

HOST = "airbnb.tech"


class AirbnbTechSource(FeedBlogSource):
    """https://airbnb.tech/

    Most posts are plain HTML. Interactive posts render their body with JavaScript and
    link a Markdown copy from ``<noscript>``; that copy is read instead.
    """

    key = "airbnb-tech"
    name = "Airbnb Tech"
    feed_url = "https://airbnb.tech/feed.xml"
    article_selector = "article[data-article]"

    async def fetch_article(self, url: str) -> ArticleContent:
        html = await self.fetch_article_html(url)
        text_url = text_version_url(html, url)
        if text_url is None:
            return replace(self.parse_article(html), image_url=find_og_image(html, url))
        await self._ensure_allowed(text_url)
        async with httpx.AsyncClient(
            timeout=30, headers=HTTP_HEADERS, follow_redirects=False
        ) as client:
            response = await client.get(text_url)
            response.raise_for_status()
        markdown = response.text.strip()
        if len(markdown) < MIN_ARTICLE_CHARS:
            raise BlogFetchError(f"Only {len(markdown)} characters in {text_url}")
        return ArticleContent(
            markdown=markdown,
            published_at=self.article_date(html),
            image_url=find_og_image(html, url),
        )


def text_version_url(html: str, page_url: str) -> str | None:
    """The Markdown copy an interactive post links from ``<noscript>``, if any.

    Only a ``.md`` link on airbnb.tech counts, and only when the page has no
    server-rendered article body.
    """
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one(AirbnbTechSource.article_selector) is not None:
        return None
    for noscript in soup.find_all("noscript"):
        # html.parser keeps <noscript> content as markup, so its links are found here.
        for link in BeautifulSoup(noscript.decode_contents(), "html.parser").find_all(
            "a", href=True
        ):
            url = urlsplit(urljoin(page_url, link["href"]))
            if (
                url.scheme == "https"
                and url.netloc == HOST
                and url.path.endswith(".md")
            ):
                return f"https://{HOST}{url.path}"
    return None
