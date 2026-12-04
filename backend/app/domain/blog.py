"""Blog watcher domain: what a source returns, and which posts are new enough to send."""

import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "jan",
            "feb",
            "mar",
            "apr",
            "may",
            "jun",
            "jul",
            "aug",
            "sep",
            "oct",
            "nov",
            "dec",
        ),
        start=1,
    )
}
_TEXT_DATE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?"
    r"|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(\d{1,2}),?\s+(\d{4})\b",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
)


@dataclass(frozen=True)
class BlogListing:
    """One post as shown on a site's listing."""

    external_id: str  # the site's own id, else the post URL; with the source key it identifies the post
    url: str
    title: str
    published_at: datetime | None = None
    author: str | None = None
    category: str | None = None
    excerpt: str | None = None


@dataclass
class ListingPage:
    """One page of a listing, newest first."""

    items: list[BlogListing] = field(default_factory=list)
    has_next: bool = False


@dataclass(frozen=True)
class ArticleContent:
    """Text of one post page."""

    markdown: str
    published_at: datetime | None = None  # used when the listing showed no date
    title: str | None = None  # full title when the listing abbreviated it
    image_url: str | None = None  # the page's og:image


@dataclass(frozen=True)
class BlogPostRecord:
    """A stored blog post."""

    id: object
    source: str
    url: str
    title: str
    discovered_at: datetime
    published_at: datetime | None = None
    category: str | None = None
    excerpt: str | None = None
    content_markdown: str | None = None
    summary: str | None = None


def parse_blog_date(value: str | None) -> datetime | None:
    """Find a date in ``value``: ISO, "July 9, 2026" or "Jul 27, 2026".

    Returns:
        The date in UTC (midnight when only a day is given), or None if there is none
    """
    if not value:
        return None

    iso = _ISO_DATE.search(value)
    if iso:
        try:
            parsed = datetime.fromisoformat(iso.group(0).replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    text = _TEXT_DATE.search(value)
    if text:
        month, day, year = text.groups()
        try:
            return datetime(
                int(year), _MONTHS[month[:3].lower()], int(day), tzinfo=timezone.utc
            )
        except ValueError:
            return None
    return None


def send_cutoff(now: datetime, max_age_days: int) -> datetime:
    """Oldest publish time still sent: midnight UTC, ``max_age_days`` days ago.

    Most sites give only a day, so the window is counted in whole days.
    """
    day = now.astimezone(timezone.utc).date() - timedelta(days=max_age_days)
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def within_send_window(
    published_at: datetime | None, now: datetime, max_age_days: int, first_crawl: bool
) -> bool:
    """Whether a newly found post should be sent.

    An undated post counts as new, except on a site's first crawl, where everything
    on the listing would otherwise be sent at once.
    """
    if published_at is None:
        return not first_crawl
    return published_at >= send_cutoff(now, max_age_days)
