"""OFZ methods (stage 3, step 3): MTH-OFZ-001/002 (`04-methods.md` §6–7).

YTM solves `0 = -initial_outflow + Σ cf_i / (1+y)^(days_i/365.25)` by
bisection on y > -1 with the precision-40 context. Accrued interest is never
replaced by zero; scenario prices are never presented as market facts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from vectorx.calculation.result import CalculationResult
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    INVALID_AMOUNT,
    NO_UNIQUE_YTM,
    TAX_UNKNOWN,
)
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX

OFZ001_ID = "MTH-OFZ-001"
OFZ002_ID = "MTH-OFZ-002"
METHOD_VERSION = "1.0.0"

YEAR_DAYS = Decimal("365.25")
_YTM_LOWER = Decimal("-0.999999999999")
_BISECTION_ITERATIONS = 200


@dataclass(frozen=True, slots=True)
class DatedCashFlow:
    day: date
    amount: Decimal


def _days(start: date, end: date) -> Decimal:
    return Decimal((end - start).days)


def _npv(rate: Decimal, initial_outflow: Decimal, flows: Sequence[DatedCashFlow], start: date) -> Decimal:
    total = -initial_outflow
    for flow in flows:
        exponent = CTX.divide(_days(start, flow.day), YEAR_DAYS)
        discount = CTX.power(CTX.add(Decimal(1), rate), exponent)
        total = CTX.add(total, CTX.divide(flow.amount, discount))
    return total


def yield_to_maturity(
    *, initial_outflow: Decimal, flows: Sequence[DatedCashFlow], purchase_date: date
) -> Decimal | None:
    """Unique YTM for non-negative flows with at least one positive inflow;
    otherwise None (`NO_UNIQUE_YTM`). YTM describes the hold scenario only."""
    if initial_outflow <= 0 or not flows:
        return None
    if any(flow.amount < 0 for flow in flows) or not any(flow.amount > 0 for flow in flows):
        return None
    total_in = sum((flow.amount for flow in flows), Decimal(0))
    if total_in == initial_outflow:
        return Decimal(0)

    lower, upper = _YTM_LOWER, Decimal(1)
    while _npv(upper, initial_outflow, flows, purchase_date) > 0:
        upper = CTX.multiply(upper, Decimal(2))
        if upper > Decimal(1000000):
            return None
    for _ in range(_BISECTION_ITERATIONS):
        mid = CTX.divide(CTX.add(lower, upper), Decimal(2))
        if _npv(mid, initial_outflow, flows, purchase_date) > 0:
            lower = mid
        else:
            upper = mid
    return CTX.divide(CTX.add(lower, upper), Decimal(2))


def hold_to_maturity(
    *,
    quantity: Decimal,
    face_value: Decimal,
    clean_price_fraction: Decimal,
    accrued_per_unit: Decimal | None,
    purchase_fee: Decimal,
    coupon_flows: Sequence[DatedCashFlow],
    amortization_flows: Sequence[DatedCashFlow] = (),
    redemption_amount: Decimal,
    redemption_date: date | None = None,
    purchase_date: date,
    tax_amount: Decimal | None,
    inflation_rate: Decimal | None = None,
) -> CalculationResult:
    """MTH-OFZ-001: hold to maturity with confirmed fixed cash flows."""
    if accrued_per_unit is None:
        return CalculationResult.error(OFZ001_ID, METHOD_VERSION, FIELD_REQUIRED, "accrued_per_unit")
    if quantity <= 0 or face_value <= 0:
        return CalculationResult.error(OFZ001_ID, METHOD_VERSION, INVALID_AMOUNT, "quantity")

    clean_purchase = CTX.multiply(CTX.multiply(quantity, face_value), clean_price_fraction)
    accrued_purchase = CTX.multiply(quantity, accrued_per_unit)
    initial_outflow = CTX.add(CTX.add(clean_purchase, accrued_purchase), purchase_fee)

    coupon_total = sum((flow.amount for flow in coupon_flows), Decimal(0))
    amortization_total = sum((flow.amount for flow in amortization_flows), Decimal(0))
    future_inflows = CTX.add(CTX.add(coupon_total, amortization_total), redemption_amount)
    gross_result = CTX.add(CTX.subtract(future_inflows, initial_outflow), purchase_fee)

    final_date = redemption_date
    if final_date is None:
        dated = [flow.day for flow in (*coupon_flows, *amortization_flows)]
        final_date = max(dated) if dated else None
    ytm: Decimal | None = None
    ytm_unavailable = False
    if final_date is not None:
        flows = sorted(
            (*coupon_flows, *amortization_flows, DatedCashFlow(final_date, redemption_amount)),
            key=lambda flow: flow.day,
        )
        ytm = yield_to_maturity(
            initial_outflow=initial_outflow, flows=flows, purchase_date=purchase_date
        )
        ytm_unavailable = ytm is None

    if tax_amount is None:
        return CalculationResult.unavailable(
            OFZ001_ID,
            METHOD_VERSION,
            TAX_UNKNOWN,
            {
                "initial_outflow": initial_outflow,
                "future_inflows": future_inflows,
                "gross_result": gross_result,
                "net_result": None,
                "net_return": None,
                "real_return": None,
                "ytm": ytm,
            },
        )
    net_result = CTX.subtract(CTX.subtract(future_inflows, initial_outflow), tax_amount)
    net_return = CTX.divide(net_result, initial_outflow)

    real_return: Decimal | None = None
    real_unavailable = False
    if inflation_rate is not None:
        real_return = CTX.subtract(
            CTX.divide(CTX.add(Decimal(1), net_return), CTX.add(Decimal(1), inflation_rate)),
            Decimal(1),
        )
    else:
        real_unavailable = True

    if ytm_unavailable:
        return CalculationResult.unavailable(
            OFZ001_ID,
            METHOD_VERSION,
            NO_UNIQUE_YTM,
            {
                "initial_outflow": initial_outflow,
                "future_inflows": future_inflows,
                "gross_result": gross_result,
                "net_result": net_result,
                "net_return": net_return,
                "real_return": real_return,
                "ytm": None,
            },
        )
    if real_unavailable:
        return CalculationResult.unavailable(
            OFZ001_ID,
            METHOD_VERSION,
            "INFLATION_UNKNOWN",
            {
                "initial_outflow": initial_outflow,
                "future_inflows": future_inflows,
                "gross_result": gross_result,
                "net_result": net_result,
                "net_return": net_return,
                "real_return": None,
                "ytm": ytm,
            },
        )
    return CalculationResult.ok(
        OFZ001_ID,
        METHOD_VERSION,
        {
            "initial_outflow": initial_outflow,
            "future_inflows": future_inflows,
            "gross_result": gross_result,
            "net_result": net_result,
            "net_return": net_return,
            "real_return": real_return,
            "ytm": ytm,
        },
    )


def early_sale(
    *,
    quantity: Decimal,
    remaining_face: Decimal,
    scenario_clean_price_fraction: Decimal | None,
    scenario_accrued_per_unit: Decimal | None,
    sale_fee: Decimal,
    initial_outflow: Decimal,
    tax_amount: Decimal | None,
) -> CalculationResult:
    """MTH-OFZ-002: scenario early sale; the sale is never executed and the
    scenario price is never presented as a market fact."""
    if scenario_clean_price_fraction is None:
        return CalculationResult.error(
            OFZ002_ID, METHOD_VERSION, FIELD_REQUIRED, "scenario_clean_price_fraction"
        )
    if scenario_accrued_per_unit is None:
        return CalculationResult.error(
            OFZ002_ID, METHOD_VERSION, FIELD_REQUIRED, "scenario_accrued_per_unit"
        )
    if quantity <= 0 or remaining_face <= 0:
        return CalculationResult.error(OFZ002_ID, METHOD_VERSION, INVALID_AMOUNT, "quantity")
    sale_amount = CTX.multiply(
        quantity,
        CTX.add(
            CTX.multiply(remaining_face, scenario_clean_price_fraction),
            scenario_accrued_per_unit,
        ),
    )
    if tax_amount is None:
        return CalculationResult.unavailable(
            OFZ002_ID,
            METHOD_VERSION,
            TAX_UNKNOWN,
            {"sale_amount": sale_amount, "net_result": None},
        )
    net_result = CTX.subtract(
        CTX.subtract(CTX.subtract(sale_amount, sale_fee), initial_outflow), tax_amount
    )
    return CalculationResult.ok(
        OFZ002_ID, METHOD_VERSION, {"sale_amount": sale_amount, "net_result": net_result}
    )
