"""SRC-004 — CBR accounting prices for precious metals (stage 2, step 3).

Reference context only: these are not a provider's ask/bid and not a
guaranteed deal price (`05-sources.md` §2). Values are stored as quotes with
`price_kind=reference` and never substitute provider quotes.

Payload:

```json
{"series": [{"date": "2026-01-15", "metal": "XAU", "price": "8100.50"}, ...]}
```

Unit is RUB per gram, per the CBR publication format.
"""

from datetime import date

from vectorx.catalog.adapters.base import AdapterOutput, QuoteInput
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    SNAPSHOT_INVALID,
    VALUE_OUT_OF_RANGE,
    CatalogError,
)
from vectorx.catalog.models import PriceKind
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.normalization import FieldValueInput
from vectorx.catalog.quality import MAX_PRICE

SOURCE_CODE = "SRC-004"

UNIT = "gram"
CURRENCY = "RUB"
METALS = frozenset({"XAU", "XAG", "XPT", "XPD"})


class CbrMetalPricesAdapter:
    source_code = SOURCE_CODE

    def normalize(self, payload: dict) -> AdapterOutput:
        series_raw = payload.get("series")
        if not isinstance(series_raw, list) or not series_raw:
            raise CatalogError(FIELD_REQUIRED, "metal price series is required")
        quotes: list[QuoteInput] = []
        seen: set[tuple[date, str]] = set()
        for index, item in enumerate(series_raw):
            context = f"series[{index}]"
            if not isinstance(item, dict):
                raise CatalogError(SNAPSHOT_INVALID, f"{context} must be an object")
            raw_day, metal, raw_price = item.get("date"), item.get("metal"), item.get("price")
            if not isinstance(raw_day, str) or not isinstance(raw_price, str):
                raise CatalogError(FIELD_REQUIRED, f"{context}: date and price are required")
            if metal not in METALS:
                raise CatalogError(SNAPSHOT_INVALID, f"{context}: unknown metal {metal!r}")
            try:
                day = date.fromisoformat(raw_day)
            except ValueError as exc:
                raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid date {raw_day!r}") from exc
            price = parse_decimal(raw_price)
            if price <= 0 or price > MAX_PRICE:
                raise CatalogError(VALUE_OUT_OF_RANGE, f"{context}: price {raw_price!r} is implausible")
            if (day, metal) in seen:
                raise CatalogError(SNAPSHOT_INVALID, f"{context}: duplicate {raw_day!r}/{metal}")
            seen.add((day, metal))
            quotes.append(
                QuoteInput(
                    instrument_isin=None,
                    metal=metal,
                    unit=UNIT,
                    price_kind=PriceKind.REFERENCE,
                    price=price,
                    currency=CURRENCY,
                    as_of=day,
                )
            )
        quotes.sort(key=lambda quote: (quote.as_of, quote.metal or ""))
        field_values = tuple(
            FieldValueInput(
                entity_kind="quote",
                entity_ref=f"quote:{quote.metal}/{quote.unit}/{quote.as_of.isoformat()}",
                field_code="CBR_METAL_REFERENCE",
                value_numeric=quote.price,
                value_date=quote.as_of,
                currency=CURRENCY,
            )
            for quote in quotes
        )
        return AdapterOutput(field_values=field_values, quotes=tuple(quotes))
