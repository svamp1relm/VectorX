"""add catalog contour tables (stage 2)

Нормализованные модели инструментов и правил: реестр источников, документы,
снимки с provenance, значения полей, справочники (банки, брокеры,
инструменты, счета-заготовки), версионированные условия (вклады, ОФЗ,
металлы), котировки, налоговые/тарифные правила и календарь. Числовые поля —
`numeric` по контракту ADR-NEXT-04 (`docs/stage-2/01-data-model.md`).
`data_sources` заполняется из реестра `docs/stage-0/05-sources.md`;
`admission` остаётся NULL до фиксации прав источника (ADR-NEXT-08).

Revision ID: e8b2f14c7a09
Revises: c3e9d47a2b51
Create Date: 2026-12-05 03:00:00.000000

"""
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e8b2f14c7a09'
down_revision: str | Sequence[str] | None = 'c3e9d47a2b51'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(38, 8)
RATE = sa.Numeric(38, 18)

_SOURCES = (
    ('SRC-001', 'Минфин РФ — параметры ОФЗ'),
    ('SRC-002', 'Московская биржа — ISS (зарегистрированный gap, адаптер запрещён)'),
    ('SRC-003', 'Официальный банк — документы по вкладу'),
    ('SRC-004', 'Банк России — учётные цены на металлы (справочно)'),
    ('SRC-005', 'Официальный провайдер цифрового металла'),
    ('SRC-006', 'Росстат — цены и инфляция'),
    ('SRC-007', 'Банк России — ключевая ставка'),
    ('SRC-008', 'ФНС — налоговые разъяснения'),
    ('SRC-009', 'Банк России — 177-ФЗ и страховые разъяснения'),
    ('SRC-010', 'Пользователь — договор, выписка, ручной ввод'),
    ('SRC-011', 'CsvDataSource исследовательского ядра'),
    ('SRC-012', 'Официальный портал правовой информации'),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'data_sources',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('admission', postgresql.JSONB(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_table(
        'source_documents',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('source_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('url', sa.Text(), nullable=True),
        sa.Column('document_date', sa.Date(), nullable=True),
        sa.Column('document_version', sa.String(), nullable=True),
        sa.Column('content_hash', sa.String(), nullable=False),
        sa.Column('description', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source_id', 'owner_id', 'content_hash', name='uq_source_documents_hash'),
    )
    op.create_table(
        'snapshots',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('source_id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.Integer(), nullable=True),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('content_hash', sa.String(), nullable=False),
        sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='ok'),
        sa.Column('status_reason', sa.String(), nullable=False, server_default=''),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('normalization_version', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['source_id'], ['data_sources.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['document_id'], ['source_documents.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source_id', 'owner_id', 'content_hash', name='uq_snapshots_hash'),
    )
    op.create_index('ix_snapshots_source_id', 'snapshots', ['source_id'])
    op.create_table(
        'field_values',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('entity_kind', sa.String(), nullable=False),
        sa.Column('entity_ref', sa.String(), nullable=False),
        sa.Column('field_code', sa.String(), nullable=False),
        sa.Column('value_numeric', RATE, nullable=True),
        sa.Column('value_text', sa.Text(), nullable=True),
        sa.Column('value_date', sa.Date(), nullable=True),
        sa.Column('currency', sa.String(), nullable=True),
        sa.Column('status', sa.String(), nullable=False, server_default='ok'),
        sa.Column('status_reason', sa.String(), nullable=False, server_default=''),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_field_values_snapshot_id', 'field_values', ['snapshot_id'])
    op.create_table(
        'banks',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_table(
        'brokers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_table(
        'instruments',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('isin', sa.String(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('issuer', sa.String(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('isin'),
    )
    op.create_table(
        'accounts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('owner_id', 'kind', 'name', name='uq_accounts_owner_kind_name'),
    )
    op.create_table(
        'deposit_terms',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('bank_id', sa.Integer(), nullable=False),
        sa.Column('product_name', sa.String(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('annual_rate', RATE, nullable=True),
        sa.Column('year_basis', sa.Integer(), nullable=True),
        sa.Column('capitalization', postgresql.JSONB(), nullable=True),
        sa.Column('early_redemption_terms', postgresql.JSONB(), nullable=True),
        sa.Column('insurance_status', sa.String(), nullable=False, server_default='unknown'),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('supersedes_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['bank_id'], ['banks.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['supersedes_id'], ['deposit_terms.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_deposit_terms_owner_id', 'deposit_terms', ['owner_id'])
    op.create_table(
        'ofz_terms',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('instrument_id', sa.Integer(), nullable=False),
        sa.Column('face_value', MONEY, nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('issue_date', sa.Date(), nullable=False),
        sa.Column('maturity_date', sa.Date(), nullable=False),
        sa.Column('redemption_amount', MONEY, nullable=True),
        sa.Column('coupon_schedule', postgresql.JSONB(), nullable=False),
        sa.Column('amortization_schedule', postgresql.JSONB(), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('supersedes_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['supersedes_id'], ['ofz_terms.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'ofz_events',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('instrument_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('event_date', sa.Date(), nullable=False),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ofz_events_instrument_id', 'ofz_events', ['instrument_id'])
    op.create_table(
        'metal_terms',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('provider_name', sa.String(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('metal', sa.String(), nullable=False),
        sa.Column('unit', sa.String(), nullable=False),
        sa.Column('asset_form', sa.String(), nullable=False),
        sa.Column('ask', MONEY, nullable=True),
        sa.Column('bid', MONEY, nullable=True),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('supersedes_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['supersedes_id'], ['metal_terms.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_metal_terms_owner_id', 'metal_terms', ['owner_id'])
    op.create_table(
        'quotes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('instrument_id', sa.Integer(), nullable=True),
        sa.Column('metal', sa.String(), nullable=True),
        sa.Column('unit', sa.String(), nullable=True),
        sa.Column('price_kind', sa.String(), nullable=False),
        sa.Column('price', RATE, nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_quotes_instrument_id', 'quotes', ['instrument_id'])
    op.create_table(
        'tax_rules',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('jurisdiction', sa.String(), nullable=False),
        sa.Column('rule_version', sa.String(), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_tax_rules_kind_jurisdiction', 'tax_rules', ['kind', 'jurisdiction'])
    op.create_table(
        'tariff_rules',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('subject_kind', sa.String(), nullable=False),
        sa.Column('subject_ref', sa.String(), nullable=False),
        sa.Column('rule_version', sa.String(), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=True),
        sa.Column('payload', postgresql.JSONB(), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_tariff_rules_subject', 'tariff_rules', ['subject_kind', 'subject_ref'])
    op.create_table(
        'calendar_days',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('calendar_id', sa.String(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('kind', sa.String(), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['snapshot_id'], ['snapshots.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('calendar_id', 'day', 'snapshot_id', name='uq_calendar_days_day_snapshot'),
    )

    sources_table = sa.table(
        'data_sources',
        sa.column('code', sa.String),
        sa.column('name', sa.String),
        sa.column('created_at', sa.DateTime(timezone=True)),
    )
    seeded_at = datetime(2026, 12, 5, tzinfo=UTC)
    op.bulk_insert(
        sources_table,
        [{'code': code, 'name': name, 'created_at': seeded_at} for code, name in _SOURCES],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('calendar_days')
    op.drop_index('ix_tariff_rules_subject', table_name='tariff_rules')
    op.drop_table('tariff_rules')
    op.drop_index('ix_tax_rules_kind_jurisdiction', table_name='tax_rules')
    op.drop_table('tax_rules')
    op.drop_index('ix_quotes_instrument_id', table_name='quotes')
    op.drop_table('quotes')
    op.drop_index('ix_metal_terms_owner_id', table_name='metal_terms')
    op.drop_table('metal_terms')
    op.drop_index('ix_ofz_events_instrument_id', table_name='ofz_events')
    op.drop_table('ofz_events')
    op.drop_table('ofz_terms')
    op.drop_index('ix_deposit_terms_owner_id', table_name='deposit_terms')
    op.drop_table('deposit_terms')
    op.drop_table('accounts')
    op.drop_table('instruments')
    op.drop_table('brokers')
    op.drop_table('banks')
    op.drop_index('ix_field_values_snapshot_id', table_name='field_values')
    op.drop_table('field_values')
    op.drop_index('ix_snapshots_source_id', table_name='snapshots')
    op.drop_table('snapshots')
    op.drop_table('source_documents')
    op.drop_table('data_sources')
