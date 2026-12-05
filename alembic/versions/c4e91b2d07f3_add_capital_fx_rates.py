"""add capital fx rates (stage 4, step 3)

Подтверждённые пользователем курсы конвертации (`capital_fx_rates`) —
единственный источник оценки в валюте оценки; без курса значение остаётся
`unknown`, ноль не подставляется (S2.1/S2.3). Курс — `numeric(38, 12)` по
ADR-NEXT-04.

Revision ID: c4e91b2d07f3
Revises: b2d5f8a13c96
Create Date: 2026-12-05 06:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c4e91b2d07f3'
down_revision: str | Sequence[str] | None = 'b2d5f8a13c96'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_fx_rates',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('base_currency', sa.String(), nullable=False),
        sa.Column('quote_currency', sa.String(), nullable=False),
        sa.Column('rate', sa.Numeric(38, 12), nullable=False),
        sa.Column('as_of', sa.Date(), nullable=False),
        sa.Column('source_code', sa.String(), nullable=False, server_default='SRC-010'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_fx_rates_owner_id', 'capital_fx_rates', ['owner_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_capital_fx_rates_owner_id', table_name='capital_fx_rates')
    op.drop_table('capital_fx_rates')
