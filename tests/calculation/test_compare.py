"""Comparison service tests (stage 3, steps 5–7).

The catalog is faked at the `CatalogService` boundary; every case checks the
read model semantics: separate nominal/real yields, `inflation_kind`,
machine reasons instead of zeros, guaranteed parameters separated from
computed ones, and the insufficient block for unrankable rows.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from vectorx.calculation.compare import (
    CURRENCY_MISMATCH,
    HORIZON_MISMATCH,
    UNSUPPORTED_TERMS,
    ComparisonRequest,
    ComparisonService,
    InflationKind,
    InstrumentKind,
)
from vectorx.calculation.result import CalcStatus
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    INFLATION_UNKNOWN,
    INVALID_AMOUNT,
    INVALID_PERIOD,
    TAX_UNKNOWN,
    CatalogError,
)
from vectorx.catalog.models import (
    AssetForm,
    Coupon,
    DataStatus,
    DepositTerms,
    InsuranceStatus,
    MetalTerms,
    OfzTerms,
    PriceKind,
    Provenance,
    Quote,
    TaxRule,
)
from vectorx.catalog.quality import DataPoint

_NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
_PROVENANCE = Provenance(
    source_code="SRC-010",
    as_of=_NOW,
    received_at=_NOW,
    snapshot_version="abc123",
    normalization_version="1.0.0",
)


def _point(value) -> DataPoint:
    return DataPoint(value, DataStatus.OK, "", _PROVENANCE)


def _deposit_terms(**overrides) -> DepositTerms:
    base = {
        "id": 1,
        "bank_id": 1,
        "bank_name": "Bank A",
        "product_name": "Вклад А",
        "variant_code": "legacy",
        "owner_id": None,
        "currency": "RUB",
        "min_amount": Decimal(10000),
        "max_amount": Decimal(1000000),
        "annual_rate": Decimal("0.12"),
        "year_basis": 365,
        "term_days": 365,
        "accrual_method": "simple",
        "payout_date_rule": "maturity_date",
        "capitalization": None,
        "fees": None,
        "availability_terms": None,
        "rounding": None,
        "early_redemption_terms": None,
        "insurance_status": InsuranceStatus.INSURED,
        "valid_from": date(2025, 1, 1),
        "valid_to": None,
        "snapshot_id": 1,
        "version": 1,
        "supersedes_id": None,
        "created_at": _NOW,
    }
    return DepositTerms(**{**base, **overrides})


def _metal_terms(**overrides) -> MetalTerms:
    base = {
        "id": 1,
        "provider_name": "Провайдер",
        "owner_id": None,
        "metal": "gold",
        "unit": "gram",
        "asset_form": AssetForm.OMS,
        "ask": Decimal(8000),
        "bid": Decimal(7600),
        "currency": "RUB",
        "valid_from": date(2025, 1, 1),
        "valid_to": None,
        "snapshot_id": 1,
        "version": 1,
        "supersedes_id": None,
        "created_at": _NOW,
    }
    return MetalTerms(**{**base, **overrides})


def _ofz_terms(**overrides) -> OfzTerms:
    base = {
        "id": 1,
        "instrument_id": 10,
        "face_value": Decimal(1000),
        "currency": "RUB",
        "issue_date": date(2024, 6, 15),
        "maturity_date": date(2026, 6, 15),
        "redemption_amount": Decimal(1000),
        "coupon_schedule": (
            Coupon(date=date(2025, 6, 15), amount=Decimal(80)),
            Coupon(date=date(2025, 12, 15), amount=Decimal(80)),
            Coupon(date=date(2026, 6, 15), amount=Decimal(80)),
        ),
        "amortization_schedule": (),
        "valid_from": date(2025, 1, 1),
        "valid_to": None,
        "snapshot_id": 1,
        "version": 1,
        "supersedes_id": None,
        "created_at": _NOW,
    }
    return OfzTerms(**{**base, **overrides})


def _quote(**overrides) -> Quote:
    base = {
        "id": 1,
        "instrument_id": 10,
        "metal": None,
        "unit": None,
        "price_kind": PriceKind.ACTUAL,
        "price": Decimal(98),
        "currency": "RUB",
        "as_of": _NOW,
        "snapshot_id": 1,
        "owner_id": None,
        "created_at": _NOW,
    }
    return Quote(**{**base, **overrides})


def _tax_rule(rate: str = "0.13") -> TaxRule:
    return TaxRule(
        id=1,
        kind="personal_income",
        jurisdiction="RU",
        rule_version="RU-2026-ndfl",
        valid_from=date(2026, 1, 1),
        valid_to=None,
        payload={"income_rate": rate},
        snapshot_id=1,
        created_at=_NOW,
    )


@dataclass
class FakeCatalog:
    deposits: tuple = ()
    ofz: tuple = ()
    metals: tuple = ()
    quotes: tuple = ()
    tax_rule: TaxRule | None = None

    def list_deposit_terms(self, *, owner_scope, on_date=None):
        return self.deposits

    def list_ofz_terms(self, *, on_date=None):
        return self.ofz

    def list_metal_terms(self, *, owner_scope, on_date=None):
        return self.metals

    def list_quotes(self, *, owner_scope, price_kind=None):
        return self.quotes

    def get_tax_rule(self, kind, jurisdiction, on_date):
        return self.tax_rule


def _request(**overrides) -> ComparisonRequest:
    base = {
        "amount": Decimal(100000),
        "start_date": date(2026, 1, 15),
        "end_date": date(2027, 1, 15),
        "kinds": frozenset(InstrumentKind),
        "inflation_rate": None,
        "inflation_kind": None,
    }
    return ComparisonRequest(**{**base, **overrides})


def _compare(catalog: FakeCatalog, request: ComparisonRequest | None = None):
    service = ComparisonService(catalog)  # type: ignore[arg-type]
    return service.compare(request or _request(), owner_scope=None)


# ---- deposits ---------------------------------------------------------------


def test_deposit_nominal_and_real_are_separate_with_inflation_kind():
    catalog = FakeCatalog(deposits=(_point(_deposit_terms()),), tax_rule=_tax_rule())
    result = _compare(
        catalog,
        _request(
            kinds=frozenset({InstrumentKind.DEPOSIT}),
            inflation_rate=Decimal("0.05"),
            inflation_kind=InflationKind.ACTUAL,
        ),
    )
    row = result.rating.ranked[0]
    assert row.status == CalcStatus.OK
    assert row.values["net_return"] is not None
    assert row.values["real_return"] is not None
    assert row.inflation_kind is not None and row.inflation_kind.value == "actual"
    # Nominal is never presented as real: the two values differ.
    assert row.values["net_return"] != row.values["real_return"]
    assert row.guaranteed["principal"] == Decimal(100000)


def test_deposit_unknown_tax_keeps_gross_and_nulls_net():
    catalog = FakeCatalog(deposits=(_point(_deposit_terms()),), tax_rule=None)
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.DEPOSIT})))
    row = result.rating.insufficient[0]
    assert row.status == CalcStatus.UNAVAILABLE
    assert TAX_UNKNOWN in row.reasons
    assert row.values["gross_interest"] is not None
    assert row.values["net_result"] is None
    assert row.values["net_return"] is None
    assert row.explanation.costs is not None and row.explanation.costs.tax is None


def test_deposit_unknown_inflation_nulls_only_real():
    catalog = FakeCatalog(deposits=(_point(_deposit_terms()),), tax_rule=_tax_rule())
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.DEPOSIT})))
    row = result.rating.ranked[0]
    assert row.values["net_return"] is not None
    assert row.values["real_return"] is None
    assert INFLATION_UNKNOWN in row.reasons


def test_deposit_missing_rate_and_capitalization_are_unrankable():
    catalog = FakeCatalog(
        deposits=(
            _point(_deposit_terms(id=1, annual_rate=None)),
            _point(_deposit_terms(id=2, capitalization={"period": "monthly"})),
            _point(_deposit_terms(id=3, currency="USD")),
        ),
        tax_rule=_tax_rule(),
    )
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.DEPOSIT})))
    reasons = {row.instrument_key: row.reasons for row in result.rating.insufficient}
    assert reasons["deposit:1"] == (FIELD_REQUIRED,)
    assert reasons["deposit:2"] == (UNSUPPORTED_TERMS,)
    assert reasons["deposit:3"] == (CURRENCY_MISMATCH,)
    assert result.rating.ranked == ()


# ---- OFZ --------------------------------------------------------------------


def test_ofz_hold_to_maturity_full_path():
    catalog = FakeCatalog(
        ofz=(_point(_ofz_terms()),),
        quotes=(_point(_quote()),),
        tax_rule=_tax_rule(),
    )
    result = _compare(
        catalog,
        _request(
            kinds=frozenset({InstrumentKind.OFZ}),
            end_date=date(2026, 6, 15),
            inflation_rate=Decimal("0.05"),
            inflation_kind=InflationKind.ACTUAL,
        ),
    )
    row = result.rating.ranked[0]
    assert row.status == CalcStatus.OK
    assert row.values["ytm"] is not None
    assert row.values["net_return"] is not None
    assert row.values["real_return"] is not None
    assert row.guaranteed["redemption_amount"] is not None
    assert row.explanation.method_id == "MTH-OFZ-001"


def test_ofz_beyond_horizon_and_missing_quote_are_unrankable():
    catalog = FakeCatalog(
        ofz=(
            _point(_ofz_terms(id=1, instrument_id=10, maturity_date=date(2028, 1, 1))),
            _point(_ofz_terms(id=2, instrument_id=11)),
        ),
        quotes=(),
        tax_rule=_tax_rule(),
    )
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.OFZ})))
    reasons = {row.instrument_key: row.reasons for row in result.rating.insufficient}
    assert reasons["ofz:10"] == (HORIZON_MISMATCH,)
    assert reasons["ofz:11"] == (FIELD_REQUIRED,)


def test_ofz_amount_below_one_bond_is_not_a_zero_result():
    catalog = FakeCatalog(
        ofz=(_point(_ofz_terms()),), quotes=(_point(_quote()),), tax_rule=_tax_rule()
    )
    result = _compare(
        catalog,
        _request(kinds=frozenset({InstrumentKind.OFZ}), amount=Decimal(500)),
    )
    row = result.rating.insufficient[0]
    assert row.reasons == (INVALID_AMOUNT,)
    assert row.values == {}


# ---- metals -----------------------------------------------------------------


def test_metal_round_trip_is_marked_as_scenario():
    catalog = FakeCatalog(metals=(_point(_metal_terms()),), tax_rule=_tax_rule())
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.METAL})))
    row = result.rating.ranked[0]
    assert row.scenario is True
    assert row.values["net_result"] is not None
    # Spread cost: ask > bid, so the immediate round trip loses money.
    assert row.values["net_result"] < 0
    assert row.explanation.costs is not None and row.explanation.costs.spread is not None


def test_metal_missing_bid_is_unrankable():
    catalog = FakeCatalog(metals=(_point(_metal_terms(bid=None)),), tax_rule=_tax_rule())
    result = _compare(catalog, _request(kinds=frozenset({InstrumentKind.METAL})))
    row = result.rating.insufficient[0]
    assert row.reasons == (FIELD_REQUIRED,)


# ---- request validation, explanation, determinism ----------------------------


def test_invalid_request_is_a_domain_error():
    catalog = FakeCatalog()
    with pytest.raises(CatalogError) as excinfo:
        _compare(catalog, _request(amount=Decimal(0)))
    assert excinfo.value.reason == INVALID_AMOUNT
    with pytest.raises(CatalogError) as excinfo:
        _compare(catalog, _request(end_date=date(2026, 1, 15)))
    assert excinfo.value.reason == INVALID_PERIOD
    with pytest.raises(CatalogError) as excinfo:
        _compare(catalog, _request(inflation_rate=Decimal("0.05"), inflation_kind=None))
    assert excinfo.value.reason == FIELD_REQUIRED


def test_every_row_has_full_explanation_with_provenance():
    catalog = FakeCatalog(
        deposits=(_point(_deposit_terms()),),
        metals=(_point(_metal_terms()),),
        tax_rule=_tax_rule(),
    )
    result = _compare(catalog)
    for row in (*result.rating.ranked, *result.rating.insufficient):
        explanation = row.explanation
        assert explanation is not None
        assert explanation.conditions["amount"] == "100000"
        assert explanation.conditions["currency"] == "RUB"
        assert explanation.method_id is not None
        assert explanation.method_version == "1.0.0"
        assert explanation.assumptions
        assert explanation.risks
        assert explanation.provenance_complete
        assert explanation.updated_at == _NOW
        assert explanation.tax_rule_version == "RU-2026-ndfl"


def test_repeat_gives_identical_order():
    catalog = FakeCatalog(
        deposits=(
            _point(_deposit_terms(id=1, annual_rate=Decimal("0.12"))),
            _point(_deposit_terms(id=2, annual_rate=Decimal("0.12"))),
        ),
        metals=(_point(_metal_terms()),),
        tax_rule=_tax_rule(),
    )
    first = _compare(catalog)
    second = _compare(catalog)
    assert [r.instrument_key for r in first.rating.ranked] == [
        r.instrument_key for r in second.rating.ranked
    ]
    # Equal metric and equal costs resolve by the stable instrument key.
    deposit_keys = [
        r.instrument_key for r in first.rating.ranked if r.kind == InstrumentKind.DEPOSIT
    ]
    assert deposit_keys == sorted(deposit_keys)


def test_ranking_never_takes_payment_or_tier_inputs():
    # The request contract has no field for payment, tier or promotion:
    # commercial influence is structurally impossible (policy section 6).
    assert "tier" not in ComparisonRequest.__dataclass_fields__
    assert "payment" not in ComparisonRequest.__dataclass_fields__
