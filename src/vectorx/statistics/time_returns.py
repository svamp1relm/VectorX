"""Calendar-aware return metrics derived from a run's total return."""

import math
from datetime import datetime

_SECONDS_PER_YEAR = 365.25 * 24 * 60 * 60


def compute_time_based_returns(
    total_return: float,
    *,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    period_years: float | None = None,
) -> tuple[float | None, float | None, float | None]:
    """Return period years, CAGR and geometric monthly equivalent."""
    if period_years is None and period_start is not None and period_end is not None:
        period_years = (period_end - period_start).total_seconds() / _SECONDS_PER_YEAR

    if period_years is None or period_years <= 0.0 or 1.0 + total_return <= 0.0:
        return period_years, None, None

    try:
        cagr = (1.0 + total_return) ** (1.0 / period_years) - 1.0
        monthly_return_equivalent = (1.0 + total_return) ** (
            1.0 / (period_years * 12.0)
        ) - 1.0
    except OverflowError:
        return period_years, None, None
    if not math.isfinite(cagr) or not math.isfinite(monthly_return_equivalent):
        return period_years, None, None
    return period_years, cagr, monthly_return_equivalent
