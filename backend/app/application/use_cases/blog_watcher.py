"""Daily blog watcher: find new posts on watched sites, summarize them, send them to Telegram.

A run has three steps, each of which survives the failure of one site or one post:

1. crawl: read each listing, save unseen posts, download the text of those worth sending
2. summarize: one LLM call per post
3. deliver: send each summary once to the blog topic, oldest first
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from app.domain.blog import (
    ArticleContent,
    BlogListing,
    BlogPostRecord,
    ListingPage,
    send_cutoff,
    within_send_window,
)
from app.infrastructure.config.settings import settings

logger = logging.getLogger(__name__)

MAX_FETCH_ATTEMPTS = 3  # runs that try to download a post page before giving up
PREVIEW_CHARS = 300


class BlogSource(Protocol):
    """One watched site."""

    key: str
    name: str

    async def fetch_listing(self, page: int = 1) -> ListingPage: ...

    async def fetch_article(self, url: str) -> ArticleContent: ...


class BlogPostRepository(Protocol):
    """Storage for blog posts. Every write is committed before it returns."""

    async def has_posts(self, source: str) -> bool: ...

    async def existing_ids(self, source: str, external_ids: list[str]) -> set[str]: ...

    async def insert_new(
        self, source: str, posts: list[tuple[BlogListing, bool]]
    ) -> int: ...

    async def pending_content(self, source: str) -> list[BlogPostRecord]: ...

    async def save_content(
        self,
        post_id,
        markdown: str,
        published_at: datetime | None,
        *,
        title: str | None = None,
        image_url: str | None = None,
    ) -> None: ...

    async def record_fetch_error(
        self, post_id, error: str, max_attempts: int
    ) -> None: ...

    async def skip_older_than(self, sources: list[str], cutoff: datetime) -> int: ...

    async def pending_summaries(self, sources: list[str]) -> list[BlogPostRecord]: ...

    async def save_summary(self, post_id, summary: str, model: str) -> None: ...

    async def pending_deliveries(self, sources: list[str]) -> list[BlogPostRecord]: ...

    async def mark_sent(self, post_id, message_id: int) -> None: ...

    async def record_send_error(self, post_id) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class BlogSummarizer(Protocol):
    """Writes the summary of one post."""

    model: str

    async def summarize(self, post: BlogPostRecord, source_name: str) -> str: ...


class BlogPostSender(Protocol):
    """What the use case needs from the Telegram side."""

    async def send(
        self, chat_id: int, topic_id: int, post: BlogPostRecord, source_name: str
    ) -> int: ...


def _new_stats() -> dict:
    return {
        "status": "ok",
        "sources": {},
        "new_posts": 0,
        "skipped_old": 0,
        "summarized": 0,
        "summary_failed": 0,
        "sent": 0,
        "send_failed": 0,
    }


class BlogWatcherUseCase:
    """Runs the blog watcher over a set of sources."""

    def __init__(
        self,
        sources: list[BlogSource],
        repo: BlogPostRepository | None = None,
        summarizer: BlogSummarizer | None = None,
        sender: BlogPostSender | None = None,
        send_delay: float = 1.0,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        """Initialize.

        Args:
            sources: Sites to watch
            repo: Post storage; not needed for :meth:`preview`
            summarizer: LLM summarizer; not needed for :meth:`preview`
            sender: Telegram sender; None means crawl and summarize only
            send_delay: Pause between messages, for Telegram's rate limit
            clock: Current time, replaceable in tests
        """
        self.sources = sources
        self.repo = repo
        self.summarizer = summarizer
        self.sender = sender
        self.send_delay = send_delay
        self.clock = clock

    async def run(self, send: bool = True, pages: int | None = None) -> dict:
        """Crawl, summarize and deliver once.

        Args:
            send: False stops after summarizing
            pages: Read this many listing pages per source even if they hold known posts (backfill).
                None reads further pages only while everything is new, up to BLOG_WATCHER_MAX_PAGES

        Returns:
            Stats dict; ``status`` says what happened
        """
        stats = _new_stats()
        now = self.clock()
        names = {source.key: source.name for source in self.sources}

        for source in self.sources:
            await self._crawl(source, pages, now, stats)

        keys = list(names)
        stats["skipped_old"] += await self.repo.skip_older_than(
            keys, send_cutoff(now, settings.blog_watcher_max_age_days)
        )
        await self._summarize(keys, names, stats)
        problem = await self._deliver(keys, names, stats) if send else None

        if problem:
            stats["status"] = problem
        elif any(s["error"] for s in stats["sources"].values()):
            stats["status"] = "source_failed"
        elif stats["summary_failed"]:
            stats["status"] = "summarize_failed"
        elif stats["send_failed"]:
            stats["status"] = "send_failed"
        return stats

    async def preview(self, pages: int | None = None, limit: int = 3) -> dict:
        """Dry run: read each listing and a few posts. No database, no LLM, nothing sent.

        Args:
            pages: Listing pages to read per source (default 1)
            limit: Post pages to download per source

        Returns:
            Stats dict with a ``preview`` list per source
        """
        stats = _new_stats()
        for source in self.sources:
            result = stats["sources"][source.key] = {
                "listed": 0,
                "error": None,
                "preview": [],
            }
            try:
                items = await self._read_listing(
                    source, pages or 1, stop_at_known=False
                )
                result["listed"] = len(items)
                for index, item in enumerate(items):
                    entry = {
                        "title": item.title,
                        "url": item.url,
                        "published_at": item.published_at,
                    }
                    if index < limit:
                        try:
                            article = await source.fetch_article(item.url)
                            entry["title"] = article.title or item.title
                            entry["published_at"] = (
                                item.published_at or article.published_at
                            )
                            entry["chars"] = len(article.markdown)
                            entry["text"] = article.markdown[:PREVIEW_CHARS]
                        except Exception as error:
                            logger.warning("Could not read %s: %s", item.url, error)
                            entry["error"] = str(error)
                            result["error"] = "a post page could not be read"
                    result["preview"].append(entry)
            except Exception as error:
                logger.exception("Blog source %s failed", source.key)
                result["error"] = str(error)
        if any(s["error"] for s in stats["sources"].values()):
            stats["status"] = "source_failed"
        return stats

    async def _read_listing(
        self, source: BlogSource, max_pages: int, stop_at_known: bool
    ) -> list[BlogListing]:
        """Collect listing items, newest first, skipping known ones when ``stop_at_known``."""
        found: dict[str, BlogListing] = {}
        for page_number in range(1, max_pages + 1):
            page = await source.fetch_listing(page_number)
            if page_number == 1 and not page.items:
                # A silent empty result is what a changed page layout looks like.
                raise ValueError("The listing returned no posts")
            known: set[str] = set()
            if self.repo is not None and page.items:
                known = await self.repo.existing_ids(
                    source.key, [item.external_id for item in page.items]
                )
            for item in page.items:
                if item.external_id not in known:
                    found.setdefault(item.external_id, item)
            if not page.has_next or (stop_at_known and known):
                break
        return list(found.values())

    async def _crawl(
        self, source: BlogSource, pages: int | None, now: datetime, stats: dict
    ) -> None:
        result = stats["sources"][source.key] = {
            "new": 0,
            "fetched": 0,
            "fetch_failed": 0,
            "error": None,
        }
        try:
            first_crawl = not await self.repo.has_posts(source.key)
            items = await self._read_listing(
                source,
                pages or settings.blog_watcher_max_pages,
                stop_at_known=pages is None,
            )
            if pages is None:
                items = items[: settings.blog_watcher_max_new_per_source]
            rows = [
                (
                    item,
                    within_send_window(
                        item.published_at,
                        now,
                        settings.blog_watcher_max_age_days,
                        first_crawl,
                    ),
                )
                for item in items
            ]
            if rows:
                result["new"] = await self.repo.insert_new(source.key, rows)
                stats["new_posts"] += result["new"]
                stats["skipped_old"] += sum(1 for _, send in rows if not send)
        except Exception as error:
            logger.exception("Blog source %s: listing failed", source.key)
            result["error"] = str(error)
            await self.repo.rollback()

        # Runs even when the listing failed, so earlier posts still get their retry.
        try:
            for post in await self.repo.pending_content(source.key):
                await self._fetch_content(source, post, result)
        except Exception as error:
            logger.exception("Blog source %s: saving post text failed", source.key)
            result["error"] = result["error"] or str(error)
            await self.repo.rollback()

    async def _fetch_content(
        self, source: BlogSource, post: BlogPostRecord, result: dict
    ) -> None:
        try:
            article = await source.fetch_article(post.url)
        except Exception as error:
            logger.warning("Could not read %s: %s", post.url, error)
            await self.repo.record_fetch_error(post.id, str(error), MAX_FETCH_ATTEMPTS)
            result["fetch_failed"] += 1
            return
        await self.repo.save_content(
            post.id,
            article.markdown,
            article.published_at,
            title=article.title,
            image_url=article.image_url,
        )
        result["fetched"] += 1

    async def _summarize(
        self, keys: list[str], names: dict[str, str], stats: dict
    ) -> None:
        for post in await self.repo.pending_summaries(keys):
            try:
                summary = await self.summarizer.summarize(post, names[post.source])
                if not summary:
                    await (
                        self.repo.commit()
                    )  # keep the record of what the empty call cost
                    raise ValueError("The model returned an empty summary")
                await self.repo.save_summary(post.id, summary, self.summarizer.model)
                stats["summarized"] += 1
            except Exception:
                logger.exception("Summary failed for %s", post.url)
                stats["summary_failed"] += 1
                await self.repo.rollback()

    async def _deliver(
        self, keys: list[str], names: dict[str, str], stats: dict
    ) -> str | None:
        """Send pending posts. Returns a status when nothing could be sent at all."""
        chat_id, topic_id = (
            settings.telegram_group_chat_id,
            settings.telegram_blog_topic_id,
        )
        if chat_id is None:
            logger.error("Blog posts not sent: TELEGRAM_GROUP_CHAT_ID is not set")
            return "no_group"
        if topic_id is None:
            logger.error("Blog posts not sent: TELEGRAM_BLOG_TOPIC_ID is not set")
            return "no_topic"

        for index, post in enumerate(await self.repo.pending_deliveries(keys)):
            if index:
                await asyncio.sleep(self.send_delay)
            try:
                message_id = await self.sender.send(
                    chat_id, topic_id, post, names[post.source]
                )
            except Exception:
                logger.exception("Could not send %s", post.url)
                stats["send_failed"] += 1
                await self.repo.record_send_error(
                    post.id
                )  # stays pending for the next run
                continue
            await self.repo.mark_sent(post.id, message_id)
            stats["sent"] += 1
        return None
