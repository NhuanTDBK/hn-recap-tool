"""The daily blog watcher job in the scheduler."""

import asyncio
import logging

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.infrastructure.config.settings import settings
from scripts import run_scheduler


@pytest.mark.parametrize(
    ("enabled", "jobs"), [(True, ["hn_pal_blog_watcher"]), (False, [])]
)
def test_the_job_exists_only_when_enabled(monkeypatch, enabled, jobs):
    monkeypatch.setattr(settings, "blog_watcher_enabled", enabled)
    monkeypatch.setattr(settings, "blog_watcher_hour", 8)
    scheduler = AsyncIOScheduler()

    run_scheduler.add_blog_watcher_job(scheduler)

    assert [job.id for job in scheduler.get_jobs()] == jobs
    if enabled:
        trigger = str(scheduler.get_jobs()[0].trigger)
        assert "hour='8'" in trigger and "minute='30'" in trigger


async def test_a_hung_run_is_cancelled_and_logged(monkeypatch, caplog):
    async def hang():
        await asyncio.sleep(60)

    monkeypatch.setattr(run_scheduler, "watch_blogs", hang)
    monkeypatch.setattr(settings, "blog_watcher_timeout_seconds", 0.01)

    with caplog.at_level(logging.ERROR):
        await run_scheduler.blog_watcher_step()

    assert "[blogs]" in caplog.text


@pytest.mark.parametrize(
    ("status", "level"), [("ok", logging.INFO), ("source_failed", logging.ERROR)]
)
async def test_the_run_status_sets_the_log_level(monkeypatch, caplog, status, level):
    async def run():
        return {"status": status}

    monkeypatch.setattr(run_scheduler, "watch_blogs", run)

    with caplog.at_level(logging.INFO):
        await run_scheduler.blog_watcher_step()

    assert caplog.records[-1].levelno == level
