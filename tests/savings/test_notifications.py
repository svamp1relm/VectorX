"""Savings-pilot maturity reminders: window, idempotency and lifecycle."""

from datetime import UTC, date, datetime

import pytest

from vectorx.accounts.service import AccountsService
from vectorx.identity.service import IdentityService
from vectorx.savings.notifications import (
    DEPOSIT_CHANGED,
    NOTIFICATION_DISABLED,
    SavingsNotificationService,
    SavingsNotificationStatus,
)
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository
from vectorx.storage.postgres.savings_repository import (
    PostgresSavingsNotificationRepository,
)

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def accounts(clean_postgres_engine) -> AccountsService:
    return AccountsService(
        PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW
    )


@pytest.fixture
def service(clean_postgres_engine, accounts) -> SavingsNotificationService:
    return SavingsNotificationService(
        PostgresSavingsNotificationRepository(clean_postgres_engine),
        PostgresAccountsRepository(clean_postgres_engine),
        now=lambda: NOW,
    )


def _payload(**overrides):
    values = {
        "request_key": "notification-key-001",
        "organization": "Bank A",
        "product_name": "Срочный вклад",
        "amount": "100000",
        "opening_date": date(2025, 12, 20),
        "maturity_date": date(2026, 1, 25),
    }
    return {**values, **overrides}


def test_reminder_is_created_once_and_reading_preserves_history(service, accounts):
    owner = accounts.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    assert service.notification_preference(None).enabled is False
    service.set_notification_preference(None, enabled=True)

    first = service.evaluate_all()
    second = service.evaluate_all()
    assert first["notifications_created"] == 1
    assert second["notifications_created"] == 0

    active = service.list_notifications(owner_scope=None)
    assert len(active) == 1
    assert active[0].notification.deposit_id == owner.deposit.id
    assert active[0].notification.maturity_date == date(2026, 1, 25)
    assert active[0].notification.status == SavingsNotificationStatus.ACTIVE

    read = service.mark_notification_read(active[0].notification.id, owner_scope=None)
    assert read.notification.status == SavingsNotificationStatus.READ
    assert read.notification.read_at == NOW
    assert service.list_notifications(owner_scope=None) == ()
    history = service.list_notifications(owner_scope=None, include_history=True)
    assert [item.notification.status for item in history] == [
        SavingsNotificationStatus.READ
    ]


def test_disabled_preference_and_closed_deposit_generate_no_active_events(
    service, accounts
):
    deposit = accounts.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    service.set_notification_preference(None, enabled=True)
    assert service.evaluate_all()["notifications_created"] == 1

    service.set_notification_preference(None, enabled=False)
    assert service.list_notifications(owner_scope=None) == ()
    history = service.list_notifications(owner_scope=None, include_history=True)
    assert history[0].notification.reason == NOTIFICATION_DISABLED
    assert history[0].notification.status == SavingsNotificationStatus.INACTIVE
    assert service.evaluate_all()["notifications_created"] == 0

    service.set_notification_preference(None, enabled=True)
    closed = accounts.close_savings_deposit(
        deposit.deposit.id,
        owner_scope=None,
        confirmed=True,
        closed_on=date(2026, 1, 20),
        reason="деньги сняты",
    )
    assert closed.deposit.status.value == "closed"
    assert service.evaluate_all()["notifications_created"] == 0
    assert service.list_notifications(owner_scope=None) == ()


def test_corrected_maturity_changes_key_and_deactivates_old_event(service, accounts):
    deposit = accounts.add_savings_deposit(
        owner_id=None,
        owner_scope=None,
        **_payload(maturity_date=date(2026, 1, 25)),
    )
    service.set_notification_preference(None, enabled=True)
    service.evaluate_all()

    corrected = accounts.correct_savings_deposit(
        deposit.deposit.id,
        owner_scope=None,
        organization="Bank A",
        product_name="Срочный вклад",
        amount="100000",
        maturity_date=date(2026, 1, 27),
        note="исправление даты",
    )
    service.invalidate_deposit(corrected.deposit.id, owner_scope=None)
    result = service.evaluate_all()

    assert result["notifications_created"] == 1
    active = service.list_notifications(owner_scope=None)
    assert [item.notification.maturity_date for item in active] == [date(2026, 1, 27)]
    history = service.list_notifications(owner_scope=None, include_history=True)
    assert [item.notification.status for item in history] == [
        SavingsNotificationStatus.INACTIVE,
        SavingsNotificationStatus.ACTIVE,
    ]
    assert history[0].notification.reason == DEPOSIT_CHANGED


def test_window_is_evaluated_in_pilot_timezone_and_is_owner_scoped(
    clean_postgres_engine, service, accounts
):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    owner = identity.register("notify-owner@example.com", "password123")
    other = identity.register("notify-other@example.com", "password123")
    # 12:00 UTC is already 15:00 on 2026-01-20 in Europe/Moscow.
    late = accounts.add_savings_deposit(
        owner_id=owner.id,
        owner_scope=owner.id,
        **_payload(
            request_key="notification-key-late", maturity_date=date(2026, 1, 27)
        ),
    )
    accounts.add_savings_deposit(
        owner_id=owner.id,
        owner_scope=owner.id,
        **_payload(
            request_key="notification-key-overdue", maturity_date=date(2026, 1, 19)
        ),
    )
    accounts.add_savings_deposit(
        owner_id=other.id,
        owner_scope=other.id,
        **_payload(
            request_key="notification-key-other", maturity_date=date(2026, 1, 25)
        ),
    )
    service.set_notification_preference(owner.id, enabled=True)

    result = service.evaluate_all()
    assert result["today"] == "2026-01-20"
    assert result["notifications_created"] == 1
    assert [
        item.notification.deposit_id
        for item in service.list_notifications(owner_scope=owner.id)
    ] == [late.deposit.id]
    assert service.list_notifications(owner_scope=other.id) == ()


def test_evaluate_owner_refreshes_only_that_owner(clean_postgres_engine, service, accounts):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    owner = identity.register("refresh-owner@example.com", "password123")
    other = identity.register("refresh-other@example.com", "password123")
    mine = accounts.add_savings_deposit(
        owner_id=owner.id,
        owner_scope=owner.id,
        **_payload(
            request_key="notification-key-refresh-owner",
            maturity_date=date(2026, 1, 23),
        ),
    )
    accounts.add_savings_deposit(
        owner_id=other.id,
        owner_scope=other.id,
        **_payload(
            request_key="notification-key-refresh-other",
            maturity_date=date(2026, 1, 23),
        ),
    )
    service.set_notification_preference(owner.id, enabled=True)
    service.set_notification_preference(other.id, enabled=True)

    result = service.evaluate_owner(owner.id)

    assert result["notifications_created"] == 1
    assert [
        item.notification.deposit_id
        for item in service.list_notifications(owner_scope=owner.id)
    ] == [mine.deposit.id]
    assert service.list_notifications(owner_scope=other.id) == ()


def test_reenabling_restores_only_the_user_disabled_event(service, accounts):
    deposit = accounts.add_savings_deposit(
        owner_id=None,
        owner_scope=None,
        **_payload(maturity_date=date(2026, 1, 23)),
    )
    service.set_notification_preference(None, enabled=True)
    assert service.evaluate_all()["notifications_created"] == 1

    service.set_notification_preference(None, enabled=False)
    assert service.list_notifications(owner_scope=None) == ()

    service.set_notification_preference(None, enabled=True)
    active = service.list_notifications(owner_scope=None)
    assert [item.notification.deposit_id for item in active] == [deposit.deposit.id]

    service.mark_notification_read(active[0].notification.id, owner_scope=None)
    service.set_notification_preference(None, enabled=False)
    service.set_notification_preference(None, enabled=True)
    assert service.list_notifications(owner_scope=None) == ()
