"""The blog watcher's SQL, compiled for PostgreSQL (no test database needed)."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.domain.blog import BlogListing
from app.infrastructure.repositories.postgres.blog_post_repo import (
    PostgresBlogPostRepository as Repo,
)


def _sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


def test_insert_leaves_known_posts_untouched():
    item = BlogListing(
        external_id="1", url="https://blog.test/1", title="t", category="c" * 200
    )
    statement = Repo.insert_stmt("blog", [(item, False)])

    assert (
        "ON CONFLICT (source, external_id) DO NOTHING RETURNING blog_posts.id"
        in _sql(statement)
    )
    params = statement.compile(dialect=postgresql.dialect()).params
    assert params["content_status_m0"] == params["delivery_status_m0"] == "skipped"
    assert len(params["category_m0"]) == 120


def test_only_posts_worth_sending_are_downloaded():
    sql = _sql(Repo.pending_content_stmt("blog"))

    assert "blog_posts.content_status = " in sql
    assert "blog_posts.delivery_status = " in sql


def test_summaries_need_text_or_a_given_up_post_with_an_excerpt():
    sql = _sql(Repo.pending_summaries_stmt(["blog"]))

    assert "blog_posts.summary IS NULL" in sql
    assert "blog_posts.excerpt IS NOT NULL" in sql


async def test_fetch_persists_the_full_title_and_body_together() -> None:
    session = AsyncMock()
    post_id = uuid4()
    await Repo(session).save_content(post_id, "Full text", None, title="Full title")

    (statement,) = session.execute.await_args.args
    params = statement.compile(dialect=postgresql.dialect()).params
    assert params["title"] == "Full title"
    assert params["content_markdown"] == "Full text"
    assert params["content_status"] == "ok"
    session.commit.assert_awaited_once()


def test_deliveries_are_summarized_pending_posts_oldest_first():
    sql = _sql(Repo.pending_deliveries_stmt(["blog"]))

    assert "blog_posts.summary IS NOT NULL" in sql
    assert (
        "ORDER BY coalesce(blog_posts.published_at, blog_posts.discovered_at) ASC"
        in sql
    )


def test_ageing_out_uses_the_discovery_date_when_there_is_no_publish_date():
    sql = _sql(
        Repo.skip_older_stmt(["blog"], datetime(2026, 11, 19, tzinfo=timezone.utc))
    )

    assert "coalesce(blog_posts.published_at, blog_posts.discovered_at) < " in sql
