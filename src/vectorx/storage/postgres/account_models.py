"""SQLAlchemy ORM models for the capital-accounts contour (stage 4).

Quantities and prices are `numeric(38, 18)` (ADR-NEXT-04,
`docs/stage-2/01-data-model.md`); binary float is never used. Position
values are append-versioned (`version`/`supersedes_id`) — a correction
never rewrites history. `owner_id` follows the stage-1 convention: nullable
with `ON DELETE SET NULL` for legacy rows.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vectorx.storage.postgres.catalog_models import DepositTermsRow  # noqa: F401
from vectorx.storage.postgres.models import Base

QUANTITY = Numeric(38, 18)


class CapitalAccountRow(Base):
    __tablename__ = "capital_accounts"
    __table_args__ = (Index("ix_capital_accounts_owner_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    organization: Mapped[str] = mapped_column(String, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CapitalPositionRow(Base):
    __tablename__ = "capital_positions"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "asset_kind", "asset_ref", "unit",
            name="uq_capital_positions_identity",
        ),
        Index("ix_capital_positions_account_id", "account_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    asset_kind: Mapped[str] = mapped_column(String, nullable=False)
    asset_ref: Mapped[str] = mapped_column(String, nullable=False)
    unit: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalPositionVersionRow(Base):
    __tablename__ = "capital_position_versions"
    __table_args__ = (
        UniqueConstraint("position_id", "version", name="uq_capital_position_versions_version"),
        Index("ix_capital_position_versions_position_id", "position_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position_id: Mapped[int] = mapped_column(
        ForeignKey("capital_positions.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    supersedes_id: Mapped[int | None] = mapped_column(
        ForeignKey("capital_position_versions.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    price: Mapped[Decimal | None] = mapped_column(QUANTITY, nullable=True)
    price_currency: Mapped[str | None] = mapped_column(String, nullable=True)
    price_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_code: Mapped[str] = mapped_column(String, nullable=False, default="SRC-010")
    status: Mapped[str] = mapped_column(String, nullable=False, default="confirmed")
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    import_id: Mapped[int | None] = mapped_column(
        ForeignKey("capital_imports.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalDepositRecordRow(Base):
    """Savings-pilot metadata of one capital position.

    The amount is intentionally absent: ``capital_position_versions.quantity``
    remains the single source for dashboard valuation. The request uniqueness
    is scoped to the owner (legacy/dev rows use owner 0 in the expression).
    """

    __tablename__ = "capital_deposit_records"
    __table_args__ = (
        UniqueConstraint("position_id", name="uq_capital_deposit_records_position"),
        Index("ix_capital_deposit_records_owner_id", "owner_id"),
        Index("ix_capital_deposit_records_status", "status"),
        Index(
            "uq_capital_deposit_records_request",
            text("COALESCE(owner_id, 0)"),
            "request_key",
            unique=True,
            postgresql_where=text("request_key IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    position_id: Mapped[int] = mapped_column(
        ForeignKey("capital_positions.id", ondelete="CASCADE"), nullable=False
    )
    request_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deposit_terms_id: Mapped[int | None] = mapped_column(
        ForeignKey("deposit_terms.id", ondelete="SET NULL"), nullable=True
    )
    product_name: Mapped[str] = mapped_column(String, nullable=False, default="")
    opening_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    maturity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    closed_reason: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalDepositRecordVersionRow(Base):
    __tablename__ = "capital_deposit_record_versions"
    __table_args__ = (
        UniqueConstraint(
            "deposit_id", "version", name="uq_capital_deposit_record_versions_version"
        ),
        Index("ix_capital_deposit_record_versions_deposit_id", "deposit_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deposit_id: Mapped[int] = mapped_column(
        ForeignKey("capital_deposit_records.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    supersedes_id: Mapped[int | None] = mapped_column(
        ForeignKey("capital_deposit_record_versions.id", ondelete="SET NULL"), nullable=True
    )
    deposit_terms_id: Mapped[int | None] = mapped_column(
        ForeignKey("deposit_terms.id", ondelete="SET NULL"), nullable=True
    )
    product_name: Mapped[str] = mapped_column(String, nullable=False, default="")
    opening_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    maturity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    closed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalImportRow(Base):
    __tablename__ = "capital_imports"
    __table_args__ = (Index("ix_capital_imports_owner_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String, nullable=False)
    format: Mapped[str] = mapped_column(String, nullable=False, default="csv")
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    mapping: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="preview")
    report: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CapitalImportItemRow(Base):
    __tablename__ = "capital_import_rows"
    __table_args__ = (Index("ix_capital_import_rows_import_id", "import_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    import_id: Mapped[int] = mapped_column(
        ForeignKey("capital_imports.id", ondelete="CASCADE"), nullable=False
    )
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False, default="")
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    position_id: Mapped[int | None] = mapped_column(
        ForeignKey("capital_positions.id", ondelete="SET NULL"), nullable=True
    )


class CapitalFxRateRow(Base):
    __tablename__ = "capital_fx_rates"
    __table_args__ = (Index("ix_capital_fx_rates_owner_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    base_currency: Mapped[str] = mapped_column(String, nullable=False)
    quote_currency: Mapped[str] = mapped_column(String, nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(38, 12), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    source_code: Mapped[str] = mapped_column(String, nullable=False, default="SRC-010")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalFlowRow(Base):
    __tablename__ = "capital_flows"
    __table_args__ = (Index("ix_capital_flows_account_id", "account_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(38, 8), nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    transfer_id: Mapped[int | None] = mapped_column(
        ForeignKey("capital_transfers.id", ondelete="SET NULL"), nullable=True
    )
    source_code: Mapped[str] = mapped_column(String, nullable=False, default="SRC-010")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CapitalTransferRow(Base):
    __tablename__ = "capital_transfers"
    __table_args__ = (
        UniqueConstraint("outflow_id", name="uq_capital_transfers_outflow"),
        UniqueConstraint("inflow_id", name="uq_capital_transfers_inflow"),
        Index("ix_capital_transfers_owner_id", "owner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    outflow_id: Mapped[int] = mapped_column(
        ForeignKey("capital_flows.id", ondelete="CASCADE"), nullable=False
    )
    inflow_id: Mapped[int] = mapped_column(
        ForeignKey("capital_flows.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CapitalConnectionRow(Base):
    __tablename__ = "capital_connections"
    __table_args__ = (
        Index("ix_capital_connections_owner_id", "owner_id"),
        Index("ix_capital_connections_account_id", "account_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    encrypted_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CapitalReconciliationRow(Base):
    __tablename__ = "capital_reconciliations"
    __table_args__ = (Index("ix_capital_reconciliations_account_id", "account_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )
    position_id: Mapped[int] = mapped_column(
        ForeignKey("capital_positions.id", ondelete="CASCADE"), nullable=False
    )
    expected: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    actual: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    resolution: Mapped[str | None] = mapped_column(String, nullable=True)
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    source_code: Mapped[str] = mapped_column(String, nullable=False, default="SRC-010")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
