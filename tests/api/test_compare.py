"""Comparison HTTP tests (stage 3, steps 5–7): the deterministic order is
computed by the backend, decimals are strings, domain errors map to 400 and
schema errors to 422 (AGENTS.md)."""

from pathlib import Path

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient

GOLDEN_DIR = Path(__file__).parents[1] / "catalog" / "golden"


@pytest.fixture
def client(clean_postgres_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("VECTORX_DATA_ROOT", str(tmp_path))
    app.dependency_overrides[get_engine] = lambda: clean_postgres_engine
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _import_snapshot(client) -> int:
    content = (GOLDEN_DIR / "user_snapshot.input.json").read_text(encoding="utf-8")
    response = client.post("/catalog/snapshots", json={"source_code": "SRC-010", "content": content})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _insert_tax_rule(client, snapshot_id: int) -> None:
    response = client.post(
        "/catalog/tax-rules",
        json={
            "kind": "personal_income",
            "jurisdiction": "RU",
            "rule_version": "RU-2026-ndfl",
            "valid_from": "2026-01-01",
            "payload": {"income_rate": "0.13"},
            "snapshot_id": snapshot_id,
        },
    )
    assert response.status_code == 201, response.text


def _compare_payload(**overrides) -> dict:
    base = {
        "amount": "100000",
        "start_date": "2026-01-15",
        "end_date": "2027-01-15",
    }
    return {**base, **overrides}


def test_compare_returns_backend_order_with_full_explanations(client):
    snapshot_id = _import_snapshot(client)
    _insert_tax_rule(client, snapshot_id)

    response = client.post("/compare", json=_compare_payload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["metric"] == "net_return"
    assert body["request"]["currency"] == "RUB"

    # The golden deposit has a capitalization schedule (UNSUPPORTED_TERMS)
    # and the OFZ matures past the horizon (HORIZON_MISMATCH): neither gets
    # a conditional number nor silently drops out.
    insufficient = {row["instrument_key"]: row for row in body["insufficient"]}
    assert insufficient["deposit:1"]["reasons"] == ["UNSUPPORTED_TERMS"]
    assert insufficient["ofz:1"]["reasons"] == ["HORIZON_MISMATCH"]

    # The metal round trip is the only rankable row: decimals are strings,
    # real yield is null with a machine reason, never a zero.
    assert len(body["ranked"]) == 1
    row = body["ranked"][0]
    assert row["rank"] == 1
    assert row["kind"] == "metal"
    assert row["scenario"] is True
    assert isinstance(row["values"]["net_result"], str)
    assert row["values"]["net_return"] is not None
    assert row["values"]["real_return"] is None
    assert "INFLATION_UNKNOWN" in row["reasons"]

    explanation = row["explanation"]
    assert explanation["method_id"] == "MTH-MET-001"
    assert explanation["method_version"] == "1.0.0"
    # The round trip loses money, so the confirmed tax base is zero — a real
    # zero, distinct from an unknown tax (which would be null).
    assert explanation["costs"]["tax"] is not None
    assert explanation["costs"]["spread"] is not None
    assert explanation["assumptions"]
    assert explanation["risks"]
    assert explanation["provenance_complete"] is True
    assert explanation["provenance"]["snapshot_version"]
    assert explanation["tax_rule_version"] == "RU-2026-ndfl"
    assert explanation["updated_at"] is not None


def test_compare_repeat_gives_identical_order(client):
    snapshot_id = _import_snapshot(client)
    _insert_tax_rule(client, snapshot_id)
    first = client.post("/compare", json=_compare_payload())
    second = client.post("/compare", json=_compare_payload())
    assert first.status_code == second.status_code == 200
    assert first.json()["ranked"] == second.json()["ranked"]
    assert first.json()["insufficient"] == second.json()["insufficient"]


def test_compare_real_yield_with_confirmed_inflation(client):
    snapshot_id = _import_snapshot(client)
    _insert_tax_rule(client, snapshot_id)
    response = client.post(
        "/compare",
        json=_compare_payload(inflation_rate="0.05", inflation_kind="forecast"),
    )
    assert response.status_code == 200, response.text
    row = response.json()["ranked"][0]
    assert row["values"]["real_return"] is not None
    assert row["inflation_kind"] == "forecast"


def test_compare_domain_errors_map_to_400(client):
    _import_snapshot(client)
    response = client.post("/compare", json=_compare_payload(amount="abc"))
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_AMOUNT"

    response = client.post("/compare", json=_compare_payload(amount="-5"))
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_AMOUNT"

    response = client.post("/compare", json=_compare_payload(end_date="2026-01-15"))
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_PERIOD"


def test_compare_schema_errors_map_to_422(client):
    response = client.post("/compare", json=_compare_payload(inflation_rate="0.05"))
    assert response.status_code == 422
    response = client.post("/compare", json=_compare_payload(metric="sharpe"))
    assert response.status_code == 422
    response = client.post("/compare", json=_compare_payload(unknown_field=1))
    assert response.status_code == 422


def test_early_exit_deposit_requires_confirmed_amount(client):
    response = client.post(
        "/compare/early-exit",
        json={"kind": "deposit", "principal": "100000", "tax_amount": "0"},
    )
    assert response.status_code == 200
    body = response.json()
    # The bank-confirmed amount is never replaced by the original rate.
    assert body["status"] == "error"
    assert body["reason"] == "FIELD_REQUIRED"
    assert body["field"] == "early_redemption_amount"

    response = client.post(
        "/compare/early-exit",
        json={
            "kind": "deposit",
            "principal": "100000",
            "early_redemption_amount": "100500",
            "tax_amount": "65",
        },
    )
    body = response.json()
    assert body["status"] == "ok"
    assert body["values"]["net_result"] == "435"
    assert body["scenario"] is True


def test_early_exit_ofz_scenario_prices_and_unknown_tax(client):
    response = client.post(
        "/compare/early-exit",
        json={
            "kind": "ofz",
            "quantity": "10",
            "remaining_face": "1000",
            "scenario_clean_price_percent": "98.5",
            "scenario_accrued_per_unit": "12.30",
        },
    )
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["reason"] == "TAX_UNKNOWN"
    assert body["values"]["sale_amount"] is not None
    assert body["values"]["net_result"] is None


def test_early_exit_metal_missing_scenario_bid_is_field_required(client):
    response = client.post(
        "/compare/early-exit",
        json={"kind": "metal", "quantity": "12.5", "buy_ask": "8100", "tax_amount": "0"},
    )
    body = response.json()
    assert body["status"] == "error"
    assert body["reason"] == "FIELD_REQUIRED"
    assert body["field"] == "scenario_bid"


def test_early_exit_invalid_decimal_maps_to_400(client):
    response = client.post(
        "/compare/early-exit",
        json={"kind": "deposit", "principal": "abc", "early_redemption_amount": "100"},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_AMOUNT"
