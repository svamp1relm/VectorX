from datetime import UTC, datetime, timedelta

import pytest

from vectorx.statistics.time_returns import compute_time_based_returns


def test_cagr_and_monthly_equivalent_use_compounding():
    years, cagr, monthly = compute_time_based_returns(0.21, period_years=2.0)

    assert years == 2.0
    assert cagr == pytest.approx(0.10)
    assert monthly == pytest.approx(1.21 ** (1.0 / 24.0) - 1.0)


def test_monthly_equivalent_matches_one_year_cagr():
    _, cagr, monthly = compute_time_based_returns(0.10, period_years=1.0)

    assert cagr == pytest.approx(0.10)
    assert monthly == pytest.approx(1.10 ** (1.0 / 12.0) - 1.0)


def test_zero_return_has_zero_time_based_returns():
    _, cagr, monthly = compute_time_based_returns(0.0, period_years=3.0)

    assert cagr == 0.0
    assert monthly == 0.0


def test_historical_period_uses_actual_elapsed_time():
    start = datetime(2024, 1, 1, tzinfo=UTC)

    years, cagr, _ = compute_time_based_returns(
        0.21,
        period_start=start,
        period_end=start + timedelta(days=365.25 * 2),
    )

    assert years == pytest.approx(2.0)
    assert cagr == pytest.approx(0.10)


@pytest.mark.parametrize("total_return", [-1.0, -1.2])
def test_non_positive_final_capital_has_unavailable_annualization(total_return):
    years, cagr, monthly = compute_time_based_returns(total_return, period_years=2.0)

    assert years == 2.0
    assert cagr is None
    assert monthly is None


def test_non_positive_period_has_unavailable_annualization():
    start = datetime(2024, 1, 1, tzinfo=UTC)

    years, cagr, monthly = compute_time_based_returns(
        0.21,
        period_start=start,
        period_end=start,
    )

    assert years == 0.0
    assert cagr is None
    assert monthly is None


def test_missing_period_has_unavailable_annualization():
    years, cagr, monthly = compute_time_based_returns(0.21)

    assert years is None
    assert cagr is None
    assert monthly is None



def test_non_finite_annualization_is_unavailable_instead_of_leaking_into_json():
    years, cagr, monthly = compute_time_based_returns(1e308, period_years=1e-308)

    assert years == 1e-308
    assert cagr is None
    assert monthly is None
