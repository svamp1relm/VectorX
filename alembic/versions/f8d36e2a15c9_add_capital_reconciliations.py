"""add capital reconciliations (stage 4, step 7)

Сверка остатков (S2.3): `capital_reconciliations` фиксирует сравнение
ожидаемого (выписка/подтверждённое значение) и записанного остатка позиции.
Расхождение остаётся видимым (`mismatch`), пока пользователь явно не выберет
версию-истину (`statement`/`current`); автоматического разрешения нет,
записи append-only.

Revision ID: f8d36e2a15c9
Revises: e7c25f1b94d8
Create Date: 2026-12-06 04:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f8d36e2a15c9'
down_revision: str | Sequence[str] | None = 'e7c25f1b94d8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUANTITY = sa.Numeric(38, 18)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_reconciliations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('position_id', sa.Integer(), nullable=False),
        sa.Column('expected', QUANTITY, nullable=False),
        sa.Column('actual', QUANTITY, nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('resolution', sa.String(), nullable=True),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('source_code', sa.String(), nullable=False, server_default='SRC-010'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['position_id'], ['capital_positions.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_capital_reconciliations_account_id', 'capital_reconciliations', ['account_id']
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        'ix_capital_reconciliations_account_id', table_name='capital_reconciliations'
    )
    op.drop_table('capital_reconciliations')
