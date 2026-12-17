"""Deviation signals (stage 5, step 4, S3.2):

creation on a breaching snapshot, dedup no-op on an unchanged recompute,
`recalculated` revisions on changed inputs, no signal on incomplete data,
and the periodic `balance_eval` pass. A signal never creates a trade.
"""

from datetime import date
from decimal import Decimal

import pytest

from tests.balance.test_deviation import _active_config
from vectorx.accounts.service import AccountsService
from vectorx.balance.errors import NO_ACTIVE_VERSION, BalanceError
from vectorx.balance.service import BalanceService
from vectorx.balance.signals import SignalStatus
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


def _breach(balance, accounts, config):
    """Move the account to 620/380 — an 8 p.p. breach over the 5 p.p. band."""
    account_id = balance._repository.list_scope(config.id)[0]
    for view in accounts.list_positions(account_id, owner_scope=None):
        if view.position.asset_ref == "RUB":
            accounts.correct_position(
                position_id=view.position.id,
                owner_scope=None,
                quantity="620",
                price="1",
                price_currency="RUB",
                price_as_of=date(2026, 1, 1),
            )
        else:
            accounts.correct_position(
                position_id=view.position.id,
                owner_scope=None,
                quantity="3.8",
                price="100",
                price_currency="RUB",
                price_as_of=date(2026, 1, 1),
            )


def test_signal_created_on_breach_with_explanation(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    created = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert len(created) == 2
    by_class = {signal.class_name: signal for signal in created}
    protective = by_class["protective"]
    assert protective.status == SignalStatus.OPEN
    assert protective.revision == 1
    detail = protective.detail
    assert Decimal(detail["current_share"]) == Decimal("0.62")
    assert Decimal(detail["target_share"]) == Decimal("0.7")
    assert Decimal(detail["deviation_pp"]) < Decimal(-5)
    assert Decimal(detail["tolerance_pp"]) == Decimal(5)
    assert detail["snapshot_status"] == "ok"
    assert detail["actions"] == ["what_if"]
    assert detail["no_trade"] is True
    assert "T-007" in detail["risks"]


def test_recompute_of_unchanged_snapshot_is_a_noop(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    first = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    second = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert len(first) == 2
    assert second == ()
    signals = balance.list_signals(config.id, owner_scope=None)
    assert len(signals) == 2
    assert all(signal.status == SignalStatus.OPEN for signal in signals)


def test_changed_inputs_mark_the_previous_signal_recalculated(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    first = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    account_id = balance._repository.list_scope(config.id)[0]
    views = {v.position.asset_ref: v for v in accounts.list_positions(account_id, owner_scope=None)}
    accounts.correct_position(
        position_id=views["RUB"].position.id,
        owner_scope=None,
        quantity="600",
        price="1",
        price_currency="RUB",
        price_as_of=date(2026, 1, 1),
    )
    accounts.correct_position(
        position_id=views["XAU"].position.id,
        owner_scope=None,
        quantity="4",
        price="100",
        price_currency="RUB",
        price_as_of=date(2026, 1, 1),
    )
    second = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert len(second) == 2
    history = balance.list_signals(config.id, owner_scope=None)
    # the previous revisions stay in the append-only history, marked
    assert len(history) == 4
    recalculated = [s for s in history if s.status == SignalStatus.RECALCULATED]
    assert {s.id for s in recalculated} == {s.id for s in first}
    open_revisions = [s for s in history if s.status == SignalStatus.OPEN]
    assert all(s.revision == 2 for s in open_revisions)
    assert Decimal(
        next(s for s in open_revisions if s.class_name == "protective").detail["current_share"]
    ) == Decimal("0.6")


def test_no_signal_without_breach(balance, accounts):
    config = _active_config(balance, accounts)
    created = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert created == ()


def test_incomplete_data_yields_no_signal(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    # prices from 2026-01-01 are stale by 2026-03-01 — «оценка недоступна»,
    # never a false signal
    created = balance.evaluate_signals(config.id, owner_scope=None, on_date=date(2026, 3, 1))
    assert created == ()
    assert balance.list_signals(config.id, owner_scope=None) == ()


def test_signals_require_an_active_version(balance, accounts):
    config = balance.create_config(owner_id=None, name="Баланс")
    with pytest.raises(BalanceError) as excinfo:
        balance.evaluate_signals(config.id, owner_scope=None)
    assert excinfo.value.reason == NO_ACTIVE_VERSION


def test_evaluate_all_active_is_idempotent(balance, accounts):
    config = _active_config(balance, accounts)
    _breach(balance, accounts, config)
    balance.create_config(owner_id=None, name="Без версии")
    first = balance.evaluate_all_active(on_date=date(2026, 1, 10))
    assert first == {"configs_evaluated": 1, "signals_created": 2}
    second = balance.evaluate_all_active(on_date=date(2026, 1, 10))
    assert second == {"configs_evaluated": 1, "signals_created": 0}
