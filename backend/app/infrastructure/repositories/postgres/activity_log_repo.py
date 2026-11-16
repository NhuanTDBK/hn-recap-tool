"""PostgreSQL implementation of ActivityLogRepository."""

import logging
from uuid import UUID, uuid4

from sqlalchemy import case, delete, func, text
from sqlalchemy.dialects.postgresql import Insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.interfaces import ActivityLogRepository
from app.domain.recommendation import (
    ACTION_SAVE,
    SAVE_SOURCE_AUTO,
    SAVE_SOURCE_MANUAL,
    SAVE_SOURCE_RANK,
)
from app.infrastructure.database.models import UserActivityLog

logger = logging.getLogger(__name__)

_table = UserActivityLog.__table__


def save_upsert_stmt(user_id: int, post_id: UUID | str, source: str) -> Insert:
    """Build the statement that saves a post, keeping one ``save`` row per (user, post).

    The conflict target is the partial unique index ``uq_activity_log_save_user_post``.

    - ``auto`` never touches an existing save: it must not downgrade a reader's tap
      or move its timestamp.
    - ``more`` / ``manual`` refresh ``created_at``, so the save is newer than an
      earlier Not for me and wins, and raise ``source`` but never lower it
      (auto < more < manual).

    Args:
        user_id: Feed owner
        post_id: Post being saved
        source: ``auto``, ``more`` or ``manual``

    Returns:
        An executable INSERT ... ON CONFLICT statement
    """
    if source not in SAVE_SOURCE_RANK:
        raise ValueError(f"unknown save source: {source!r}")

    stmt = pg_insert(UserActivityLog).values(
        id=uuid4(),
        user_id=user_id,
        post_id=UUID(str(post_id)),
        action_type=ACTION_SAVE,
        source=source,
    )
    # The predicate must be a literal, not a bound parameter: Postgres matches the
    # ON CONFLICT target to the partial index by comparing predicates when it plans.
    conflict = {
        "index_elements": [_table.c.user_id, _table.c.post_id],
        "index_where": text(f"action_type = '{ACTION_SAVE}'"),
    }
    if source == SAVE_SOURCE_AUTO:
        return stmt.on_conflict_do_nothing(**conflict)

    # Keep the existing source when it ranks higher (only "manual" outranks "more").
    stronger = [s for s, r in SAVE_SOURCE_RANK.items() if r > SAVE_SOURCE_RANK[source]]
    new_source = (
        case((_table.c.source.in_(stronger), _table.c.source), else_=source)
        if stronger
        else source
    )
    return stmt.on_conflict_do_update(
        **conflict,
        set_={"created_at": func.now(), "source": new_source},
    )


class PostgresActivityLogRepository(ActivityLogRepository):
    """PostgreSQL implementation of ActivityLogRepository."""

    def __init__(self, session: AsyncSession):
        """Initialize repository with database session.

        Args:
            session: Async SQLAlchemy session
        """
        self.session = session

    async def log_activity(
        self,
        user_id: int,
        post_id: str,
        action_type: str,
    ) -> dict:
        """Log a user activity (rating or save).

        Args:
            user_id: User who performed the action
            post_id: Post being acted upon
            action_type: Type of action ("rate_up", "rate_down", "save")

        Returns:
            Activity log record with ID and timestamp
        """
        activity = UserActivityLog(
            id=uuid4(),
            user_id=user_id,
            post_id=post_id,
            action_type=action_type,
        )

        self.session.add(activity)
        await self.session.commit()
        await self.session.refresh(activity)

        logger.debug(
            f"Logged activity: user={user_id}, post={post_id}, action={action_type}"
        )

        return {
            "id": str(activity.id),
            "user_id": activity.user_id,
            "post_id": str(activity.post_id),
            "action_type": activity.action_type,
            "created_at": activity.created_at.isoformat(),
        }

    async def upsert_save(
        self,
        user_id: int,
        post_id: str,
        source: str = SAVE_SOURCE_MANUAL,
    ) -> None:
        """Save a post, or refresh its existing save (see ``save_upsert_stmt``).

        Args:
            user_id: Feed owner
            post_id: Post being saved
            source: ``manual`` (Save tapped), ``more`` (More on a pick) or ``auto``
        """
        await self.session.execute(save_upsert_stmt(user_id, post_id, source))
        await self.session.commit()
        logger.debug(f"Saved post: user={user_id}, post={post_id}, source={source}")

    async def remove_save(self, user_id: int, post_id: str) -> bool:
        """Remove a post from the user's saves.

        Args:
            user_id: Feed owner
            post_id: Post to remove

        Returns:
            True if a save was removed
        """
        result = await self.session.execute(
            delete(UserActivityLog).where(
                UserActivityLog.user_id == user_id,
                UserActivityLog.post_id == UUID(str(post_id)),
                UserActivityLog.action_type == ACTION_SAVE,
            )
        )
        await self.session.commit()
        return bool(result.rowcount)
