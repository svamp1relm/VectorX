"""MTH-MET-001 — digital metal in RUB (stage 3, step 4; `04-methods.md` §8).

One provider's ask/bid for the same quantity; ask and bid are never swapped,
an unknown tax never becomes zero, and CBR reference prices are never used
as ask/bid (enforced at the data contour).
"""

from decimal import Decimal

from vectorx.calculation.result import CalculationResult
from vectorx.catalog.errors import INVALID_AMOUNT, TAX_UNKNOWN
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX

METHOD_ID = "MTH-MET-001"
METHOD_VERSION = "1.0.0"


def metal_round_trip(
    *,
    quantity: Decimal,
    buy_ask: Decimal,
    sell_bid: Decimal,
    buy_fee: Decimal,
    sell_fee: Decimal,
    tax_amount: Decimal | None,
) -> CalculationResult:
    if quantity <= 0:
        return CalculationResult.error(METHOD_ID, METHOD_VERSION, INVALID_AMOUNT, "quantity")
    # The ask/bid order rule applies to one simultaneous provider snapshot
    # (enforced at the data contour); buy and sell at different times may
    # legitimately have sell_bid > buy_ask.

    buy_notional = CTX.multiply(quantity, buy_ask)
    sell_notional = CTX.multiply(quantity, sell_bid)
    gross_price_result = CTX.subtract(sell_notional, buy_notional)
    invested_capital = CTX.add(buy_notional, buy_fee)
    if tax_amount is None:
        return CalculationResult.unavailable(
            METHOD_ID,
            METHOD_VERSION,
            TAX_UNKNOWN,
            {
                "buy_notional": buy_notional,
                "sell_notional": sell_notional,
                "gross_price_result": gross_price_result,
                "invested_capital": invested_capital,
                "net_result": None,
                "net_return": None,
            },
        )
    net_result = CTX.subtract(
        CTX.subtract(CTX.subtract(sell_notional, sell_fee), buy_notional),
        CTX.add(buy_fee, tax_amount),
    )
    net_return = CTX.divide(net_result, invested_capital)
    return CalculationResult.ok(
        METHOD_ID,
        METHOD_VERSION,
        {
            "buy_notional": buy_notional,
            "sell_notional": sell_notional,
            "gross_price_result": gross_price_result,
            "invested_capital": invested_capital,
            "net_result": net_result,
            "net_return": net_return,
        },
    )
