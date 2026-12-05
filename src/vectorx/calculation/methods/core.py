"""MTH-CORE-001 — nominal and real return over one horizon (`04-methods.md` §2)."""

from decimal import Decimal

from vectorx.calculation.result import CalculationResult
from vectorx.catalog.errors import INFLATION_UNKNOWN, INVALID_AMOUNT
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX

METHOD_ID = "MTH-CORE-001"
METHOD_VERSION = "1.0.0"


def nominal_and_real_return(
    *,
    net_money_result: Decimal,
    invested_capital: Decimal,
    inflation_rate: Decimal | None,
) -> CalculationResult:
    """`nominal_return = net/invested`; `real = (1+nominal)/(1+inflation)-1`.
    Unknown inflation keeps the nominal result and nulls the real one."""
    if invested_capital <= 0:
        return CalculationResult.error(METHOD_ID, METHOD_VERSION, INVALID_AMOUNT, "invested_capital")
    nominal = CTX.divide(net_money_result, invested_capital)
    if inflation_rate is None:
        return CalculationResult.unavailable(
            METHOD_ID,
            METHOD_VERSION,
            INFLATION_UNKNOWN,
            {"nominal_return": nominal, "real_return": None},
        )
    real = CTX.subtract(
        CTX.divide(CTX.add(Decimal(1), nominal), CTX.add(Decimal(1), inflation_rate)),
        Decimal(1),
    )
    return CalculationResult.ok(
        METHOD_ID, METHOD_VERSION, {"nominal_return": nominal, "real_return": real}
    )
