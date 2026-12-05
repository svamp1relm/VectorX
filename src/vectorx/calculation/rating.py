"""Deterministic rating (stage 3, step 6; `01-rating-policy.md` section 4).

The order is computed from internal unrounded values only; display rounding
never changes it. Rows whose primary metric is unavailable are not mixed with
numeric results and never silently drop out — they go to the `insufficient`
block with their machine reason. Tie-breaks follow the published order:
greater net money result, lower total explicit costs, stable instrument key.
A missing tie-break value is never an advantage.

Payment, subscription tier and any commercial flag are not inputs of this
module and cannot influence the order (policy section 6).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from vectorx.catalog.errors import CatalogError

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vectorx.calculation.compare import ComparisonRow

INVALID_METRIC = "INVALID_METRIC"

DEFAULT_METRIC = "net_return"
ALLOWED_METRICS = (DEFAULT_METRIC, "net_result", "ytm")


@dataclass(frozen=True, slots=True)
class RatingResult:
    """`ranked` is ordered best-first; the place of a row is its 1-based
    position. `insufficient` keeps every row that cannot be ranked, sorted by
    the stable instrument key."""

    metric: str
    ranked: tuple["ComparisonRow", ...]
    insufficient: tuple["ComparisonRow", ...]


def _sort_key(metric: str, row: "ComparisonRow") -> tuple:
    primary = row.values[metric]
    net_result = row.values.get("net_result")
    costs = row.explanation.costs.total() if row.explanation is not None else None
    return (
        -primary,
        (0, -net_result) if net_result is not None else (1, Decimal(0)),
        (0, costs) if costs is not None else (1, Decimal(0)),
        row.instrument_key,
    )


def rank_rows(rows: "Iterable[ComparisonRow]", metric: str = DEFAULT_METRIC) -> RatingResult:
    if metric not in ALLOWED_METRICS:
        raise CatalogError(INVALID_METRIC, f"unknown primary metric: {metric}")
    materialized = list(rows)
    ranked = sorted(
        (row for row in materialized if row.values.get(metric) is not None),
        key=lambda row: _sort_key(metric, row),
    )
    insufficient = sorted(
        (row for row in materialized if row.values.get(metric) is None),
        key=lambda row: row.instrument_key,
    )
    return RatingResult(metric=metric, ranked=tuple(ranked), insufficient=tuple(insufficient))
