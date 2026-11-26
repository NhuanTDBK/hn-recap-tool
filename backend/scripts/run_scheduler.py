#!/usr/bin/env python3
"""Unified APScheduler workflow — runs the full HN Pal pipeline every hour.

Pipeline steps (sequential):
  1. collect   — fetch top HN posts → PostgreSQL
  2. crawl     — extract content from URLs → RocksDB
  3. summarize — AI summarization → PostgreSQL
  4. recommend — send picks learned from saves to their own topic (when
                 RECOMMENDATION_ENABLED=true)
  5. deliver   — send the remaining summaries to the Streaming feed via Telegram

Recommend runs before deliver so that Streaming can leave out the posts that were
just recommended: each post goes to one topic. Recommend is bounded by
RECOMMENDATION_STEP_TIMEOUT_SECONDS, so a slow or hung LLM call cannot hold up
Streaming.

Each step is called from its existing script module. One APScheduler trigger
(CronTrigger minute=0) fires the whole pipeline. Individual steps fail
independently so a crawl failure doesn't block delivery of already-ready content.

A second job, separate from the pipeline, runs the blog watcher once a day when
BLOG_WATCHER_ENABLED=true (docs/blog-watcher.md).

Usage:
    python scripts/run_scheduler.py
"""

import asyncio
import logging
import signal
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.infrastructure.config.settings import settings
from scripts.crawl_and_store import HNCrawler
from scripts.crawl_and_store import run_once as crawl_run_once
from scripts.run_blog_watcher import FAILURE_STATUSES as BLOG_WATCHER_FAILURES
from scripts.run_blog_watcher import main_async as watch_blogs
from scripts.run_delivery_daemon import main_async as deliver
from scripts.run_personalized_summarization import main_async as summarize
from scripts.run_recommendations import FAILURE_STATUSES as RECOMMENDATION_FAILURES
from scripts.run_recommendations import main_async as recommend
from scripts.trigger_posts_collection import run_once as collect_run_once

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def pipeline() -> None:
    """Run all pipeline steps sequentially."""
    logger.info("=" * 60)
    logger.info("HN PAL PIPELINE — START")
    logger.info("=" * 60)

    # Step 1: Collect posts
    logger.info("[1/5] Collecting HN posts...")
    try:
        engine = create_async_engine(
            settings.database_url, echo=False, pool_pre_ping=True
        )
        session_factory = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        async with session_factory() as session:
            await collect_run_once(session, score_threshold=50, posts_limit=100)
        await engine.dispose()
        logger.info("[1/5] Collection complete")
    except Exception:
        logger.exception("[1/5] Collection failed — continuing to next step")

    # Step 2: Crawl content
    logger.info("[2/5] Crawling post content...")
    crawler = None
    try:
        crawler = HNCrawler()
        # daemon=True tells run_once to skip HN fetch (collection already done above)
        crawl_args = Namespace(daemon=True, limit=100, score_threshold=100)
        await crawl_run_once(crawl_args, crawler)
        logger.info("[2/5] Crawl complete")
    except Exception:
        logger.exception("[2/5] Crawl failed — continuing to next step")
    finally:
        if crawler is not None:
            crawler.content_store.close()

    # Step 3: Summarize
    logger.info("[3/5] Running summarization...")
    try:
        await summarize()
        logger.info("[3/5] Summarization complete")
    except Exception:
        logger.exception("[3/5] Summarization failed — continuing to next step")

    # Step 4: Recommend (before delivery, so Streaming can leave out the picks)
    if settings.recommendation_enabled:
        await recommend_step()

    # Step 5: Deliver
    await deliver_step()

    logger.info("=" * 60)
    logger.info("HN PAL PIPELINE — DONE")
    logger.info("=" * 60)


async def recommend_step() -> None:
    """Send the new hour's recommended posts. A failure here never fails the pipeline.

    Bounded by RECOMMENDATION_STEP_TIMEOUT_SECONDS: Streaming waits for this step,
    so a hung model call must not hold it up. Picks stored but not yet sent when the
    timeout hits are resent by the next run.
    """
    logger.info("[4/5] Recommending posts...")
    timeout = settings.recommendation_step_timeout_seconds
    try:
        # force: the pipeline fires hourly, under the CLI's minimum gap between runs.
        stats = await asyncio.wait_for(recommend(force=True), timeout=timeout)
    except TimeoutError:
        logger.error(
            "[4/5] Recommendations timed out after %ss — delivering Streaming anyway",
            timeout,
        )
        return
    except Exception:
        logger.exception("[4/5] Recommendations crashed")
        return
    status = stats.get("status")
    logger.log(
        logging.ERROR if status in RECOMMENDATION_FAILURES else logging.INFO,
        "[4/5] Recommendations — %s (sent=%s, failed=%s)",
        status,
        stats.get("sent", 0),
        stats.get("failed", 0),
    )


async def deliver_step() -> None:
    """Send the remaining summaries to Streaming. A failure is logged, never raised."""
    logger.info("[5/5] Delivering summaries...")
    try:
        stats = await deliver()
        # deliver() returns None only on the early-exit paths; treat a run that
        # sent nothing while posts were queued as a failure, not a success.
        if isinstance(stats, dict) and (
            stats.get("users_failed") or stats.get("total_failures")
        ):
            logger.error(
                "[5/5] Delivery FAILED: sent=%s, failures=%s, users_failed=%s",
                stats.get("total_messages_sent", 0),
                stats.get("total_failures", 0),
                stats.get("users_failed", 0),
            )
        else:
            logger.info("[5/5] Delivery complete")
    except Exception:
        logger.exception("[5/5] Delivery failed")


async def blog_watcher_step() -> None:
    """Crawl the watched blogs and send new posts. A failure is logged, never raised."""
    logger.info("[blogs] Running the blog watcher...")
    timeout = settings.blog_watcher_timeout_seconds
    try:
        stats = await asyncio.wait_for(watch_blogs(), timeout=timeout)
    except TimeoutError:
        logger.error("[blogs] Blog watcher timed out after %ss", timeout)
        return
    except Exception:
        logger.exception("[blogs] Blog watcher crashed")
        return
    status = stats.get("status")
    logger.log(
        logging.ERROR if status in BLOG_WATCHER_FAILURES else logging.INFO,
        "[blogs] Blog watcher — %s (new=%s, summarized=%s, sent=%s)",
        status,
        stats.get("new_posts", 0),
        stats.get("summarized", 0),
        stats.get("sent", 0),
    )


def add_blog_watcher_job(scheduler: AsyncIOScheduler) -> None:
    """Register the daily blog watcher when it is enabled."""
    if not settings.blog_watcher_enabled:
        return
    scheduler.add_job(
        blog_watcher_step,
        trigger=CronTrigger(
            hour=settings.blog_watcher_hour,
            minute=30,
            timezone=settings.blog_watcher_timezone,
        ),
        id="hn_pal_blog_watcher",
        name="Daily Blog Watcher",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
        replace_existing=True,
    )
    logger.info(
        "Blog watcher runs daily at %02d:30 %s",
        settings.blog_watcher_hour,
        settings.blog_watcher_timezone,
    )


async def main() -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _handle_shutdown() -> None:
        logger.info("Shutdown signal received — stopping scheduler...")
        stop_event.set()

    loop.add_signal_handler(signal.SIGTERM, _handle_shutdown)
    loop.add_signal_handler(signal.SIGINT, _handle_shutdown)

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        pipeline,
        trigger=CronTrigger(minute=0, timezone="UTC"),
        id="hn_pal_pipeline",
        name="HN Pal Hourly Pipeline",
        max_instances=1,
        replace_existing=True,
    )
    add_blog_watcher_job(scheduler)
    scheduler.start()
    logger.info(
        "Scheduler started — pipeline fires every hour at :00 UTC (recommendations: %s)",
        "on" if settings.recommendation_enabled else "off",
    )

    await stop_event.wait()
    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")


if __name__ == "__main__":
    asyncio.run(main())
