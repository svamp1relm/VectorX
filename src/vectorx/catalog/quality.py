"""Data quality, freshness and quarantine (stage 2, step 6).

Read model rule: a stale or quarantined snapshot is never served as current —
the read model returns the status and machine reason instead of the value
(`docs/stage-2-plan.md` step 6, `02-glossary.md` §12).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from vectorx.catalog.errors import ASK_BID_REVERSED, STALE, VALUE_OUT_OF_RANGE
from vectorx.catalog.models import DataStatus, MetalTerms, Provenance, Snapshot

# Plausibility ranges for quarantine checks (admission `quarantine_rules`).
MAX_ANNUAL_RATE = Decimal(1)
MAX_PRICE = Decimal(1000000000)


@dataclass(frozen=True, slots=True)
class DataPoint[T]:
    """A read-model value: the payload is present only when `status` is `ok`;
    otherwise `value` is None and `reason` explains why."""

    value: T | None
    status: DataStatus
    reason: str
    provenance: Provenance | None


def freshness_status(
    snapshot: Snapshot, freshness_days: int | None, now: datetime
) -> tuple[DataStatus, str]:
    """`stale` when the snapshot age exceeds the admission threshold."""
    if snapshot.status == DataStatus.QUARANTINED:
        return DataStatus.QUARANTINED, snapshot.status_reason
    if freshness_days is not None and now - snapshot.received_at > timedelta(
        days=freshness_days
    ):
        return DataStatus.STALE, STALE
    return DataStatus.OK, ""


def check_annual_rate(rate: Decimal | None) -> str:
    """Returns a quarantine reason for an implausible rate, else ""."""
    if rate is None:
        return ""
    if rate < Decimal(-1) or rate > MAX_ANNUAL_RATE:
        return VALUE_OUT_OF_RANGE
    return ""


def check_price(price: Decimal) -> str:
    if price <= 0 or price > MAX_PRICE:
        return VALUE_OUT_OF_RANGE
    return ""


def check_ask_bid(ask: Decimal | None, bid: Decimal | None) -> str:
    """Ask/bid are never swapped (`05-sources.md` section 4)."""
    if ask is not None and bid is not None and ask < bid:
        return ASK_BID_REVERSED
    for price in (ask, bid):
        if price is not None:
            reason = check_price(price)
            if reason:
                return reason
    return ""


def check_metal_terms(terms: MetalTerms) -> str:
    return check_ask_bid(terms.ask, terms.bid)
