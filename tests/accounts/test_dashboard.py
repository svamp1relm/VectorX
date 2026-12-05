"""Capital dashboard read model tests (stage 4, step 5, S2.3): total with an
always-visible completeness measure, shares by asset kind/organization,
capital movement from external flows only (an active transfer is internal,
a cancelled one is external again), stale prices never shown as current."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.service import AccountsService
from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)
AS_OF = date(2026, 1, 20)


@pytest.fixture
def service(clean_postgres_engine) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(clean_postgres_engine), now=lambda: NOW)


def _account(service, name, organization="Банк", kind="brokerage", currency="RUB"):
    return service.create_account(
        owner_id=None, organization=organization, kind=kind, name=name, currency=currency
    )


def _position(service, account_id, asset_ref, quantity, price, price_currency="RUB",
              price_as_of=date(2026, 1, 15), asset_kind="security", unit="piece"):
    return service.add_position(
        account_id=account_id, owner_scope=None, asset_kind=asset_kind,
        asset_ref=asset_ref, unit=unit, quantity=quantity, price=price,
        price_currency=price_currency, price_as_of=price_as_of,
    )


def test_dashboard_total_shares_and_breakdowns(service):
    brokerage = _account(service, "ИИС", organization="Брокер А")
    wallet = _account(service, "Кошелёк", organization="Банк Б", kind="cash")
    _position(service, brokerage.id, "RU000A0", "10", "100")  # 1000 RUB security
    _position(
        service, wallet.id, "USD", "100", "1", price_currency="USD",
        asset_kind="currency", unit="currency",
    )  # 100 USD = 9000 RUB
    service.add_fx_rate(
        owner_id=None, base_currency="USD", quote_currency="RUB",
        rate="90", as_of=date(2026, 1, 19),
    )
    dashboard = service.capital_dashboard(owner_scope=None)
    assert dashboard.total == Decimal(10000)
    assert dashboard.complete
    assert dashboard.target_currency == "RUB"
    assert dashboard.as_of == AS_OF

    by_kind = {s.key: s for s in dashboard.shares_by_asset_kind}
    assert by_kind["currency"].value == Decimal(9000)
    assert by_kind["currency"].share == Decimal("0.9")
    assert by_kind["security"].value == Decimal(1000)
    by_org = {s.key: s for s in dashboard.shares_by_organization}
    assert by_org["Банк Б"].value == Decimal(9000)
    assert by_org["Брокер А"].share == Decimal("0.1")

    entries = {e.account.name: e for e in dashboard.accounts}
    assert entries["Кошелёк"].share == Decimal("0.9")
    assert entries["ИИС"].valuation.total == Decimal(1000)


def test_dashboard_completeness_blocks_false_precision(service):
    account = _account(service, "ИИС")
    _position(service, account.id, "RU000A0", "10", "100")
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="USD", unit="currency", quantity="50",
        price="1", price_currency="USD", price_as_of=date(2026, 1, 15),
    )  # FX unknown
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="security",
        asset_ref="RU000B1", unit="piece", quantity="5",
    )  # price unknown
    service.add_position(
        account_id=account.id, owner_scope=None, asset_kind="currency",
        asset_ref="EUR", unit="currency", quantity="10", status="draft",
    )
    archived = _account(service, "Старый", kind="cash")
    service.archive_account(archived.id, owner_scope=None, confirmed=True)

    dashboard = service.capital_dashboard(owner_scope=None)
    assert dashboard.total == Decimal(1000)
    assert not dashboard.complete
    completeness = dashboard.completeness
    assert completeness.positions_total == 4
    assert completeness.positions_valued == 1
    assert completeness.fx_unknown == 1
    assert completeness.price_unknown == 1
    assert completeness.drafts == 1
    assert completeness.archived_accounts == 1


def test_stale_price_counts_and_breaks_completeness(service):
    account = _account(service, "ИИС")
    _position(
        service, account.id, "RU000A0", "10", "100", price_as_of=date(2025, 12, 1)
    )
    dashboard = service.capital_dashboard(owner_scope=None)
    assert dashboard.total == Decimal(1000)
    assert dashboard.completeness.stale_prices == 1
    assert not dashboard.complete


def test_movements_exclude_active_transfers(service):
    first = _account(service, "ИИС")
    second = _account(service, "Карта", kind="cash")
    service.add_flow(
        account_id=first.id, owner_scope=None, kind="deposit",
        amount="5000", currency="RUB", occurred_on=date(2026, 1, 10),
    )
    outflow = service.add_flow(
        account_id=first.id, owner_scope=None, kind="withdrawal",
        amount="1000", currency="RUB", occurred_on=date(2026, 1, 12),
    )
    inflow = service.add_flow(
        account_id=second.id, owner_scope=None, kind="deposit",
        amount="1000", currency="RUB", occurred_on=date(2026, 1, 12),
    )
    transfer = service.link_transfer(
        owner_id=None, owner_scope=None, outflow_id=outflow.id, inflow_id=inflow.id
    )
    dashboard = service.capital_dashboard(owner_scope=None)
    assert len(dashboard.movements) == 1
    movement = dashboard.movements[0]
    assert movement.currency == "RUB"
    assert movement.deposits == Decimal(5000)
    assert movement.withdrawals == Decimal(0)
    assert movement.net == Decimal(5000)

    service.cancel_transfer(transfer.id, owner_scope=None, confirmed=True)
    after = service.capital_dashboard(owner_scope=None)
    movement = after.movements[0]
    assert movement.deposits == Decimal(6000)
    assert movement.withdrawals == Decimal(1000)
    assert movement.net == Decimal(5000)


def test_empty_dashboard_is_complete_with_null_total(service):
    dashboard = service.capital_dashboard(owner_scope=None)
    assert dashboard.total is None
    assert dashboard.complete
    assert dashboard.accounts == ()
    assert dashboard.movements == ()
    assert dashboard.completeness.positions_total == 0


def test_dashboard_owner_isolation(service, clean_postgres_engine):
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("dash-a@example.com", "password123")
    user_b = identity.register("dash-b@example.com", "password123")
    own = service.create_account(
        owner_id=user_a.id, organization="Банк", kind="cash", name="Мой", currency="RUB"
    )
    service.add_position(
        account_id=own.id, owner_scope=user_a.id, asset_kind="currency",
        asset_ref="RUB", unit="currency", quantity="700",
        price="1", price_currency="RUB", price_as_of=date(2026, 1, 15),
    )
    visible = service.capital_dashboard(owner_scope=user_a.id)
    assert visible.total == Decimal(700)
    foreign = service.capital_dashboard(owner_scope=user_b.id)
    assert foreign.total is None
    assert foreign.accounts == ()
