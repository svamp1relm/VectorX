"""SQLAlchemy ORM models for the target-balance contour (stage 5).

Shares and tolerances are `numeric(38, 18)`, money is `numeric(38, 8)`
(ADR-NEXT-04, `docs/stage-2/01-data-model.md`); binary float is never used.
Rule versions are append-versioned (`version`/`supersedes_id`) — a new
edition never rewrites history. `owner_id` follows the stage-1 convention:
nullable with `ON DELETE SET NULL` for legacy rows.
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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vectorx.storage.postgres.models import Base

SHARE = Numeric(38, 18)
MONEY = Numeric(38, 8)


class BalanceConfigRow(Base):
    __tablename__ = "balance_configs"
    __table_args__ = (Index("ix_balance_configs_owner_id", "owner_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str] = mapped_column(String, nullable=False, default="")
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BalanceConfigVersionRow(Base):
    __tablename__ = "balance_config_versions"
    __table_args__ = (
        UniqueConstraint("config_id", "version", name="uq_balance_config_versions_version"),
        Index("ix_balance_config_versions_config_id", "config_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("balance_configs.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    supersedes_id: Mapped[int | None] = mapped_column(
        ForeignKey("balance_config_versions.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft")
    review_horizon_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    constraint_codes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    expense_limit: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BalanceTargetRow(Base):
    __tablename__ = "balance_targets"
    __table_args__ = (
        UniqueConstraint("version_id", "class_name", name="uq_balance_targets_class"),
        Index("ix_balance_targets_version_id", "version_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("balance_config_versions.id", ondelete="CASCADE"), nullable=False
    )
    class_name: Mapped[str] = mapped_column(String, nullable=False)
    target_share: Mapped[Decimal] = mapped_column(SHARE, nullable=False)
    tolerance_pp: Mapped[Decimal] = mapped_column(SHARE, nullable=False)


class BalanceScopeAccountRow(Base):
    __tablename__ = "balance_scope_accounts"
    __table_args__ = (
        UniqueConstraint("config_id", "account_id", name="uq_balance_scope_account"),
        Index("ix_balance_scope_accounts_config_id", "config_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("balance_configs.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(
        ForeignKey("capital_accounts.id", ondelete="CASCADE"), nullable=False
    )


class BalanceClassificationRow(Base):
    __tablename__ = "balance_classifications"
    __table_args__ = (
        UniqueConstraint("config_id", "position_id", name="uq_balance_classifications_position"),
        Index("ix_balance_classifications_config_id", "config_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("balance_configs.id", ondelete="CASCADE"), nullable=False
    )
    position_id: Mapped[int] = mapped_column(
        ForeignKey("capital_positions.id", ondelete="CASCADE"), nullable=False
    )
    class_name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BalancePlanRow(Base):
    """A saved what-if scenario (S3.3): operations, confirmed inputs and the
    computed result as JSON payloads (decimals as strings, ADR-NEXT-04).
    Rows are append-only — a saved plan never changes the ledger."""

    __tablename__ = "balance_plans"
    __table_args__ = (Index("ix_balance_plans_config_id", "config_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("balance_configs.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[int] = mapped_column(
        ForeignKey("balance_config_versions.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    target_currency: Mapped[str] = mapped_column(String, nullable=False)
    operations: Mapped[list] = mapped_column(JSONB, nullable=False)
    inputs: Mapped[dict] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BalanceSignalRow(Base):
    """One deviation-signal revision (S3.2). The dedup key is (config,
    version, class, as_of) + revision; a recalculation marks the previous
    revision instead of erasing it. A signal never creates a trade."""

    __tablename__ = "balance_signals"
    __table_args__ = (
        UniqueConstraint(
            "config_id",
            "version_id",
            "class_name",
            "as_of",
            "revision",
            name="uq_balance_signals_dedup",
        ),
        Index("ix_balance_signals_config_id", "config_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(
        ForeignKey("balance_configs.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[int] = mapped_column(
        ForeignKey("balance_config_versions.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    class_name: Mapped[str] = mapped_column(String, nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BalanceSignalDecisionRow(Base):
    """One user decision on one signal revision (S3.2): append-only history,
    never a consent to future signals."""

    __tablename__ = "balance_signal_decisions"
    __table_args__ = (Index("ix_balance_signal_decisions_signal_id", "signal_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    signal_id: Mapped[int] = mapped_column(
        ForeignKey("balance_signals.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decision: Mapped[str] = mapped_column(String, nullable=False)
    comment: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BalanceNotificationRow(Base):
    """One local in-app message (REG-10 v1), deduplicated by
    (kind, signal_id): a retry never duplicates it."""

    __tablename__ = "balance_notifications"
    __table_args__ = (
        UniqueConstraint("kind", "signal_id", name="uq_balance_notifications_signal"),
        Index("ix_balance_notifications_owner_id", "owner_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String, nullable=False)
    signal_id: Mapped[int] = mapped_column(
        ForeignKey("balance_signals.id", ondelete="CASCADE"), nullable=False
    )
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BalanceNotificationPrefsRow(Base):
    """Per-owner in-app switches; a missing row means every kind enabled.
    Unsubscribing stops new messages without deleting history."""

    __tablename__ = "balance_notification_prefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    enabled_kinds: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
