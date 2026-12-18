"""SQLAlchemy ORM models for savings-pilot notifications."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from vectorx.storage.postgres.models import Base


class SavingsNotificationPreferenceRow(Base):
    """One in-app reminder switch per pilot participant (or local demo)."""

    __tablename__ = "savings_notification_prefs"
    __table_args__ = (
        Index(
            "uq_savings_notification_prefs_owner",
            text("COALESCE(owner_id, 0)"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SavingsNotificationRow(Base):
    """A deduplicated maturity reminder.

    The expression index makes `COALESCE(owner_id, 0)` part of the unique key;
    a local anonymous row and authenticated participant rows cannot duplicate.
    """

    __tablename__ = "savings_notifications"
    __table_args__ = (
        Index(
            "uq_savings_notifications_term",
            text("COALESCE(owner_id, 0)"),
            "deposit_id",
            "maturity_date",
            unique=True,
        ),
        Index("ix_savings_notifications_owner_id", "owner_id"),
        Index("ix_savings_notifications_deposit_id", "deposit_id"),
        Index("ix_savings_notifications_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deposit_id: Mapped[int] = mapped_column(
        ForeignKey("capital_deposit_records.id", ondelete="CASCADE"), nullable=False
    )
    maturity_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    reason: Mapped[str] = mapped_column(String, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
