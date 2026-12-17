"""add sandbox automation journal and idempotent orders (stage 7)

Revision ID: b8a4f3d910c2
Revises: f3d8a7b2c610
Create Date: 2026-12-15 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b8a4f3d910c2"
down_revision: str | Sequence[str] | None = "f3d8a7b2c610"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "automation_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("account_ref", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("strategy_type", sa.String(length=64), nullable=False),
        sa.Column("strategy_version", sa.Integer(), nullable=False),
        sa.Column("strategy_spec", postgresql.JSONB(), nullable=False),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("allowed_symbols", postgresql.JSONB(), nullable=False),
        sa.Column("order_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("max_order_notional", sa.Numeric(38, 18), nullable=False),
        sa.Column("daily_notional_limit", sa.Numeric(38, 18), nullable=False),
        sa.Column("gross_exposure_limit", sa.Numeric(38, 18), nullable=False),
        sa.Column("daily_order_limit", sa.Integer(), nullable=False),
        sa.Column("max_data_age_minutes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["research_market_data_snapshots.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_automation_configs_owner_id", "automation_configs", ["owner_id"])

    op.create_table(
        "automation_orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("config_id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("signal_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=64), nullable=False),
        sa.Column("side", sa.String(length=8), nullable=False),
        sa.Column("quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("price", sa.Numeric(38, 18), nullable=False),
        sa.Column("notional", sa.Numeric(38, 18), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("external_order_id", sa.String(length=128), nullable=True),
        sa.Column("filled_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("average_price", sa.Numeric(38, 18), nullable=True),
        sa.Column("signal", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["config_id"], ["automation_configs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("config_id", "idempotency_key", name="uq_automation_orders_idempotency"),
    )
    op.create_index("ix_automation_orders_config_id", "automation_orders", ["config_id"])
    op.create_index("ix_automation_orders_owner_id", "automation_orders", ["owner_id"])

    op.create_table(
        "automation_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("config_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["config_id"], ["automation_configs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["automation_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_automation_events_config_id", "automation_events", ["config_id"])
    op.create_index("ix_automation_events_order_id", "automation_events", ["order_id"])

    op.create_table(
        "automation_global_stops",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("automation_global_stops")
    op.drop_index("ix_automation_events_order_id", table_name="automation_events")
    op.drop_index("ix_automation_events_config_id", table_name="automation_events")
    op.drop_table("automation_events")
    op.drop_index("ix_automation_orders_owner_id", table_name="automation_orders")
    op.drop_index("ix_automation_orders_config_id", table_name="automation_orders")
    op.drop_table("automation_orders")
    op.drop_index("ix_automation_configs_owner_id", table_name="automation_configs")
    op.drop_table("automation_configs")
