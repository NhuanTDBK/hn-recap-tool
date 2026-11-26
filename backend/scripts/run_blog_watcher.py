#!/usr/bin/env python
"""CLI for the blog watcher: new posts from watched blogs, summarized and sent to Telegram.

The scheduler runs this once a day when BLOG_WATCHER_ENABLED=true. See docs/blog-watcher.md.

Usage:
    # Check the crawlers: no database, no LLM calls, nothing sent
    python scripts/run_blog_watcher.py --dry-run [--source meta-ai-blog] [--limit 3]

    # Real run
    python scripts/run_blog_watcher.py

    # Crawl and summarize, send nothing (it is sent by the next run)
    python scripts/run_blog_watcher.py --no-send

    # Read 5 listing pages to record older posts (only recent ones are sent)
    python scripts/run_blog_watcher.py --source anthropic-research --pages 5
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from dotenv import load_dotenv

load_dotenv()

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.application.use_cases.blog_watcher import BlogWatcherUseCase
from app.infrastructure.agents.blog_summarization_agent import BlogSummarizationAgent
from app.infrastructure.agents.config import settings as agent_settings
from app.infrastructure.blog_sources.registry import get_sources
from app.infrastructure.config.settings import settings
from app.infrastructure.repositories.postgres.blog_post_repo import (
    PostgresBlogPostRepository,
)
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser
from app.presentation.bot.bot import BotManager
from app.presentation.bot.handlers.blog_delivery import BlogPostDeliveryHandler

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Statuses that mean the run should have produced something and did not.
FAILURE_STATUSES = {
    "no_group",
    "no_topic",
    "source_failed",
    "summarize_failed",
    "send_failed",
}


def _print_report(stats: dict) -> None:
    print("=" * 80)
    print(f"BLOG WATCHER — status: {stats['status']}")
    print("=" * 80)
    for key, result in stats["sources"].items():
        counts = ", ".join(
            f"{k}={v}" for k, v in result.items() if k not in ("preview", "error")
        )
        print(f"{key}: {counts}")
        if result["error"]:
            print(f"  ERROR: {result['error']}")
        for entry in result.get("preview", []):
            date = (
                entry["published_at"].date().isoformat()
                if entry["published_at"]
                else "no date"
            )
            print(f"\n  [{date}] {entry['title']}\n  {entry['url']}")
            if "text" in entry:
                print(f"  {entry['chars']} chars: {' '.join(entry['text'].split())}")
            if "error" in entry:
                print(f"  ERROR: {entry['error']}")
    if not any("preview" in result for result in stats["sources"].values()):
        print(
            f"\nNew: {stats['new_posts']}  Skipped (too old): {stats['skipped_old']}  "
            f"Summarized: {stats['summarized']} (failed {stats['summary_failed']})  "
            f"Sent: {stats['sent']} (failed {stats['send_failed']})"
        )
    print("=" * 80)


def _configured_sources() -> list[str]:
    return [
        key.strip() for key in settings.blog_watcher_sources.split(",") if key.strip()
    ]


async def main_async(
    source_keys: list[str] | None = None,
    dry_run: bool = False,
    send: bool = True,
    pages: int | None = None,
    limit: int = 3,
) -> dict:
    """Run the blog watcher once.

    Args:
        source_keys: Sources to crawl; None uses BLOG_WATCHER_SOURCES (empty = all)
        dry_run: Only read the sites and report what was found
        send: False crawls and summarizes without sending
        pages: Listing pages per source; see :meth:`BlogWatcherUseCase.run`
        limit: Dry run only: post pages to download per source

    Returns:
        Stats dict from the use case; ``status`` says what happened
    """
    extractor = EnhancedContentExtractor()
    async with HeadlessBrowser() as browser:
        sources = get_sources(source_keys or _configured_sources(), browser, extractor)

        if dry_run:
            stats = await BlogWatcherUseCase(sources).preview(pages=pages, limit=limit)
            _print_report(stats)
            return stats

        engine = create_async_engine(
            settings.database_url, echo=False, pool_pre_ping=True
        )
        session_factory = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        bot_manager = None
        try:
            sender = None
            if (
                send
                and settings.telegram_group_chat_id is not None
                and settings.telegram_blog_topic_id is not None
            ):
                # Own manager, never set as the global: see BlogPostDeliveryHandler.
                bot_manager = BotManager()
                await bot_manager.initialize()
                sender = BlogPostDeliveryHandler(bot_manager)

            async with session_factory() as session:
                model = settings.blog_summary_model or agent_settings.openai_model
                use_case = BlogWatcherUseCase(
                    sources,
                    repo=PostgresBlogPostRepository(session),
                    summarizer=BlogSummarizationAgent(session, model),
                    sender=sender,
                )
                stats = await use_case.run(send=send, pages=pages)
            _print_report(stats)
            return stats
        finally:
            if bot_manager is not None and bot_manager._bot:
                await bot_manager.shutdown()
            await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Watch company blogs and send new posts to Telegram"
    )
    parser.add_argument(
        "--source",
        action="append",
        dest="sources",
        metavar="KEY",
        help="Repeatable; default: all",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only read the sites; no database, LLM or Telegram",
    )
    parser.add_argument(
        "--no-send", action="store_true", help="Crawl and summarize, send nothing"
    )
    parser.add_argument(
        "--pages", type=int, help="Listing pages to read per source (backfill)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="Dry run: post pages to download per source",
    )
    args = parser.parse_args()

    stats = asyncio.run(
        main_async(
            source_keys=args.sources,
            dry_run=args.dry_run,
            send=not args.no_send,
            pages=args.pages,
            limit=args.limit,
        )
    )
    sys.exit(1 if stats["status"] in FAILURE_STATUSES else 0)


if __name__ == "__main__":
    main()
