"""add capital flows and transfers (stage 4, step 4)

Денежные потоки счетов (`capital_flows`) и явные связки переводов между
собственными счетами (`capital_transfers`): связанный активным переводом
поток — внутренний и не считается доходом/расходом капитала (исключение
двойного учёта, S2.3). Отмена перевода не удаляет запись (append-only).

Revision ID: d5a03c8e91b7
Revises: c4e91b2d07f3
Create Date: 2026-12-05 07:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd5a03c8e91b7'
down_revision: str | Sequence[str] | None = 'c4e91b2d07f3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_flows',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('amount', sa.Numeric(38, 8), nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('occurred_on', sa.Date(), nullable=False),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('transfer_id', sa.Integer(), nullable=True),
        sa.Column('source_code', sa.String(), nullable=False, server_default='SRC-010'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_flows_account_id', 'capital_flows', ['account_id'])
    op.create_table(
        'capital_transfers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('outflow_id', sa.Integer(), nullable=False),
        sa.Column('inflow_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='active'),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['outflow_id'], ['capital_flows.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['inflow_id'], ['capital_flows.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('outflow_id', name='uq_capital_transfers_outflow'),
        sa.UniqueConstraint('inflow_id', name='uq_capital_transfers_inflow'),
    )
    op.create_index('ix_capital_transfers_owner_id', 'capital_transfers', ['owner_id'])
    op.create_foreign_key(
        'fk_capital_flows_transfer_id',
        'capital_flows',
        'capital_transfers',
        ['transfer_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'fk_capital_flows_transfer_id', 'capital_flows', type_='foreignkey'
    )
    op.drop_index('ix_capital_transfers_owner_id', table_name='capital_transfers')
    op.drop_table('capital_transfers')
    op.drop_index('ix_capital_flows_account_id', table_name='capital_flows')
    op.drop_table('capital_flows')
