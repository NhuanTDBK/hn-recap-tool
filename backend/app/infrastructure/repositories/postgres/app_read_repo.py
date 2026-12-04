"""Read-only queries for the HN Pal app's HTTP API."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    BlogPost,
    Delivery,
    Post,
    Recommendation,
    Summary,
    UserActivityLog,
)
from app.infrastructure.repositories.postgres.recommendation_repo import (
    PostgresRecommendationRepository,
)

# A page position: the sort time of the last row shown and its id, which breaks ties
# between rows written in the same transaction (they share one timestamp).
Position = tuple[datetime, UUID]


def _older_than(when, row_id, before: Position):
    """Rows that come after ``before`` in newest-first order."""
    return or_(when < before[0], and_(when == before[0], row_id < before[1]))


def _blog_time():
    return func.coalesce(BlogPost.published_at, BlogPost.discovered_at)


class AppReadRepository:
    """Everything the app shows. It never writes."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # ------------------------------------------------------------- statements

    @staticmethod
    def feed_stmt(user_id: int, before: Position | None, limit: int) -> Select:
        """Delivered posts, newest delivery first, one row per post."""
        when = func.max(Delivery.delivered_at)
        stmt = (
            select(Delivery.post_id, when.label("at"))
            .where(Delivery.user_id == user_id)
            .group_by(Delivery.post_id)
        )
        if before:
            stmt = stmt.having(_older_than(when, Delivery.post_id, before))
        return stmt.order_by(when.desc(), Delivery.post_id.desc()).limit(limit)

    @staticmethod
    def picks_stmt(user_id: int, before: Position | None, limit: int) -> Select:
        """Recommendations that were sent, newest first."""
        stmt = select(
            Recommendation.post_id,
            Recommendation.sent_at.label("at"),
            Recommendation.fit_score,
            Recommendation.reason,
            Recommendation.topic,
            Recommendation.kind,
        ).where(Recommendation.user_id == user_id, Recommendation.sent_at.is_not(None))
        if before:
            stmt = stmt.where(
                _older_than(Recommendation.sent_at, Recommendation.post_id, before)
            )
        return stmt.order_by(
            Recommendation.sent_at.desc(), Recommendation.post_id.desc()
        ).limit(limit)

    @staticmethod
    def saved_stmt(user_id: int, before: Position | None, limit: int) -> Select:
        """Saved posts, newest save first."""
        stmt = select(
            UserActivityLog.post_id,
            UserActivityLog.created_at.label("at"),
            UserActivityLog.source.label("save_source"),
        ).where(
            UserActivityLog.user_id == user_id, UserActivityLog.action_type == "save"
        )
        if before:
            stmt = stmt.where(
                _older_than(UserActivityLog.created_at, UserActivityLog.post_id, before)
            )
        return stmt.order_by(
            UserActivityLog.created_at.desc(), UserActivityLog.post_id.desc()
        ).limit(limit)

    @staticmethod
    def blogs_stmt(source: str | None, before: Position | None, limit: int) -> Select:
        """Summarized blog posts, newest first."""
        when = _blog_time()
        stmt = select(BlogPost, when.label("at")).where(BlogPost.summary.is_not(None))
        if source:
            stmt = stmt.where(BlogPost.source == source)
        if before:
            stmt = stmt.where(_older_than(when, BlogPost.id, before))
        return stmt.order_by(when.desc(), BlogPost.id.desc()).limit(limit)

    @staticmethod
    def blog_sources_stmt() -> Select:
        return (
            select(BlogPost.source, func.count().label("count"))
            .where(BlogPost.summary.is_not(None))
            .group_by(BlogPost.source)
            .order_by(BlogPost.source)
        )

    # ------------------------------------------------------------------ reads

    async def _rows(self, stmt: Select) -> list:
        return list((await self.session.execute(stmt)).all())

    async def feed_page(self, user_id: int, before: Position | None, limit: int):
        return await self._rows(self.feed_stmt(user_id, before, limit))

    async def picks_page(self, user_id: int, before: Position | None, limit: int):
        return await self._rows(self.picks_stmt(user_id, before, limit))

    async def saved_page(self, user_id: int, before: Position | None, limit: int):
        return await self._rows(self.saved_stmt(user_id, before, limit))

    async def posts_with_summaries(
        self, user_id: int, post_ids: list[UUID]
    ) -> dict[UUID, tuple[Post, str | None, list]]:
        """Load ``(post, summary, key_points)`` keyed by post id.

        The summary choice (this feed's, else ``posts.summary``) is the one the
        recommendation pipeline uses.
        """
        if not post_ids:
            return {}
        loaded = await PostgresRecommendationRepository(
            self.session
        ).get_posts_with_summaries(user_id, post_ids)
        rows = await self._rows(
            select(Summary.post_id, Summary.key_points)
            .where(Summary.user_id == user_id, Summary.post_id.in_(post_ids))
            .order_by(Summary.created_at.asc())  # newest wins, like the summary text
        )
        points = dict(tuple(row) for row in rows)
        return {
            post_id: (post, summary, points.get(post_id) or [])
            for post_id, (post, summary) in loaded.items()
        }

    async def blogs_page(
        self, source: str | None, before: Position | None, limit: int
    ) -> list[tuple[BlogPost, datetime]]:
        return await self._rows(self.blogs_stmt(source, before, limit))

    async def blog_post(self, post_id: UUID) -> BlogPost | None:
        return await self.session.get(BlogPost, post_id)

    async def blog_source_counts(self) -> list[tuple[str, int]]:
        return [(r[0], r[1]) for r in await self._rows(self.blog_sources_stmt())]
