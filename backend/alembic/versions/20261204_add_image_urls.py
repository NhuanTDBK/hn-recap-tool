"""add image_url to posts and blog_posts

The page's og:image address, shown by the app. NULL means no image, or not looked yet.

Revision ID: 20261204001
Revises: 20261130001
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261204001"
down_revision: str | None = "20261130001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("posts", sa.Column("image_url", sa.Text(), nullable=True))
    op.add_column("blog_posts", sa.Column("image_url", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("blog_posts", "image_url")
    op.drop_column("posts", "image_url")
