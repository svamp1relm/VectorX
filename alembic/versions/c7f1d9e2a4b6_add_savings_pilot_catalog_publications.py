"""Add savings-pilot deposit fields and explicit publications.

Revision ID: c7f1d9e2a4b6
Revises: b8a4f3d910c2
Create Date: 2026-12-16 18:05:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c7f1d9e2a4b6"
down_revision: str | Sequence[str] | None = "b8a4f3d910c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(38, 8)
RATE = sa.Numeric(38, 18)


def upgrade() -> None:
    """Add nullable contractual fields and explicit publication records."""
    op.create_index(
        "uq_source_documents_common_hash",
        "source_documents",
        ["source_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("owner_id IS NULL"),
    )
    op.create_index(
        "uq_snapshots_common_hash",
        "snapshots",
        ["source_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("owner_id IS NULL"),
    )
    op.add_column("deposit_terms", sa.Column("variant_code", sa.String(), nullable=True))
    op.add_column("deposit_terms", sa.Column("min_amount", MONEY, nullable=True))
    op.add_column("deposit_terms", sa.Column("max_amount", MONEY, nullable=True))
    op.add_column("deposit_terms", sa.Column("term_days", sa.Integer(), nullable=True))
    op.add_column("deposit_terms", sa.Column("accrual_method", sa.String(), nullable=True))
    op.add_column("deposit_terms", sa.Column("payout_date_rule", sa.String(), nullable=True))
    op.add_column("deposit_terms", sa.Column("fees", postgresql.JSONB(), nullable=True))
    op.add_column(
        "deposit_terms", sa.Column("availability_terms", postgresql.JSONB(), nullable=True)
    )
    op.add_column("deposit_terms", sa.Column("rounding", postgresql.JSONB(), nullable=True))
    op.create_index(
        "ix_deposit_terms_bank_product_variant",
        "deposit_terms",
        ["bank_id", "product_name", "variant_code"],
    )
    op.create_table(
        "deposit_publications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("deposit_terms_id", sa.Integer(), nullable=False),
        sa.Column("published_by", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_by", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("reason", sa.String(), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(
            ["deposit_terms_id"], ["deposit_terms.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["published_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["retired_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("deposit_terms_id", name="uq_deposit_publications_terms"),
    )
    op.create_index(
        "ix_deposit_publications_status", "deposit_publications", ["status"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_deposit_publications_status", table_name="deposit_publications"
    )
    op.drop_table("deposit_publications")
    op.drop_index(
        "ix_deposit_terms_bank_product_variant", table_name="deposit_terms"
    )
    op.drop_index("uq_snapshots_common_hash", table_name="snapshots")
    op.drop_index("uq_source_documents_common_hash", table_name="source_documents")
    op.drop_column("deposit_terms", "availability_terms")
    op.drop_column("deposit_terms", "rounding")
    op.drop_column("deposit_terms", "fees")
    op.drop_column("deposit_terms", "payout_date_rule")
    op.drop_column("deposit_terms", "accrual_method")
    op.drop_column("deposit_terms", "term_days")
    op.drop_column("deposit_terms", "max_amount")
    op.drop_column("deposit_terms", "min_amount")
    op.drop_column("deposit_terms", "variant_code")
