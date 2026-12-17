"""Savings-pilot comparison tests: one amount, one availability date."""

from datetime import UTC, date, datetime
from decimal import Decimal

from vectorx.calculation.result import CalcStatus
from vectorx.catalog.models import DataStatus, DepositTerms, InsuranceStatus, Provenance
from vectorx.catalog.quality import DataPoint
from vectorx.savings.comparison import (
    ManualDepositOffer,
    SavingsComparisonRequest,
    SavingsComparisonService,
)

_NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
_PROVENANCE = Provenance(
    source_code="SRC-003",
    as_of=_NOW,
    received_at=_NOW,
    snapshot_version="snapshot-1",
    normalization_version="1.1.0",
)


class FakeCatalog:
    def __init__(self, points=()):
        self._points = tuple(points)

    def list_pilot_deposit_terms(self, *, owner_scope, on_date):
        assert owner_scope == 7
        return self._points


def _terms(
    terms_id=1,
    *,
    annual_rate="0.18",
    term_days=365,
    accrual_method="simple",
    min_amount="10000",
    max_amount="1000000",
    payout_date_rule="maturity_date",
    fees=None,
    rounding=None,
    capitalization=None,
    owner_id=None,
):
    return DepositTerms(
        id=terms_id,
        bank_id=1,
        bank_name="Bank A",
        product_name="Срочный вклад",
        variant_code=f"variant-{terms_id}",
        owner_id=owner_id,
        currency="RUB",
        min_amount=Decimal(min_amount),
        max_amount=Decimal(max_amount),
        annual_rate=Decimal(annual_rate),
        year_basis=365,
        term_days=term_days,
        accrual_method=accrual_method,
        payout_date_rule=payout_date_rule,
        capitalization=capitalization,
        fees=fees
        if fees is not None
        else {"opening": "0", "service": "0", "confirmed": True},
        availability_terms={"funds_available": payout_date_rule, "confirmed": True},
        rounding=rounding
        if rounding is not None
        else {"decimal_places": 2, "mode": "half_up"},
        early_redemption_terms={"interest": "lost", "confirmed": True},
        insurance_status=InsuranceStatus.INSURED,
        valid_from=date(2026, 1, 10),
        valid_to=None,
        snapshot_id=1,
        version=1,
        supersedes_id=None,
        created_at=_NOW,
    )


def _point(value):
    return DataPoint(value, DataStatus.OK, "", _PROVENANCE)


def _request(**overrides):
    base = {
        "amount": Decimal(100000),
        "opening_date": date(2026, 1, 31),
        "available_by": date(2027, 1, 31),
        "manual_offer": None,
    }
    return SavingsComparisonRequest(**{**base, **overrides})


def _service(points=()):
    return SavingsComparisonService(FakeCatalog(points), now=lambda: _NOW)  # type: ignore[arg-type]


def test_same_maturity_compares_simple_capitalizing_and_manual_offer():
    service = _service(
        (
            _point(_terms(1, annual_rate="0.18")),
            _point(
                _terms(
                    2,
                    annual_rate="0.17",
                    accrual_method="monthly_capitalization",
                    capitalization={
                        "frequency": "monthly",
                        "calendar_rule": "calendar_month",
                        "month_end_rule": "clamp_to_month_end",
                        "last_partial_period": "actual_days",
                    },
                )
            ),
        )
    )
    request = _request(
        manual_offer=ManualDepositOffer(
            bank_name="Мой банк",
            product_name="Продление",
            annual_rate=Decimal("0.16"),
            year_basis=365,
            term_days=365,
            accrual_method="simple",
            payout_date_rule="maturity_date",
            fee_amount=Decimal(0),
            capitalization=None,
            rounding={"decimal_places": 2, "mode": "half_up"},
        )
    )

    result = service.compare(request, owner_scope=7)

    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.maturity_date == date(2027, 1, 31)
    assert [row.offer_key for row in group.rows] == ["deposit:2", "deposit:1", "manual:1"]
    assert [row.values["ending_amount_before_tax"] for row in group.rows] == [
        Decimal("118389.05"),
        Decimal("118000.00"),
        Decimal("116000.00"),
    ]
    assert all(row.comparable for row in group.rows)
    assert group.rows[0].status == CalcStatus.OK
    assert group.rows[-1].entered_by_user is True
    assert group.rows[-1].provenance is None
    assert all(row.values["tax_amount"] is None for row in group.rows)
    assert all("TAX_NOT_CALCULATED" in row.reasons for row in group.rows)
    assert group.rows[1].explanation.method_version == "1.1.0"
    assert group.rows[1].explanation.costs.tax is None


def test_month_end_leap_year_and_last_partial_period_use_contract_calendar():
    capitalization = {
        "frequency": "monthly",
        "calendar_rule": "calendar_month",
        "month_end_rule": "clamp_to_month_end",
        "last_partial_period": "actual_days",
    }
    month_end = _service(
        (_point(_terms(1, annual_rate="0.17", accrual_method="monthly_capitalization", capitalization=capitalization)),)
    )
    result = month_end.compare(_request(), owner_scope=7)
    assert result.groups[0].rows[0].values["ending_amount_before_tax"] == Decimal("118389.05")

    leap = _service(
        (
            _point(
                _terms(
                    2,
                    annual_rate="0.17",
                    term_days=365,
                    accrual_method="monthly_capitalization",
                    capitalization=capitalization,
                )
            ),
        )
    )
    leap_result = leap.compare(
        _request(opening_date=date(2024, 2, 29), available_by=date(2025, 2, 28)),
        owner_scope=7,
    )
    assert leap_result.groups[0].maturity_date == date(2025, 2, 28)
    assert leap_result.groups[0].rows[0].values["ending_amount_before_tax"] == Decimal("118389.12")

    partial = _service(
        (
            _point(
                _terms(
                    3,
                    annual_rate="0.17",
                    term_days=90,
                    accrual_method="monthly_capitalization",
                    capitalization=capitalization,
                )
            ),
        )
    )
    partial_result = partial.compare(
        _request(available_by=date(2026, 5, 1)), owner_scope=7
    )
    assert partial_result.groups[0].maturity_date == date(2026, 5, 1)
    assert partial_result.groups[0].rows[0].values["ending_amount_before_tax"] == Decimal("104251.22")


def test_exact_amount_and_date_boundaries_are_inclusive():
    service = _service((_point(_terms()),))
    for amount in ("10000", "1000000"):
        result = service.compare(_request(amount=Decimal(amount)), owner_scope=7)
        assert result.groups[0].rows[0].comparable is True

    for amount in ("9999.99", "1000000.01"):
        result = service.compare(_request(amount=Decimal(amount)), owner_scope=7)
        row = result.groups[0].rows[0]
        assert row.comparable is False
        assert "AMOUNT_OUT_OF_RANGE" in row.reasons
        assert row.values["ending_amount_before_tax"] is None

    exact_date = service.compare(
        _request(available_by=date(2027, 1, 31)), owner_scope=7
    )
    assert exact_date.groups[0].rows[0].comparable is True
    late = service.compare(_request(available_by=date(2027, 1, 30)), owner_scope=7)
    row = late.groups[0].rows[0]
    assert row.comparable is False
    assert "MATURITY_AFTER_AVAILABLE_BY" in row.reasons
    assert row.values["ending_amount_before_tax"] == Decimal("118000.00")


def test_unknown_fee_late_payout_and_unsupported_terms_stay_visible_with_reasons():
    points = (
        _point(_terms(1, fees={"opening": None, "confirmed": True})),
        _point(_terms(2, payout_date_rule="next_business_day")),
        _point(_terms(3, accrual_method="quarterly_capitalization")),
        _point(
            _terms(
                4,
                accrual_method="monthly_capitalization",
                capitalization={
                    "frequency": "weekly",
                    "calendar_rule": "calendar_month",
                    "month_end_rule": "clamp_to_month_end",
                    "last_partial_period": "actual_days",
                },
            )
        ),
    )
    result = _service(points).compare(_request(), owner_scope=7)
    rows = {row.offer_key: row for group in result.groups for row in group.rows}

    assert rows["deposit:1"].status == CalcStatus.UNAVAILABLE
    assert "FIELD_REQUIRED" in rows["deposit:1"].reasons
    assert rows["deposit:1"].values["ending_amount_before_tax"] is None
    assert rows["deposit:1"].values["fees"] is None

    assert rows["deposit:2"].funds_available_date is None
    assert "PAYOUT_DATE_UNKNOWN" in rows["deposit:2"].reasons
    assert rows["deposit:2"].values["ending_amount_before_tax"] == Decimal("118000.00")

    assert "UNSUPPORTED_TERMS" in rows["deposit:3"].reasons
    assert "UNSUPPORTED_TERMS" in rows["deposit:4"].reasons


def test_stale_catalog_point_is_not_presented_as_calculable():
    point = DataPoint(None, DataStatus.STALE, "STALE", _PROVENANCE)
    result = _service((point,)).compare(_request(), owner_scope=7)
    assert result.unavailable[0].status == CalcStatus.UNAVAILABLE
    assert result.unavailable[0].reasons == ("STALE",)
    assert result.unavailable[0].values == {}


def test_different_maturity_dates_are_separate_groups_without_cross_date_rank():
    service = _service(
        (
            _point(_terms(1, term_days=181, annual_rate="0.181")),
            _point(_terms(2, term_days=365)),
        )
    )
    result = service.compare(_request(), owner_scope=7)
    assert [group.maturity_date for group in result.groups] == [
        date(2026, 7, 31),
        date(2027, 1, 31),
    ]
    assert result.groups[0].rows[0].values["ending_amount_before_tax"] == Decimal("108975.62")
    assert all(group.rank is None for group in result.groups)


def test_future_opening_and_tax_have_explicit_notes():
    service = _service((_point(_terms()),))
    result = service.compare(
        _request(opening_date=date(2026, 2, 1)), owner_scope=7
    )
    assert any("банк может изменить" in note for note in result.notes)
    assert any("до налога" in note for note in result.notes)
    assert result.checked_at == date(2026, 1, 15)
