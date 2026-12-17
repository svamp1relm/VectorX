"""SRC-010 — user snapshot adapter (stage 2, step 2).

Manual entry / import of the owner's confirmed documents (contract,
statement, tariff). This is the only source without external rights
restrictions — the data owner is the platform user. It also carries verified
manual input for SRC-001/SRC-003/SRC-005 until those sources get their own
admission; for SRC-003/SRC-005 the document url, date and version are
mandatory, otherwise the values stay `unknown` (`05-sources.md`).

Snapshot payload (JSON):

```json
{
  "document": {"url": "...", "date": "2026-01-15", "version": "v1"},
  "deposit_terms": [{"bank": "...", "product": "...", "currency": "RUB",
    "annual_rate": "0.15", "year_basis": 365, "valid_from": "2026-01-15",
    "insurance_status": "insured"}],
  "metal_terms": [{"provider": "...", "metal": "XAU", "unit": "gram",
    "asset_form": "oms", "ask": "8100.00", "bid": "7900.00",
    "currency": "RUB", "valid_from": "2026-01-15"}],
  "quotes": [{"isin": "RU000A100000", "price_kind": "actual",
    "price": "99.5", "currency": "RUB", "as_of": "2026-01-15"}]
}
```

All decimals are strings (ADR-NEXT-04).
"""

from datetime import date
from decimal import Decimal

from vectorx.catalog.adapters.base import (
    AccountInput,
    AdapterOutput,
    CalendarDayInput,
    DepositTermsInput,
    MetalTermsInput,
    OfzCashFlow,
    OfzEventInput,
    OfzTermsInput,
    QuoteInput,
)
from vectorx.catalog.errors import (
    ASK_BID_REVERSED,
    DOCUMENT_INCOMPLETE,
    FIELD_REQUIRED,
    SNAPSHOT_INVALID,
    CatalogError,
)
from vectorx.catalog.models import (
    AssetForm,
    CalendarDayKind,
    DataStatus,
    InsuranceStatus,
    OfzEventKind,
    PriceKind,
)
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.normalization import FieldValueInput

SOURCE_CODE = "SRC-010"

# Sources whose documents must carry url/date/version (`05-sources.md` §2).
DOCUMENTED_SOURCES = frozenset({"SRC-001", "SRC-003", "SRC-005"})

_DEPOSIT_FIELD_CODES = {
    "currency": "FLD-001",
    "variant_code": "FLD-002",
    "min_amount": "FLD-003",
    "max_amount": "FLD-004",
    "term_days": "FLD-005",
    "annual_rate": "FLD-011",
    "year_basis": "FLD-012",
    "capitalization": "FLD-013",
    "accrual_method": "FLD-006",
    "payout_date_rule": "FLD-007",
    "fees": "FLD-008",
    "availability_terms": "FLD-009",
    "rounding": "FLD-019",
    "early_redemption_amount": "FLD-015",
    "insurance_status": "FLD-016",
}

_METAL_FIELD_CODES = {
    "provider": "FLD-030",
    "metal": "FLD-031",
    "ask": "FLD-032",
    "bid": "FLD-033",
}


def validate_document_metadata(payload: dict, source_code: str) -> None:
    """SRC-003/SRC-005 (and manual SRC-001 input) require url, document date
    and document version; without them values must stay `unknown`, so the
    snapshot is rejected as incomplete."""
    document = payload.get("document")
    if source_code in DOCUMENTED_SOURCES and (
        not isinstance(document, dict)
        or not all(document.get(key) for key in ("url", "date", "version"))
    ):
        raise CatalogError(
            DOCUMENT_INCOMPLETE,
            f"{source_code} requires document url, date and version",
        )


class UserSnapshotAdapter:
    source_code = SOURCE_CODE

    def normalize(self, payload: dict) -> AdapterOutput:
        document = payload.get("document")
        if document is not None and not isinstance(document, dict):
            raise CatalogError(SNAPSHOT_INVALID, "document must be an object")

        deposit_terms = tuple(
            _parse_deposit(item, index)
            for index, item in enumerate(_list(payload, "deposit_terms"))
        )
        metal_terms = tuple(
            _parse_metal(item, index) for index, item in enumerate(_list(payload, "metal_terms"))
        )
        quotes = tuple(
            _parse_quote(item, index) for index, item in enumerate(_list(payload, "quotes"))
        )
        ofz_terms = tuple(
            _parse_ofz(item, index) for index, item in enumerate(_list(payload, "ofz_terms"))
        )
        ofz_events = tuple(
            _parse_ofz_event(item, index)
            for index, item in enumerate(_list(payload, "ofz_events"))
        )
        accounts = tuple(
            _parse_account(item, index) for index, item in enumerate(_list(payload, "accounts"))
        )
        calendar_days = tuple(
            _parse_calendar_day(item, index)
            for index, item in enumerate(_list(payload, "calendar_days"))
        )
        field_values = (
            _deposit_field_values(deposit_terms)
            + _metal_field_values(metal_terms)
            + _quote_field_values(quotes)
            + _ofz_field_values(ofz_terms)
        )
        return AdapterOutput(
            field_values=field_values,
            deposit_terms=deposit_terms,
            metal_terms=metal_terms,
            quotes=quotes,
            ofz_terms=ofz_terms,
            ofz_events=ofz_events,
            accounts=accounts,
            calendar_days=calendar_days,
        )


def _list(payload: dict, key: str) -> list[dict]:
    value = payload.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise CatalogError(SNAPSHOT_INVALID, f"{key} must be a list of objects")
    return value


def _required_str(item: dict, key: str, context: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value:
        raise CatalogError(FIELD_REQUIRED, f"{context}: {key} is required")
    return value


def _required_date(item: dict, key: str, context: str) -> date:
    raw = _required_str(item, key, context)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid {key} date {raw!r}") from exc


def _optional_date(item: dict, key: str, context: str) -> date | None:
    raw = item.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid {key}")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid {key} date {raw!r}") from exc


def _optional_decimal(item: dict, key: str, context: str) -> Decimal | None:
    raw = item.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise CatalogError(
            SNAPSHOT_INVALID, f"{context}: {key} must be a decimal string, got {raw!r}"
        )
    return parse_decimal(raw)


def _optional_str(item: dict, key: str, context: str) -> str | None:
    raw = item.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid {key}")
    return raw


def _optional_dict(item: dict, key: str, context: str) -> dict | None:
    raw = item.get(key)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: {key} must be an object")
    return raw


def _optional_positive_int(item: dict, key: str, context: str) -> int | None:
    raw = item.get(key)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: {key} must be a positive int")
    return raw


def _parse_deposit(item: dict, index: int) -> DepositTermsInput:
    context = f"deposit_terms[{index}]"
    insurance_raw = item.get("insurance_status", InsuranceStatus.UNKNOWN.value)
    try:
        insurance = InsuranceStatus(insurance_raw)
    except ValueError as exc:
        raise CatalogError(
            SNAPSHOT_INVALID, f"{context}: invalid insurance_status {insurance_raw!r}"
        ) from exc
    year_basis_raw = item.get("year_basis")
    if year_basis_raw is not None and (
        not isinstance(year_basis_raw, int) or year_basis_raw <= 0
    ):
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: year_basis must be a positive int")
    return DepositTermsInput(
        bank_name=_required_str(item, "bank", context),
        product_name=_required_str(item, "product", context),
        variant_code=_optional_str(item, "variant_code", context),
        currency=_required_str(item, "currency", context),
        min_amount=_optional_decimal(item, "min_amount", context),
        max_amount=_optional_decimal(item, "max_amount", context),
        annual_rate=_optional_decimal(item, "annual_rate", context),
        year_basis=year_basis_raw,
        term_days=_optional_positive_int(item, "term_days", context),
        accrual_method=_optional_str(item, "accrual_method", context),
        payout_date_rule=_optional_str(item, "payout_date_rule", context),
        capitalization=_optional_dict(item, "capitalization", context),
        fees=_optional_dict(item, "fees", context),
        availability_terms=_optional_dict(item, "availability_terms", context),
        rounding=_optional_dict(item, "rounding", context),
        early_redemption_terms=_optional_dict(item, "early_redemption_terms", context),
        insurance_status=insurance,
        valid_from=_required_date(item, "valid_from", context),
        valid_to=_optional_date(item, "valid_to", context),
    )


def _parse_metal(item: dict, index: int) -> MetalTermsInput:
    context = f"metal_terms[{index}]"
    asset_form_raw = _required_str(item, "asset_form", context)
    try:
        asset_form = AssetForm(asset_form_raw)
    except ValueError as exc:
        raise CatalogError(
            SNAPSHOT_INVALID, f"{context}: invalid asset_form {asset_form_raw!r}"
        ) from exc
    terms = MetalTermsInput(
        provider_name=_required_str(item, "provider", context),
        metal=_required_str(item, "metal", context),
        unit=_required_str(item, "unit", context),
        asset_form=asset_form,
        ask=_optional_decimal(item, "ask", context),
        bid=_optional_decimal(item, "bid", context),
        currency=_required_str(item, "currency", context),
        valid_from=_required_date(item, "valid_from", context),
        valid_to=_optional_date(item, "valid_to", context),
    )
    if terms.ask is not None and terms.bid is not None and terms.ask < terms.bid:
        raise CatalogError(
            ASK_BID_REVERSED, f"{context}: ask {terms.ask} is below bid {terms.bid}"
        )
    return terms


def _parse_quote(item: dict, index: int) -> QuoteInput:
    context = f"quotes[{index}]"
    price_kind_raw = _required_str(item, "price_kind", context)
    try:
        price_kind = PriceKind(price_kind_raw)
    except ValueError as exc:
        raise CatalogError(
            SNAPSHOT_INVALID, f"{context}: invalid price_kind {price_kind_raw!r}"
        ) from exc
    price = _optional_decimal(item, "price", context)
    if price is None:
        raise CatalogError(FIELD_REQUIRED, f"{context}: price is required")
    return QuoteInput(
        instrument_isin=item.get("isin"),
        metal=item.get("metal"),
        unit=item.get("unit"),
        price_kind=price_kind,
        price=price,
        currency=_required_str(item, "currency", context),
        as_of=_required_date(item, "as_of", context),
    )


def _parse_flows(item: dict, key: str, context: str) -> tuple[OfzCashFlow, ...]:
    flows: list[OfzCashFlow] = []
    for flow_index, flow in enumerate(_list(item, key)):
        flow_context = f"{context}.{key}[{flow_index}]"
        flows.append(
            OfzCashFlow(
                day=_required_date(flow, "date", flow_context),
                amount=parse_decimal(_required_str(flow, "amount", flow_context)),
            )
        )
    flows.sort(key=lambda flow: flow.day)
    return tuple(flows)


def _parse_ofz(item: dict, index: int) -> OfzTermsInput:
    context = f"ofz_terms[{index}]"
    return OfzTermsInput(
        isin=_required_str(item, "isin", context),
        name=_required_str(item, "name", context),
        face_value=parse_decimal(_required_str(item, "face_value", context)),
        currency=_required_str(item, "currency", context),
        issue_date=_required_date(item, "issue_date", context),
        maturity_date=_required_date(item, "maturity_date", context),
        redemption_amount=_optional_decimal(item, "redemption_amount", context),
        coupon_schedule=_parse_flows(item, "coupon_schedule", context),
        amortization_schedule=_parse_flows(item, "amortization_schedule", context),
        valid_from=_required_date(item, "valid_from", context),
        valid_to=_optional_date(item, "valid_to", context),
    )


def _parse_ofz_event(item: dict, index: int) -> OfzEventInput:
    context = f"ofz_events[{index}]"
    kind_raw = _required_str(item, "kind", context)
    try:
        kind = OfzEventKind(kind_raw)
    except ValueError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid kind {kind_raw!r}") from exc
    payload = item.get("payload", {})
    if not isinstance(payload, dict):
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: payload must be an object")
    return OfzEventInput(
        isin=_required_str(item, "isin", context),
        kind=kind,
        event_date=_required_date(item, "date", context),
        payload=payload,
    )


def _parse_account(item: dict, index: int) -> AccountInput:
    context = f"accounts[{index}]"
    return AccountInput(
        kind=_required_str(item, "kind", context),
        name=_required_str(item, "name", context),
        currency=_required_str(item, "currency", context),
    )


def _parse_calendar_day(item: dict, index: int) -> CalendarDayInput:
    context = f"calendar_days[{index}]"
    kind_raw = _required_str(item, "kind", context)
    try:
        kind = CalendarDayKind(kind_raw)
    except ValueError as exc:
        raise CatalogError(SNAPSHOT_INVALID, f"{context}: invalid kind {kind_raw!r}") from exc
    return CalendarDayInput(
        calendar_id=_required_str(item, "calendar_id", context),
        day=_required_date(item, "date", context),
        kind=kind,
    )


_OFZ_FIELD_CODES = {
    "isin": "FLD-020",
    "face_value": "FLD-022",
    "coupon_schedule": "FLD-025",
    "amortization_schedule": "FLD-026",
    "redemption_amount": "FLD-027",
}


def _ofz_field_values(terms: tuple[OfzTermsInput, ...]) -> tuple[FieldValueInput, ...]:
    values: list[FieldValueInput] = []
    for term in terms:
        ref = f"ofz_terms:{term.isin}"
        kind = "ofz_terms"
        values.append(
            FieldValueInput(kind, ref, _OFZ_FIELD_CODES["isin"], value_text=term.isin)
        )
        values.append(
            FieldValueInput(
                kind,
                ref,
                _OFZ_FIELD_CODES["face_value"],
                value_numeric=term.face_value,
                currency=term.currency,
            )
        )
        for flow in term.coupon_schedule:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _OFZ_FIELD_CODES["coupon_schedule"],
                    value_numeric=flow.amount,
                    value_date=flow.day,
                    currency=term.currency,
                )
            )
        for flow in term.amortization_schedule:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _OFZ_FIELD_CODES["amortization_schedule"],
                    value_numeric=flow.amount,
                    value_date=flow.day,
                    currency=term.currency,
                )
            )
        values.append(
            FieldValueInput(
                kind,
                ref,
                _OFZ_FIELD_CODES["redemption_amount"],
                value_numeric=term.redemption_amount,
                currency=term.currency,
                status=DataStatus.OK if term.redemption_amount is not None else DataStatus.PARTIAL,
                status_reason="" if term.redemption_amount is not None else FIELD_REQUIRED,
            )
        )
    return tuple(values)


def _deposit_field_values(terms: tuple[DepositTermsInput, ...]) -> tuple[FieldValueInput, ...]:
    values: list[FieldValueInput] = []
    for index, term in enumerate(terms):
        ref = f"deposit_terms:{term.bank_name}/{term.product_name}/{term.variant_code or '-'}"
        kind = "deposit_terms"
        values.append(
            FieldValueInput(kind, ref, _DEPOSIT_FIELD_CODES["currency"], value_text=term.currency)
        )
        if term.variant_code is not None:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _DEPOSIT_FIELD_CODES["variant_code"],
                    value_text=term.variant_code,
                )
            )
        for code, amount in (("min_amount", term.min_amount), ("max_amount", term.max_amount)):
            if amount is not None:
                values.append(
                    FieldValueInput(
                        kind,
                        ref,
                        _DEPOSIT_FIELD_CODES[code],
                        value_numeric=amount,
                        currency=term.currency,
                    )
                )
        if term.term_days is not None:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _DEPOSIT_FIELD_CODES["term_days"],
                    value_numeric=Decimal(term.term_days),
                )
            )
        for code, text in (
            ("accrual_method", term.accrual_method),
            ("payout_date_rule", term.payout_date_rule),
        ):
            if text is not None:
                values.append(
                    FieldValueInput(kind, ref, _DEPOSIT_FIELD_CODES[code], value_text=text)
                )
        values.append(
            FieldValueInput(
                kind,
                ref,
                _DEPOSIT_FIELD_CODES["annual_rate"],
                value_numeric=term.annual_rate,
                currency=term.currency,
                status=DataStatus.OK if term.annual_rate is not None else DataStatus.PARTIAL,
                status_reason="" if term.annual_rate is not None else FIELD_REQUIRED,
            )
        )
        if term.year_basis is not None:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _DEPOSIT_FIELD_CODES["year_basis"],
                    value_numeric=Decimal(term.year_basis),
                )
            )
        if term.capitalization is not None:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _DEPOSIT_FIELD_CODES["capitalization"],
                    value_text=str(sorted(term.capitalization.items())),
                )
            )
        for code, payload in (
            ("fees", term.fees),
            ("availability_terms", term.availability_terms),
            ("rounding", term.rounding),
        ):
            if payload is not None:
                values.append(
                    FieldValueInput(
                        kind, ref, _DEPOSIT_FIELD_CODES[code], value_text=str(payload)
                    )
                )
        early = (term.early_redemption_terms or {}).get("early_redemption_amount")
        if early is not None:
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _DEPOSIT_FIELD_CODES["early_redemption_amount"],
                    value_numeric=parse_decimal(str(early)),
                    currency=term.currency,
                )
            )
        values.append(
            FieldValueInput(
                kind,
                ref,
                _DEPOSIT_FIELD_CODES["insurance_status"],
                value_text=term.insurance_status.value,
            )
        )
    return tuple(values)


def _metal_field_values(terms: tuple[MetalTermsInput, ...]) -> tuple[FieldValueInput, ...]:
    values: list[FieldValueInput] = []
    for term in terms:
        ref = f"metal_terms:{term.provider_name}/{term.metal}/{term.unit}"
        kind = "metal_terms"
        values.append(
            FieldValueInput(
                kind,
                ref,
                _METAL_FIELD_CODES["provider"],
                value_text=f"{term.provider_name}/{term.asset_form.value}",
            )
        )
        values.append(
            FieldValueInput(
                kind, ref, _METAL_FIELD_CODES["metal"], value_text=f"{term.metal}/{term.unit}"
            )
        )
        for code, price in (("ask", term.ask), ("bid", term.bid)):
            values.append(
                FieldValueInput(
                    kind,
                    ref,
                    _METAL_FIELD_CODES[code],
                    value_numeric=price,
                    currency=term.currency,
                    status=DataStatus.OK if price is not None else DataStatus.PARTIAL,
                    status_reason="" if price is not None else FIELD_REQUIRED,
                )
            )
    return tuple(values)


def _quote_field_values(quotes: tuple[QuoteInput, ...]) -> tuple[FieldValueInput, ...]:
    values: list[FieldValueInput] = []
    for quote in quotes:
        subject = quote.instrument_isin or f"{quote.metal}/{quote.unit}"
        ref = f"quote:{subject}/{quote.as_of.isoformat()}"
        values.append(
            FieldValueInput("quote", ref, "FLD-001", value_text=quote.currency)
        )
        values.append(
            FieldValueInput("quote", ref, "FLD-007", value_date=quote.as_of)
        )
        values.append(
            FieldValueInput(
                "quote",
                ref,
                "FLD-023" if quote.instrument_isin else "FLD-032",
                value_numeric=quote.price,
                currency=quote.currency,
            )
        )
    return tuple(values)
