"""Meta AI blog: read with headless Chrome.

Its CSS class names are generated, so posts are found by their link pattern.
"""

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from app.domain.blog import BlogListing, ListingPage, parse_blog_date
from app.infrastructure.blog_sources.base import BrowserBlogSource, find_page_date

LISTING_URL = "https://ai.meta.com/blog/"
_POST_URL = re.compile(r"^https://ai\.meta\.com/blog/[a-z0-9-]+/$")
_NOT_TITLES = {"featured", "learn more", "read more"}
_MAX_CLIMB = 4


def _post_url(link: Tag) -> str | None:
    url = urljoin(LISTING_URL, link.get("href", ""))
    return url if _POST_URL.match(url) else None


class MetaAIBlogSource(BrowserBlogSource):
    """https://ai.meta.com/blog/"""

    key = "meta-ai-blog"
    name = "Meta AI"
    wait_for = 'a[href^="https://ai.meta.com/blog/"]'

    def listing_url(self, page: int) -> str | None:
        return LISTING_URL if page == 1 else None

    def parse_listing(self, html: str) -> ListingPage:
        links: dict[str, list[Tag]] = {}  # insertion order = page order
        for link in BeautifulSoup(html, "html.parser").find_all("a", href=True):
            url = _post_url(link)
            if url:
                links.setdefault(url, []).append(link)

        items = []
        for url, anchors in links.items():
            # Each card has an image link, sometimes a badge, and the title link.
            titles = [a.get_text(" ", strip=True) for a in anchors]
            titles = [t for t in titles if t and t.lower() not in _NOT_TITLES]
            if not titles:
                continue
            published = next(
                (date for a in anchors if (date := self._card_date(a, url))), None
            )
            items.append(
                BlogListing(
                    external_id=url,
                    url=url,
                    title=max(titles, key=len),
                    published_at=published,
                )
            )
        return ListingPage(items=items)

    @staticmethod
    def _card_date(link: Tag, url: str):
        """Date printed on the card holding ``link``; never read from another post's card."""
        node = link
        for _ in range(_MAX_CLIMB):
            node = node.parent
            if node is None or any(
                _post_url(a) not in (None, url) for a in node.find_all("a", href=True)
            ):
                return None
            date = parse_blog_date(node.get_text(" ", strip=True))
            if date:
                return date
        return None

    def article_date(self, html: str):
        """The post page prints the date as text just after the title."""
        date = find_page_date(html)
        if date:
            return date
        heading = BeautifulSoup(html, "html.parser").find("h1")
        if heading is None:
            return None
        following = " ".join(
            text.strip() for text in heading.find_all_next(string=True, limit=40)
        )
        return parse_blog_date(following)
