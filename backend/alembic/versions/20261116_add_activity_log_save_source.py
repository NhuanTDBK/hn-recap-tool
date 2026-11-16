"""add source to user_activity_log and keep one save row per post

Recommended posts are now saved automatically when sent, and More on a pick also
counts as a save. ``source`` records which of the three made the row: ``manual``
(Save tapped), ``more`` or ``auto``. Saves are upserted from now on, so a partial
unique index allows one ``save`` row per (user, post).

Existing rows backfill as ``manual``. Duplicate ``save`` rows are deleted first,
keeping the newest per (user, post); the downgrade does not bring them back.

Revision ID: 20261116001
Revises: 20261113001
Create Date: 2026-11-16

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261116001"
down_revision: str | None = "20261113001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX_NAME = "uq_activity_log_save_user_post"


def upgrade() -> None:
    op.add_column(
        "user_activity_log",
        sa.Column(
            "source", sa.String(length=10), nullable=False, server_default="manual"
        ),
    )
    # Keep only the newest save per (user, post) so the unique index can be built.
    op.execute(
        """
        DELETE FROM user_activity_log
        WHERE action_type = 'save'
          AND id NOT IN (
              SELECT DISTINCT ON (user_id, post_id) id
              FROM user_activity_log
              WHERE action_type = 'save'
              ORDER BY user_id, post_id, created_at DESC
          )
        """
    )
    op.create_index(
        INDEX_NAME,
        "user_activity_log",
        ["user_id", "post_id"],
        unique=True,
        postgresql_where=sa.text("action_type = 'save'"),
    )


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="user_activity_log")
    op.drop_column("user_activity_log", "source")
