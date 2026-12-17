"""Current shares and deviations of the target balance (stage 5, step 2).

The read model sits on top of the stage-4 valuation (`accounts/valuation.py`):
only confirmed prices and FX rates are used, and a value is never substituted
with a zero. When the valuation is incomplete or stale the snapshot is marked
`degraded`/`unavailable` with machine-readable limitations — never a false
deviation (S3.2). Shares are fractions of the valued total, deviations are
percentage points (glossary §3). All computation is backend-side; the
frontend only displays this read model.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from vectorx.accounts.models import Position
from vectorx.accounts.valuation import PositionValuation, ValuationStatus
from vectorx.balance.models import ClassTarget, ConfigVersion
from vectorx.catalog.money import CALCULATION_CONTEXT

HUNDRED = Decimal(100)

PRICE_UNKNOWN = "PRICE_UNKNOWN"
FX_UNKNOWN = "FX_UNKNOWN"
STALE_PRICE = "STALE_PRICE"
UNCLASSIFIED_POSITION = "UNCLASSIFIED_POSITION"
DRAFT_EXCLUDED = "DRAFT_EXCLUDED"
UNSUPPORTED = "UNSUPPORTED"


class SnapshotStatus(str, Enum):
    """`ok` — every covered position is valued, classified and fresh;
    `degraded` — a total exists but gaps make the result unsuitable for
    signals («оценка недоступна», S3.2); `unavailable` — no valued positions
    at all, the total is unknown and shares are null."""

    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class ClassDeviation:
    """One class on one snapshot: current value, share of the valued total
    and the deviation from the user's target in percentage points. `share`
    is None when the total is unknown — never a fabricated zero."""

    class_name: str
    target_share: Decimal
    tolerance_pp: Decimal
    value: Decimal
    share: Decimal | None
    deviation_pp: Decimal | None
    breached: bool | None


@dataclass(frozen=True, slots=True)
class BalanceSnapshot:
    """The current balance of one config on one date with provenance: the
    version of the rules, the valuation date and the data limitations."""

    config_id: int
    version_id: int
    as_of: date
    target_currency: str
    status: SnapshotStatus
    complete: bool
    total: Decimal | None
    classes: tuple[ClassDeviation, ...]
    limitations: tuple[str, ...]
    stale_positions: int


def compute_deviations(
    targets: tuple[ClassTarget, ...],
    class_values: dict[str, Decimal],
    total: Decimal | None,
) -> tuple[ClassDeviation, ...]:
    """Shares and deviations per class, sorted by class name for a
    deterministic output. `share`/`deviation_pp`/`breached` are None when
    the valued total is unknown or zero."""
    result: list[ClassDeviation] = []
    for target in sorted(targets, key=lambda t: t.class_name):
        value = class_values.get(target.class_name, Decimal(0))
        share: Decimal | None = None
        deviation_pp: Decimal | None = None
        breached: bool | None = None
        if total is not None and total != 0:
            share = CALCULATION_CONTEXT.divide(value, total)
            deviation_pp = CALCULATION_CONTEXT.multiply(
                CALCULATION_CONTEXT.subtract(share, target.target_share), HUNDRED
            )
            breached = abs(deviation_pp) > target.tolerance_pp
        result.append(
            ClassDeviation(
                class_name=target.class_name,
                target_share=target.target_share,
                tolerance_pp=target.tolerance_pp,
                value=value,
                share=share,
                deviation_pp=deviation_pp,
                breached=breached,
            )
        )
    return tuple(result)


def build_snapshot(
    *,
    version: ConfigVersion,
    valuations: tuple[PositionValuation, ...],
    positions: tuple[Position, ...],
    classifications: dict[int, str],
    as_of: date,
    target_currency: str,
    stale_ids: set[int],
) -> BalanceSnapshot:
    """Assemble the read model from stage-4 position valuations. Limitations
    list machine codes of every gap; `degraded` never hides it."""
    total: Decimal | None = None
    class_values: dict[str, Decimal] = {}
    limitations: list[str] = []
    for item in valuations:
        if item.status in (ValuationStatus.DRAFT_EXCLUDED, ValuationStatus.UNSUPPORTED):
            limitations.append(item.status.value.upper())
            continue
        class_name = classifications.get(item.position.id)
        if class_name is None and UNCLASSIFIED_POSITION not in limitations:
            limitations.append(UNCLASSIFIED_POSITION)
        if item.status == ValuationStatus.OK:
            assert item.value_target is not None
            total = (
                item.value_target
                if total is None
                else CALCULATION_CONTEXT.add(total, item.value_target)
            )
            if class_name is not None:
                class_values[class_name] = CALCULATION_CONTEXT.add(
                    class_values.get(class_name, Decimal(0)), item.value_target
                )
            if item.position.id in stale_ids and STALE_PRICE not in limitations:
                limitations.append(STALE_PRICE)
        elif item.status == ValuationStatus.PRICE_UNKNOWN:
            limitations.append(PRICE_UNKNOWN)
        elif item.status == ValuationStatus.FX_UNKNOWN:
            limitations.append(FX_UNKNOWN)
    degrading = {PRICE_UNKNOWN, FX_UNKNOWN, STALE_PRICE, UNCLASSIFIED_POSITION}
    degraded = any(code in limitations for code in degrading)
    status = (
        SnapshotStatus.UNAVAILABLE
        if total is None
        else SnapshotStatus.DEGRADED
        if degraded
        else SnapshotStatus.OK
    )
    return BalanceSnapshot(
        config_id=version.config_id,
        version_id=version.id,
        as_of=as_of,
        target_currency=target_currency,
        status=status,
        complete=status == SnapshotStatus.OK,
        total=total,
        classes=compute_deviations(version.targets, class_values, total),
        limitations=tuple(dict.fromkeys(limitations)),
        stale_positions=len(stale_ids),
    )
