"""SRC-007 — CBR key rate adapter (stage 2, step 3).

A versioned snapshot of the official date/rate series, imported from a
verified file (no network access in this contour; admission is recorded in
`docs/stage-2/02-source-admission.md` before history is stored). The series
supports tax rules: values are selected by the rules of the specific tax
year, never "today's rate for last year" (`05-sources.md` §2/§4).

Payload:

```json
{"series": [{"date": "2024-01-01", "rate": "0.16"}, ...],
 "published_at": "2024-01-15"}
```
"""

from datetime import date
from decimal import Decimal

from vectorx.catalog.adapters.base import AdapterOutput, KeyRatePoint
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    SNAPSHOT_INVALID,
    VALUE_OUT_OF_RANGE,
    CatalogError,
)
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.normalization import FieldValueInput

SOURCE_CODE = "SRC-007"

MAX_KEY_RATE = Decimal(1)


class CbrKeyRateAdapter:
    source_code = SOURCE_CODE

    def normalize(self, payload: dict) -> AdapterOutput:
        series_raw = payload.get("series")
        if not isinstance(series_raw, list) or not series_raw:
            raise CatalogError(FIELD_REQUIRED, "key rate series is required")
        points: list[KeyRatePoint] = []
        seen: set[date] = set()
        for index, item in enumerate(series_raw):
            context = f"series[{index}]"
            if not isinstance(item, dict):
                raise CatalogError(SNAPSHOT_INVALID, f"{context} must be an object")
            raw_day = item.get("date")
            raw_rate = item.get("rate")
            if not isinstance(raw_day, str) or not isinstance(raw_rate, str):
                raise CatalogError(FIELD_REQUIRED, f"{context}: date and rate are required")
            try:
                day = date.fromisoformat(raw_day)
            except ValueError as exc:
                raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid date {raw_day!r}") from exc
            rate = parse_decimal(raw_rate)
            if rate < 0 or rate > MAX_KEY_RATE:
                raise CatalogError(VALUE_OUT_OF_RANGE, f"{context}: rate {raw_rate!r} is implausible")
            if day in seen:
                raise CatalogError(SNAPSHOT_INVALID, f"{context}: duplicate date {raw_day!r}")
            seen.add(day)
            points.append(KeyRatePoint(day=day, rate=rate))
        points.sort(key=lambda point: point.day)
        field_values = tuple(
            FieldValueInput(
                entity_kind="key_rate",
                entity_ref=f"key_rate:{point.day.isoformat()}",
                field_code="CBR_KEY_RATE",
                value_numeric=point.rate,
                value_date=point.day,
                currency=None,
            )
            for point in points
        )
        return AdapterOutput(field_values=field_values, key_rate_series=tuple(points))


def key_rate_on(series: tuple[KeyRatePoint, ...], day: date) -> KeyRatePoint | None:
    """The rate effective on `day`: the latest point not after it."""
    effective = [point for point in series if point.day <= day]
    return max(effective, key=lambda point: point.day) if effective else None
