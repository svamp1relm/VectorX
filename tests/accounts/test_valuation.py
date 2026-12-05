"""Valuation tests (stage 4, step 3): confirmed prices and FX rates only;
unknown price/rate excludes the position from the total with a machine
reason — never a zero. Drafts and unsupported assets are excluded."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.errors import (
    INVALID_AMOUNT,
    INVALID_CURRENCY,
    AccountsError,
)
from vectorx.accounts.service import AccountsService
from vectorx.accounts.valuation import ValuationStatus
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


@pytest.fixture
def account(service: AccountsService):
    return service.create_account(
        owner_id=None, organization="Банк", kind="brokerage", name="ИИС", currency="RUB"
    )


def test_same_currency_valuation_without_fx(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000A0", unit="piece", quantity="10",
        price="99.5", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    result = service.valuate_account(account.id, owner_scope=None)
    assert result.complete
    assert result.total == Decimal(995)
    item = result.positions[0]
    assert item.status == ValuationStatus.OK
    assert item.fx_rate is None


def test_fx_conversion_uses_confirmed_rate_with_provenance(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="100",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )
    service.add_fx_rate(
        owner_id=None, base_currency="USD", quote_currency="RUB",
        rate="90.5", as_of=date(2026, 1, 10),
    )
    result = service.valuate_account(account.id, owner_scope=None)
    assert result.complete
    assert result.total == Decimal(9050)
    item = result.positions[0]
    assert item.fx_rate == Decimal("90.5")
    assert item.fx_as_of == date(2026, 1, 10)
    assert item.fx_source == "SRC-010"


def test_missing_fx_rate_excludes_position_and_marks_incomplete(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="100",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )
    result = service.valuate_account(account.id, owner_scope=None)
    assert result.total is None
    assert not result.complete
    assert result.positions[0].status == ValuationStatus.FX_UNKNOWN
    assert result.positions[0].value_target is None


def test_future_rate_is_never_used_for_past_valuation(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="100",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )
    service.add_fx_rate(
        owner_id=None, base_currency="USD", quote_currency="RUB",
        rate="95", as_of=date(2026, 1, 19),
    )
    past = service.valuate_account(
        account.id, owner_scope=None, on_date=date(2026, 1, 18)
    )
    assert past.positions[0].status == ValuationStatus.FX_UNKNOWN
    current = service.valuate_account(
        account.id, owner_scope=None, on_date=date(2026, 1, 20)
    )
    assert current.positions[0].status == ValuationStatus.OK
    assert current.total == Decimal(9500)


def test_unknown_price_draft_and_unsupported_excluded(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000A0", unit="piece", quantity="10",
    )
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="5000", status="draft",
    )
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="unsupported",
        asset_ref="artifact", unit="piece", quantity="1",
    )
    result = service.valuate_account(account.id, owner_scope=None)
    statuses = {p.position.asset_ref: p.status for p in result.positions}
    assert statuses == {
        "RU000A0": ValuationStatus.PRICE_UNKNOWN,
        "RUB": ValuationStatus.DRAFT_EXCLUDED,
        "artifact": ValuationStatus.UNSUPPORTED,
    }
    assert result.total is None
    assert not result.complete


def test_fx_rate_validation(service):
    with pytest.raises(AccountsError) as excinfo:
        service.add_fx_rate(
            owner_id=None, base_currency="USD", quote_currency="USD",
            rate="1", as_of=date(2026, 1, 10),
        )
    assert excinfo.value.reason == INVALID_CURRENCY
    with pytest.raises(AccountsError) as excinfo:
        service.add_fx_rate(
            owner_id=None, base_currency="USD", quote_currency="RUB",
            rate="-1", as_of=date(2026, 1, 10),
        )
    assert excinfo.value.reason == INVALID_AMOUNT


def test_partial_total_sums_only_valued_positions(service, account):
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="1000",
        price="1", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000A0", unit="piece", quantity="10",
    )
    result = service.valuate_account(account.id, owner_scope=None)
    assert result.total == Decimal(1000)
    assert not result.complete
