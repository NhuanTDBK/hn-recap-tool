"""Tests for the recommend step in the hourly pipeline and how usage is recorded."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from scripts import run_recommendations, run_scheduler


@pytest.mark.asyncio
async def test_step_forces_the_run_so_the_hourly_gap_guard_cannot_skip_it():
    recommend = AsyncMock(return_value={"status": "sent", "sent": 3, "failed": 0})
    with patch.object(run_scheduler, "recommend", recommend):
        await run_scheduler.recommend_step()

    recommend.assert_awaited_once_with(force=True)


@pytest.mark.asyncio
async def test_step_swallows_a_crash():
    with patch.object(
        run_scheduler, "recommend", AsyncMock(side_effect=RuntimeError("boom"))
    ):
        await run_scheduler.recommend_step()  # must not raise


@pytest.mark.asyncio
async def test_usage_is_written_in_its_own_session():
    usage_session = MagicMock(name="usage_session")
    factory = MagicMock()
    factory.return_value.__aenter__ = AsyncMock(return_value=usage_session)
    factory.return_value.__aexit__ = AsyncMock(return_value=False)
    tracker = MagicMock()
    tracker.return_value.track_usage = AsyncMock()

    with patch.object(run_recommendations, "TokenTracker", tracker):
        logger = run_recommendations.make_usage_logger(factory, 7, "m")
        await logger(input_tokens=10, output_tokens=2, status="success")

    tracker.assert_called_once_with(usage_session)
    kwargs = tracker.return_value.track_usage.await_args.kwargs
    assert (kwargs["user_id"], kwargs["model"], kwargs["input_tokens"]) == (7, "m", 10)


# ------------------------------------------------- order and timeout


@pytest.fixture
def quiet_steps():
    """Patch the steps before recommend/deliver so pipeline() runs no real work."""
    with (
        patch.object(run_scheduler, "create_async_engine", MagicMock()),
        patch.object(run_scheduler, "collect_run_once", AsyncMock()),
        patch.object(run_scheduler, "HNCrawler", MagicMock()),
        patch.object(run_scheduler, "crawl_run_once", AsyncMock()),
        patch.object(run_scheduler, "summarize", AsyncMock()),
    ):
        yield


@pytest.mark.asyncio
async def test_recommend_runs_before_streaming_delivery(quiet_steps):
    order = []

    async def recommend(force):
        order.append("recommend")
        return {"status": "sent"}

    async def deliver():
        order.append("deliver")
        return {}

    with (
        patch.object(run_scheduler.settings, "recommendation_enabled", True),
        patch.object(run_scheduler, "recommend", recommend),
        patch.object(run_scheduler, "deliver", deliver),
    ):
        await run_scheduler.pipeline()

    assert order == ["recommend", "deliver"]


@pytest.mark.asyncio
async def test_streaming_is_still_delivered_when_recommend_crashes(quiet_steps):
    deliver = AsyncMock(return_value={})
    with (
        patch.object(run_scheduler.settings, "recommendation_enabled", True),
        patch.object(
            run_scheduler, "recommend", AsyncMock(side_effect=RuntimeError("boom"))
        ),
        patch.object(run_scheduler, "deliver", deliver),
    ):
        await run_scheduler.pipeline()

    deliver.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_hung_recommend_step_times_out_and_streaming_goes_out(quiet_steps):
    import asyncio

    async def hang(force):
        await asyncio.sleep(60)

    deliver = AsyncMock(return_value={})
    with (
        patch.object(run_scheduler.settings, "recommendation_enabled", True),
        patch.object(
            run_scheduler.settings, "recommendation_step_timeout_seconds", 0.05
        ),
        patch.object(run_scheduler, "recommend", hang),
        patch.object(run_scheduler, "deliver", deliver),
    ):
        await asyncio.wait_for(run_scheduler.pipeline(), timeout=5)

    deliver.assert_awaited_once()


@pytest.mark.asyncio
async def test_recommend_is_skipped_when_disabled(quiet_steps):
    recommend = AsyncMock()
    deliver = AsyncMock(return_value={})
    with (
        patch.object(run_scheduler.settings, "recommendation_enabled", False),
        patch.object(run_scheduler, "recommend", recommend),
        patch.object(run_scheduler, "deliver", deliver),
    ):
        await run_scheduler.pipeline()

    recommend.assert_not_awaited()
    deliver.assert_awaited_once()
