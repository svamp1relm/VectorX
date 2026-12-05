"""Decimal money contract of the product contour (stage 2).

Implements ADR-NEXT-04 (`docs/stage-2/01-data-model.md` section 2): money,
rates and FX are `Decimal` with a precision-40 context; currency is a
mandatory part of a monetary value, and mixing currencies without a
confirmed rate and date is rejected with `INCOMPARABLE_FLOWS`.
Binary float is never used in this contour.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation

from vectorx.catalog.errors import INCOMPARABLE_FLOWS, INVALID_AMOUNT, CatalogError

CALCULATION_CONTEXT = Context(prec=40, rounding=ROUND_HALF_UP)

DISPLAY_QUANT = Decimal("0.01")


def parse_decimal(value: str | int | Decimal) -> Decimal:
    """Parse a decimal from its string/int form; float input is rejected."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        raise CatalogError(
            INVALID_AMOUNT, "binary float is not allowed in the product contour"
        )
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise CatalogError(INVALID_AMOUNT, f"invalid decimal value: {value!r}") from exc
    if not result.is_finite():
        raise CatalogError(INVALID_AMOUNT, f"non-finite decimal value: {value!r}")
    return result


def display_round(amount: Decimal) -> Decimal:
    """Presentation-only rounding (kopecks, ROUND_HALF_UP); never a calc input."""
    return amount.quantize(DISPLAY_QUANT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class FxRate:
    """A confirmed conversion rate with provenance (`02-glossary.md` §3.7)."""

    base_currency: str
    quote_currency: str
    rate: Decimal
    as_of: date
    source_code: str


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def _require_same_currency(self, other: "Money") -> None:
        if self.currency != other.currency:
            raise CatalogError(
                INCOMPARABLE_FLOWS,
                f"cannot combine {self.currency} with {other.currency} without an FX rate",
            )

    def __add__(self, other: "Money") -> "Money":
        self._require_same_currency(other)
        return Money(CALCULATION_CONTEXT.add(self.amount, other.amount), self.currency)

    def __sub__(self, other: "Money") -> "Money":
        self._require_same_currency(other)
        return Money(CALCULATION_CONTEXT.subtract(self.amount, other.amount), self.currency)

    def convert(self, fx: FxRate) -> "Money":
        """Convert via a confirmed rate; the rate date is part of the result's
        provenance and is never presented as a guaranteed future deal rate."""
        if self.currency != fx.base_currency:
            raise CatalogError(
                INCOMPARABLE_FLOWS,
                f"FX rate {fx.base_currency}/{fx.quote_currency} does not match {self.currency}",
            )
        return Money(CALCULATION_CONTEXT.multiply(self.amount, fx.rate), fx.quote_currency)
