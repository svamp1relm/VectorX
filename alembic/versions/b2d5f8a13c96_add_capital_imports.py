"""add capital import sessions (stage 4, step 2)

Сессии импорта выписок (`capital_imports`) и их строки (`capital_import_rows`);
у версий позиций появляется `import_id` — provenance импортированного значения.
Идемпотентность импорта — по `(owner_id, account_id, content_hash)` на уровне
домена; повторное применение не создаёт дубликатов (S2.2).

Revision ID: b2d5f8a13c96
Revises: a1c4e7b92d05
Create Date: 2026-12-05 05:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b2d5f8a13c96'
down_revision: str | Sequence[str] | None = 'a1c4e7b92d05'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'capital_imports',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('filename', sa.String(), nullable=False),
        sa.Column('format', sa.String(), nullable=False, server_default='csv'),
        sa.Column('content_hash', sa.String(), nullable=False),
        sa.Column('mapping', postgresql.JSONB(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='preview'),
        sa.Column('report', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['account_id'], ['capital_accounts.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_imports_owner_id', 'capital_imports', ['owner_id'])
    op.create_table(
        'capital_import_rows',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('import_id', sa.Integer(), nullable=False),
        sa.Column('row_no', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('reason', sa.String(), nullable=False, server_default=''),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('position_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['import_id'], ['capital_imports.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['position_id'], ['capital_positions.id'], ondelete='SET NULL'
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_capital_import_rows_import_id', 'capital_import_rows', ['import_id'])
    op.add_column(
        'capital_position_versions',
        sa.Column('import_id', sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        'fk_capital_position_versions_import_id',
        'capital_position_versions',
        'capital_imports',
        ['import_id'],
        ['id'],
        ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'fk_capital_position_versions_import_id', 'capital_position_versions', type_='foreignkey'
    )
    op.drop_column('capital_position_versions', 'import_id')
    op.drop_index('ix_capital_import_rows_import_id', table_name='capital_import_rows')
    op.drop_table('capital_import_rows')
    op.drop_index('ix_capital_imports_owner_id', table_name='capital_imports')
    op.drop_table('capital_imports')
