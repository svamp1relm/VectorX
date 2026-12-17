"""Source adapter contracts (stage 2, steps 2–3).

An adapter is admitted only after its admission is recorded (rights, limits,
retry/timeout, response schema, freshness threshold, quarantine rules —
ADR-NEXT-08, `docs/stage-2/02-source-admission.md`). Stage-2 adapters are
import-only: raw content is handed in explicitly (user document or a verified
series file); scraping and network access are not part of this contour
(`05-sources.md` rule 2). Every adapter normalizes a raw snapshot
deterministically — the contract test replays a golden snapshot.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from vectorx.catalog.models import (
    AssetForm,
    CalendarDayKind,
    InsuranceStatus,
    OfzEventKind,
    PriceKind,
)
from vectorx.catalog.normalization import FieldValueInput


@dataclass(frozen=True, slots=True)
class Admission:
    """Recorded admission of one source (ADR-NEXT-08)."""

    source_code: str
    rights: str
    rate_limits: str
    retry_timeout: str
    response_schema: str
    freshness_days: int | None
    quarantine_rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DepositTermsInput:
    bank_name: str
    product_name: str
    variant_code: str | None
    currency: str
    min_amount: Decimal | None
    max_amount: Decimal | None
    annual_rate: Decimal | None
    year_basis: int | None
    term_days: int | None
    accrual_method: str | None
    payout_date_rule: str | None
    capitalization: dict | None
    fees: dict | None
    availability_terms: dict | None
    rounding: dict | None
    early_redemption_terms: dict | None
    insurance_status: InsuranceStatus
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class MetalTermsInput:
    provider_name: str
    metal: str
    unit: str
    asset_form: AssetForm
    ask: Decimal | None
    bid: Decimal | None
    currency: str
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class QuoteInput:
    instrument_isin: str | None
    metal: str | None
    unit: str | None
    price_kind: PriceKind
    price: Decimal
    currency: str
    as_of: date


@dataclass(frozen=True, slots=True)
class OfzCashFlow:
    day: date
    amount: Decimal


@dataclass(frozen=True, slots=True)
class OfzTermsInput:
    isin: str
    name: str
    face_value: Decimal
    currency: str
    issue_date: date
    maturity_date: date
    redemption_amount: Decimal | None
    coupon_schedule: tuple[OfzCashFlow, ...]
    amortization_schedule: tuple[OfzCashFlow, ...]
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class OfzEventInput:
    isin: str
    kind: OfzEventKind
    event_date: date
    payload: dict


@dataclass(frozen=True, slots=True)
class AccountInput:
    kind: str
    name: str
    currency: str


@dataclass(frozen=True, slots=True)
class KeyRatePoint:
    day: date
    rate: Decimal


@dataclass(frozen=True, slots=True)
class CalendarDayInput:
    calendar_id: str
    day: date
    kind: CalendarDayKind


@dataclass(frozen=True, slots=True)
class AdapterOutput:
    """Normalized content of one snapshot (deterministic for a given input)."""

    field_values: tuple[FieldValueInput, ...] = ()
    deposit_terms: tuple[DepositTermsInput, ...] = ()
    metal_terms: tuple[MetalTermsInput, ...] = ()
    quotes: tuple[QuoteInput, ...] = ()
    ofz_terms: tuple[OfzTermsInput, ...] = ()
    ofz_events: tuple[OfzEventInput, ...] = ()
    accounts: tuple[AccountInput, ...] = ()
    key_rate_series: tuple[KeyRatePoint, ...] = ()
    calendar_days: tuple[CalendarDayInput, ...] = ()


class SourceAdapter(Protocol):
    """Normalizes raw snapshot content into an `AdapterOutput`."""

    source_code: str

    def normalize(self, payload: dict) -> AdapterOutput: ...
