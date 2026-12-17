"""Add recorded savings deposits and maturity history.

Revision ID: e4b7d2a9c6f8
Revises: c7f1d9e2a4b6
Create Date: 2026-12-17 10:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4b7d2a9c6f8"
down_revision: str | Sequence[str] | None = "c7f1d9e2a4b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "capital_deposit_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("position_id", sa.Integer(), nullable=False),
        sa.Column("request_key", sa.String(length=64), nullable=True),
        sa.Column("request_hash", sa.String(length=64), nullable=True),
        sa.Column("deposit_terms_id", sa.Integer(), nullable=True),
        sa.Column("product_name", sa.String(), nullable=False, server_default=""),
        sa.Column("opening_date", sa.Date(), nullable=True),
        sa.Column("maturity_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("closed_reason", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["account_id"], ["capital_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["position_id"], ["capital_positions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["deposit_terms_id"], ["deposit_terms.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("position_id", name="uq_capital_deposit_records_position"),
    )
    op.create_index(
        "ix_capital_deposit_records_owner_id", "capital_deposit_records", ["owner_id"]
    )
    op.create_index(
        "ix_capital_deposit_records_status", "capital_deposit_records", ["status"]
    )
    op.create_index(
        "uq_capital_deposit_records_request",
        "capital_deposit_records",
        [sa.text("COALESCE(owner_id, 0)"), sa.text("request_key")],
        unique=True,
        postgresql_where=sa.text("request_key IS NOT NULL"),
    )

    op.create_table(
        "capital_deposit_record_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("deposit_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("supersedes_id", sa.Integer(), nullable=True),
        sa.Column("deposit_terms_id", sa.Integer(), nullable=True),
        sa.Column("product_name", sa.String(), nullable=False, server_default=""),
        sa.Column("opening_date", sa.Date(), nullable=True),
        sa.Column("maturity_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("reason", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["deposit_id"], ["capital_deposit_records.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["capital_deposit_record_versions.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["deposit_terms_id"], ["deposit_terms.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "deposit_id", "version", name="uq_capital_deposit_record_versions_version"
        ),
    )
    op.create_index(
        "ix_capital_deposit_record_versions_deposit_id",
        "capital_deposit_record_versions",
        ["deposit_id"],
    )

    # Legacy deposit positions stay untouched. Their maturity remains unknown;
    # a later user correction appends history instead of inventing a date.
    op.execute(
        """
        INSERT INTO capital_deposit_records
            (owner_id, account_id, position_id, product_name, status,
             closed_at, closed_reason, created_at, updated_at)
        SELECT ca.owner_id, ca.id, cp.id, ca.name,
               CASE WHEN ca.status = 'archived' THEN 'closed' ELSE 'active' END,
               ca.archived_at,
               CASE WHEN ca.status = 'archived' THEN 'account archived' ELSE '' END,
               cp.created_at, cp.created_at
        FROM capital_positions AS cp
        JOIN capital_accounts AS ca ON ca.id = cp.account_id
        WHERE cp.asset_kind = 'deposit'
        """
    )
    op.execute(
        """
        INSERT INTO capital_deposit_record_versions
            (deposit_id, version, product_name, status, reason, created_at)
        SELECT id, 1, product_name, status,
               'legacy deposit without maturity date', created_at
        FROM capital_deposit_records
        """
    )


def downgrade() -> None:
    op.drop_table("capital_deposit_record_versions")
    op.drop_table("capital_deposit_records")
