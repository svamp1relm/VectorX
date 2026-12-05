"""Deterministic rating tests (stage 3, step 6; `01-rating-policy.md` §4, §8).

RP-01/RP-04/RP-05: identical inputs give an identical order on unrounded
values; ties resolve by net money result, then explicit costs, then the
stable instrument key. RP-03: rows without the primary metric are never
mixed into the numeric ranking and never silently dropped.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vectorx.calculation.compare import (
    ComparisonRow,
    CostBreakdown,
    Explanation,
    InstrumentKind,
)
from vectorx.calculation.rating import INVALID_METRIC, rank_rows
from vectorx.calculation.result import CalcStatus
from vectorx.catalog.errors import CatalogError

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _row(
    key: str,
    *,
    net_return: Decimal | None,
    net_result: Decimal | None = None,
    fees: Decimal = Decimal(0),
    tax: Decimal | None = Decimal(0),
    spread: Decimal | None = None,
) -> ComparisonRow:
    values: dict[str, Decimal | None] = {"net_return": net_return, "net_result": net_result}
    return ComparisonRow(
        instrument_key=key,
        kind=InstrumentKind.DEPOSIT,
        title=key,
        status=CalcStatus.OK if net_return is not None else CalcStatus.UNAVAILABLE,
        reasons=(),
        horizon_days=365,
        scenario=False,
        values=values,
        guaranteed={},
        inflation_kind=None,
        explanation=Explanation(
            conditions={},
            method_id="MTH-DEP-001",
            method_version="1.0.0",
            costs=CostBreakdown(fees=fees, tax=tax, spread=spread),
            assumptions=(),
            risks=(),
            provenance=None,
            tax_rule_version=None,
            updated_at=_NOW,
        ),
    )


def test_orders_by_unrounded_values_not_display_rounding():
    # Display rounding to 4 places would show both as 0.0420; the internal
    # values decide the order (RP-05).
    higher = _row("deposit:1", net_return=Decimal("0.04200001"))
    lower = _row("deposit:2", net_return=Decimal("0.04200002"))
    result = rank_rows([higher, lower])
    assert [row.instrument_key for row in result.ranked] == ["deposit:2", "deposit:1"]


def test_tie_breaks_by_net_result_then_costs_then_key():
    by_net = _row(
        "deposit:c", net_return=Decimal("0.04"), net_result=Decimal(5000), tax=Decimal(0)
    )
    by_costs = _row(
        "deposit:b",
        net_return=Decimal("0.04"),
        net_result=Decimal(4000),
        fees=Decimal(10),
        tax=Decimal(0),
    )
    cheaper = _row(
        "deposit:a",
        net_return=Decimal("0.04"),
        net_result=Decimal(4000),
        fees=Decimal(5),
        tax=Decimal(0),
    )
    result = rank_rows([by_net, by_costs, cheaper])
    assert [row.instrument_key for row in result.ranked] == [
        "deposit:c",
        "deposit:a",
        "deposit:b",
    ]


def test_missing_tie_break_value_is_never_an_advantage():
    known_costs = _row(
        "deposit:b",
        net_return=Decimal("0.04"),
        net_result=Decimal(4000),
        fees=Decimal(100),
        tax=Decimal(50),
    )
    unknown_costs = _row(
        "deposit:a",
        net_return=Decimal("0.04"),
        net_result=Decimal(4000),
        fees=Decimal(1),
        tax=None,
    )
    result = rank_rows([unknown_costs, known_costs])
    assert [row.instrument_key for row in result.ranked] == ["deposit:b", "deposit:a"]


def test_unavailable_rows_are_separated_not_mixed_not_dropped():
    ranked_row = _row("deposit:1", net_return=Decimal("0.04"), net_result=Decimal(4000))
    unavailable = _row("deposit:2", net_return=None)
    result = rank_rows([unavailable, ranked_row])
    assert [row.instrument_key for row in result.ranked] == ["deposit:1"]
    assert [row.instrument_key for row in result.insufficient] == ["deposit:2"]


def test_order_is_deterministic_regardless_of_input_order():
    rows = [
        _row("deposit:1", net_return=Decimal("0.04"), net_result=Decimal(4000)),
        _row("deposit:2", net_return=Decimal("0.05"), net_result=Decimal(3000)),
        _row("deposit:3", net_return=None),
    ]
    first = rank_rows(rows)
    second = rank_rows(list(reversed(rows)))
    assert [row.instrument_key for row in first.ranked] == [
        row.instrument_key for row in second.ranked
    ]
    assert [row.instrument_key for row in first.insufficient] == [
        row.instrument_key for row in second.insufficient
    ]


def test_alternative_metric_and_unknown_metric():
    rows = [
        _row("deposit:1", net_return=Decimal("0.04"), net_result=Decimal(4000)),
        _row("deposit:2", net_return=Decimal("0.05"), net_result=Decimal(3000)),
    ]
    result = rank_rows(rows, metric="net_result")
    assert [row.instrument_key for row in result.ranked] == ["deposit:1", "deposit:2"]
    with pytest.raises(CatalogError) as excinfo:
        rank_rows(rows, metric="sharpe")
    assert excinfo.value.reason == INVALID_METRIC
