"""add balance plans (stage 5, step 3)

What-if варианты ребалансировки (S3.3): `balance_plans` — сохранённые
сценарные записи с явными операциями, подтверждёнными входами и результатом
расчёта (JSON, decimal строками по ADR-NEXT-04). История append-only;
сохранение плана не создаёт ордер и не меняет учёт.

Revision ID: b4c21e9a73f5
Revises: a9e3b7c41f08
Create Date: 2026-12-06 00:10:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b4c21e9a73f5'
down_revision: str | Sequence[str] | None = 'a9e3b7c41f08'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'balance_plans',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('config_id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('as_of', sa.Date(), nullable=False),
        sa.Column('target_currency', sa.String(), nullable=False),
        sa.Column('operations', postgresql.JSONB(), nullable=False),
        sa.Column('inputs', postgresql.JSONB(), nullable=False),
        sa.Column('result', postgresql.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['config_id'], ['balance_configs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['version_id'], ['balance_config_versions.id'], ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_balance_plans_config_id', 'balance_plans', ['config_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_balance_plans_config_id', table_name='balance_plans')
    op.drop_table('balance_plans')
