"""OpenAI Developers blog: the listing is complete in the plain HTML.

The site's RSS feed leaves the blog out, and the cards print dates without a year
("Nov 24"), so the year is worked out from the order of the cards, newest first.
"""

import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.domain.blog import BlogListing, ListingPage, parse_blog_date
from app.infrastructure.blog_sources.base import HttpBlogSource

LISTING_URL = "https://developers.openai.com/blog"
_POST_PATH = re.compile(r"^/blog/(?!topic/)[a-z0-9.-]+/?$")
_CARD_DATE = re.compile(
    r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{1,2})$"
)
_CLOCK_SLACK = timedelta(days=2)  # the site's "today" can be ahead of UTC
_ORDER_SLACK = timedelta(days=31)  # neighbouring cards are not always in exact order


class OpenAIDevelopersSource(HttpBlogSource):
    """https://developers.openai.com/blog"""

    key = "openai-developers"
    name = "OpenAI Developers"
    article_selector = "article"

    def __init__(
        self,
        browser,
        extractor,
        today: Callable[[], date] = lambda: datetime.now(timezone.utc).date(),
    ):
        super().__init__(browser, extractor)
        self.today = today

    def listing_url(self, page: int) -> str | None:
        return LISTING_URL if page == 1 else None

    def parse_listing(self, data: str) -> ListingPage:
        items: dict[str, BlogListing] = {}
        latest = self.today() + _CLOCK_SLACK  # no card can be later than this
        for link in BeautifulSoup(data, "html.parser").find_all("a", href=_POST_PATH):
            url = urljoin(LISTING_URL, link["href"]).rstrip("/")
            texts = list(link.stripped_strings)
            shown = next((t for t in texts if _CARD_DATE.match(t)), None)
            # Menu links carry no date. A card reads: date, title, description, topic.
            if shown is None or url in items or texts.index(shown) + 1 >= len(texts):
                continue
            published = _dated(shown, latest)
            if published is None:
                continue
            latest = published.date() + _ORDER_SLACK
            rest = texts[texts.index(shown) + 1 :]
            items[url] = BlogListing(
                external_id=url,
                url=url,
                title=rest[0],
                published_at=published,
                excerpt=rest[1] if len(rest) > 2 else None,
                category=rest[-1] if len(rest) > 2 else None,
            )
        return ListingPage(items=list(items.values()))


def _dated(shown: str, latest: date) -> datetime | None:
    """The most recent "Mon D" that is not after ``latest``."""
    for year in range(latest.year, latest.year - 5, -1):  # 5 years covers Feb 29
        published = parse_blog_date(f"{shown}, {year}")
        if published and published.date() <= latest:
            return published
    return None
