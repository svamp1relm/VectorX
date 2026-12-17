"""add balance configs (stage 5, step 1)

Целевой баланс (S3.1): `balance_configs` — стабильная идентичность
конфигурации; `balance_config_versions` — append-only версии правил (новая
редакция не переписывает историю, активна одна версия); `balance_targets` —
целевые доли и допустимые отклонения по классам; `balance_scope_accounts` —
охват счетов; `balance_classifications` — явный маппинг позиций в классы.

Revision ID: a9e3b7c41f08
Revises: f8d36e2a15c9
Create Date: 2026-12-06 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a9e3b7c41f08'
down_revision: str | Sequence[str] | None = 'f8d36e2a15c9'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SHARE = sa.Numeric(38, 18)
MONEY = sa.Numeric(38, 8)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'balance_configs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('note', sa.String(), nullable=False, server_default=''),
        sa.Column('status', sa.String(), nullable=False, server_default='open'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_balance_configs_owner_id', 'balance_configs', ['owner_id'])

    op.create_table(
        'balance_config_versions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('config_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('supersedes_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(), nullable=False, server_default='draft'),
        sa.Column('review_horizon_days', sa.Integer(), nullable=True),
        sa.Column('constraint_codes', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('expense_limit', MONEY, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['config_id'], ['balance_configs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['supersedes_id'], ['balance_config_versions.id'], ondelete='SET NULL'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('config_id', 'version', name='uq_balance_config_versions_version'),
    )
    op.create_index(
        'ix_balance_config_versions_config_id', 'balance_config_versions', ['config_id']
    )

    op.create_table(
        'balance_targets',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('class_name', sa.String(), nullable=False),
        sa.Column('target_share', SHARE, nullable=False),
        sa.Column('tolerance_pp', SHARE, nullable=False),
        sa.ForeignKeyConstraint(
            ['version_id'], ['balance_config_versions.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('version_id', 'class_name', name='uq_balance_targets_class'),
    )
    op.create_index('ix_balance_targets_version_id', 'balance_targets', ['version_id'])

    op.create_table(
        'balance_scope_accounts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('config_id', sa.Integer(), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['config_id'], ['balance_configs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('config_id', 'account_id', name='uq_balance_scope_account'),
    )
    op.create_index(
        'ix_balance_scope_accounts_config_id', 'balance_scope_accounts', ['config_id']
    )

    op.create_table(
        'balance_classifications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('config_id', sa.Integer(), nullable=False),
        sa.Column('position_id', sa.Integer(), nullable=False),
        sa.Column('class_name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['config_id'], ['balance_configs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['position_id'], ['capital_positions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'config_id', 'position_id', name='uq_balance_classifications_position'
        ),
    )
    op.create_index(
        'ix_balance_classifications_config_id', 'balance_classifications', ['config_id']
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_balance_classifications_config_id', table_name='balance_classifications')
    op.drop_table('balance_classifications')
    op.drop_index('ix_balance_scope_accounts_config_id', table_name='balance_scope_accounts')
    op.drop_table('balance_scope_accounts')
    op.drop_index('ix_balance_targets_version_id', table_name='balance_targets')
    op.drop_table('balance_targets')
    op.drop_index('ix_balance_config_versions_config_id', table_name='balance_config_versions')
    op.drop_table('balance_config_versions')
    op.drop_index('ix_balance_configs_owner_id', table_name='balance_configs')
    op.drop_table('balance_configs')
