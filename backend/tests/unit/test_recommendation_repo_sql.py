"""Checks the candidate query's SQL, since no test database is available here.

These compile the statement for PostgreSQL and look for the filters that matter. They
do not replace running it against a real database (see the dry run in the plan).
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy.dialects import postgresql

from app.domain.recommendation import NewPick
from app.infrastructure.repositories.postgres.recommendation_repo import (
    PostgresRecommendationRepository,
)


@pytest.fixture(scope="module")
def sql() -> str:
    stmt = PostgresRecommendationRepository(None).candidates_query(
        7, datetime.now(timezone.utc), 150
    )
    return str(stmt.compile(dialect=postgresql.dialect()))


def test_only_this_feeds_summaries_are_joined(sql):
    assert "summaries.user_id =" in sql and "summaries.created_at >=" in sql


def test_only_live_crawled_stories(sql):
    for fragment in (
        "posts.type =",
        "posts.is_dead IS false",
        "posts.is_deleted IS false",
        "posts.is_crawl_success IS true",
    ):
        assert fragment in sql


def test_video_posts_and_untitled_posts_are_excluded(sql):
    assert "posts.title NOT ILIKE" in sql and "posts.title IS NOT NULL" in sql


def test_saved_rejected_and_already_recommended_posts_are_excluded(sql):
    assert "posts.id NOT IN (SELECT user_activity_log.post_id" in sql
    assert "posts.id NOT IN (SELECT recommendations.post_id" in sql


def test_highest_score_first(sql):
    assert "ORDER BY posts.score DESC" in sql


def test_insert_skips_a_post_already_recommended_to_the_user():
    from datetime import date
    from uuid import uuid4

    stmt = PostgresRecommendationRepository.insert_picks_stmt(
        uuid4(),
        7,
        date(2026, 11, 9),
        [NewPick(uuid4(), 1, 5, "r"), NewPick(uuid4(), 2, 4, "s")],
    )
    sql = str(stmt.compile(dialect=postgresql.dialect()))

    assert "ON CONFLICT ON CONSTRAINT uq_recommendations_user_post DO NOTHING" in sql
    assert "RETURNING recommendations.id" in sql


def test_the_unique_constraint_the_insert_names_exists_on_the_model():
    from app.infrastructure.database.models import Recommendation

    names = {c.name for c in Recommendation.__table__.constraints}
    assert "uq_recommendations_user_post" in names


def test_insert_stores_topic_kind_and_quality():
    from datetime import date
    from uuid import uuid4

    stmt = PostgresRecommendationRepository.insert_picks_stmt(
        uuid4(),
        7,
        date(2026, 11, 9),
        [NewPick(uuid4(), 1, 2, "r", topic="typography", kind="explore", quality=5)],
    )
    compiled = stmt.compile(dialect=postgresql.dialect())
    insert_clause = str(compiled).split("VALUES")[0]

    for column in ("topic", "kind", "quality"):
        assert column in insert_clause
    assert "typography" in compiled.params.values()
    assert "explore" in compiled.params.values()


def test_explore_columns_exist_on_the_model():
    from app.infrastructure.database.models import Recommendation

    cols = Recommendation.__table__.columns
    assert cols["kind"].nullable is False
    assert cols["topic"].nullable and cols["quality"].nullable
    assert "ix_recommendations_user_topic" in {
        i.name for i in Recommendation.__table__.indexes
    }


def test_posts_already_delivered_to_streaming_are_excluded(sql):
    # Keeps each post in one topic even after a failed run or a re-summarized post.
    assert "posts.id NOT IN (SELECT deliveries.post_id" in sql


# ------------------------------------------------------------- save upsert


def _compile(stmt):
    compiled = stmt.compile(dialect=postgresql.dialect())
    return str(compiled), compiled.params


def test_save_upsert_targets_the_partial_unique_index():
    from uuid import uuid4

    from app.infrastructure.repositories.postgres.activity_log_repo import (
        save_upsert_stmt,
    )

    sql, _ = _compile(save_upsert_stmt(7, uuid4(), "manual"))
    # A literal, so Postgres can match the partial index predicate.
    assert "ON CONFLICT (user_id, post_id) WHERE action_type = 'save' DO" in sql


def test_an_auto_save_never_touches_an_existing_save():
    from uuid import uuid4

    from app.infrastructure.repositories.postgres.activity_log_repo import (
        save_upsert_stmt,
    )

    sql, params = _compile(save_upsert_stmt(7, uuid4(), "auto"))
    assert sql.rstrip().endswith("DO NOTHING")
    assert "auto" in params.values()


def test_a_manual_save_refreshes_the_time_and_sets_manual():
    from uuid import uuid4

    from app.infrastructure.repositories.postgres.activity_log_repo import (
        save_upsert_stmt,
    )

    sql, params = _compile(save_upsert_stmt(7, uuid4(), "manual"))
    update = sql.split("DO UPDATE SET")[1]
    assert "created_at = now()" in update and "source = " in update
    assert "CASE" not in sql  # nothing outranks manual
    assert "manual" in params.values()


def test_a_more_save_never_downgrades_a_manual_one():
    from uuid import uuid4

    from app.infrastructure.repositories.postgres.activity_log_repo import (
        save_upsert_stmt,
    )

    sql, params = _compile(save_upsert_stmt(7, uuid4(), "more"))
    assert "CASE WHEN (user_activity_log.source IN" in sql
    assert "THEN user_activity_log.source" in sql
    assert "manual" in str(params.values())


def test_an_unknown_save_source_is_refused():
    from uuid import uuid4

    from app.infrastructure.repositories.postgres.activity_log_repo import (
        save_upsert_stmt,
    )

    with pytest.raises(ValueError):
        save_upsert_stmt(7, uuid4(), "bogus")


def test_the_save_index_exists_on_the_model():
    from app.infrastructure.database.models import UserActivityLog

    index = next(
        i
        for i in UserActivityLog.__table__.indexes
        if i.name == "uq_activity_log_save_user_post"
    )
    assert index.unique
    assert [c.name for c in index.columns] == ["user_id", "post_id"]
    assert UserActivityLog.__table__.columns["source"].nullable is False


@pytest.mark.asyncio
async def test_mark_sent_saves_the_pick_in_the_same_commit():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock
    from uuid import uuid4

    rec = SimpleNamespace(user_id=7, post_id=uuid4(), message_id=None, sent_at=None)
    session = MagicMock()
    session.get = AsyncMock(return_value=rec)
    session.execute = AsyncMock()
    session.commit = AsyncMock()

    await PostgresRecommendationRepository(session).mark_sent(uuid4(), 501)

    assert rec.message_id == 501 and rec.sent_at is not None
    session.execute.assert_awaited_once()
    stmt = session.execute.await_args.args[0]
    sql, params = _compile(stmt)
    assert "INSERT INTO user_activity_log" in sql and "DO NOTHING" in sql
    assert "auto" in params.values()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_mark_sent_for_a_missing_pick_does_nothing():
    from unittest.mock import AsyncMock, MagicMock
    from uuid import uuid4

    session = MagicMock()
    session.get = AsyncMock(return_value=None)
    session.execute = AsyncMock()
    session.commit = AsyncMock()

    await PostgresRecommendationRepository(session).mark_sent(uuid4(), 501)

    session.execute.assert_not_awaited()
    session.commit.assert_not_awaited()
