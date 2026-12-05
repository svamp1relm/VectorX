"""Quality/freshness/quarantine tests (stage 2, step 6)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from vectorx.catalog.errors import ASK_BID_REVERSED, VALUE_OUT_OF_RANGE
from vectorx.catalog.models import DataStatus, Snapshot
from vectorx.catalog.quality import (
    check_annual_rate,
    check_ask_bid,
    check_price,
    freshness_status,
)


def _snapshot(status: DataStatus = DataStatus.OK, received_at: datetime | None = None) -> Snapshot:
    return Snapshot(
        id=1,
        source_id=1,
        document_id=None,
        owner_id=None,
        content_hash="hash",
        as_of=datetime(2026, 1, 1, tzinfo=UTC),
        received_at=received_at or datetime(2026, 1, 1, tzinfo=UTC),
        status=status,
        status_reason="manual" if status == DataStatus.QUARANTINED else "",
        payload={},
        normalization_version="1.0.0",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_fresh_snapshot_is_ok():
    status, reason = freshness_status(_snapshot(), 30, datetime(2026, 1, 10, tzinfo=UTC))
    assert status == DataStatus.OK
    assert reason == ""


def test_stale_snapshot_beyond_threshold():
    status, _reason = freshness_status(
        _snapshot(received_at=datetime(2026, 1, 1, tzinfo=UTC)),
        5,
        datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=6),
    )
    assert status == DataStatus.STALE


def test_quarantined_snapshot_stays_quarantined():
    status, reason = freshness_status(
        _snapshot(status=DataStatus.QUARANTINED), None, datetime(2026, 1, 2, tzinfo=UTC)
    )
    assert status == DataStatus.QUARANTINED
    assert reason == "manual"


def test_no_threshold_means_no_staleness():
    status, _ = freshness_status(
        _snapshot(), None, datetime(2030, 1, 1, tzinfo=UTC)
    )
    assert status == DataStatus.OK


def test_ask_bid_reversed_detected():
    assert check_ask_bid(Decimal(90), Decimal(100)) == ASK_BID_REVERSED
    assert check_ask_bid(Decimal(100), Decimal(90)) == ""
    assert check_ask_bid(None, Decimal(90)) == ""


def test_range_checks():
    assert check_annual_rate(Decimal("0.15")) == ""
    assert check_annual_rate(Decimal(5)) == VALUE_OUT_OF_RANGE
    assert check_annual_rate(None) == ""
    assert check_price(Decimal(0)) == VALUE_OUT_OF_RANGE
    assert check_price(Decimal("99.5")) == ""
