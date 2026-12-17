"""Domain containers of the capital-accounts contour (stage 4, step 1).

Frozen immutable dataclasses only — no storage or HTTP dependencies
(library-first, `docs/stage-1/01-architecture.md`). Position values are
versioned: a correction creates a new `PositionVersion` and never rewrites
history (S2.1). Absent values stay `None` with a machine reason — never a
substituted zero; `AssetKind.UNSUPPORTED` marks an asset without assigning
it a value.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum

MANUAL_SOURCE_CODE = "SRC-010"


def utc_now() -> datetime:
    return datetime.now(UTC)


class AccountKind(str, Enum):
    CASH = "cash"
    DEPOSIT = "deposit"
    BROKERAGE = "brokerage"
    METAL = "metal"
    CRYPTO = "crypto"
    OTHER = "other"


class AccountStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class AssetKind(str, Enum):
    """Kind of a held asset; `UNSUPPORTED` keeps the asset visible without a
    zero value (S2.1 alternative path)."""

    CURRENCY = "currency"
    DEPOSIT = "deposit"
    SECURITY = "security"
    METAL = "metal"
    CRYPTO = "crypto"
    UNSUPPORTED = "unsupported"


class EntryStatus(str, Enum):
    """A draft is saved but excluded from any aggregate view (S2.1)."""

    DRAFT = "draft"
    CONFIRMED = "confirmed"


class SavingsDepositStatus(str, Enum):
    """Lifecycle of a recorded deposit. Passing the maturity date does not
    change this status: money, renewal and availability require a user action."""

    ACTIVE = "active"
    CLOSED = "closed"
    EXTENDED = "extended"


@dataclass(frozen=True, slots=True)
class Account:
    """A user-owned account (S2.1): organization, kind, original currency and
    lifecycle status. Archiving preserves the record and its history."""

    id: int
    owner_id: int | None
    organization: str
    kind: AccountKind
    name: str
    currency: str
    status: AccountStatus
    note: str
    created_at: datetime
    archived_at: datetime | None


@dataclass(frozen=True, slots=True)
class Position:
    """Identity of a held position inside an account; the changing values
    live in `PositionVersion`."""

    id: int
    account_id: int
    asset_kind: AssetKind
    asset_ref: str
    unit: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PositionVersion:
    """One version of a position value. `price=None` means the valuation
    price is unknown — it is never replaced by zero. Provenance of a manual
    entry is `source_code` (SRC-010 by default) plus `created_at`."""

    id: int
    position_id: int
    version: int
    supersedes_id: int | None
    quantity: Decimal
    price: Decimal | None
    price_currency: str | None
    price_as_of: date | None
    source_code: str
    status: EntryStatus
    note: str
    import_id: int | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PositionView:
    """A position with its current version — the read unit of step 1."""

    position: Position
    current: PositionVersion


@dataclass(frozen=True, slots=True)
class SavingsDeposit:
    """Pilot deposit metadata attached one-to-one to a capital position.

    The placed amount is never duplicated here: it is the current position
    version quantity. ``request_hash`` makes a repeated client request with
    the same key but a different payload an explicit conflict.
    """

    id: int
    owner_id: int | None
    account_id: int
    position_id: int
    request_key: str | None
    request_hash: str | None
    deposit_terms_id: int | None
    product_name: str
    opening_date: date | None
    maturity_date: date | None
    status: SavingsDepositStatus
    closed_at: datetime | None
    closed_on: date | None
    closed_reason: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SavingsDepositView:
    """Read projection of one recorded deposit."""

    deposit: SavingsDeposit
    account: Account
    position: Position
    current: PositionVersion


@dataclass(frozen=True, slots=True)
class SavingsDepositCreateInput:
    owner_id: int | None
    request_key: str
    request_hash: str
    organization: str
    product_name: str
    amount: Decimal
    currency: str
    opening_date: date | None
    maturity_date: date
    deposit_terms_id: int | None
    note: str


@dataclass(frozen=True, slots=True)
class SavingsDepositCorrectionInput:
    organization: str
    product_name: str
    amount: Decimal
    currency: str
    opening_date: date | None
    maturity_date: date | None
    deposit_terms_id: int | None
    note: str


@dataclass(frozen=True, slots=True)
class SavingsDepositWriteResult:
    view: SavingsDepositView
    created: bool


@dataclass(frozen=True, slots=True)
class SavingsDepositExtensionResult:
    old: SavingsDepositView
    new: SavingsDepositWriteResult


@dataclass(frozen=True, slots=True)
class SavingsDepositVersion:
    """Append-only history of deposit metadata. Amount history remains in
    ``PositionVersion`` — there is only one source for the placed amount."""

    id: int
    deposit_id: int
    version: int
    supersedes_id: int | None
    deposit_terms_id: int | None
    product_name: str
    opening_date: date | None
    maturity_date: date | None
    status: SavingsDepositStatus
    closed_on: date | None
    reason: str
    created_at: datetime


class ImportStatus(str, Enum):
    """An import is applied only after an explicit confirmation (S2.2)."""

    PREVIEW = "preview"
    CONFIRMED = "confirmed"


class ImportRowStatus(str, Enum):
    VALID = "valid"
    ERROR = "error"
    DUPLICATE = "duplicate"
    IMPORTED = "imported"


@dataclass(frozen=True, slots=True)
class ImportSession:
    """One file import session. Re-importing identical content for the same
    account returns the existing session (idempotency by content hash)."""

    id: int
    owner_id: int | None
    account_id: int
    filename: str
    format: str
    content_hash: str
    mapping: dict
    status: ImportStatus
    report: dict
    created_at: datetime
    confirmed_at: datetime | None


@dataclass(frozen=True, slots=True)
class ImportRow:
    """One parsed file row with its validation status; `payload` holds the
    canonical column values. A duplicate is reported, never merged silently."""

    id: int
    import_id: int
    row_no: int
    status: ImportRowStatus
    reason: str
    payload: dict
    position_id: int | None


@dataclass(frozen=True, slots=True)
class ImportPreview:
    """An import session with its parsed rows — the preview and the report
    read unit (S2.2)."""

    session: ImportSession
    rows: tuple[ImportRow, ...]


class FlowKind(str, Enum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"


class TransferStatus(str, Enum):
    """Cancelling keeps the record and its history (append-only audit)."""

    ACTIVE = "active"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class CashFlow:
    """A money flow of an account (S2.3). A flow linked to an active transfer
    is internal: never income/expense of the capital."""

    id: int
    account_id: int
    kind: FlowKind
    amount: Decimal
    currency: str
    occurred_on: date
    note: str
    transfer_id: int | None
    source_code: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Transfer:
    """An explicit link between a withdrawal on one own account and a deposit
    on another (double-counting exclusion, S2.3). Linking is always a user's
    action — ambiguous pairs are never linked automatically."""

    id: int
    owner_id: int | None
    outflow_id: int
    inflow_id: int
    status: TransferStatus
    note: str
    created_at: datetime
    cancelled_at: datetime | None


class ConnectionStatus(str, Enum):
    """Sync state of a read-only connection (S2.4). A failure never clears
    the last confirmed values; `revoked` stops all updates."""

    ACTIVE = "active"
    SYNC_ERROR = "sync_error"
    TOKEN_EXPIRED = "token_expired"
    INSUFFICIENT_SCOPES = "insufficient_scopes"
    DISCREPANCY = "discrepancy"
    REVOKED = "revoked"


@dataclass(frozen=True, slots=True)
class Connection:
    """A read-only provider connection bound to one account (S2.4). The
    encrypted token is never part of the domain model: it is readable only
    through the repository's secret accessor at sync time."""

    id: int
    owner_id: int | None
    account_id: int
    provider: str
    status: ConnectionStatus
    scopes: tuple[str, ...]
    last_synced_at: datetime | None
    last_error: str
    created_at: datetime
    revoked_at: datetime | None


class ReconciliationStatus(str, Enum):
    """A mismatch stays visible until the user resolves it explicitly —
    there is no automatic resolution (S2.3)."""

    MATCH = "match"
    MISMATCH = "mismatch"
    RESOLVED = "resolved"


class ReconciliationResolution(str, Enum):
    """Which side of a mismatch the user confirmed as truth."""

    STATEMENT = "statement"
    CURRENT = "current"


@dataclass(frozen=True, slots=True)
class Reconciliation:
    """One reconciliation check: the statement/confirmed value against the
    recorded one (S2.3). The record is kept with its resolution history."""

    id: int
    account_id: int
    position_id: int
    expected: Decimal
    actual: Decimal
    status: ReconciliationStatus
    resolution: ReconciliationResolution | None
    note: str
    source_code: str
    created_at: datetime
    resolved_at: datetime | None

