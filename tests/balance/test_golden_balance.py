"""Golden target-balance acceptance (stage 5, step 7): the reference
scenario converges with the frozen expectations — the snapshot breaches
both tolerances with exact shares and deviations, the deviation signals
carry the frozen explainable payload (never a trade), an unchanged
recompute is a no-op, the what-if variant returns the portfolio to the
target with confirmed fee/spread and a `TAX_UNKNOWN` tax, and the saved
plan round-trips through the append-only storage unchanged."""

from datetime import date

import pytest

from tests.balance.golden.reference_balance import (
    AS_OF,
    EXPECTED_CASH_NEEDED,
    EXPECTED_CLASS_AFTER,
    EXPECTED_CLASSES,
    EXPECTED_FEE,
    EXPECTED_SIGNAL_CLASSES,
    EXPECTED_SIGNAL_REVISION,
    EXPECTED_SPREAD,
    EXPECTED_TOTAL,
    EXPECTED_TOTAL_AFTER,
    GROWTH,
    PLAN_NAME,
    PROTECTIVE,
    WHATIF_INPUTS,
    WHATIF_OPERATIONS,
    build_reference_balance,
)
from vectorx.accounts.service import AccountsService
from vectorx.balance.deviation import SnapshotStatus
from vectorx.balance.service import BalanceService
from vectorx.balance.signals import SignalStatus
from vectorx.balance.whatif import (
    ASSUMPTION_SCENARIO_PRICES,
    ASSUMPTION_STRUCTURE_ONLY,
    TAX_UNKNOWN,
)
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository


@pytest.fixture
def scenario(clean_postgres_engine):
    accounts_repo = PostgresAccountsRepository(clean_postgres_engine)
    accounts = AccountsService(accounts_repo)
    balance = BalanceService(PostgresBalanceRepository(clean_postgres_engine), accounts_repo)
    ids = build_reference_balance(balance, accounts)
    return balance, ids


def test_snapshot_matches_frozen_deviations(scenario):
    balance, ids = scenario
    snapshot = balance.current_balance(ids["config_id"], owner_scope=None, on_date=AS_OF)
    assert snapshot.status == SnapshotStatus.OK
    assert snapshot.complete is True
    assert snapshot.total == EXPECTED_TOTAL
    assert snapshot.limitations == ()
    assert snapshot.stale_positions == 0
    assert snapshot.version_id == ids["version_id"]

    classes = {item.class_name: item for item in snapshot.classes}
    assert set(classes) == set(EXPECTED_CLASSES)
    for class_name, expected in EXPECTED_CLASSES.items():
        item = classes[class_name]
        assert item.value == expected["value"], class_name
        assert item.share == expected["share"], class_name
        assert item.deviation_pp == expected["deviation_pp"], class_name
        assert item.breached is expected["breached"], class_name

    repeat = balance.current_balance(ids["config_id"], owner_scope=None, on_date=AS_OF)
    assert repeat == snapshot


def test_signals_match_frozen_payload_and_dedup(scenario):
    balance, ids = scenario
    signals = balance.evaluate_signals(ids["config_id"], owner_scope=None, on_date=AS_OF)
    assert tuple(signal.class_name for signal in signals) == EXPECTED_SIGNAL_CLASSES
    for signal in signals:
        expected = EXPECTED_CLASSES[signal.class_name]
        assert signal.revision == EXPECTED_SIGNAL_REVISION
        assert signal.status == SignalStatus.OPEN
        assert signal.as_of == AS_OF
        detail = signal.detail
        assert detail["no_trade"] is True
        assert detail["actions"] == ["what_if"]
        assert detail["risks"] == ["T-007"]
        assert detail["snapshot_status"] == "ok"
        assert detail["limitations"] == []
        assert float(detail["current_share"]) == float(expected["share"])
        assert float(detail["deviation_pp"]) == float(expected["deviation_pp"])
        assert float(detail["total"]) == float(EXPECTED_TOTAL)

    # Both signals produced exactly one local in-app notification each.
    notifications = balance.list_notifications(owner_scope=None)
    assert len(notifications) == len(EXPECTED_SIGNAL_CLASSES)
    assert {notification.signal_id for notification in notifications} == {
        signal.id for signal in signals
    }

    # An unchanged recompute is a no-op: no new revisions, no new messages.
    assert balance.evaluate_signals(ids["config_id"], owner_scope=None, on_date=AS_OF) == ()
    assert balance.list_notifications(owner_scope=None) == notifications


def test_whatif_matches_frozen_result(scenario):
    balance, ids = scenario
    evaluation = balance.simulate_whatif(
        ids["config_id"],
        owner_scope=None,
        operations=WHATIF_OPERATIONS,
        inputs=WHATIF_INPUTS,
        on_date=AS_OF,
    )
    result = evaluation.result
    assert evaluation.version_id == ids["version_id"]
    assert evaluation.as_of == AS_OF
    assert result.applicable is True
    assert result.blocked == ()
    assert result.cash_needed == EXPECTED_CASH_NEEDED
    assert result.total_after == EXPECTED_TOTAL_AFTER
    assert result.limitations == ()
    assert result.assumptions == (ASSUMPTION_STRUCTURE_ONLY, ASSUMPTION_SCENARIO_PRICES)

    expenses = result.expenses
    assert expenses.fee == EXPECTED_FEE
    assert expenses.spread == EXPECTED_SPREAD
    assert expenses.penalty is None
    # The taxable base is not confirmed: the tax is TAX_UNKNOWN, never a
    # substituted zero, and the expense total stays unknown (UX-S3-02).
    assert expenses.tax is None
    assert expenses.tax_rule_version is None
    assert expenses.total is None
    assert expenses.reasons == (TAX_UNKNOWN,)

    for item in result.classes:
        assert item.value == EXPECTED_CLASS_AFTER["value"], item.class_name
        assert item.share == EXPECTED_CLASS_AFTER["share"], item.class_name
        assert item.deviation_pp == EXPECTED_CLASS_AFTER["deviation_pp"], item.class_name
        assert item.breached is EXPECTED_CLASS_AFTER["breached"], item.class_name

    repeat = balance.simulate_whatif(
        ids["config_id"],
        owner_scope=None,
        operations=WHATIF_OPERATIONS,
        inputs=WHATIF_INPUTS,
        on_date=AS_OF,
    )
    assert repeat == evaluation


def test_saved_plan_round_trips_unchanged(scenario):
    balance, ids = scenario
    evaluation = balance.simulate_whatif(
        ids["config_id"],
        owner_scope=None,
        operations=WHATIF_OPERATIONS,
        inputs=WHATIF_INPUTS,
        on_date=AS_OF,
    )
    plan = balance.save_plan(
        ids["config_id"],
        owner_scope=None,
        owner_id=None,
        name=PLAN_NAME,
        operations=WHATIF_OPERATIONS,
        inputs=WHATIF_INPUTS,
        on_date=AS_OF,
    )
    assert plan.name == PLAN_NAME
    assert plan.as_of == AS_OF
    assert plan.operations == WHATIF_OPERATIONS
    assert plan.inputs == WHATIF_INPUTS
    assert plan.result == evaluation.result

    plans = balance.list_plans(ids["config_id"], owner_scope=None)
    assert plans == (plan,)


def test_golden_dates_are_timezone_free(scenario):
    """The snapshot date is the caller's date; the scenario never depends
    on the wall clock."""
    balance, ids = scenario
    snapshot = balance.current_balance(ids["config_id"], owner_scope=None, on_date=AS_OF)
    assert snapshot.as_of == date(2026, 2, 10)
    assert snapshot.classes[0].class_name == GROWTH
    assert snapshot.classes[1].class_name == PROTECTIVE
