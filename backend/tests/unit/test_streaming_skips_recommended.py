"""Streaming leaves out posts that were sent to the Recommended topic.

Each post goes to one topic: the recommend step runs first in the pipeline, and the
Streaming delivery skips every post with a ``recommendations`` row for the feed.
"""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.infrastructure.database.models import User
from app.infrastructure.jobs import hourly_delivery_job
from app.infrastructure.jobs.hourly_delivery_job import HourlyDeliveryJob


def _rows(ids):
    result = MagicMock()
    result.fetchall.return_value = [(i,) for i in ids]
    return result


def make_job(session) -> HourlyDeliveryJob:
    with patch.object(hourly_delivery_job, "DigestDeliveryHandler"):
        return HourlyDeliveryJob(db_session=session, delivery_repo=MagicMock())


@pytest.mark.asyncio
async def test_recommended_post_ids_come_from_the_feeds_picks():
    picked = uuid4()
    session = MagicMock()
    session.execute = AsyncMock(return_value=_rows([picked]))

    ids = await make_job(session).get_recommended_post_ids(7)

    assert ids == {picked}
    sql = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "FROM recommendations" in sql and "recommendations.user_id =" in sql


@pytest.mark.asyncio
async def test_excluded_ids_are_delivered_and_recommended():
    delivered, picked = uuid4(), uuid4()
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[_rows([delivered]), _rows([picked])])

    assert await make_job(session).get_excluded_post_ids(7) == {delivered, picked}


@pytest.mark.asyncio
async def test_hourly_delivery_skips_recommended_posts():
    delivered, picked = uuid4(), uuid4()
    job = make_job(MagicMock())
    job.find_active_users = AsyncMock(return_value=[User(id=7, telegram_id=-100)])
    job.get_delivered_post_ids = AsyncMock(return_value={delivered})
    job.get_recommended_post_ids = AsyncMock(return_value={picked})
    job.find_posts_with_summaries = AsyncMock(return_value=[])

    await job.deliver_summaries()

    job.find_posts_with_summaries.assert_awaited_once_with(7, {delivered, picked})


@pytest.mark.asyncio
async def test_a_failed_lookup_of_picks_does_not_stop_streaming():
    session = MagicMock()
    session.execute = AsyncMock(side_effect=RuntimeError("db down"))

    assert await make_job(session).get_recommended_post_ids(7) == set()
