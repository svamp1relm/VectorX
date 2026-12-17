"""Domain containers of the target-balance contour (stage 5, step 1).

Frozen immutable dataclasses only — no storage or HTTP dependencies
(library-first, `docs/stage-1/01-architecture.md`). Rule versions are
append-versioned: a new edition creates a new `ConfigVersion` and never
rewrites history; the previously activated version stays active until an
explicit replacement (S3.1). Shares are fractions (`0.70` means 70%),
tolerances are percentage points — the two units never mix (glossary §3).
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum

MANUAL_SOURCE_CODE = "SRC-010"


def utc_now() -> datetime:
    return datetime.now(UTC)


class ConfigStatus(str, Enum):
    """Archiving preserves the record and its full history (append-only)."""

    OPEN = "open"
    ARCHIVED = "archived"


class VersionStatus(str, Enum):
    """A draft is saved but produces no signals; exactly one version of a
    config may be ACTIVE at a time; a superseded version stays in history
    and is never reactivated."""

    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"


class ConstraintCode(str, Enum):
    """User-chosen limits honoured by the what-if modelling (S3.3); they
    never turn into an automatic action."""

    NO_NEW_TRADES = "no_new_trades"
    EXPENSE_LIMIT = "expense_limit"
    DEPOSIT_DATES = "deposit_dates"


@dataclass(frozen=True, slots=True)
class BalanceConfig:
    """A user-owned target-balance configuration (S3.1). The changing rules
    live in `ConfigVersion`; the config itself is the stable identity."""

    id: int
    owner_id: int | None
    name: str
    note: str
    status: ConfigStatus
    created_at: datetime
    archived_at: datetime | None


@dataclass(frozen=True, slots=True)
class ClassTarget:
    """One class of the target structure: a user-named class, its target
    share (fraction) and the tolerated deviation in percentage points."""

    class_name: str
    target_share: Decimal
    tolerance_pp: Decimal


@dataclass(frozen=True, slots=True)
class ConfigConstraints:
    """Limits the user attaches to the rules; `expense_limit` caps the total
    explicit expenses of a what-if variant (S3.3)."""

    codes: tuple[str, ...]
    expense_limit: Decimal | None


@dataclass(frozen=True, slots=True)
class ConfigVersion:
    """One version of the target rules. A draft may hold an inconsistent
    sum of shares — activation is a separate validated action (S3.1)."""

    id: int
    config_id: int
    version: int
    supersedes_id: int | None
    status: VersionStatus
    targets: tuple[ClassTarget, ...]
    review_horizon_days: int | None
    constraints: ConfigConstraints
    created_at: datetime
    activated_at: datetime | None


@dataclass(frozen=True, slots=True)
class Classification:
    """An explicit assignment of one position to one class. Ambiguity is
    never guessed: a position without a class blocks activation (S3.1)."""

    id: int
    config_id: int
    position_id: int
    class_name: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ConfigDetail:
    """A config with its versions, covered accounts and classifications —
    the read unit of step 1."""

    config: BalanceConfig
    versions: tuple[ConfigVersion, ...]
    account_ids: tuple[int, ...]
    classifications: tuple[Classification, ...]
