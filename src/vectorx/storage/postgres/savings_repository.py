"""PostgreSQL adapter for savings-pilot in-app notifications."""

from datetime import date, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vectorx.savings.notifications import (
    DEPOSIT_CHANGED,
    NOTIFICATION_DISABLED,
    WINDOW_ENDED,
    SavingsNotification,
    SavingsNotificationPreference,
    SavingsNotificationStatus,
    SavingsNotificationWriteResult,
)
from vectorx.storage.postgres.savings_models import (
    SavingsNotificationPreferenceRow,
    SavingsNotificationRow,
)

_VALID_REASONS = {DEPOSIT_CHANGED, NOTIFICATION_DISABLED, WINDOW_ENDED}


def _owned(row_owner_id: int | None, scope_owner_id: int | None) -> bool:
    return scope_owner_id is None or row_owner_id == scope_owner_id


def _notification_from_row(row: SavingsNotificationRow) -> SavingsNotification:
    return SavingsNotification(
        id=row.id,
        owner_id=row.owner_id,
        deposit_id=row.deposit_id,
        maturity_date=row.maturity_date,
        status=SavingsNotificationStatus(row.status),
        reason=row.reason,
        created_at=row.created_at,
        read_at=row.read_at,
        deactivated_at=row.deactivated_at,
    )


def _preference_from_row(
    row: SavingsNotificationPreferenceRow,
) -> SavingsNotificationPreference:
    return SavingsNotificationPreference(
        owner_id=row.owner_id,
        enabled=row.enabled,
        updated_at=row.updated_at,
    )


class PostgresSavingsNotificationRepository:
    def __init__(self, engine) -> None:
        self._engine = engine

    def get_notification_preference(
        self, owner_id: int | None
    ) -> SavingsNotificationPreference:
        with Session(self._engine) as session:
            row = self._preference_row(session, owner_id)
            if row is None:
                return SavingsNotificationPreference(
                    owner_id=owner_id, enabled=False, updated_at=None
                )
            return _preference_from_row(row)

    def set_notification_preference(
        self, owner_id: int | None, *, enabled: bool, now: datetime
    ) -> SavingsNotificationPreference:
        with Session(self._engine) as session:
            row = self._preference_row(session, owner_id)
            if row is None:
                row = SavingsNotificationPreferenceRow(
                    owner_id=owner_id,
                    enabled=enabled,
                    updated_at=now,
                )
                session.add(row)
            else:
                row.enabled = enabled
                row.updated_at = now
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                row = self._preference_row(session, owner_id)
                if row is None:  # pragma: no cover - only the owner index can conflict
                    raise
                row.enabled = enabled
                row.updated_at = now
                session.commit()
            assert row is not None
            return _preference_from_row(row)

    def list_notification_preferences(
        self,
    ) -> tuple[SavingsNotificationPreference, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(SavingsNotificationPreferenceRow).order_by(
                    SavingsNotificationPreferenceRow.id
                )
            ).all()
            return tuple(_preference_from_row(row) for row in rows)

    def insert_notification(
        self,
        *,
        owner_id: int | None,
        deposit_id: int,
        maturity_date: date,
        now: datetime,
    ) -> SavingsNotificationWriteResult:
        with Session(self._engine) as session:
            existing = self._notification_row(
                session, owner_id=owner_id, deposit_id=deposit_id, maturity_date=maturity_date
            )
            if existing is not None:
                return SavingsNotificationWriteResult(
                    notification=_notification_from_row(existing), created=False
                )
            row = SavingsNotificationRow(
                owner_id=owner_id,
                deposit_id=deposit_id,
                maturity_date=maturity_date,
                status=SavingsNotificationStatus.ACTIVE.value,
                reason="",
                created_at=now,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = self._notification_row(
                    session,
                    owner_id=owner_id,
                    deposit_id=deposit_id,
                    maturity_date=maturity_date,
                )
                if existing is None:  # pragma: no cover - only the term index can conflict
                    raise
                return SavingsNotificationWriteResult(
                    notification=_notification_from_row(existing), created=False
                )
            return SavingsNotificationWriteResult(
                notification=_notification_from_row(row), created=True
            )

    def list_notifications(
        self, *, owner_scope: int | None, include_history: bool
    ) -> tuple[SavingsNotification, ...]:
        query = select(SavingsNotificationRow).order_by(SavingsNotificationRow.id)
        if not include_history:
            query = query.where(
                SavingsNotificationRow.status == SavingsNotificationStatus.ACTIVE.value
            )
        with Session(self._engine) as session:
            rows = session.scalars(query).all()
            return tuple(
                _notification_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def get_notification(
        self, notification_id: int, *, owner_scope: int | None
    ) -> SavingsNotification | None:
        with Session(self._engine) as session:
            row = session.get(SavingsNotificationRow, notification_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _notification_from_row(row)

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None, now: datetime
    ) -> SavingsNotification | None:
        with Session(self._engine) as session:
            row = session.get(SavingsNotificationRow, notification_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            if row.status == SavingsNotificationStatus.ACTIVE.value:
                row.status = SavingsNotificationStatus.READ.value
                row.read_at = now
                session.commit()
            return _notification_from_row(row)

    def deactivate_notification(
        self,
        notification_id: int,
        *,
        owner_scope: int | None,
        reason: str,
        now: datetime,
    ) -> SavingsNotification | None:
        if reason not in _VALID_REASONS:
            raise ValueError(f"unknown notification deactivation reason: {reason}")
        with Session(self._engine) as session:
            row = session.get(SavingsNotificationRow, notification_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            if row.status == SavingsNotificationStatus.ACTIVE.value:
                row.status = SavingsNotificationStatus.INACTIVE.value
                row.reason = reason
                row.deactivated_at = now
                session.commit()
            return _notification_from_row(row)

    def deactivate_owner_notifications(
        self, owner_id: int | None, *, reason: str, now: datetime
    ) -> int:
        if reason not in _VALID_REASONS:
            raise ValueError(f"unknown notification deactivation reason: {reason}")
        with Session(self._engine) as session:
            result = session.execute(
                update(SavingsNotificationRow)
                .where(
                    SavingsNotificationRow.owner_id.is_(None)
                    if owner_id is None
                    else SavingsNotificationRow.owner_id == owner_id,
                    SavingsNotificationRow.status == SavingsNotificationStatus.ACTIVE.value,
                )
                .values(
                    status=SavingsNotificationStatus.INACTIVE.value,
                    reason=reason,
                    deactivated_at=now,
                )
            )
            session.commit()
            return int(result.rowcount or 0)

    def reactivate_owner_notifications(self, owner_id: int | None) -> int:
        """Bring back only events hidden by the user's own off switch.

        Rows deactivated because the deposit changed or left the window must
        stay inactive until a new scheduler pass validates the current state.
        """
        with Session(self._engine) as session:
            owner_condition = (
                SavingsNotificationRow.owner_id.is_(None)
                if owner_id is None
                else SavingsNotificationRow.owner_id == owner_id
            )
            rows = session.scalars(
                select(SavingsNotificationRow).where(
                    owner_condition,
                    SavingsNotificationRow.status
                    == SavingsNotificationStatus.INACTIVE.value,
                    SavingsNotificationRow.reason == NOTIFICATION_DISABLED,
                )
            ).all()
            for row in rows:
                row.status = SavingsNotificationStatus.ACTIVE.value
                row.reason = ""
                row.deactivated_at = None
                row.read_at = None
            session.commit()
            return len(rows)

    def _preference_row(
        self, session: Session, owner_id: int | None
    ) -> SavingsNotificationPreferenceRow | None:
        condition = (
            SavingsNotificationPreferenceRow.owner_id.is_(None)
            if owner_id is None
            else SavingsNotificationPreferenceRow.owner_id == owner_id
        )
        return session.scalar(
            select(SavingsNotificationPreferenceRow).where(condition)
        )

    def _notification_row(
        self,
        session: Session,
        *,
        owner_id: int | None,
        deposit_id: int,
        maturity_date: date,
    ) -> SavingsNotificationRow | None:
        owner_condition = (
            SavingsNotificationRow.owner_id.is_(None)
            if owner_id is None
            else SavingsNotificationRow.owner_id == owner_id
        )
        return session.scalar(
            select(SavingsNotificationRow).where(
                owner_condition,
                SavingsNotificationRow.deposit_id == deposit_id,
                SavingsNotificationRow.maturity_date == maturity_date,
            )
        )
