"""Recorded savings deposits: idempotency, history, lifecycle and valuation."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from vectorx.accounts.errors import (
    CONFIRMATION_REQUIRED,
    IDEMPOTENCY_CONFLICT,
    INVALID_PERIOD,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import AccountKind, AccountStatus, SavingsDepositStatus
from vectorx.accounts.service import AccountsService
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


def _payload(**overrides):
    values = {
        "request_key": "savings-key-001",
        "organization": "Bank A",
        "product_name": "Срочный вклад",
        "amount": "100000.50",
        "maturity_date": date(2026, 6, 20),
        "opening_date": date(2025, 12, 20),
    }
    return {**values, **overrides}


def test_create_is_idempotent_and_uses_position_as_amount_source(service):
    first = service.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    repeated = service.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())

    assert repeated.deposit.id == first.deposit.id
    assert first.account.kind == AccountKind.DEPOSIT
    assert first.position.asset_kind.value == "deposit"
    assert first.current.quantity == Decimal("100000.5")
    assert first.current.price == Decimal(1)
    assert first.current.price_currency == "RUB"
    assert first.deposit.maturity_date == date(2026, 6, 20)

    second = service.add_savings_deposit(
        owner_id=None,
        owner_scope=None,
        **_payload(
            request_key="savings-key-002",
            maturity_date=date(2026, 5, 20),
        ),
    )
    listed = service.list_savings_deposits(owner_scope=None)
    assert [view.deposit.id for view in listed] == [second.deposit.id, first.deposit.id]
    assert [view.account.organization for view in listed] == ["Bank A", "Bank A"]

    dashboard = service.capital_dashboard(owner_scope=None)
    assert dashboard.total == Decimal(200001)
    assert dashboard.complete is True


def test_same_request_key_with_another_payload_is_rejected(service):
    service.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    with pytest.raises(AccountsError) as excinfo:
        service.add_savings_deposit(
            owner_id=None, owner_scope=None, **_payload(amount="200000")
        )
    assert excinfo.value.reason == IDEMPOTENCY_CONFLICT


def test_invalid_amount_and_period_are_domain_errors(service):
    with pytest.raises(AccountsError) as excinfo:
        service.add_savings_deposit(
            owner_id=None, owner_scope=None, **_payload(amount="-1")
        )
    assert excinfo.value.reason == "INVALID_AMOUNT"
    with pytest.raises(AccountsError) as excinfo:
        service.add_savings_deposit(
            owner_id=None,
            owner_scope=None,
            **_payload(maturity_date=date(2025, 12, 20)),
        )
    assert excinfo.value.reason == INVALID_PERIOD


def test_correction_and_close_preserve_history_and_current_valuation(service):
    view = service.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    corrected = service.correct_savings_deposit(
        view.deposit.id,
        owner_scope=None,
        organization="Bank A",
        product_name="Срочный вклад",
        amount="95000",
        maturity_date=date(2026, 7, 20),
        note="исправление по договору",
    )
    assert corrected.current.quantity == Decimal(95000)
    assert corrected.current.version == 2
    assert corrected.deposit.maturity_date == date(2026, 7, 20)
    assert [version.version for version in service.savings_deposit_history(view.deposit.id, owner_scope=None)] == [2, 1]
    assert [version.version for version in service.position_history(view.position.id, owner_scope=None)] == [2, 1]

    with pytest.raises(AccountsError) as excinfo:
        service.close_savings_deposit(view.deposit.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED

    closed = service.close_savings_deposit(
        view.deposit.id,
        owner_scope=None,
        confirmed=True,
        closed_on=date(2026, 1, 19),
        reason="деньги сняты",
    )
    assert closed.deposit.status == SavingsDepositStatus.CLOSED
    assert closed.account.status == AccountStatus.ARCHIVED
    assert service.list_savings_deposits(owner_scope=None) == ()
    assert service.capital_dashboard(owner_scope=None).total is None
    closed_list = service.list_savings_deposits(owner_scope=None, include_closed=True)
    assert [item.deposit.status for item in closed_list] == [SavingsDepositStatus.CLOSED]


def test_extension_replaces_old_deposit_in_one_transaction(service):
    old = service.add_savings_deposit(owner_id=None, owner_scope=None, **_payload())
    result = service.extend_savings_deposit(
        old.deposit.id,
        owner_id=None,
        owner_scope=None,
        request_key="savings-key-renewal",
        organization="Bank B",
        product_name="Новое продление",
        amount="110000",
        maturity_date=date(2027, 1, 20),
        confirmed=True,
    )
    assert result.old.deposit.status == SavingsDepositStatus.EXTENDED
    assert result.old.account.status == AccountStatus.ARCHIVED
    assert result.new.view.deposit.status == SavingsDepositStatus.ACTIVE
    assert result.new.view.current.quantity == Decimal(110000)
    assert [view.deposit.id for view in service.list_savings_deposits(owner_scope=None)] == [
        result.new.view.deposit.id
    ]
    assert service.capital_dashboard(owner_scope=None).total == Decimal(110000)

    repeated = service.extend_savings_deposit(
        old.deposit.id,
        owner_id=None,
        owner_scope=None,
        request_key="savings-key-renewal",
        organization="Bank B",
        product_name="Новое продление",
        amount="110000",
        maturity_date=date(2027, 1, 20),
        confirmed=True,
    )
    assert repeated.new.view.deposit.id == result.new.view.deposit.id
    assert repeated.new.created is False
    assert len(service.list_savings_deposits(owner_scope=None)) == 1


def test_owner_isolation_and_passing_date_do_not_change_status(service, clean_postgres_engine):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    owner = identity.register("savings-owner@example.com", "password123")
    other = identity.register("savings-other@example.com", "password123")
    own = service.add_savings_deposit(owner_id=owner.id, owner_scope=owner.id, **_payload())

    assert [view.deposit.id for view in service.list_savings_deposits(owner_scope=other.id)] == []
    with pytest.raises(AccountsNotFoundError):
        service.get_savings_deposit(own.deposit.id, owner_scope=other.id)

    later = AccountsService(
        PostgresAccountsRepository(clean_postgres_engine),
        now=lambda: datetime(2026, 7, 1, tzinfo=UTC),
    )
    view = later.get_savings_deposit(own.deposit.id, owner_scope=owner.id)
    assert view.deposit.status == SavingsDepositStatus.ACTIVE
    assert view.current.quantity == Decimal("100000.5")


def test_legacy_deposit_without_maturity_can_be_supplemented(
    service, clean_postgres_engine
):
    account = service.create_account(
        owner_id=None,
        organization="Legacy Bank",
        kind="deposit",
        name="Старый вклад",
        currency="RUB",
    )
    position = service.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="deposit",
        asset_ref="legacy-deposit",
        unit="RUB",
        quantity="70000",
        price="1",
        price_currency="RUB",
        price_as_of=date(2025, 1, 1),
    )
    with clean_postgres_engine.begin() as connection:
        deposit_id = connection.execute(
            text(
                """
                INSERT INTO capital_deposit_records
                    (owner_id, account_id, position_id, product_name, status,
                     closed_reason, created_at, updated_at)
                VALUES (NULL, :account_id, :position_id, 'Старый вклад', 'active',
                        '', :created_at, :created_at)
                RETURNING id
                """
            ),
            {
                "account_id": account.id,
                "position_id": position.position.id,
                "created_at": NOW,
            },
        ).scalar_one()
        connection.execute(
            text(
                """
                INSERT INTO capital_deposit_record_versions
                    (deposit_id, version, product_name, status, reason, created_at)
                VALUES (:deposit_id, 1, 'Старый вклад', 'active',
                        'legacy deposit without maturity date', :created_at)
                """
            ),
            {"deposit_id": deposit_id, "created_at": NOW},
        )

    legacy = service.list_savings_deposits(owner_scope=None)[0]
    assert legacy.deposit.maturity_date is None
    corrected = service.correct_savings_deposit(
        deposit_id,
        owner_scope=None,
        organization="Legacy Bank",
        product_name="Старый вклад",
        amount="70000",
        opening_date=date(2025, 1, 10),
        maturity_date=date(2026, 1, 10),
    )
    assert corrected.deposit.maturity_date == date(2026, 1, 10)
    assert corrected.current.quantity == Decimal(70000)
    assert [version.version for version in service.savings_deposit_history(deposit_id, owner_scope=None)] == [2, 1]
