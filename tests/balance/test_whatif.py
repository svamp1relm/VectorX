"""What-if rebalancing variants (stage 5, step 3, S3.3):

deviations after user-edited flows, explicit expenses with `TAX_UNKNOWN`
instead of a substituted zero, blocking constraint codes, determinism of a
repeated evaluation and append-only saved plans that never touch the ledger.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from tests.balance.test_deviation import _active_config
from vectorx.accounts.service import AccountsService
from vectorx.balance.errors import FIELD_REQUIRED, INVALID_AMOUNT, BalanceError
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.service import BalanceService
from vectorx.balance.whatif import (
    CONSTRAINT_DEPOSIT_DATES,
    CONSTRAINT_NO_NEW_TRADES,
    EXPENSE_LIMIT_EXCEEDED,
    EXPENSES_UNKNOWN,
    INSUFFICIENT_CASH,
    SELL_EXCEEDS_CLASS,
    TAX_UNKNOWN,
    OperationKind,
    WhatIfInputs,
    WhatIfOperation,
)
from vectorx.catalog.models import TaxRule
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository


@pytest.fixture
def accounts_repo(clean_postgres_engine):
    return PostgresAccountsRepository(clean_postgres_engine)


@pytest.fixture
def accounts(accounts_repo):
    return AccountsService(accounts_repo)


class _StubTaxRules:
    def __init__(self, rate: str, version: str) -> None:
        self._rate = rate
        self._version = version

    def get_tax_rule(self, kind, jurisdiction, on_date) -> TaxRule:
        return TaxRule(
            id=1,
            kind=kind,
            jurisdiction=jurisdiction,
            rule_version=self._version,
            valid_from=date(2020, 1, 1),
            valid_to=None,
            payload={"income_rate": self._rate},
            snapshot_id=1,
            created_at=datetime.now(UTC),
        )


@pytest.fixture
def balance(clean_postgres_engine, accounts_repo):
    return BalanceService(
        PostgresBalanceRepository(clean_postgres_engine),
        accounts_repo,
        tax_rules=_StubTaxRules("0.13", "ru-ndfl-2025"),
    )


def _inputs(**overrides) -> WhatIfInputs:
    base = {
        "available_cash": Decimal(1000),
        "fee": Decimal(0),
        "spread": Decimal(0),
        "taxable_income": Decimal(0),
        "early_close_penalty": None,
    }
    base.update(overrides)
    return WhatIfInputs(**base)


def test_buy_moves_deviation_into_the_band(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[
            WhatIfOperation(OperationKind.BUY, "protective", Decimal(80)),
        ],
        inputs=_inputs(available_cash=Decimal(80)),
        on_date=date(2026, 1, 10),
    )
    result = evaluation.result
    assert result.applicable is True
    assert result.blocked == ()
    assert result.total_after == Decimal(1080)
    assert result.cash_needed == Decimal(80)
    classes = {item.class_name: item for item in result.classes}
    protective = classes["protective"]
    assert protective.value == Decimal(780)
    assert protective.deviation_pp is not None
    assert abs(protective.deviation_pp) < Decimal(5)
    assert protective.breached is False
    # repeated evaluation of the same variant on the same snapshot is identical
    repeat = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[
            WhatIfOperation(OperationKind.BUY, "protective", Decimal(80)),
        ],
        inputs=_inputs(available_cash=Decimal(80)),
        on_date=date(2026, 1, 10),
    )
    assert repeat == evaluation


def test_insufficient_cash_blocks_the_variant(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.BUY, "protective", Decimal(200))],
        inputs=_inputs(available_cash=Decimal(100)),
        on_date=date(2026, 1, 10),
    )
    assert evaluation.result.applicable is False
    assert INSUFFICIENT_CASH in evaluation.result.blocked


def test_sell_beyond_class_value_is_blocked(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(400))],
        inputs=_inputs(),
        on_date=date(2026, 1, 10),
    )
    assert SELL_EXCEEDS_CLASS in evaluation.result.blocked
    assert evaluation.result.applicable is False


def test_tax_uses_the_versioned_rule(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(100))],
        inputs=_inputs(
            fee=Decimal(1), spread=Decimal(2), taxable_income=Decimal(30)
        ),
        on_date=date(2026, 1, 10),
    )
    expenses = evaluation.result.expenses
    assert expenses.tax == Decimal("3.90")
    assert expenses.tax_rule_version == "ru-ndfl-2025"
    assert expenses.total == Decimal("6.90")
    assert expenses.reasons == ()


def test_unknown_tax_never_becomes_zero(clean_postgres_engine, accounts, accounts_repo):
    service = BalanceService(
        PostgresBalanceRepository(clean_postgres_engine), accounts_repo
    )
    config = _active_config(service, accounts)
    evaluation = service.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(100))],
        inputs=_inputs(fee=Decimal(1), spread=Decimal(2), taxable_income=Decimal(30)),
        on_date=date(2026, 1, 10),
    )
    expenses = evaluation.result.expenses
    assert expenses.tax is None
    assert expenses.total is None
    assert TAX_UNKNOWN in expenses.reasons
    # the variant still shows the structure after operations — only the
    # numeric net result is withheld
    assert evaluation.result.total_after == Decimal(900)


def test_unconfirmed_expense_inputs_withhold_the_total(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(100))],
        inputs=_inputs(fee=None, taxable_income=Decimal(30)),
        on_date=date(2026, 1, 10),
    )
    expenses = evaluation.result.expenses
    assert expenses.tax == Decimal("3.90")
    assert expenses.total is None
    assert EXPENSES_UNKNOWN in expenses.reasons


def _constrained_version(balance, config, *, codes, expense_limit=None):
    version = balance.create_version(
        config_id=config.id,
        owner_scope=None,
        targets=[
            ClassTargetInput("protective", Decimal("0.7"), Decimal(5)),
            ClassTargetInput("growth", Decimal("0.3"), Decimal(5)),
        ],
        constraint_codes=codes,
        expense_limit=expense_limit,
    )
    balance.activate(config.id, version.id, owner_scope=None, confirmed=True)
    return version


def test_no_new_trades_constraint_blocks_any_operation(balance, accounts):
    config = _active_config(balance, accounts)
    _constrained_version(balance, config, codes=["no_new_trades"])
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.BUY, "protective", Decimal(10))],
        inputs=_inputs(),
        on_date=date(2026, 1, 10),
    )
    assert CONSTRAINT_NO_NEW_TRADES in evaluation.result.blocked
    assert evaluation.result.applicable is False


def test_deposit_dates_constraint_blocks_early_close(balance, accounts):
    config = _active_config(balance, accounts)
    _constrained_version(balance, config, codes=["deposit_dates"])
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[
            WhatIfOperation(OperationKind.EARLY_CLOSE, "protective", Decimal(100)),
        ],
        inputs=_inputs(early_close_penalty=Decimal(5)),
        on_date=date(2026, 1, 10),
    )
    assert CONSTRAINT_DEPOSIT_DATES in evaluation.result.blocked


def test_early_close_needs_a_confirmed_penalty(balance, accounts):
    config = _active_config(balance, accounts)
    evaluation = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[
            WhatIfOperation(OperationKind.EARLY_CLOSE, "protective", Decimal(100)),
        ],
        inputs=_inputs(),
        on_date=date(2026, 1, 10),
    )
    expenses = evaluation.result.expenses
    assert expenses.penalty is None
    assert expenses.total is None
    assert EXPENSES_UNKNOWN in expenses.reasons


def test_expense_limit_blocks_unconfirmed_and_excessive(balance, accounts):
    config = _active_config(balance, accounts)
    _constrained_version(balance, config, codes=["expense_limit"], expense_limit=Decimal(10))

    unknown = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(50))],
        inputs=_inputs(fee=None, taxable_income=None),
        on_date=date(2026, 1, 10),
    )
    assert EXPENSES_UNKNOWN in unknown.result.blocked

    excessive = balance.simulate_whatif(
        config.id,
        owner_scope=None,
        operations=[WhatIfOperation(OperationKind.SELL, "growth", Decimal(50))],
        inputs=_inputs(fee=Decimal(20), spread=Decimal(5), taxable_income=Decimal(10)),
        on_date=date(2026, 1, 10),
    )
    assert EXPENSE_LIMIT_EXCEEDED in excessive.result.blocked
    assert excessive.result.expenses.total == Decimal("26.30")


def test_save_plan_appends_without_touching_the_ledger(balance, accounts):
    config = _active_config(balance, accounts)
    plan = balance.save_plan(
        config.id,
        owner_scope=None,
        owner_id=None,
        name="Вариант 1",
        operations=[WhatIfOperation(OperationKind.BUY, "protective", Decimal(80))],
        inputs=_inputs(available_cash=Decimal(80)),
        on_date=date(2026, 1, 10),
    )
    assert plan.id > 0
    assert plan.name == "Вариант 1"
    assert plan.result.total_after == Decimal(1080)
    assert plan.as_of == date(2026, 1, 10)

    plans = balance.list_plans(config.id, owner_scope=None)
    assert len(plans) == 1
    assert plans[0] == plan

    # the ledger is untouched: positions and the current balance are unchanged
    snapshot = balance.current_balance(config.id, owner_scope=None, on_date=date(2026, 1, 10))
    assert snapshot.total == Decimal("1000.000000000000000000")


def test_whatif_input_validation(balance, accounts):
    config = _active_config(balance, accounts)
    with pytest.raises(BalanceError) as excinfo:
        balance.simulate_whatif(
            config.id, owner_scope=None, operations=[], inputs=_inputs()
        )
    assert excinfo.value.reason == FIELD_REQUIRED
    with pytest.raises(BalanceError) as excinfo:
        balance.simulate_whatif(
            config.id,
            owner_scope=None,
            operations=[WhatIfOperation(OperationKind.BUY, "protective", Decimal(0))],
            inputs=_inputs(),
        )
    assert excinfo.value.reason == INVALID_AMOUNT
