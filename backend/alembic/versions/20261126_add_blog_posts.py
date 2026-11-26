"""add blog_posts for the blog watcher

One row per post found on a watched company blog. ``UNIQUE (source, external_id)``
means a post is crawled once.

Revision ID: 20261126001
Revises: 20261116001
Create Date: 2026-11-26

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261126001"
down_revision: str | None = "20261116001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str, *, nullable: bool = True, now: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.TIMESTAMP(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if now else None,
    )


def upgrade() -> None:
    op.create_table(
        "blog_posts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=512), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=120), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        _timestamp("published_at"),
        _timestamp("discovered_at", nullable=False, now=True),
        sa.Column("content_markdown", sa.Text(), nullable=True),
        sa.Column(
            "content_status",
            sa.String(length=10),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("fetch_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fetch_error", sa.Text(), nullable=True),
        _timestamp("content_fetched_at"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("summary_model", sa.String(length=100), nullable=True),
        _timestamp("summarized_at"),
        sa.Column(
            "delivery_status",
            sa.String(length=10),
            nullable=False,
            server_default="pending",
        ),
        _timestamp("sent_at"),
        sa.Column("telegram_message_id", sa.Integer(), nullable=True),
        sa.Column("send_attempts", sa.Integer(), nullable=False, server_default="0"),
        _timestamp("updated_at", nullable=False, now=True),
        sa.UniqueConstraint(
            "source", "external_id", name="uq_blog_posts_source_external_id"
        ),
    )
    op.create_index("ix_blog_posts_source", "blog_posts", ["source"])
    op.create_index("ix_blog_posts_published_at", "blog_posts", ["published_at"])
    op.create_index("ix_blog_posts_delivery_status", "blog_posts", ["delivery_status"])


def downgrade() -> None:
    op.drop_table("blog_posts")
