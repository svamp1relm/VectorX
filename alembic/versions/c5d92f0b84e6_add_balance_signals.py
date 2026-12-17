"""add balance signals (stage 5, step 4)

Сигналы отклонений (S3.2): `balance_signals` — append-only ревизии сигналов.
Ключ дедупликации (config, version, class, as_of) + revision: повторная
обработка того же снимка — no-op, изменение входов помечает прежнюю ревизию
`recalculated` без стирания. Сигнал не создаёт сделку и не инициирует
операции.

Revision ID: c5d92f0b84e6
Revises: b4c21e9a73f5
Create Date: 2026-12-06 00:20:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c5d92f0b84e6'
down_revision: str | Sequence[str] | None = 'b4c21e9a73f5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'balance_signals',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('config_id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('class_name', sa.String(), nullable=False),
        sa.Column('as_of', sa.Date(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='open'),
        sa.Column('detail', postgresql.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['config_id'], ['balance_configs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['version_id'], ['balance_config_versions.id'], ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'config_id',
            'version_id',
            'class_name',
            'as_of',
            'revision',
            name='uq_balance_signals_dedup',
        ),
    )
    op.create_index('ix_balance_signals_config_id', 'balance_signals', ['config_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_balance_signals_config_id', table_name='balance_signals')
    op.drop_table('balance_signals')
