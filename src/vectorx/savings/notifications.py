"""In-app maturity reminders for the savings pilot.

The reminder window is evaluated in the pilot timezone on the backend. A
notification is keyed by owner, deposit and current maturity date, so repeated
scheduler runs (or a restarted process) do not create duplicates.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Protocol

from vectorx.accounts.models import SavingsDepositStatus, SavingsDepositView
from vectorx.catalog.models import utc_now
from vectorx.savings.comparison import PILOT_TIMEZONE
from vectorx.savings.errors import SavingsNotFoundError

NOTIFICATION_WINDOW_DAYS = 7
NOTIFICATION_DISABLED = "NOTIFICATION_DISABLED"
DEPOSIT_CHANGED = "DEPOSIT_CHANGED"
WINDOW_ENDED = "WINDOW_ENDED"


class SavingsNotificationStatus(str, Enum):
    """`read` and `inactive` preserve history without showing the event again."""

    ACTIVE = "active"
    READ = "read"
    INACTIVE = "inactive"


@dataclass(frozen=True, slots=True)
class SavingsNotificationPreference:
    owner_id: int | None
    enabled: bool
    updated_at: datetime | None


@dataclass(frozen=True, slots=True)
class SavingsNotification:
    id: int
    owner_id: int | None
    deposit_id: int
    maturity_date: date
    status: SavingsNotificationStatus
    reason: str
    created_at: datetime
    read_at: datetime | None
    deactivated_at: datetime | None


@dataclass(frozen=True, slots=True)
class SavingsNotificationWriteResult:
    notification: SavingsNotification
    created: bool


@dataclass(frozen=True, slots=True)
class SavingsNotificationView:
    notification: SavingsNotification
    deposit: SavingsDepositView


class SavingsNotificationRepository(Protocol):
    def get_notification_preference(
        self, owner_id: int | None
    ) -> SavingsNotificationPreference: ...

    def set_notification_preference(
        self, owner_id: int | None, *, enabled: bool, now: datetime
    ) -> SavingsNotificationPreference: ...

    def list_notification_preferences(
        self,
    ) -> tuple[SavingsNotificationPreference, ...]: ...

    def insert_notification(
        self,
        *,
        owner_id: int | None,
        deposit_id: int,
        maturity_date: date,
        now: datetime,
    ) -> SavingsNotificationWriteResult: ...

    def list_notifications(
        self, *, owner_scope: int | None, include_history: bool
    ) -> tuple[SavingsNotification, ...]: ...

    def get_notification(
        self, notification_id: int, *, owner_scope: int | None
    ) -> SavingsNotification | None: ...

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None, now: datetime
    ) -> SavingsNotification | None: ...

    def deactivate_notification(
        self,
        notification_id: int,
        *,
        owner_scope: int | None,
        reason: str,
        now: datetime,
    ) -> SavingsNotification | None: ...

    def deactivate_owner_notifications(
        self, owner_id: int | None, *, reason: str, now: datetime
    ) -> int: ...

    def reactivate_owner_notifications(self, owner_id: int | None) -> int: ...


class SavingsDepositReader(Protocol):
    def list_savings_deposits(
        self, *, owner_scope: int | None, include_closed: bool
    ) -> tuple[SavingsDepositView, ...]: ...

    def get_savings_deposit(
        self, deposit_id: int, *, owner_scope: int | None
    ) -> SavingsDepositView | None: ...


class SavingsNotificationService:
    def __init__(
        self,
        repository: SavingsNotificationRepository,
        deposits: SavingsDepositReader,
        *,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repository = repository
        self._deposits = deposits
        self._now = now

    def notification_preference(
        self, owner_id: int | None
    ) -> SavingsNotificationPreference:
        return self._repository.get_notification_preference(owner_id)

    def set_notification_preference(
        self, owner_id: int | None, *, enabled: bool
    ) -> SavingsNotificationPreference:
        preference = self._repository.set_notification_preference(
            owner_id, enabled=enabled, now=self._now()
        )
        if enabled:
            self._repository.reactivate_owner_notifications(owner_id)
        else:
            self._repository.deactivate_owner_notifications(
                owner_id, reason=NOTIFICATION_DISABLED, now=self._now()
            )
        return preference

    def evaluate_all(self) -> dict:
        """One scheduler pass over all pilot participants.

        Existing rows are never reactivated. A corrected maturity creates a
        different unique key and therefore a new event, while the old event is
        deactivated.
        """
        return self._evaluate(owner_scope=None, owner_id=None)

    def evaluate_owner(self, owner_id: int | None) -> dict:
        """Evaluate one owner immediately after a preference or deposit change.

        The daily scheduler remains the fallback for dates that enter the
        window later, but a participant should not have to wait until the next
        scheduler pass after explicitly enabling reminders or recording a
        deposit that is already inside the window.
        """
        if owner_id is None:
            return self.evaluate_all()
        return self._evaluate(owner_scope=owner_id, owner_id=owner_id)

    def _evaluate(self, *, owner_scope: int | None, owner_id: int | None) -> dict:
        now = self._now()
        today = now.astimezone(PILOT_TIMEZONE).date()
        if owner_id is None:
            preferences = self._repository.list_notification_preferences()
            enabled_owners = {
                preference.owner_id
                for preference in preferences
                if preference.enabled
            }
        else:
            preference = self._repository.get_notification_preference(owner_id)
            enabled_owners = {owner_id} if preference.enabled else set()
        deposits = self._deposits.list_savings_deposits(
            owner_scope=owner_scope, include_closed=True
        )
        deposit_by_id = {view.deposit.id: view for view in deposits}

        deactivated = 0
        for event in self._repository.list_notifications(
            owner_scope=owner_scope, include_history=False
        ):
            reason = self._invalid_active_reason(
                event, deposit_by_id.get(event.deposit_id), enabled_owners, today
            )
            if reason is not None:
                updated = self._repository.deactivate_notification(
                    event.id, owner_scope=None, reason=reason, now=now
                )
                if updated is not None:
                    deactivated += 1

        created = 0
        for view in deposits:
            deposit = view.deposit
            if (
                deposit.owner_id not in enabled_owners
                or deposit.status != SavingsDepositStatus.ACTIVE
                or deposit.maturity_date is None
                or not _in_window(deposit.maturity_date, today)
            ):
                continue
            result = self._repository.insert_notification(
                owner_id=deposit.owner_id,
                deposit_id=deposit.id,
                maturity_date=deposit.maturity_date,
                now=now,
            )
            created += int(result.created)

        return {
            "today": today.isoformat(),
            "notifications_created": created,
            "notifications_deactivated": deactivated,
        }

    def list_notifications(
        self, *, owner_scope: int | None, include_history: bool = False
    ) -> tuple[SavingsNotificationView, ...]:
        now = self._now()
        today = now.astimezone(PILOT_TIMEZONE).date()
        views: list[SavingsNotificationView] = []
        for event in self._repository.list_notifications(
            owner_scope=owner_scope, include_history=include_history
        ):
            deposit = self._deposits.get_savings_deposit(
                event.deposit_id, owner_scope=owner_scope
            )
            if deposit is None:
                continue
            if event.status == SavingsNotificationStatus.ACTIVE:
                preference = self._repository.get_notification_preference(
                    event.owner_id
                )
                enabled_owners = {event.owner_id} if preference.enabled else set()
                reason = self._invalid_active_reason(
                    event, deposit, enabled_owners, today
                )
                if reason is not None:
                    self._repository.deactivate_notification(
                        event.id, owner_scope=owner_scope, reason=reason, now=now
                    )
                    continue
            views.append(SavingsNotificationView(notification=event, deposit=deposit))
        return tuple(views)

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None
    ) -> SavingsNotificationView:
        event = self._repository.get_notification(notification_id, owner_scope=owner_scope)
        if event is None:
            raise SavingsNotFoundError(f"savings notification {notification_id} not found")
        updated = self._repository.mark_notification_read(
            notification_id, owner_scope=owner_scope, now=self._now()
        )
        event = updated or event
        deposit = self._deposits.get_savings_deposit(
            event.deposit_id, owner_scope=owner_scope
        )
        if deposit is None:  # pragma: no cover - protected by the FK
            raise SavingsNotFoundError(f"savings deposit {event.deposit_id} not found")
        return SavingsNotificationView(notification=event, deposit=deposit)

    def invalidate_deposit(self, deposit_id: int, *, owner_scope: int | None) -> int:
        """Hide active events immediately after a correction or lifecycle change.

        The next scheduler pass remains the authoritative re-evaluation, so this
        method only makes stale rows inactive and never creates a new event.
        """
        current = self._deposits.get_savings_deposit(deposit_id, owner_scope=owner_scope)
        if current is None:
            return 0
        now = self._now()
        deactivated = 0
        for event in self._repository.list_notifications(
            owner_scope=owner_scope, include_history=True
        ):
            if event.deposit_id != deposit_id:
                continue
            if event.status != SavingsNotificationStatus.ACTIVE:
                continue
            if (
                current.deposit.status != SavingsDepositStatus.ACTIVE
                or event.maturity_date != current.deposit.maturity_date
            ):
                updated = self._repository.deactivate_notification(
                    event.id,
                    owner_scope=owner_scope,
                    reason=DEPOSIT_CHANGED,
                    now=now,
                )
                if updated is not None:
                    deactivated += 1
        return deactivated

    def _invalid_active_reason(
        self,
        event: SavingsNotification,
        deposit: SavingsDepositView | None,
        enabled_owners: set[int | None],
        today: date,
    ) -> str | None:
        if deposit is None or deposit.deposit.owner_id != event.owner_id:
            return DEPOSIT_CHANGED
        if event.owner_id not in enabled_owners:
            return NOTIFICATION_DISABLED
        if deposit.deposit.status != SavingsDepositStatus.ACTIVE:
            return DEPOSIT_CHANGED
        if event.maturity_date != deposit.deposit.maturity_date:
            return DEPOSIT_CHANGED
        if not _in_window(event.maturity_date, today):
            return WINDOW_ENDED
        return None


def _in_window(maturity_date: date, today: date) -> bool:
    return today <= maturity_date <= today + timedelta(days=NOTIFICATION_WINDOW_DAYS)
