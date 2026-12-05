"""Decimal money contract tests (stage 2): currency is mandatory, binary
float is rejected, mixed currencies without a confirmed FX rate are refused
with `INCOMPARABLE_FLOWS` (`02-glossary.md` §3)."""

from datetime import date
from decimal import Decimal

import pytest

from vectorx.catalog.errors import INCOMPARABLE_FLOWS, INVALID_AMOUNT, CatalogError
from vectorx.catalog.money import FxRate, Money, display_round, parse_decimal


def test_money_add_same_currency():
    total = Money(Decimal("1.10"), "RUB") + Money(Decimal("2.20"), "RUB")
    assert total == Money(Decimal("3.30"), "RUB")


def test_money_mixed_currencies_rejected():
    with pytest.raises(CatalogError) as excinfo:
        Money(Decimal(1), "RUB") + Money(Decimal(1), "USD")
    assert excinfo.value.reason == INCOMPARABLE_FLOWS


def test_money_convert_with_confirmed_fx():
    fx = FxRate("USD", "RUB", Decimal("90.5"), date(2026, 1, 15), "SRC-010")
    converted = Money(Decimal(2), "USD").convert(fx)
    assert converted.amount == Decimal("181.0")
    assert converted.currency == "RUB"


def test_money_convert_mismatched_rate_rejected():
    fx = FxRate("EUR", "RUB", Decimal(100), date(2026, 1, 15), "SRC-010")
    with pytest.raises(CatalogError) as excinfo:
        Money(Decimal(2), "USD").convert(fx)
    assert excinfo.value.reason == INCOMPARABLE_FLOWS


def test_parse_decimal_rejects_float():
    with pytest.raises(CatalogError) as excinfo:
        parse_decimal(0.1)
    assert excinfo.value.reason == INVALID_AMOUNT


def test_parse_decimal_rejects_non_finite():
    with pytest.raises(CatalogError):
        parse_decimal("NaN")


def test_display_round_is_presentation_only():
    assert display_round(Decimal("10.005")) == Decimal("10.01")
    assert display_round(Decimal("10.004")) == Decimal("10.00")
