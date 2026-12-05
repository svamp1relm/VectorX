"""Valuation of account positions (stage 4, step 3).

A position has a numeric value only with a confirmed price (currency and
date included); conversion into the valuation currency uses only a confirmed
FX rate with provenance (`FxRateRecord`). Without a price or a rate the value
stays `None` with a machine reason — never a zero and never an interpolated
rate (S2.1/S2.3). Drafts and unsupported assets are excluded from totals.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from vectorx.accounts.models import EntryStatus, Position, PositionVersion
from vectorx.catalog.money import CALCULATION_CONTEXT

PRICE_UNKNOWN = "PRICE_UNKNOWN"
FX_UNKNOWN = "FX_UNKNOWN"
DRAFT_EXCLUDED = "DRAFT_EXCLUDED"
UNSUPPORTED_ASSET = "UNSUPPORTED_ASSET"


class ValuationStatus(str, Enum):
    OK = "ok"
    PRICE_UNKNOWN = "price_unknown"
    FX_UNKNOWN = "fx_unknown"
    DRAFT_EXCLUDED = "draft_excluded"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class FxRateRecord:
    """A confirmed conversion rate entered by the owner (SRC-010)."""

    id: int
    owner_id: int | None
    base_currency: str
    quote_currency: str
    rate: Decimal
    as_of: date
    source_code: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PositionValuation:
    position: Position
    version: PositionVersion
    value_original: Decimal | None
    value_currency: str | None
    value_target: Decimal | None
    fx_rate: Decimal | None
    fx_as_of: date | None
    fx_source: str | None
    status: ValuationStatus
    reason: str


@dataclass(frozen=True, slots=True)
class AccountValuation:
    """Valuation of one account; `complete` is False when any position is
    excluded or unvalued — the total never pretends to be full (S2.3)."""

    account_id: int
    target_currency: str
    as_of: date
    total: Decimal | None
    complete: bool
    positions: tuple[PositionValuation, ...]


def select_fx_rate(
    rates: tuple[FxRateRecord, ...], base: str, quote: str, on_date: date
) -> FxRateRecord | None:
    """The latest confirmed rate with `as_of <= on_date`; future rates are
    never used for a past valuation. None means the conversion is unknown."""
    candidates = [
        rate
        for rate in rates
        if rate.base_currency == base and rate.quote_currency == quote and rate.as_of <= on_date
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda rate: (rate.as_of, rate.id))


def _valuation(
    position: Position,
    version: PositionVersion,
    status: ValuationStatus,
    reason: str,
    *,
    value_original: Decimal | None = None,
    value_currency: str | None = None,
    value_target: Decimal | None = None,
    fx_rate: Decimal | None = None,
    fx_as_of: date | None = None,
    fx_source: str | None = None,
) -> PositionValuation:
    return PositionValuation(
        position=position,
        version=version,
        value_original=value_original,
        value_currency=value_currency,
        value_target=value_target,
        fx_rate=fx_rate,
        fx_as_of=fx_as_of,
        fx_source=fx_source,
        status=status,
        reason=reason,
    )


def valuate_position(
    position: Position,
    version: PositionVersion,
    *,
    target_currency: str,
    fx_rates: tuple[FxRateRecord, ...],
    on_date: date,
) -> PositionValuation:
    if version.status == EntryStatus.DRAFT:
        return _valuation(
            position, version, ValuationStatus.DRAFT_EXCLUDED, DRAFT_EXCLUDED
        )
    if position.asset_kind.value == "unsupported":
        return _valuation(position, version, ValuationStatus.UNSUPPORTED, UNSUPPORTED_ASSET)
    if version.price is None:
        return _valuation(position, version, ValuationStatus.PRICE_UNKNOWN, PRICE_UNKNOWN)
    value_original = CALCULATION_CONTEXT.multiply(version.quantity, version.price)
    price_currency = version.price_currency
    if price_currency == target_currency:
        return _valuation(
            position,
            version,
            ValuationStatus.OK,
            "",
            value_original=value_original,
            value_currency=price_currency,
            value_target=value_original,
        )
    rate = select_fx_rate(fx_rates, price_currency, target_currency, on_date)
    if rate is None:
        return _valuation(
            position,
            version,
            ValuationStatus.FX_UNKNOWN,
            FX_UNKNOWN,
            value_original=value_original,
            value_currency=price_currency,
        )
    return _valuation(
        position,
        version,
        ValuationStatus.OK,
        "",
        value_original=value_original,
        value_currency=price_currency,
        value_target=CALCULATION_CONTEXT.multiply(value_original, rate.rate),
        fx_rate=rate.rate,
        fx_as_of=rate.as_of,
        fx_source=rate.source_code,
    )
