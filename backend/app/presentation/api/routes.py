"""The ``/api`` endpoints. All reads; everything but health needs the token."""

import base64
import binascii
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.blog_sources.registry import source_names
from app.infrastructure.config.settings import settings
from app.infrastructure.database.models import BlogPost, Post
from app.infrastructure.repositories.postgres.app_read_repo import (
    AppReadRepository,
    Position,
)
from app.infrastructure.storage.article_reader import ArticleReader
from app.presentation.api import deps, schemas

PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

public = APIRouter(prefix="/api")
router = APIRouter(prefix="/api", dependencies=[Depends(deps.require_token)])

Limit = Query(PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)


def encode_cursor(when: datetime, row_id: UUID) -> str:
    return base64.urlsafe_b64encode(f"{when.isoformat()}|{row_id}".encode()).decode()


def decode_cursor(cursor: str | None) -> Position | None:
    if not cursor:
        return None
    try:
        when, row_id = base64.urlsafe_b64decode(cursor).decode().split("|")
        return datetime.fromisoformat(when), UUID(row_id)
    except (binascii.Error, ValueError, UnicodeDecodeError) as error:
        raise HTTPException(400, "Bad cursor") from error


def domain_of(url: str | None) -> str:
    """The linked site, for rows stored without one. A post with no link lives on Hacker News."""
    host = (urlsplit(url or "").hostname or "").removeprefix("www.")
    return host or "news.ycombinator.com"


def post_card(
    post: Post, summary: str | None, key_points: list, **extra
) -> schemas.PostCard:
    return schemas.PostCard(
        id=str(post.id),
        hn_id=post.hn_id,
        title=post.title or "(untitled)",
        url=post.url or None,
        domain=post.domain or domain_of(post.url),
        score=post.score or 0,
        comments=post.comment_count or 0,
        created_at=post.created_at,
        summary=summary or "",
        key_points=[p for p in key_points if isinstance(p, str)]
        if isinstance(key_points, list)
        else [],
        image_url=post.image_url,
        **extra,
    )


def blog_fields(post: BlogPost, names: dict[str, str]) -> dict:
    return {
        "id": str(post.id),
        "source": post.source,
        "source_name": names.get(post.source, post.source),
        "title": post.title,
        "url": post.url,
        "category": post.category,
        "published_at": post.published_at or post.discovered_at,
        "summary": post.summary or "",
        "image_url": post.image_url,
    }


async def _post_page(
    repo: AppReadRepository, user_id: int, rows: list, limit: int, fields: tuple = ()
) -> schemas.Page[schemas.PostCard]:
    """Turn ``limit + 1`` rows of ``(post_id, at, ...)`` into a page of cards."""
    shown = rows[:limit]
    loaded = await repo.posts_with_summaries(user_id, [row.post_id for row in shown])
    items = [
        post_card(*loaded[row.post_id], **{name: getattr(row, name) for name in fields})
        for row in shown
        if row.post_id in loaded
    ]
    more = len(rows) > limit
    return schemas.Page(
        items=items,
        next_cursor=encode_cursor(shown[-1].at, shown[-1].post_id) if more else None,
    )


@public.get("/health", response_model=schemas.Health)
async def health(session: AsyncSession = Depends(deps.get_session)) -> schemas.Health:
    try:
        await session.execute(text("SELECT 1"))
        database = True
    except Exception:
        database = False
    return schemas.Health(version=settings.app_version, database=database)


@router.get("/feed", response_model=schemas.Page[schemas.PostCard])
async def feed(
    before: str | None = None,
    limit: int = Limit,
    user_id: int = Depends(deps.get_feed_user_id),
    repo: AppReadRepository = Depends(deps.get_repository),
):
    rows = await repo.feed_page(user_id, decode_cursor(before), limit + 1)
    return await _post_page(repo, user_id, rows, limit)


@router.get("/picks", response_model=schemas.Page[schemas.PostCard])
async def picks(
    before: str | None = None,
    limit: int = Limit,
    user_id: int = Depends(deps.get_feed_user_id),
    repo: AppReadRepository = Depends(deps.get_repository),
):
    rows = await repo.picks_page(user_id, decode_cursor(before), limit + 1)
    return await _post_page(
        repo, user_id, rows, limit, ("fit_score", "reason", "topic", "kind")
    )


@router.get("/saved", response_model=schemas.Page[schemas.PostCard])
async def saved(
    before: str | None = None,
    limit: int = Limit,
    user_id: int = Depends(deps.get_feed_user_id),
    repo: AppReadRepository = Depends(deps.get_repository),
):
    rows = await repo.saved_page(user_id, decode_cursor(before), limit + 1)
    return await _post_page(repo, user_id, rows, limit, ("save_source",))


@router.get("/posts/{post_id}", response_model=schemas.PostDetail)
async def post_detail(
    post_id: UUID,
    user_id: int = Depends(deps.get_feed_user_id),
    repo: AppReadRepository = Depends(deps.get_repository),
    articles: ArticleReader = Depends(deps.get_article_reader),
):
    loaded = await repo.posts_with_summaries(user_id, [post_id])
    if post_id not in loaded:
        raise HTTPException(404, "No such post")
    post, summary, key_points = loaded[post_id]
    card = post_card(post, summary, key_points)
    return schemas.PostDetail(
        **card.model_dump(), markdown=await articles.markdown(post.hn_id)
    )


@router.get("/blogs", response_model=schemas.Page[schemas.BlogPostCard])
async def blogs(
    source: str | None = None,
    before: str | None = None,
    limit: int = Limit,
    repo: AppReadRepository = Depends(deps.get_repository),
):
    rows = await repo.blogs_page(source, decode_cursor(before), limit + 1)
    shown = rows[:limit]
    names = source_names()
    return schemas.Page(
        items=[schemas.BlogPostCard(**blog_fields(post, names)) for post, _ in shown],
        next_cursor=encode_cursor(shown[-1][1], shown[-1][0].id)
        if len(rows) > limit
        else None,
    )


@router.get("/blogs/sources", response_model=list[schemas.BlogSourceInfo])
async def blog_sources(repo: AppReadRepository = Depends(deps.get_repository)):
    names = source_names()
    return [
        schemas.BlogSourceInfo(key=key, name=names.get(key, key), count=count)
        for key, count in await repo.blog_source_counts()
    ]


@router.get("/blogs/{post_id}", response_model=schemas.BlogPostDetail)
async def blog_detail(
    post_id: UUID, repo: AppReadRepository = Depends(deps.get_repository)
):
    post = await repo.blog_post(post_id)
    if post is None or post.summary is None:
        raise HTTPException(404, "No such blog post")
    return schemas.BlogPostDetail(
        **blog_fields(post, source_names()), markdown=post.content_markdown
    )
