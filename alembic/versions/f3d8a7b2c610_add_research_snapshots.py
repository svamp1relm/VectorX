"""add research market snapshots and strategy selections (stage 6)

Research market data (S4.1): user-owned, content-hashed OHLCV snapshots with
explicit source, market and calendar metadata. Strategy selection (S4.4) is
append-only and never grants trading or automation permission.

Revision ID: f3d8a7b2c610
Revises: d6e03f1c95a7
Create Date: 2026-12-15 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f3d8a7b2c610"
down_revision: str | Sequence[str] | None = "d6e03f1c95a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "research_market_data_snapshots",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("symbol", sa.String(length=64), nullable=False),
        sa.Column("timeframe", sa.String(length=32), nullable=False),
        sa.Column("market", sa.String(length=32), nullable=False),
        sa.Column("source_code", sa.String(length=32), nullable=False),
        sa.Column("calendar_id", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("candles", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_research_market_data_owner_id",
        "research_market_data_snapshots",
        ["owner_id"],
    )
    op.create_index(
        "ix_research_market_data_hash",
        "research_market_data_snapshots",
        ["owner_id", "content_hash"],
    )

    op.create_table(
        "research_strategy_selections",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("strategy_type", sa.String(length=64), nullable=False),
        sa.Column("strategy_version", sa.Integer(), nullable=False),
        sa.Column("selected_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_research_strategy_selections_owner_id",
        "research_strategy_selections",
        ["owner_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "ix_research_strategy_selections_owner_id",
        table_name="research_strategy_selections",
    )
    op.drop_table("research_strategy_selections")
    op.drop_index("ix_research_market_data_hash", table_name="research_market_data_snapshots")
    op.drop_index(
        "ix_research_market_data_owner_id", table_name="research_market_data_snapshots"
    )
    op.drop_table("research_market_data_snapshots")
