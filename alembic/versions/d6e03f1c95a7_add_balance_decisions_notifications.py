"""add balance signal decisions and in-app notifications (stage 5, step 5)

Решения по сигналам и локальные in-app уведомления (S3.2, REG-10 v1):
`balance_signal_decisions` — append-only история явных решений пользователя
по конкретной ревизии сигнала; `balance_notifications` — локальные сообщения
с дедупликацией по (kind, signal_id); `balance_notification_prefs` —
переключатели типов уведомлений, отписка не удаляет историю. Внешние каналы
не реализуются (C-003 — отдельное согласие).

Revision ID: d6e03f1c95a7
Revises: c5d92f0b84e6
Create Date: 2026-12-06 00:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd6e03f1c95a7'
down_revision: str | Sequence[str] | None = 'c5d92f0b84e6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'balance_signal_decisions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('signal_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('decision', sa.String(), nullable=False),
        sa.Column('comment', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['signal_id'], ['balance_signals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_balance_signal_decisions_signal_id', 'balance_signal_decisions', ['signal_id']
    )

    op.create_table(
        'balance_notifications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('signal_id', sa.Integer(), nullable=False),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['signal_id'], ['balance_signals.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', 'signal_id', name='uq_balance_notifications_signal'),
    )
    op.create_index(
        'ix_balance_notifications_owner_id', 'balance_notifications', ['owner_id']
    )

    op.create_table(
        'balance_notification_prefs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('enabled_kinds', postgresql.JSONB(), nullable=False, server_default='[]'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', name='uq_balance_notification_prefs_owner'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('balance_notification_prefs')
    op.drop_index('ix_balance_notifications_owner_id', table_name='balance_notifications')
    op.drop_table('balance_notifications')
    op.drop_index(
        'ix_balance_signal_decisions_signal_id', table_name='balance_signal_decisions'
    )
    op.drop_table('balance_signal_decisions')
