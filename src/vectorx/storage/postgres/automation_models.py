"""SQLAlchemy ORM models for sandbox automation (stage 7)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vectorx.storage.postgres.models import Base


class AutomationConfigRow(Base):
    """One explicitly enabled sandbox automation configuration."""

    __tablename__ = "automation_configs"
    __table_args__ = (Index("ix_automation_configs_owner_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    account_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    strategy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version: Mapped[int] = mapped_column(Integer, nullable=False)
    strategy_spec: Mapped[dict] = mapped_column(JSONB, nullable=False)
    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("research_market_data_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    allowed_symbols: Mapped[list] = mapped_column(JSONB, nullable=False)
    order_quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    max_order_notional: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    daily_notional_limit: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    gross_exposure_limit: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    daily_order_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    max_data_age_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutomationOrderRow(Base):
    """One idempotent sandbox command and its adapter state."""

    __tablename__ = "automation_orders"
    __table_args__ = (
        UniqueConstraint("config_id", "idempotency_key", name="uq_automation_orders_idempotency"),
        Index("ix_automation_orders_config_id", "config_id"),
        Index("ix_automation_orders_owner_id", "owner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("automation_configs.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    signal_id: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    notional: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    external_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    filled_quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18), nullable=False)
    average_price: Mapped[Decimal | None] = mapped_column(Numeric(38, 18), nullable=True)
    signal: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutomationEventRow(Base):
    """Append-only journal of every automation decision and state transition."""

    __tablename__ = "automation_events"
    __table_args__ = (
        Index("ix_automation_events_config_id", "config_id"),
        Index("ix_automation_events_order_id", "order_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("automation_configs.id", ondelete="CASCADE"), nullable=False
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("automation_orders.id", ondelete="CASCADE"), nullable=True
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AutomationGlobalStopRow(Base):
    """Operator-level stop for all sandbox commands."""

    __tablename__ = "automation_global_stops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
