"""PostgreSQL storage for the blog watcher."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.blog import BlogListing, BlogPostRecord
from app.infrastructure.database.models import BlogPost

MAX_ERROR_CHARS = 1000


def _record(row: BlogPost) -> BlogPostRecord:
    """Copy a row into a plain object, which stays readable after a commit or rollback."""
    return BlogPostRecord(
        id=row.id,
        source=row.source,
        url=row.url,
        title=row.title,
        discovered_at=row.discovered_at,
        published_at=row.published_at,
        category=row.category,
        excerpt=row.excerpt,
        content_markdown=row.content_markdown,
        summary=row.summary,
    )


def _age_order():
    return func.coalesce(BlogPost.published_at, BlogPost.discovered_at)


class PostgresBlogPostRepository:
    """Blog posts in the ``blog_posts`` table. Every write is committed before it returns."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()

    async def has_posts(self, source: str) -> bool:
        result = await self.session.execute(
            select(BlogPost.id).where(BlogPost.source == source).limit(1)
        )
        return result.first() is not None

    async def existing_ids(self, source: str, external_ids: list[str]) -> set[str]:
        result = await self.session.execute(
            select(BlogPost.external_id).where(
                BlogPost.source == source, BlogPost.external_id.in_(external_ids)
            )
        )
        return set(result.scalars().all())

    @staticmethod
    def insert_stmt(source: str, posts: list[tuple[BlogListing, bool]]):
        """Build the insert that leaves already-known posts untouched."""
        rows = []
        for item, send in posts:
            status = "pending" if send else "skipped"
            rows.append(
                {
                    "id": uuid4(),
                    "source": source,
                    "external_id": item.external_id,
                    "url": item.url,
                    "title": item.title,
                    "author": item.author,
                    "category": item.category[:120] if item.category else None,
                    "excerpt": item.excerpt,
                    "published_at": item.published_at,
                    "content_status": status,  # a post that is never sent is never downloaded
                    "delivery_status": status,
                }
            )
        return (
            pg_insert(BlogPost)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["source", "external_id"])
            .returning(BlogPost.id)
        )

    async def insert_new(
        self, source: str, posts: list[tuple[BlogListing, bool]]
    ) -> int:
        """Save posts with ``(listing, send)`` pairs. Returns how many were new."""
        result = await self.session.execute(self.insert_stmt(source, posts))
        inserted = len(result.fetchall())
        await self.session.commit()
        return inserted

    @staticmethod
    def pending_content_stmt(source: str):
        return (
            select(BlogPost)
            .where(
                BlogPost.source == source,
                BlogPost.content_status == "pending",
                BlogPost.delivery_status == "pending",
            )
            .order_by(_age_order().asc())
        )

    async def pending_content(self, source: str) -> list[BlogPostRecord]:
        result = await self.session.execute(self.pending_content_stmt(source))
        return [_record(row) for row in result.scalars().all()]

    async def _update(self, post_id, **values) -> None:
        await self.session.execute(
            update(BlogPost).where(BlogPost.id == post_id).values(**values)
        )
        await self.session.commit()

    async def save_content(
        self,
        post_id,
        markdown: str,
        published_at: datetime | None,
        *,
        title: str | None = None,
        image_url: str | None = None,
    ) -> None:
        await self._update(
            post_id,
            content_markdown=markdown.replace(
                "\x00", ""
            ),  # PostgreSQL text cannot hold NUL
            content_status="ok",
            content_fetched_at=func.now(),
            fetch_attempts=BlogPost.fetch_attempts + 1,
            fetch_error=None,
            # The listing's date wins; the post page only fills a gap.
            published_at=func.coalesce(BlogPost.published_at, published_at),
            **({"title": title.replace("\x00", "")} if title else {}),
            **({"image_url": image_url.replace("\x00", "")} if image_url else {}),
        )

    async def record_fetch_error(self, post_id, error: str, max_attempts: int) -> None:
        row = await self.session.get(BlogPost, post_id, populate_existing=True)
        attempts = row.fetch_attempts + 1
        await self._update(
            post_id,
            fetch_attempts=attempts,
            fetch_error=error[:MAX_ERROR_CHARS],
            content_status="failed" if attempts >= max_attempts else "pending",
        )

    @staticmethod
    def skip_older_stmt(sources: list[str], cutoff: datetime):
        return (
            update(BlogPost)
            .where(
                BlogPost.source.in_(sources),
                BlogPost.delivery_status == "pending",
                _age_order() < cutoff,
            )
            .values(delivery_status="skipped")
        )

    async def skip_older_than(self, sources: list[str], cutoff: datetime) -> int:
        """Give up on unsent posts that have aged out of the send window."""
        result = await self.session.execute(
            self.skip_older_stmt(sources, cutoff),
            execution_options={"synchronize_session": False},
        )
        await self.session.commit()
        return result.rowcount

    @staticmethod
    def pending_summaries_stmt(sources: list[str]):
        """Unsummarized posts with text, or with an excerpt once downloading has been given up."""
        return (
            select(BlogPost)
            .where(
                BlogPost.source.in_(sources),
                BlogPost.delivery_status == "pending",
                BlogPost.summary.is_(None),
                or_(
                    BlogPost.content_status == "ok",
                    and_(
                        BlogPost.content_status == "failed",
                        BlogPost.excerpt.is_not(None),
                    ),
                ),
            )
            .order_by(_age_order().asc())
        )

    async def pending_summaries(self, sources: list[str]) -> list[BlogPostRecord]:
        result = await self.session.execute(self.pending_summaries_stmt(sources))
        return [_record(row) for row in result.scalars().all()]

    async def save_summary(self, post_id, summary: str, model: str) -> None:
        await self._update(
            post_id, summary=summary, summary_model=model, summarized_at=func.now()
        )

    @staticmethod
    def pending_deliveries_stmt(sources: list[str]):
        return (
            select(BlogPost)
            .where(
                BlogPost.source.in_(sources),
                BlogPost.delivery_status == "pending",
                BlogPost.summary.is_not(None),
            )
            .order_by(_age_order().asc())
        )

    async def pending_deliveries(self, sources: list[str]) -> list[BlogPostRecord]:
        result = await self.session.execute(self.pending_deliveries_stmt(sources))
        return [_record(row) for row in result.scalars().all()]

    async def mark_sent(self, post_id, message_id: int) -> None:
        await self._update(
            post_id,
            delivery_status="sent",
            sent_at=func.now(),
            telegram_message_id=message_id,
            send_attempts=BlogPost.send_attempts + 1,
        )

    async def record_send_error(self, post_id) -> None:
        await self._update(post_id, send_attempts=BlogPost.send_attempts + 1)
