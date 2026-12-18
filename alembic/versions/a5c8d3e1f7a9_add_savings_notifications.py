"""Add savings-pilot in-app maturity reminders.

`savings_notification_prefs` stores one switch per participant; local
development without login uses the single `owner_id IS NULL` row.
`savings_notifications` is deduplicated by owner, deposit and maturity date,
so repeated scheduler passes cannot create a second active event.

Revision ID: a5c8d3e1f7a9
Revises: e4b7d2a9c6f8
Create Date: 2026-12-17 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a5c8d3e1f7a9"
down_revision: str | Sequence[str] | None = "e4b7d2a9c6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "savings_notification_prefs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_savings_notification_prefs_owner_id",
        "savings_notification_prefs",
        ["owner_id"],
    )
    op.create_index(
        "uq_savings_notification_prefs_owner",
        "savings_notification_prefs",
        [sa.text("COALESCE(owner_id, 0)")],
        unique=True,
    )

    op.create_table(
        "savings_notifications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("deposit_id", sa.Integer(), nullable=False),
        sa.Column("maturity_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("reason", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["deposit_id"], ["capital_deposit_records.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_savings_notifications_owner_id", "savings_notifications", ["owner_id"]
    )
    op.create_index(
        "ix_savings_notifications_deposit_id", "savings_notifications", ["deposit_id"]
    )
    op.create_index(
        "ix_savings_notifications_status", "savings_notifications", ["status"]
    )
    op.create_index(
        "uq_savings_notifications_term",
        "savings_notifications",
        [
            sa.text("COALESCE(owner_id, 0)"),
            sa.text("deposit_id"),
            sa.text("maturity_date"),
        ],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_savings_notifications_term", table_name="savings_notifications"
    )
    op.drop_index("ix_savings_notifications_status", table_name="savings_notifications")
    op.drop_index(
        "ix_savings_notifications_deposit_id", table_name="savings_notifications"
    )
    op.drop_index(
        "ix_savings_notifications_owner_id", table_name="savings_notifications"
    )
    op.drop_table("savings_notifications")
    op.drop_index(
        "uq_savings_notification_prefs_owner",
        table_name="savings_notification_prefs",
    )
    op.drop_index(
        "ix_savings_notification_prefs_owner_id",
        table_name="savings_notification_prefs",
    )
    op.drop_table("savings_notification_prefs")
