"""Accounts service + PostgreSQL repository integration tests (stage 4,
step 1) on an ephemeral cluster: manual entry validation, versioned
corrections, drafts, archiving with confirmation and owner isolation."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.errors import (
    ACCOUNT_ARCHIVED,
    CONFIRMATION_REQUIRED,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    INVALID_AMOUNT,
    INVALID_CURRENCY,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import AccountStatus, EntryStatus
from vectorx.accounts.service import AccountsService
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


def _account(service: AccountsService, owner_id: int | None = None, name: str = "Основной"):
    return service.create_account(
        owner_id=owner_id,
        organization="Банк",
        kind="cash",
        name=name,
        currency="rub",
    )


def test_create_account_normalizes_currency_and_lists(service):
    account = _account(service)
    assert account.currency == "RUB"
    assert account.status == AccountStatus.ACTIVE
    listed = service.list_accounts(owner_scope=None)
    assert [a.id for a in listed] == [account.id]


def test_duplicate_account_rejected_unless_explicit(service):
    _account(service)
    with pytest.raises(AccountsError) as excinfo:
        _account(service)
    assert excinfo.value.reason == DUPLICATE_VALUE
    explicit = service.create_account(
        owner_id=None,
        organization="Банк",
        kind="cash",
        name="Основной",
        currency="RUB",
        allow_duplicate=True,
    )
    assert explicit.id is not None
    assert len(service.list_accounts(owner_scope=None)) == 2


def test_invalid_currency_rejected(service):
    with pytest.raises(AccountsError) as excinfo:
        service.create_account(
            owner_id=None, organization="", kind="cash", name="X", currency="RU"
        )
    assert excinfo.value.reason == INVALID_CURRENCY


def test_unknown_kind_rejected(service):
    with pytest.raises(AccountsError) as excinfo:
        service.create_account(
            owner_id=None, organization="", kind="vault", name="X", currency="RUB"
        )
    assert excinfo.value.reason == FIELD_REQUIRED


def test_add_position_and_correction_keep_history(service):
    account = _account(service)
    view = service.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="RUB",
        unit="currency",
        quantity="100000",
        status="confirmed",
    )
    assert view.current.version == 1
    assert view.current.quantity == Decimal(100000)

    corrected = service.correct_position(
        position_id=view.position.id,
        owner_scope=None,
        quantity="95000.50",
        note="сверка с выпиской",
    )
    assert corrected.version == 2
    assert corrected.supersedes_id == view.current.id

    history = service.position_history(view.position.id, owner_scope=None)
    assert [v.version for v in history] == [2, 1]
    assert history[1].quantity == Decimal(100000)

    current = service.list_positions(account.id, owner_scope=None)
    assert len(current) == 1
    assert current[0].current.quantity == Decimal("95000.5")


def test_duplicate_position_identity_rejected(service):
    account = _account(service)
    service.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="RUB",
        unit="currency",
        quantity="100",
    )
    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id,
            owner_scope=None,
            asset_kind="currency",
            asset_ref="RUB",
            unit="currency",
            quantity="200",
        )
    assert excinfo.value.reason == DUPLICATE_VALUE


def test_invalid_quantity_and_price_rules(service):
    account = _account(service)
    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id, owner_scope=None, asset_kind="currency",
            asset_ref="RUB", unit="currency", quantity="-5",
        )
    assert excinfo.value.reason == INVALID_AMOUNT
    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id, owner_scope=None, asset_kind="currency",
            asset_ref="RUB", unit="currency", quantity="abc",
        )
    assert excinfo.value.reason == INVALID_AMOUNT
    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id, owner_scope=None, asset_kind="security",
            asset_ref="RU000A0", unit="piece", quantity="10", price="99.5",
        )
    assert excinfo.value.reason == FIELD_REQUIRED
    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id, owner_scope=None, asset_kind="security",
            asset_ref="RU000A0", unit="piece", quantity="10",
            price_currency="RUB", price_as_of=date(2026, 1, 15),
        )
    assert excinfo.value.reason == FIELD_REQUIRED


def test_price_roundtrip(service):
    account = _account(service)
    view = service.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="metal",
        asset_ref="XAU",
        unit="gram",
        quantity="12.5",
        price="8500.123",
        price_currency="rub",
        price_as_of=date(2026, 1, 15),
    )
    current = view.current
    assert current.price == Decimal("8500.123")
    assert current.price_currency == "RUB"
    assert current.price_as_of == date(2026, 1, 15)


def test_draft_is_stored_with_draft_status(service):
    account = _account(service)
    view = service.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="unsupported",
        asset_ref="artifact",
        unit="piece",
        quantity="1",
        status="draft",
    )
    assert view.current.status == EntryStatus.DRAFT


def test_archive_requires_confirmation_and_blocks_writes(service):
    account = _account(service)
    with pytest.raises(AccountsError) as excinfo:
        service.archive_account(account.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED

    archived = service.archive_account(account.id, owner_scope=None, confirmed=True)
    assert archived.status == AccountStatus.ARCHIVED
    assert archived.archived_at == NOW
    assert service.list_accounts(owner_scope=None) == ()
    assert len(service.list_accounts(owner_scope=None, include_archived=True)) == 1

    with pytest.raises(AccountsError) as excinfo:
        service.add_position(
            account_id=account.id, owner_scope=None, asset_kind="currency",
            asset_ref="RUB", unit="currency", quantity="10",
        )
    assert excinfo.value.reason == ACCOUNT_ARCHIVED


def test_owner_isolation(service, clean_postgres_engine):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("owner-a@example.com", "password123")
    user_b = identity.register("owner-b@example.com", "password123")
    own = _account(service, owner_id=user_a.id, name="A")
    _account(service, owner_id=user_b.id, name="B")

    visible = service.list_accounts(owner_scope=user_a.id)
    assert [a.name for a in visible] == ["A"]
    with pytest.raises(AccountsNotFoundError):
        service.get_account(own.id, owner_scope=user_b.id)
    with pytest.raises(AccountsNotFoundError):
        service.add_position(
            account_id=own.id, owner_scope=user_b.id, asset_kind="currency",
            asset_ref="RUB", unit="currency", quantity="1",
        )

    position = service.add_position(
        account_id=own.id, owner_scope=user_a.id, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="1",
    )
    with pytest.raises(AccountsNotFoundError):
        service.position_history(position.position.id, owner_scope=user_b.id)
