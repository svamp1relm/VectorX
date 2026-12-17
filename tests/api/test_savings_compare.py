"""Savings-pilot comparison HTTP contract tests."""

import json
from datetime import UTC, datetime

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient

from vectorx.catalog.service import CatalogService
from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def client(clean_postgres_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("VECTORX_DATA_ROOT", str(tmp_path))
    app.dependency_overrides[get_engine] = lambda: clean_postgres_engine
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _catalog_snapshot() -> str:
    return json.dumps(
        {
            "document": {
                "url": "https://bank-a.example/deposits/2026-01",
                "date": "2026-01-15",
                "version": "2026-01",
            },
            "as_of": "2026-01-15",
            "deposit_terms": [
                {
                    "bank": "Bank A",
                    "product": "Срочный вклад",
                    "variant_code": "bank-a-standard-365",
                    "currency": "RUB",
                    "min_amount": "10000",
                    "max_amount": "1000000",
                    "annual_rate": "0.18",
                    "year_basis": 365,
                    "term_days": 365,
                    "accrual_method": "simple",
                    "payout_date_rule": "maturity_date",
                    "fees": {"opening": "0", "service": "0", "confirmed": True},
                    "availability_terms": {
                        "funds_available": "maturity_date",
                        "confirmed": True,
                    },
                    "rounding": {"decimal_places": 2, "mode": "half_up"},
                    "early_redemption_terms": {
                        "interest": "lost",
                        "confirmed": True,
                    },
                    "valid_from": "2026-01-10",
                    "valid_to": "2027-06-30",
                }
            ],
        },
        ensure_ascii=False,
    )


def _publish_offer(engine) -> None:
    service = CatalogService(
        PostgresCatalogRepository(engine), now=lambda: NOW
    )
    service.import_snapshot(
        "SRC-003", _catalog_snapshot(), owner_id=None, description="verified"
    )
    terms = [
        point.value
        for point in service.list_deposit_terms(owner_scope=None)
        if point.value is not None
    ]
    service.publish_deposit_terms(terms[0].id, operator_id=None)


def _payload(**overrides) -> dict:
    base = {
        "amount": "100000",
        "opening_date": "2026-01-31",
        "available_by": "2027-01-31",
        "manual_offer": {
            "bank_name": "Мой банк",
            "product_name": "Продление",
            "annual_rate": "0.16",
            "year_basis": 365,
            "term_days": 365,
            "accrual_method": "simple",
            "payout_date_rule": "maturity_date",
            "fee_amount": "0",
            "rounding": {"decimal_places": 2, "mode": "half_up"},
        },
    }
    return {**base, **overrides}


def test_savings_compare_returns_grouped_decimal_rows(client, clean_postgres_engine):
    _publish_offer(clean_postgres_engine)
    response = client.post("/savings-pilot/compare", json=_payload())
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["request"]["currency"] == "RUB"
    assert body["request"]["manual_offer_present"] is True
    assert body["method_id"] == "MTH-SAV-CMP-001"
    assert len(body["groups"]) == 1
    group = body["groups"][0]
    assert group["maturity_date"] == "2027-01-31"
    assert group["rank"] is None
    assert [row["source"] for row in group["rows"]] == ["catalog", "manual"]
    assert [row["values"]["ending_amount_before_tax"] for row in group["rows"]] == [
        "118000.00",
        "116000.00",
    ]
    assert all(isinstance(row["values"]["ending_amount_before_tax"], str) for row in group["rows"])
    assert all(row["values"]["tax_amount"] is None for row in group["rows"])
    assert all("TAX_NOT_CALCULATED" in row["reasons"] for row in group["rows"])
    assert group["rows"][1]["entered_by_user"] is True
    assert group["rows"][0]["explanation"]["provenance"]["source_code"] == "SRC-003"
    assert any("до налога" in note for note in body["notes"])


def test_savings_compare_domain_error_maps_to_400(client, clean_postgres_engine):
    _publish_offer(clean_postgres_engine)
    response = client.post(
        "/savings-pilot/compare", json=_payload(amount="-1", manual_offer=None)
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_AMOUNT"


def test_savings_compare_schema_error_maps_to_422(client):
    response = client.post(
        "/savings-pilot/compare", json={"amount": "100000", "opening_date": "2026-01-31"}
    )
    assert response.status_code == 422


def test_savings_compare_requires_session_in_auth_mode(client, monkeypatch):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    response = client.post("/savings-pilot/compare", json=_payload(manual_offer=None))
    assert response.status_code == 401
