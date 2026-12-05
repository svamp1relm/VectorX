"""Domain containers of the data catalog contour (stage 2, step 1).

Frozen immutable dataclasses only — no storage or HTTP dependencies
(library-first, `docs/stage-1/01-architecture.md`). Every conditional entity
carries an effective range (`valid_from`/`valid_to`), a snapshot reference
and a version: editing creates a new version and never rewrites history
(`docs/stage-2/01-data-model.md`). Absent values stay `None` with a machine
reason — never a substituted zero.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum


def utc_now() -> datetime:
    return datetime.now(UTC)


class DataStatus(str, Enum):
    """Read-model status of a value (`02-glossary.md` §12)."""

    OK = "ok"
    PARTIAL = "partial"
    STALE = "stale"
    QUARANTINED = "quarantined"


class AssetForm(str, Enum):
    """Legal form of a digital metal holding (FLD-030)."""

    OMS = "oms"
    BAR = "bar"
    COIN = "coin"
    CFA = "cfa"


class PriceKind(str, Enum):
    """`reference` is a context price (e.g. CBR accounting price, SRC-004) and
    never substitutes a provider's ask/bid; `scenario` is a what-if input."""

    ACTUAL = "actual"
    SCENARIO = "scenario"
    REFERENCE = "reference"


class InsuranceStatus(str, Enum):
    INSURED = "insured"
    NOT_INSURED = "not_insured"
    UNKNOWN = "unknown"


class InstrumentKind(str, Enum):
    OFZ = "ofz"
    BOND = "bond"
    STOCK = "stock"
    ETF = "etf"
    OTHER = "other"


class OfzEventKind(str, Enum):
    """Versioned corporate events of an issue (stage 2, step 5)."""

    AMORTIZATION = "amortization"
    OFFER = "offer"
    DEFAULT = "default"


class CalendarDayKind(str, Enum):
    WORKDAY = "workday"
    WEEKEND = "weekend"
    HOLIDAY = "holiday"


@dataclass(frozen=True, slots=True)
class Provenance:
    """Mandatory metadata layer of every value (stage 2, step 4)."""

    source_code: str
    as_of: datetime
    received_at: datetime
    snapshot_version: str
    normalization_version: str


@dataclass(frozen=True, slots=True)
class DataSource:
    id: int
    code: str
    name: str
    admission: dict | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """A confirmed document of the owner (contract, statement, tariff)."""

    id: int
    source_id: int
    owner_id: int | None
    url: str | None
    document_date: date | None
    document_version: str | None
    content_hash: str
    description: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Snapshot:
    """An immutable source snapshot; `content_hash` is its `snapshot_version`."""

    id: int
    source_id: int
    document_id: int | None
    owner_id: int | None
    content_hash: str
    as_of: datetime
    received_at: datetime
    status: DataStatus
    status_reason: str
    payload: dict
    normalization_version: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class FieldValue:
    """One field of a snapshot with provenance; `value_*` all None + a reason
    means "absent" (`FIELD_REQUIRED` …) — never a zero substitution."""

    id: int
    snapshot_id: int
    entity_kind: str
    entity_ref: str
    field_code: str
    value_numeric: Decimal | None
    value_text: str | None
    value_date: date | None
    currency: str | None
    status: DataStatus
    status_reason: str


@dataclass(frozen=True, slots=True)
class Bank:
    id: int
    name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Broker:
    id: int
    name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Instrument:
    id: int
    isin: str
    kind: InstrumentKind
    name: str
    currency: str
    issuer: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Account:
    """Reference type only; the capital contour is stage 4."""

    id: int
    owner_id: int | None
    kind: str
    name: str
    currency: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Coupon:
    date: date
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Amortization:
    date: date
    amount: Decimal


@dataclass(frozen=True, slots=True)
class DepositTerms:
    """Versioned deposit conditions (FLD-010–FLD-018). `annual_rate=None`
    means the rate is `unknown` — calculation is then forbidden."""

    id: int
    bank_id: int
    product_name: str
    owner_id: int | None
    currency: str
    annual_rate: Decimal | None
    year_basis: int | None
    capitalization: dict | None
    early_redemption_terms: dict | None
    insurance_status: InsuranceStatus
    valid_from: date
    valid_to: date | None
    snapshot_id: int
    version: int
    supersedes_id: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OfzTerms:
    """Versioned OFZ issue parameters (FLD-020–FLD-029)."""

    id: int
    instrument_id: int
    face_value: Decimal
    currency: str
    issue_date: date
    maturity_date: date
    redemption_amount: Decimal | None
    coupon_schedule: tuple[Coupon, ...]
    amortization_schedule: tuple[Amortization, ...]
    valid_from: date
    valid_to: date | None
    snapshot_id: int
    version: int
    supersedes_id: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OfzEvent:
    id: int
    instrument_id: int
    kind: OfzEventKind
    event_date: date
    payload: dict
    snapshot_id: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MetalTerms:
    """Provider ask/bid for a digital metal (FLD-030–FLD-034). CBR accounting
    prices are never stored here — they live in `quotes` as `reference`."""

    id: int
    provider_name: str
    owner_id: int | None
    metal: str
    unit: str
    asset_form: AssetForm
    ask: Decimal | None
    bid: Decimal | None
    currency: str
    valid_from: date
    valid_to: date | None
    snapshot_id: int
    version: int
    supersedes_id: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Quote:
    id: int
    instrument_id: int | None
    metal: str | None
    unit: str | None
    price_kind: PriceKind
    price: Decimal
    currency: str
    as_of: datetime
    snapshot_id: int
    owner_id: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TaxRule:
    """A versioned tax regime; selection is by calculation date and old
    calculations are never silently rewritten (stage 2, step 7)."""

    id: int
    kind: str
    jurisdiction: str
    rule_version: str
    valid_from: date
    valid_to: date | None
    payload: dict
    snapshot_id: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TariffRule:
    id: int
    subject_kind: str
    subject_ref: str
    rule_version: str
    valid_from: date
    valid_to: date | None
    payload: dict
    snapshot_id: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class CalendarDay:
    id: int
    calendar_id: str
    day: date
    kind: CalendarDayKind
    snapshot_id: int
