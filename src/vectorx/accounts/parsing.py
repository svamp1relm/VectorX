"""Shared input parsing of the capital-accounts contour (stage 4).

One validation path for manual entry (S2.1), file imports (S2.2) and
provider sync (S2.4): invalid numbers and currencies are rejected, an
unknown price stays `None` with empty metadata — never a zero.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from vectorx.accounts.errors import (
    FIELD_REQUIRED,
    INVALID_AMOUNT,
    INVALID_CURRENCY,
    AccountsError,
)


def parse_enum(enum_type, raw: str, field: str):
    try:
        return enum_type(raw)
    except ValueError as exc:
        allowed = ", ".join(member.value for member in enum_type)
        raise AccountsError(
            FIELD_REQUIRED, f"unknown {field} {raw!r}; allowed: {allowed}"
        ) from exc


def parse_currency(raw: str) -> str:
    code = raw.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise AccountsError(INVALID_CURRENCY, f"invalid currency code {raw!r}")
    return code


def parse_decimal(raw: str, field: str) -> Decimal:
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise AccountsError(INVALID_AMOUNT, f"invalid decimal {field}: {raw!r}") from exc
    if not value.is_finite():
        raise AccountsError(INVALID_AMOUNT, f"non-finite decimal {field}: {raw!r}")
    return value


def parse_position_values(
    quantity: str,
    price: str | None,
    price_currency: str | None,
    price_as_of: date | None,
) -> tuple[Decimal, Decimal | None, str | None]:
    """Unknown price stays `None` with its metadata empty — never a zero.
    A known price requires its currency and date (S2.1 inputs)."""
    quantity_value = parse_decimal(quantity, "quantity")
    if quantity_value <= 0:
        raise AccountsError(INVALID_AMOUNT, f"quantity must be positive, got {quantity!r}")
    if price is None:
        if price_currency is not None or price_as_of is not None:
            raise AccountsError(
                FIELD_REQUIRED, "price is required when price_currency/price_as_of are given"
            )
        return quantity_value, None, None
    price_value = parse_decimal(price, "price")
    if price_value <= 0:
        raise AccountsError(INVALID_AMOUNT, f"price must be positive, got {price!r}")
    if price_currency is None:
        raise AccountsError(FIELD_REQUIRED, "price_currency is required with price")
    if price_as_of is None:
        raise AccountsError(FIELD_REQUIRED, "price_as_of is required with price")
    return quantity_value, price_value, parse_currency(price_currency)
