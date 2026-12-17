"""Deviation signals of the target balance (stage 5, step 4, S3.2).

A signal is created when the current snapshot breaches the user-defined
tolerance of a class. A signal never creates a trade, an order or any
operation (S3.2); it only explains: what changed, which threshold was
breached, the calculation composition, the data freshness and limitations,
and what the user may do next (the what-if modelling of step 3).

Dedup key is (config, rules version, class, snapshot date): reprocessing
the same snapshot with unchanged numbers is a no-op; changed numbers mark
the previous signal `recalculated` and append a new revision — history is
append-only and nothing is erased. An incomplete or stale snapshot yields
no signal at all («оценка недоступна» instead of a false signal).
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

from vectorx.balance.deviation import BalanceSnapshot, ClassDeviation

SIGNAL_ACTION_WHAT_IF = "what_if"
RISK_NOT_ADVICE = "T-007"


class SignalStatus(str, Enum):
    """`open` — awaiting the user's decision (step 5); `recalculated` — the
    inputs changed and a newer revision exists; the record stays in the
    append-only history."""

    OPEN = "open"
    RECALCULATED = "recalculated"


@dataclass(frozen=True, slots=True)
class BalanceSignal:
    """One deviation signal revision. `detail` is the explainable payload:
    current and target share, the breached threshold, the calculation
    composition (class value, total), the data state and the possible
    actions. Decimals are strings inside the payload (ADR-NEXT-04)."""

    id: int
    config_id: int
    version_id: int
    owner_id: int | None
    class_name: str
    as_of: date
    revision: int
    status: SignalStatus
    detail: dict[str, Any]
    created_at: datetime


def signal_detail(item: ClassDeviation, snapshot: BalanceSnapshot) -> dict[str, Any]:
    """The explainable composition of one signal (S3.2): what changed, the
    breached threshold, the calculation inputs, the data freshness and the
    allowed follow-up — the what-if modelling, never a trade."""
    return {
        "class_name": item.class_name,
        "current_share": str(item.share) if item.share is not None else None,
        "target_share": str(item.target_share),
        "deviation_pp": str(item.deviation_pp) if item.deviation_pp is not None else None,
        "tolerance_pp": str(item.tolerance_pp),
        "class_value": str(item.value),
        "total": str(snapshot.total) if snapshot.total is not None else None,
        "snapshot_status": snapshot.status.value,
        "as_of": snapshot.as_of.isoformat(),
        "limitations": list(snapshot.limitations),
        "stale_positions": snapshot.stale_positions,
        "actions": [SIGNAL_ACTION_WHAT_IF],
        "risks": [RISK_NOT_ADVICE],
        "no_trade": True,
    }


def same_signal_payload(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """Dedup comparison over the numeric and data-state fields; metadata
    like the action list does not participate."""
    keys = (
        "current_share",
        "target_share",
        "deviation_pp",
        "tolerance_pp",
        "class_value",
        "total",
        "snapshot_status",
        "limitations",
        "stale_positions",
    )
    return all(left.get(key) == right.get(key) for key in keys)


# ---- decisions and in-app notifications (stage 5, step 5) ---------------------


class DecisionKind(str, Enum):
    """The explicit user decision on one signal revision (S3.2). Confirmed
    and dismissed are final — a repeated decision is a no-op; `later`
    postpones and allows a subsequent final decision. A decision never
    changes the rules and never initiates an operation."""

    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    LATER = "later"

    @property
    def final(self) -> bool:
        return self is not DecisionKind.LATER


@dataclass(frozen=True, slots=True)
class SignalDecision:
    """One decision record in the append-only history: the signal revision,
    the kind, the optional comment and the timestamp. A decision applies to
    exactly this signal revision — it is never a consent to future signals."""

    id: int
    signal_id: int
    owner_id: int | None
    decision: DecisionKind
    comment: str
    created_at: datetime


NOTIFICATION_SIGNAL_CREATED = "signal_created"
NOTIFICATION_KINDS: tuple[str, ...] = (NOTIFICATION_SIGNAL_CREATED,)


@dataclass(frozen=True, slots=True)
class BalanceNotification:
    """One local in-app message (REG-10 v1). External channels are not
    implemented (C-003 — separate consent). Deduplicated by
    (kind, signal_id): a retry never duplicates the message, and a delivery
    failure never cancels the signal itself."""

    id: int
    owner_id: int | None
    kind: str
    signal_id: int
    payload: dict[str, Any]
    created_at: datetime
    read_at: datetime | None


@dataclass(frozen=True, slots=True)
class NotificationPrefs:
    """Per-owner in-app notification switches. Unsubscribing stops new
    messages of the disabled kinds; the history is never deleted. Without a
    stored row every kind is enabled."""

    owner_id: int | None
    enabled_kinds: tuple[str, ...]
    updated_at: datetime


def notification_payload(signal: BalanceSignal) -> dict[str, Any]:
    """The in-app message body mirrors the signal explanation — no extra
    computation, no advice."""
    return {
        "config_id": signal.config_id,
        "class_name": signal.class_name,
        "as_of": signal.as_of.isoformat(),
        "deviation_pp": signal.detail.get("deviation_pp"),
        "tolerance_pp": signal.detail.get("tolerance_pp"),
        "no_trade": True,
    }
