"""Edge-case unit tests of the calculation methods (stage 3) beyond the
golden cases: invalid inputs, unavailable results and versioning behavior."""

from datetime import date
from decimal import Decimal

from vectorx.calculation.methods.core import nominal_and_real_return
from vectorx.calculation.methods.deposit import (
    CapitalizationPeriod,
    EventOrder,
    capitalizing_deposit,
    early_redemption,
    remaining_insurance_limit,
    simple_deposit,
)
from vectorx.calculation.methods.metal import metal_round_trip
from vectorx.calculation.methods.ofz import (
    DatedCashFlow,
    early_sale,
    hold_to_maturity,
    yield_to_maturity,
)
from vectorx.calculation.result import CalcStatus


def test_core_rejects_nonpositive_capital():
    result = nominal_and_real_return(
        net_money_result=Decimal(1), invested_capital=Decimal(0), inflation_rate=None
    )
    assert result.status == CalcStatus.ERROR
    assert result.reason == "INVALID_AMOUNT"


def test_simple_deposit_rejects_invalid_period():
    result = simple_deposit(
        principal=Decimal(1000),
        annual_rate=Decimal("0.1"),
        actual_days=10,
        year_basis=0,
        fee_amount=Decimal(0),
        tax_amount=Decimal(0),
    )
    assert result.status == CalcStatus.ERROR
    assert result.reason == "INVALID_PERIOD"


def test_capitalizing_deposit_forbids_negative_balance():
    result = capitalizing_deposit(
        principal=Decimal(100),
        year_basis=365,
        periods=[
            CapitalizationPeriod(
                actual_days=30,
                annual_rate=Decimal("0.1"),
                withdrawals=Decimal(500),
                event_order=EventOrder.EVENTS_FIRST,
            )
        ],
    )
    assert result.status == CalcStatus.ERROR


def test_capitalizing_deposit_event_order_changes_result():
    common = {
        "principal": Decimal(10000),
        "year_basis": 360,
    }
    accrue_first = capitalizing_deposit(
        **common,
        periods=[
            CapitalizationPeriod(
                actual_days=30,
                annual_rate=Decimal("0.12"),
                deposits=Decimal(1000),
                event_order=EventOrder.ACCRUE_FIRST,
            )
        ],
    )
    events_first = capitalizing_deposit(
        **common,
        periods=[
            CapitalizationPeriod(
                actual_days=30,
                annual_rate=Decimal("0.12"),
                deposits=Decimal(1000),
                event_order=EventOrder.EVENTS_FIRST,
            )
        ],
    )
    # deposit before accrual earns interest in the same period
    assert events_first.values["ending_balance"] > accrue_first.values["ending_balance"]


def test_early_redemption_unavailable_without_tax():
    result = early_redemption(
        principal=Decimal(100000),
        early_redemption_amount=Decimal(100500),
        tax_amount=None,
    )
    assert result.status == CalcStatus.UNAVAILABLE
    assert result.reason == "TAX_UNKNOWN"
    assert result.values["net_result"] is None


def test_insurance_limit_informational_only():
    assert remaining_insurance_limit(
        verified_general_limit=Decimal(1400000), eligible_existing_balance=Decimal(900000)
    ) == Decimal(500000)
    assert remaining_insurance_limit(
        verified_general_limit=Decimal(1400000), eligible_existing_balance=Decimal(1500000)
    ) == Decimal(0)
    assert remaining_insurance_limit(
        verified_general_limit=None, eligible_existing_balance=Decimal(1)
    ) is None


def test_ytm_no_unique_solution():
    # negative flow inside the schedule → NO_UNIQUE_YTM
    flows = [
        DatedCashFlow(date(2026, 7, 1), Decimal(100)),
        DatedCashFlow(date(2027, 1, 1), Decimal(-50)),
    ]
    assert yield_to_maturity(
        initial_outflow=Decimal(1000), flows=flows, purchase_date=date(2026, 1, 1)
    ) is None
    # no flows at all
    assert yield_to_maturity(
        initial_outflow=Decimal(1000), flows=[], purchase_date=date(2026, 1, 1)
    ) is None


def test_hold_to_maturity_unavailable_ytm_keeps_money_results():
    result = hold_to_maturity(
        quantity=Decimal(1),
        face_value=Decimal(1000),
        clean_price_fraction=Decimal(1),
        accrued_per_unit=Decimal(0),
        purchase_fee=Decimal(0),
        coupon_flows=[DatedCashFlow(date(2026, 7, 1), Decimal(-10))],
        redemption_amount=Decimal(1000),
        purchase_date=date(2026, 1, 1),
        tax_amount=Decimal(0),
        inflation_rate=Decimal("0.05"),
    )
    assert result.status == CalcStatus.UNAVAILABLE
    assert result.reason == "NO_UNIQUE_YTM"
    assert result.values["ytm"] is None
    assert result.values["net_result"] is not None


def test_early_sale_requires_scenario_accrued():
    result = early_sale(
        quantity=Decimal(1),
        remaining_face=Decimal(1000),
        scenario_clean_price_fraction=Decimal("0.99"),
        scenario_accrued_per_unit=None,
        sale_fee=Decimal(0),
        initial_outflow=Decimal(990),
        tax_amount=Decimal(0),
    )
    assert result.status == CalcStatus.ERROR
    assert result.field == "scenario_accrued_per_unit"


def test_metal_rejects_nonpositive_quantity():
    result = metal_round_trip(
        quantity=Decimal(0),
        buy_ask=Decimal(100),
        sell_bid=Decimal(100),
        buy_fee=Decimal(0),
        sell_fee=Decimal(0),
        tax_amount=Decimal(0),
    )
    assert result.status == CalcStatus.ERROR
    assert result.reason == "INVALID_AMOUNT"
