"""Golden portfolio acceptance (stage 4, step 8): the reference portfolio
converges with the reference statement — per-account valuations, dashboard
total, shares, external movement and the recorded-value history all match
the frozen expectations; every statement row reconciles as `match`."""

from datetime import date
from decimal import Decimal

import pytest

from tests.accounts.golden.reference_portfolio import (
    AS_OF,
    DAY2,
    EXPECTED_ACCOUNT_TOTALS,
    EXPECTED_COMPLETENESS,
    EXPECTED_HISTORY_DAY1,
    EXPECTED_MOVEMENTS,
    EXPECTED_SHARES_BY_KIND,
    EXPECTED_TOTAL,
    STATEMENT,
    build_reference_portfolio,
)
from vectorx.accounts.models import ReconciliationStatus
from vectorx.accounts.service import AccountsService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository


@pytest.fixture
def portfolio(clean_postgres_engine):
    repository = PostgresAccountsRepository(clean_postgres_engine)
    ids = build_reference_portfolio(repository)
    service = AccountsService(repository, now=lambda: DAY2)
    return service, ids


def test_account_valuations_match_statement(portfolio):
    service, ids = portfolio
    for name, expected in EXPECTED_ACCOUNT_TOTALS.items():
        valuation = service.valuate_account(ids[name], owner_scope=None, on_date=AS_OF)
        assert valuation.total == expected, name


def test_dashboard_matches_reference(portfolio):
    service, _ = portfolio
    dashboard = service.capital_dashboard(owner_scope=None, on_date=AS_OF)
    assert dashboard.total == EXPECTED_TOTAL
    assert not dashboard.complete  # черновик и устаревшая цена видны всегда
    completeness = dashboard.completeness
    for field, expected in EXPECTED_COMPLETENESS.items():
        assert getattr(completeness, field) == expected, field

    by_kind = {share.key: share.value for share in dashboard.shares_by_asset_kind}
    assert by_kind == EXPECTED_SHARES_BY_KIND
    by_org = {share.key: share.value for share in dashboard.shares_by_organization}
    assert by_org == {
        "Брокер А": Decimal(8000),
        "Банк Б": Decimal(9000),
        "Банк В": Decimal(50000),
    }

    movements = {m.currency: m for m in dashboard.movements}
    assert set(movements) == set(EXPECTED_MOVEMENTS)
    for currency, (deposits, withdrawals, net) in EXPECTED_MOVEMENTS.items():
        movement = movements[currency]
        assert (movement.deposits, movement.withdrawals, movement.net) == (
            deposits,
            withdrawals,
            net,
        ), currency


def test_statement_reconciles_without_mismatches(portfolio):
    service, ids = portfolio
    for account_name, asset_ref, unit, quantity in STATEMENT:
        positions = service.list_positions(ids[account_name], owner_scope=None)
        position = next(
            p for p in positions if p.position.asset_ref == asset_ref and p.position.unit == unit
        )
        check = service.check_position(
            position_id=position.position.id, owner_scope=None, expected=quantity,
            note="эталонная выписка",
        )
        assert check.status == ReconciliationStatus.MATCH, (account_name, asset_ref)


def test_recorded_history_is_reproducible(portfolio):
    service, ids = portfolio
    history = service.valuation_history(
        ids["ИИС"], owner_scope=None, dates=[date(2026, 1, 19), AS_OF]
    )
    assert history[0].total == EXPECTED_HISTORY_DAY1["ИИС"]
    assert history[1].total == EXPECTED_ACCOUNT_TOTALS["ИИС"]
