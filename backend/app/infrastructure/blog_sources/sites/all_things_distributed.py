"""All Things Distributed: Werner Vogels's Hugo blog with an RSS feed (served at ``atom.xml``)."""

from dataclasses import replace
from urllib.parse import urlsplit, urlunsplit

from app.domain.blog import ListingPage
from app.infrastructure.blog_sources.base import FeedBlogSource

AUTHOR = "Werner Vogels"


class AllThingsDistributedSource(FeedBlogSource):
    """https://www.allthingsdistributed.com/"""

    key = "all-things-distributed"
    name = "All Things Distributed"
    feed_url = "https://www.allthingsdistributed.com/atom.xml"
    article_selector = "main > section"

    def parse_listing(self, data: bytes | str) -> ListingPage:
        """Read the feed, dropping the ``utm_*`` query the feed adds to every link.

        The feed names the author only in a plain ``<author>`` email field, and every post is by Werner Vogels.
        """
        page = super().parse_listing(data)
        page.items = [
            replace(
                item,
                url=urlunsplit(urlsplit(item.url)._replace(query="")),
                author=item.author or AUTHOR,
            )
            for item in page.items
        ]
        return page
