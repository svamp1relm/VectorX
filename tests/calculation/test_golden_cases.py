"""Golden-case runner (stage 3, steps 1–4, 8): every case of
`docs/stage-0/04-golden-cases.json` for the implemented product methods is
executed against the real calculators and compared within the case/default
tolerances. Inputs of the file are synthetic (`synthetic_inputs: true`)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from vectorx.calculation.methods.core import nominal_and_real_return
from vectorx.calculation.methods.deposit import (
    CapitalizationPeriod,
    capitalizing_deposit,
    early_redemption,
    simple_deposit,
)
from vectorx.calculation.methods.metal import metal_round_trip
from vectorx.calculation.methods.ofz import DatedCashFlow, early_sale, hold_to_maturity
from vectorx.calculation.result import CalcStatus, CalculationResult

GOLDEN_PATH = Path(__file__).parents[2] / "docs" / "stage-0" / "04-golden-cases.json"

RATIO_FIELDS = frozenset({"nominal_return", "real_return", "net_return", "ytm"})


def _decimal(value) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _date(value: str) -> date:
    return date.fromisoformat(value)


def _run(case: dict) -> CalculationResult:
    inputs = case["inputs"]
    method = case["method_id"]
    if method == "MTH-CORE-001":
        return nominal_and_real_return(
            net_money_result=_decimal(inputs["net_money_result"]),
            invested_capital=_decimal(inputs["invested_capital"]),
            inflation_rate=_decimal(inputs.get("inflation_rate")),
        )
    if method == "MTH-DEP-001":
        return simple_deposit(
            principal=_decimal(inputs["principal"]),
            annual_rate=_decimal(inputs["annual_rate"]),
            actual_days=int(inputs["actual_days"]),
            year_basis=int(inputs["year_basis"]),
            fee_amount=_decimal(inputs["fee_amount"]),
            tax_amount=_decimal(inputs.get("tax_amount")),
        )
    if method == "MTH-DEP-002":
        periods = [
            CapitalizationPeriod(
                actual_days=int(inputs["period_days"]),
                annual_rate=_decimal(inputs["annual_rate"]),
                fees=_decimal(inputs.get("fees", "0")),
            )
            for _ in range(int(inputs["periods"]))
        ]
        return capitalizing_deposit(
            principal=_decimal(inputs["principal"]),
            year_basis=int(inputs["year_basis"]),
            periods=periods,
        )
    if method == "MTH-DEP-003":
        return early_redemption(
            principal=_decimal(inputs["principal"]),
            early_redemption_amount=_decimal(inputs.get("early_redemption_amount")),
        )
    if method == "MTH-OFZ-001":
        quantity = _decimal(inputs["quantity"])
        coupon_flows = [
            DatedCashFlow(_date(day), _decimal(inputs["coupon_per_unit"]) * quantity)
            for day in inputs.get("coupon_dates", [])
        ]
        return hold_to_maturity(
            quantity=quantity,
            face_value=_decimal(inputs["face_value"]),
            clean_price_fraction=_decimal(inputs["clean_price_fraction"]),
            accrued_per_unit=_decimal(inputs.get("accrued_per_unit")),
            purchase_fee=_decimal(inputs.get("purchase_fee", "0")),
            coupon_flows=coupon_flows,
            redemption_amount=_decimal(inputs.get("redemption_amount", "0")),
            redemption_date=_date(inputs["redemption_date"]) if inputs.get("redemption_date") else None,
            purchase_date=_date(inputs.get("purchase_date", "2026-01-01")),
            tax_amount=_decimal(inputs.get("tax_amount")),
            inflation_rate=_decimal(inputs.get("inflation_rate")),
        )
    if method == "MTH-OFZ-002":
        return early_sale(
            quantity=_decimal(inputs["quantity"]),
            remaining_face=_decimal(inputs.get("remaining_face", "1000")),
            scenario_clean_price_fraction=_decimal(inputs.get("scenario_clean_price_fraction")),
            scenario_accrued_per_unit=_decimal(inputs.get("scenario_accrued_per_unit")),
            sale_fee=_decimal(inputs.get("sale_fee", "0")),
            initial_outflow=_decimal(inputs.get("initial_outflow", "0")),
            tax_amount=_decimal(inputs.get("tax_amount", "0")),
        )
    if method == "MTH-MET-001":
        return metal_round_trip(
            quantity=_decimal(inputs["quantity"]),
            buy_ask=_decimal(inputs["buy_ask"]),
            sell_bid=_decimal(inputs["sell_bid"]),
            buy_fee=_decimal(inputs["buy_fee"]),
            sell_fee=_decimal(inputs["sell_fee"]),
            tax_amount=_decimal(inputs.get("tax_amount")),
        )
    pytest.skip(f"method {method} is documented by the research kernel, not this contour")


def _cases() -> list[dict]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _cases(), ids=lambda case: case["case_id"])
def test_golden_case(case: dict):
    result = _run(case)
    expected = case["expected"]
    assert result.status == CalcStatus(expected["status"]), (
        f"{case['case_id']}: {result.status} != {expected['status']}"
    )
    if "reason" in expected:
        assert result.reason == expected["reason"]
    if "field" in expected:
        assert result.field == expected["field"]

    defaults = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    money_tolerance = Decimal(defaults["default_money_tolerance"])
    ratio_tolerance = Decimal(
        expected.get("ratio_tolerance", defaults["default_ratio_tolerance"])
    )
    for name, expected_value in expected.get("values", {}).items():
        actual = result.values.get(name)
        if expected_value is None:
            assert actual is None, f"{case['case_id']}.{name}: expected null, got {actual}"
            continue
        assert actual is not None, f"{case['case_id']}.{name}: expected {expected_value}, got null"
        tolerance = ratio_tolerance if name in RATIO_FIELDS else money_tolerance
        assert abs(actual - Decimal(expected_value)) <= tolerance, (
            f"{case['case_id']}.{name}: {actual} != {expected_value} (tol {tolerance})"
        )
