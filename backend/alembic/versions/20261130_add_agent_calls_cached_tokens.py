"""add cached_tokens to agent_calls

Records how many of a call's input tokens the provider served from its prompt cache,
so the cache hit rate can be queried instead of guessed:

    SELECT operation, sum(cached_tokens)::float / nullif(sum(input_tokens), 0)
    FROM agent_calls GROUP BY operation;

Rows written before this migration have NULL (unknown), not 0.

Revision ID: 20261130001
Revises: 20261126001
Create Date: 2026-11-30

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261130001"
down_revision: str | None = "20261126001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_calls", sa.Column("cached_tokens", sa.Integer(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("agent_calls", "cached_tokens")
