"""Catalog contour HTTP tests (stage 2): owner-scoped snapshots, domain
error mapping (400/404/422) and the read model's data statuses."""

import json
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


@pytest.fixture
def authed_client(client, monkeypatch):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    return client


def _register_and_token(client, email):
    client.post("/auth/register", json={"email": email, "password": "password123"})
    response = client.post("/auth/login", json={"email": email, "password": "password123"})
    return response.json()["token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _golden_content() -> str:
    return (GOLDEN_DIR / "user_snapshot.input.json").read_text(encoding="utf-8")


def test_sources_list_includes_registry(client):
    response = client.get("/catalog/sources")
    assert response.status_code == 200
    codes = {source["code"] for source in response.json()}
    assert {"SRC-010", "SRC-007", "SRC-004", "SRC-002"} <= codes


def test_import_and_read_roundtrip(client):
    response = client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": _golden_content()},
    )
    assert response.status_code == 201, response.text
    snapshot = response.json()
    assert snapshot["status"] == "ok"

    terms = client.get("/catalog/deposit-terms")
    assert terms.status_code == 200
    points = terms.json()
    assert len(points) == 1
    assert points[0]["status"] == "ok"
    assert points[0]["value"]["annual_rate"] == "0.150000000000000000"
    assert points[0]["provenance"]["source_code"] == "SRC-010"

    detail = client.get(f"/catalog/snapshots/{snapshot['id']}")
    assert detail.status_code == 200
    assert detail.json()["field_values"]

    reimport = client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": _golden_content()},
    )
    assert reimport.status_code == 201
    assert reimport.json()["id"] == snapshot["id"]


def test_domain_error_maps_to_400_with_reason(client):
    payload = {
        "metal_terms": [
            {
                "provider": "P",
                "metal": "XAU",
                "unit": "gram",
                "asset_form": "oms",
                "ask": "100",
                "bid": "200",
                "currency": "RUB",
                "valid_from": "2026-01-15",
            }
        ]
    }
    response = client.post(
        "/catalog/snapshots", json={"source_code": "SRC-010", "content": json.dumps(payload)}
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "ASK_BID_REVERSED"


def test_missing_snapshot_maps_to_404(client):
    response = client.get("/catalog/snapshots/4242")
    assert response.status_code == 404


def test_schema_error_maps_to_422(client):
    response = client.post("/catalog/snapshots", json={"content": "{}"})
    assert response.status_code == 422


def test_quarantined_snapshot_not_served_as_current(client):
    created = client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": _golden_content()},
    ).json()
    quarantine = client.post(
        f"/catalog/snapshots/{created['id']}/quarantine", json={"reason": "manual review"}
    )
    assert quarantine.status_code == 200
    assert quarantine.json()["status"] == "quarantined"

    points = client.get("/catalog/deposit-terms").json()
    assert points[0]["status"] == "quarantined"
    assert points[0]["value"] is None
    assert points[0]["reason"]


def test_moex_gap_refused(client):
    response = client.post(
        "/catalog/snapshots", json={"source_code": "SRC-002", "content": "{}"}
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "SOURCE_NOT_ADMITTED"


def test_tax_rules_versioned_by_date(client):
    snapshot = client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": _golden_content()},
    ).json()
    for version, valid_from, valid_to in (
        ("ndfl-2024", "2024-01-01", "2025-01-01"),
        ("ndfl-2025", "2025-01-01", None),
    ):
        created = client.post(
            "/catalog/tax-rules",
            json={
                "kind": "deposit_ndfl",
                "jurisdiction": "RU",
                "rule_version": version,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "payload": {"rate": "0.13"},
                "snapshot_id": snapshot["id"],
            },
        )
        assert created.status_code == 201, created.text

    old = client.get(
        "/catalog/tax-rules", params={"kind": "deposit_ndfl", "jurisdiction": "RU", "on_date": "2024-06-01"}
    )
    assert old.json()["rule"]["rule_version"] == "ndfl-2024"
    new = client.get(
        "/catalog/tax-rules", params={"kind": "deposit_ndfl", "jurisdiction": "RU", "on_date": "2025-06-01"}
    )
    assert new.json()["rule"]["rule_version"] == "ndfl-2025"
    missing = client.get(
        "/catalog/tax-rules", params={"kind": "deposit_ndfl", "jurisdiction": "RU", "on_date": "2023-06-01"}
    )
    assert missing.json()["rule"] is None
    assert missing.json()["reason"] == "TAX_UNKNOWN"


def test_owner_isolation_over_http(authed_client):
    token_a = _register_and_token(authed_client, "a@example.com")
    token_b = _register_and_token(authed_client, "b@example.com")

    created = authed_client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": _golden_content()},
        headers=_auth(token_a),
    )
    assert created.status_code == 201

    own = authed_client.get("/catalog/deposit-terms", headers=_auth(token_a))
    assert len(own.json()) == 1
    other = authed_client.get("/catalog/deposit-terms", headers=_auth(token_b))
    assert other.json() == []
    other_snapshot = authed_client.get(
        f"/catalog/snapshots/{created.json()['id']}", headers=_auth(token_b)
    )
    assert other_snapshot.status_code == 404

    anonymous = authed_client.get("/catalog/deposit-terms")
    assert anonymous.status_code == 401
