"""Deposit methods (stage 3, step 2): MTH-DEP-001/002/003 (`04-methods.md` §3–5)."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from vectorx.calculation.result import CalculationResult
from vectorx.catalog.errors import FIELD_REQUIRED, INVALID_AMOUNT, TAX_UNKNOWN
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX

DEP001_ID = "MTH-DEP-001"
DEP002_ID = "MTH-DEP-002"
DEP003_ID = "MTH-DEP-003"
METHOD_VERSION = "1.0.0"
ROUNDED_METHOD_VERSION = "1.1.0"


@dataclass(frozen=True, slots=True)
class RoundingPolicy:
    """Contractual interest rounding; only explicit bank rules are allowed."""

    decimal_places: int
    mode: str = "half_up"

    def quantize(self, amount: Decimal) -> Decimal:
        if self.mode != "half_up":
            raise ValueError(f"unsupported rounding mode: {self.mode}")
        quantum = Decimal(1).scaleb(-self.decimal_places)
        return amount.quantize(quantum, rounding=ROUND_HALF_UP)


def simple_deposit(
    *,
    principal: Decimal,
    annual_rate: Decimal,
    actual_days: int,
    year_basis: int,
    fee_amount: Decimal,
    tax_amount: Decimal | None,
    rounding: RoundingPolicy | None = None,
) -> CalculationResult:
    """MTH-DEP-001: simple ACT/year_basis interest, no capitalization.
    `tax_amount=None` keeps the gross result and nulls the net one."""
    if principal <= 0:
        return CalculationResult.error(DEP001_ID, METHOD_VERSION, INVALID_AMOUNT, "principal")
    if actual_days < 0 or year_basis <= 0:
        return CalculationResult.error(DEP001_ID, METHOD_VERSION, "INVALID_PERIOD", "actual_days")
    gross_interest = CTX.multiply(
        CTX.multiply(principal, annual_rate), CTX.divide(Decimal(actual_days), Decimal(year_basis))
    )
    if rounding is not None:
        gross_interest = rounding.quantize(gross_interest)
    method_version = ROUNDED_METHOD_VERSION if rounding is not None else METHOD_VERSION
    gross_ending = CTX.add(principal, gross_interest)
    if tax_amount is None:
        return CalculationResult.unavailable(
            DEP001_ID,
            method_version,
            TAX_UNKNOWN,
            {
                "gross_interest": gross_interest,
                "gross_ending": gross_ending,
                "net_result": None,
                "net_ending": None,
                "net_return": None,
            },
        )
    net_result = CTX.subtract(CTX.subtract(gross_interest, fee_amount), tax_amount)
    net_ending = CTX.add(principal, net_result)
    net_return = CTX.divide(net_result, principal)
    return CalculationResult.ok(
        DEP001_ID,
        method_version,
        {
            "gross_interest": gross_interest,
            "gross_ending": gross_ending,
            "net_result": net_result,
            "net_ending": net_ending,
            "net_return": net_return,
        },
    )


class EventOrder(str, Enum):
    """Event timing within a period; never chosen for the better result."""

    ACCRUE_FIRST = "accrue_first"
    EVENTS_FIRST = "events_first"


@dataclass(frozen=True, slots=True)
class CapitalizationPeriod:
    actual_days: int
    annual_rate: Decimal
    deposits: Decimal = Decimal(0)
    withdrawals: Decimal = Decimal(0)
    fees: Decimal = Decimal(0)
    event_order: EventOrder = EventOrder.ACCRUE_FIRST


def capitalizing_deposit(
    *,
    principal: Decimal,
    year_basis: int,
    periods: Sequence[CapitalizationPeriod],
    rounding: RoundingPolicy | None = None,
) -> CalculationResult:
    """MTH-DEP-002: per-period interest on the opening balance with dated
    additional flows; a negative balance is forbidden."""
    if principal <= 0:
        return CalculationResult.error(DEP002_ID, METHOD_VERSION, INVALID_AMOUNT, "principal")
    if year_basis <= 0:
        return CalculationResult.error(DEP002_ID, METHOD_VERSION, "INVALID_PERIOD", "year_basis")
    balance = principal
    total_interest = Decimal(0)
    for period in periods:
        if period.event_order == EventOrder.EVENTS_FIRST:
            balance = CTX.add(CTX.subtract(balance, period.withdrawals), period.deposits)
        interest = CTX.multiply(
            CTX.multiply(balance, period.annual_rate),
            CTX.divide(Decimal(period.actual_days), Decimal(year_basis)),
        )
        if rounding is not None:
            interest = rounding.quantize(interest)
        balance = CTX.add(balance, interest)
        total_interest = CTX.add(total_interest, interest)
        if period.event_order == EventOrder.ACCRUE_FIRST:
            balance = CTX.add(CTX.subtract(balance, period.withdrawals), period.deposits)
        balance = CTX.subtract(balance, period.fees)
        if balance < 0:
            return CalculationResult.error(DEP002_ID, METHOD_VERSION, INVALID_AMOUNT, "balance")
    return CalculationResult.ok(
        DEP002_ID,
        ROUNDED_METHOD_VERSION if rounding is not None else METHOD_VERSION,
        {"ending_balance": balance, "gross_interest": total_interest},
    )


def early_redemption(
    *,
    principal: Decimal,
    early_redemption_amount: Decimal | None,
    fee_amount: Decimal = Decimal(0),
    tax_amount: Decimal | None = Decimal(0),
) -> CalculationResult:
    """MTH-DEP-003: early closure uses the confirmed bank amount only — the
    original rate is never applied instead (`04-methods.md` §5)."""
    if early_redemption_amount is None:
        return CalculationResult.error(
            DEP003_ID, METHOD_VERSION, FIELD_REQUIRED, "early_redemption_amount"
        )
    if principal <= 0:
        return CalculationResult.error(DEP003_ID, METHOD_VERSION, INVALID_AMOUNT, "principal")
    if tax_amount is None:
        return CalculationResult.unavailable(
            DEP003_ID, METHOD_VERSION, TAX_UNKNOWN, {"net_result": None}
        )
    net_result = CTX.subtract(CTX.subtract(early_redemption_amount, principal), fee_amount)
    net_result = CTX.subtract(net_result, tax_amount)
    return CalculationResult.ok(DEP003_ID, METHOD_VERSION, {"net_result": net_result})


def remaining_insurance_limit(
    *,
    verified_general_limit: Decimal | None,
    eligible_existing_balance: Decimal | None,
) -> Decimal | None:
    """Informational remainder of the deposit-insurance limit — not a payout
    guarantee; None when the limit or the balance composition is unconfirmed."""
    if verified_general_limit is None or eligible_existing_balance is None:
        return None
    return max(Decimal(0), CTX.subtract(verified_general_limit, eligible_existing_balance))
