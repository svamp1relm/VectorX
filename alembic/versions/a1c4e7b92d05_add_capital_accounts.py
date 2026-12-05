"""add capital accounts tables (stage 4, step 1)

Контур учёта капитала: пользовательские счета (`capital_accounts`), позиции
(`capital_positions`) и версионированные значения позиций
(`capital_position_versions`). Числовые поля — `numeric(38, 18)` по контракту
ADR-NEXT-04; исправление значения создаёт новую версию и не переписывает
историю (S2.1). `owner_id` — по конвенции этапа 1 (nullable, SET NULL).

Revision ID: a1c4e7b92d05
Revises: e8b2f14c7a09
Create Date: 2026-12-05 04:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1c4e7b92d05'
down_revision: str | Sequence[str] | None = 'e8b2f14c7a09'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUANTITY = sa.Numeric(38, 18)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_accounts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('organization', sa.String(), nullable=False, server_default=''),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='active'),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_accounts_owner_id', 'capital_accounts', ['owner_id'])
    op.create_table(
        'capital_positions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('asset_kind', sa.String(), nullable=False),
        sa.Column('asset_ref', sa.String(), nullable=False),
        sa.Column('unit', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'account_id', 'asset_kind', 'asset_ref', 'unit',
            name='uq_capital_positions_identity',
        ),
    )
    op.create_index('ix_capital_positions_account_id', 'capital_positions', ['account_id'])
    op.create_table(
        'capital_position_versions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('position_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('supersedes_id', sa.Integer(), nullable=True),
        sa.Column('quantity', QUANTITY, nullable=False),
        sa.Column('price', QUANTITY, nullable=True),
        sa.Column('price_currency', sa.String(), nullable=True),
        sa.Column('price_as_of', sa.Date(), nullable=True),
        sa.Column('source_code', sa.String(), nullable=False, server_default='SRC-010'),
        sa.Column('status', sa.String(), nullable=False, server_default='confirmed'),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['position_id'], ['capital_positions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['supersedes_id'], ['capital_position_versions.id'], ondelete='SET NULL'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'position_id', 'version', name='uq_capital_position_versions_version'
        ),
    )
    op.create_index(
        'ix_capital_position_versions_position_id',
        'capital_position_versions',
        ['position_id'],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_capital_position_versions_position_id', table_name='capital_position_versions')
    op.drop_table('capital_position_versions')
    op.drop_index('ix_capital_positions_account_id', table_name='capital_positions')
    op.drop_table('capital_positions')
    op.drop_index('ix_capital_accounts_owner_id', table_name='capital_accounts')
    op.drop_table('capital_accounts')
