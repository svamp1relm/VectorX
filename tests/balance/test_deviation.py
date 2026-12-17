"""Current deviations of the target balance (stage 5, step 2, S3.2):

shares against the active rules, percentage-point deviations and breach
flags, `degraded`/`unavailable` instead of a false deviation, deterministic
recompute and owner isolation.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from vectorx.accounts.service import AccountsService
from vectorx.balance.deviation import (
    FX_UNKNOWN,
    PRICE_UNKNOWN,
    STALE_PRICE,
    UNCLASSIFIED_POSITION,
    SnapshotStatus,
)
from vectorx.balance.errors import NO_ACTIVE_VERSION, BalanceError
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.service import BalanceService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository


@pytest.fixture
def accounts_repo(clean_postgres_engine):
    return PostgresAccountsRepository(clean_postgres_engine)


@pytest.fixture
def accounts(accounts_repo):
    return AccountsService(accounts_repo)


@pytest.fixture
def balance(clean_postgres_engine, accounts_repo):
    return BalanceService(PostgresBalanceRepository(clean_postgres_engine), accounts_repo)


def _active_config(balance, accounts, *, price_as_of=date(2026, 1, 1)):
    """Active rules: protective 0.7 / growth 0.3, tolerance 5 p.p.; one
    account with cash 700 RUB and metal 300 RUB (both classified)."""
    config = balance.create_config(owner_id=None, name="Баланс")
    account = accounts.create_account(
        owner_id=None, organization="Банк", kind="cash", name="Текущий", currency="RUB"
    )
    cash = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="RUB",
        unit="currency",
        quantity="700",
        price="1",
        price_currency="RUB",
        price_as_of=price_as_of,
    )
    metal = accounts.add_position(
        account_id=account.id,
        owner_scope=None,
        asset_kind="metal",
        asset_ref="XAU",
        unit="gram",
        quantity="1",
        price="300",
        price_currency="RUB",
        price_as_of=price_as_of,
    )
    balance.set_scope(config.id, owner_scope=None, account_ids=[account.id])
    balance.set_classification(
        config_id=config.id,
        owner_scope=None,
        mappings=[(cash.position.id, "protective"), (metal.position.id, "growth")],
    )
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=[
            ClassTargetInput(
                class_name="protective",
                target_share=Decimal("0.7"),
                tolerance_pp=Decimal(5),
            ),
            ClassTargetInput(
                class_name="growth",
                target_share=Decimal("0.3"),
                tolerance_pp=Decimal(5),
            ),
        ],
    )
    balance.activate(config.id, version.id, owner_scope=None, confirmed=True)
    return config


def test_current_deviations_match_targets(balance, accounts):
    config = _active_config(balance, accounts)
    snapshot = balance.current_balance(
        config.id, owner_scope=None, on_date=date(2026, 1, 10)
    )
    assert snapshot.status == SnapshotStatus.OK
    assert snapshot.complete is True
    assert snapshot.total == Decimal("1000.000000000000000000")
    classes = {item.class_name: item for item in snapshot.classes}
    assert classes["protective"].share == Decimal("0.7")
    assert classes["protective"].deviation_pp == Decimal(0)
    assert classes["protective"].breached is False
    assert classes["growth"].value == Decimal("300.000000000000000000")

    # Deterministic: a repeated read of the same snapshot gives the same result.
    repeat = balance.current_balance(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert repeat == snapshot


def test_deviation_breach_in_percentage_points(balance, accounts):
    config = _active_config(balance, accounts)
    # Rebalance the account to 620/380 — an 8 p.p. deviation over the 5 p.p. band.
    accounts_service = accounts
    views = accounts_service.list_positions(
        balance._repository.list_scope(config.id)[0], owner_scope=None
    )
    cash = next(v for v in views if v.position.asset_ref == "RUB")
    accounts_service.correct_position(
        position_id=cash.position.id,
        owner_scope=None,
        quantity="620",
        price="1",
        price_currency="RUB",
        price_as_of=date(2026, 1, 1),
    )
    metal = next(v for v in views if v.position.asset_ref == "XAU")
    accounts_service.correct_position(
        position_id=metal.position.id,
        owner_scope=None,
        quantity="1.266666666666666667",
        price="300",
        price_currency="RUB",
        price_as_of=date(2026, 1, 1),
    )

    snapshot = balance.current_balance(
        config.id, owner_scope=None, on_date=date(2026, 1, 10)
    )
    classes = {item.class_name: item for item in snapshot.classes}
    protective = classes["protective"]
    assert protective.share is not None
    assert protective.deviation_pp is not None
    assert abs(protective.deviation_pp) > Decimal(5)
    assert protective.breached is True
    assert classes["growth"].breached is True


def test_unknown_price_degrades_without_false_deviation(balance, accounts):
    config = _active_config(balance, accounts)
    account_id = balance._repository.list_scope(config.id)[0]
    accounts.add_position(
        account_id=account_id,
        owner_scope=None,
        asset_kind="security",
        asset_ref="T-BILL",
        unit="piece",
        quantity="5",
    )
    snapshot = balance.current_balance(config.id, owner_scope=None)
    assert snapshot.status == SnapshotStatus.DEGRADED
    assert PRICE_UNKNOWN in snapshot.limitations
    assert UNCLASSIFIED_POSITION in snapshot.limitations
    # Known positions still value; the total is the partial sum, never zeroed.
    assert snapshot.total == Decimal("1000.000000000000000000")


def test_unknown_fx_rate_excludes_position(balance, accounts):
    config = _active_config(balance, accounts)
    account_id = balance._repository.list_scope(config.id)[0]
    usd = accounts.add_position(
        account_id=account_id,
        owner_scope=None,
        asset_kind="currency",
        asset_ref="USD",
        unit="currency",
        quantity="100",
        price="1",
        price_currency="USD",
        price_as_of=date(2026, 1, 1),
    )
    balance.set_classification(
        config_id=config.id, owner_scope=None, mappings=[(usd.position.id, "protective")]
    )
    snapshot = balance.current_balance(config.id, owner_scope=None)
    assert FX_UNKNOWN in snapshot.limitations
    assert snapshot.status == SnapshotStatus.DEGRADED
    assert snapshot.total == Decimal("1000.000000000000000000")


def test_stale_price_degrades(balance, accounts):
    config = _active_config(balance, accounts)
    snapshot = balance.current_balance(
        config.id, owner_scope=None, on_date=date(2026, 1, 1) + timedelta(days=45)
    )
    assert snapshot.status == SnapshotStatus.DEGRADED
    assert STALE_PRICE in snapshot.limitations
    assert snapshot.stale_positions == 2


def test_no_active_version_rejected(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    with pytest.raises(BalanceError) as excinfo:
        balance.current_balance(config.id, owner_scope=None)
    assert excinfo.value.reason == NO_ACTIVE_VERSION


def test_empty_scope_total_unavailable(balance, accounts):
    config = _active_config(balance, accounts)
    balance.set_scope(config.id, owner_scope=None, account_ids=[])
    snapshot = balance.current_balance(config.id, owner_scope=None)
    assert snapshot.status == SnapshotStatus.UNAVAILABLE
    assert snapshot.total is None
    for item in snapshot.classes:
        assert item.share is None
        assert item.deviation_pp is None
        assert item.breached is None


def test_deviations_use_active_version(balance, accounts):
    config = _active_config(balance, accounts)
    account_id = balance._repository.list_scope(config.id)[0]
    cash = next(
        p
        for p in accounts.list_positions(account_id, owner_scope=None)
        if p.position.asset_ref == "RUB"
    )
    version2 = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=[
            ClassTargetInput(
                class_name="protective",
                target_share=Decimal("0.6"),
                tolerance_pp=Decimal(5),
            ),
            ClassTargetInput(
                class_name="growth",
                target_share=Decimal("0.4"),
                tolerance_pp=Decimal(5),
            ),
        ],
    )
    balance.set_classification(
        config_id=config.id,
        owner_scope=None,
        mappings=[(cash.position.id, "protective")],
    )
    balance.activate(config.id, version2.id, owner_scope=None, confirmed=True)
    snapshot = balance.current_balance(config.id, owner_scope=None)
    assert snapshot.version_id == version2.id
    classes = {item.class_name: item for item in snapshot.classes}
    assert classes["protective"].target_share == Decimal("0.6")
    assert classes["protective"].deviation_pp is not None
    assert abs(classes["protective"].deviation_pp) > Decimal(5)
    assert classes["protective"].breached is True
