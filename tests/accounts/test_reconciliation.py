"""Reconciliation tests (stage 4, step 7, S2.3): statement vs recorded value,
a mismatch stays visible until an explicit resolution by version choice;
`statement` applies the expected value as a new correction version (history
preserved), `current` keeps the recorded one. No automatic resolution."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.errors import (
    CONFIRMATION_REQUIRED,
    INVALID_AMOUNT,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import ReconciliationResolution, ReconciliationStatus
from vectorx.accounts.service import AccountsService
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


@pytest.fixture
def position(service: AccountsService):
    account = service.create_account(
        owner_id=None, organization="Банк", kind="brokerage", name="ИИС", currency="RUB"
    )
    return service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000A0", unit="piece", quantity="10",
        price="100", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )


def test_check_match_closes_immediately(service, position):
    item = service.check_position(
        position_id=position.position.id, owner_scope=None, expected="10",
        note="выписка за январь",
    )
    assert item.status == ReconciliationStatus.MATCH
    assert item.expected == Decimal(10)
    assert item.actual == Decimal(10)
    listed = service.list_reconciliations(position.position.account_id, owner_scope=None)
    assert [r.id for r in listed] == [item.id]


def test_mismatch_stays_visible_until_resolved(service, position):
    item = service.check_position(
        position_id=position.position.id, owner_scope=None, expected="12"
    )
    assert item.status == ReconciliationStatus.MISMATCH
    assert item.resolution is None
    # позиция не изменилась — автоматического разрешения нет
    views = service.list_positions(position.position.account_id, owner_scope=None)
    assert views[0].current.quantity == Decimal(10)


def test_resolve_requires_confirmation(service, position):
    item = service.check_position(
        position_id=position.position.id, owner_scope=None, expected="12"
    )
    with pytest.raises(AccountsError) as excinfo:
        service.resolve_reconciliation(
            item.id, owner_scope=None, resolution="statement", confirmed=False
        )
    assert excinfo.value.reason == CONFIRMATION_REQUIRED


def test_resolve_statement_applies_correction_version(service, position):
    item = service.check_position(
        position_id=position.position.id, owner_scope=None, expected="12"
    )
    resolved = service.resolve_reconciliation(
        item.id, owner_scope=None, resolution="statement", confirmed=True
    )
    assert resolved.status == ReconciliationStatus.RESOLVED
    assert resolved.resolution == ReconciliationResolution.STATEMENT
    assert resolved.resolved_at == NOW

    history = service.position_history(position.position.id, owner_scope=None)
    assert [v.version for v in history] == [2, 1]
    assert history[0].quantity == Decimal(12)
    assert history[0].price == Decimal(100)  # ценовые метаданные сохранены
    assert f"reconciliation #{item.id}" in history[0].note
    # повторный resolve — запись уже resolved, побочных эффектов нет
    again = service.resolve_reconciliation(
        item.id, owner_scope=None, resolution="statement", confirmed=True
    )
    assert again.status == ReconciliationStatus.RESOLVED
    assert len(service.position_history(position.position.id, owner_scope=None)) == 2


def test_resolve_current_keeps_recorded_value(service, position):
    item = service.check_position(
        position_id=position.position.id, owner_scope=None, expected="12"
    )
    resolved = service.resolve_reconciliation(
        item.id, owner_scope=None, resolution="current", confirmed=True
    )
    assert resolved.resolution == ReconciliationResolution.CURRENT
    views = service.list_positions(position.position.account_id, owner_scope=None)
    assert views[0].current.quantity == Decimal(10)
    assert len(service.position_history(position.position.id, owner_scope=None)) == 1


def test_check_validation_and_not_found(service, position):
    with pytest.raises(AccountsError) as excinfo:
        service.check_position(
            position_id=position.position.id, owner_scope=None, expected="0"
        )
    assert excinfo.value.reason == INVALID_AMOUNT
    with pytest.raises(AccountsNotFoundError):
        service.check_position(position_id=99999, owner_scope=None, expected="1")
    with pytest.raises(AccountsNotFoundError):
        service.resolve_reconciliation(
            99999, owner_scope=None, resolution="current", confirmed=True
        )


def test_reconciliation_owner_isolation(service, clean_postgres_engine):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("rec-a@example.com", "password123")
    user_b = identity.register("rec-b@example.com", "password123")
    account = service.create_account(
        owner_id=user_a.id, organization="Банк", kind="cash", name="Мой", currency="RUB"
    )
    view = service.add_position(
        account_id=account.id, owner_scope=user_a.id, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="100",
    )
    item = service.check_position(
        position_id=view.position.id, owner_scope=user_a.id, expected="50"
    )
    with pytest.raises(AccountsNotFoundError):
        service.list_reconciliations(account.id, owner_scope=user_b.id)
    with pytest.raises(AccountsNotFoundError):
        service.resolve_reconciliation(
            item.id, owner_scope=user_b.id, resolution="statement", confirmed=True
        )
