"""add capital connections (stage 4, step 6)

Read-only подключения к провайдерам данных (S2.4): `capital_connections`
хранит только Fernet-шифротекст токена (D-106), сырые токены не хранятся.
Отзыв (`revoked`) останавливает обновления и затирает шифротекст, запись
сохраняется. Также регистрируется источник `SRC-013` (данные из read-only
подключения) — provenance синхронизированных версий позиций.

Revision ID: e7c25f1b94d8
Revises: d5a03c8e91b7
Create Date: 2026-12-05 10:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = 'e7c25f1b94d8'
down_revision: str | Sequence[str] | None = 'd5a03c8e91b7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_connections',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('provider', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='active'),
        sa.Column('encrypted_token', sa.Text(), nullable=True),
        sa.Column('scopes', JSONB, nullable=False, server_default='[]'),
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_connections_owner_id', 'capital_connections', ['owner_id'])
    op.create_index('ix_capital_connections_account_id', 'capital_connections', ['account_id'])
    op.execute(
        "INSERT INTO data_sources (code, name, created_at) "
        "SELECT 'SRC-013', 'Read-only подключение к брокеру/банку (этап 4)', now() "
        "WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE code = 'SRC-013')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM data_sources WHERE code = 'SRC-013'")
    op.drop_index('ix_capital_connections_account_id', table_name='capital_connections')
    op.drop_index('ix_capital_connections_owner_id', table_name='capital_connections')
    op.drop_table('capital_connections')
