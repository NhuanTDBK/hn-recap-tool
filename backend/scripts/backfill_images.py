#!/usr/bin/env python3
"""Fill ``image_url`` for posts stored before images were captured. No LLM calls.

python scripts/backfill_images.py              # HN posts, from the stored HTML
python scripts/backfill_images.py --blogs      # blog posts, downloading each page again
python scripts/backfill_images.py --dry-run    # count what would be filled
"""

import argparse
import asyncio
import logging
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import func, select, update

from app.infrastructure.blog_sources.registry import SOURCES, get_sources
from app.infrastructure.config.settings import settings
from app.infrastructure.database.base import async_session_maker, engine
from app.infrastructure.database.models import BlogPost, Post
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser
from app.infrastructure.services.og_image import find_og_image
from app.infrastructure.storage.rocksdb_store import RocksDBContentStore

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("backfill_images")


async def backfill_posts(days: int | None, dry_run: bool) -> int:
    """Read each stored HN page and save its og:image."""
    store = RocksDBContentStore(
        db_path=str(Path(settings.data_dir) / "content.rocksdb"), read_only=True
    )
    stmt = select(Post.id, Post.hn_id, Post.url).where(
        Post.image_url.is_(None), Post.has_html.is_(True), Post.url.is_not(None)
    )
    if days:
        stmt = stmt.where(Post.created_at >= func.now() - timedelta(days=days))
    found = 0
    try:
        async with async_session_maker() as session:
            rows = (await session.execute(stmt.order_by(Post.created_at.desc()))).all()
            logger.info("%d HN posts to look at", len(rows))
            for number, (post_id, hn_id, url) in enumerate(rows, start=1):
                image = find_og_image(await store.get_html_content(hn_id), url)
                if image:
                    found += 1
                    if not dry_run:
                        await session.execute(
                            update(Post)
                            .where(Post.id == post_id)
                            .values(image_url=image.replace("\x00", ""))
                        )
                if number % 200 == 0:
                    await session.commit()
                    logger.info("%d looked at, %d images", number, found)
            await session.commit()
    finally:
        store.close()
    return found


async def backfill_blogs(dry_run: bool) -> int:
    """Download each summarized blog post's page again and save its og:image."""
    found = 0
    async with HeadlessBrowser() as browser, async_session_maker() as session:
        sources = {
            source.key: source
            for source in get_sources(
                list(SOURCES), browser, EnhancedContentExtractor()
            )
        }
        rows = (
            await session.execute(
                select(BlogPost.id, BlogPost.source, BlogPost.url).where(
                    BlogPost.image_url.is_(None), BlogPost.summary.is_not(None)
                )
            )
        ).all()
        logger.info("%d blog posts to look at", len(rows))
        for post_id, key, url in rows:
            if key not in sources:
                continue
            try:
                image = find_og_image(await sources[key].fetch_article_html(url), url)
            except Exception as error:
                logger.warning("Could not read %s: %s", url, error)
                continue
            if not image:
                continue
            found += 1
            if not dry_run:
                await session.execute(
                    update(BlogPost)
                    .where(BlogPost.id == post_id)
                    .values(image_url=image.replace("\x00", ""))
                )
                await session.commit()
    return found


async def main(args: argparse.Namespace) -> None:
    try:
        if args.blogs:
            found = await backfill_blogs(args.dry_run)
        else:
            found = await backfill_posts(args.days, args.dry_run)
        logger.info("%s %d images", "Found" if args.dry_run else "Saved", found)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blogs", action="store_true", help="Blog posts, not HN")
    parser.add_argument("--days", type=int, help="HN only: posts from the last N days")
    parser.add_argument("--dry-run", action="store_true", help="Write nothing")
    asyncio.run(main(parser.parse_args()))
