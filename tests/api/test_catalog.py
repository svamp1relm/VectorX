"""Catalog contour HTTP tests (stage 2): owner-scoped snapshots, domain
error mapping (400/404/422) and the read model's data statuses."""

import json
from pathlib import Path

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient
from sqlalchemy import text

from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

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


def _official_content() -> str:
    return json.dumps(
        {
            "document": {
                "url": "https://bank-a.example/deposit-181",
                "date": "2026-01-15",
                "version": "2026-01-15",
            },
            "deposit_terms": [
                {
                    "bank": "Bank A",
                    "product": "Срочный вклад",
                    "variant_code": "bank-a-standard-181",
                    "currency": "RUB",
                    "min_amount": "10000",
                    "max_amount": "1000000",
                    "annual_rate": "0.18",
                    "year_basis": 365,
                    "term_days": 181,
                    "accrual_method": "simple",
                    "payout_date_rule": "maturity_date",
                    "fees": {"opening": "0", "service": "0", "confirmed": True},
                    "availability_terms": {"payout": "maturity_date", "confirmed": True},
                    "rounding": {"decimal_places": 2, "mode": "half_up"},
                    "early_redemption_terms": {"interest": "lost", "confirmed": True},
                    "valid_from": "2026-01-15",
                    "valid_to": "2026-04-01",
                }
            ],
        },
        ensure_ascii=False,
    )


def _admin_token(client, clean_postgres_engine, email="operator@example.com"):
    _service_token(clean_postgres_engine, email)
    with clean_postgres_engine.begin() as conn:
        conn.execute(text("UPDATE users SET role = 'admin' WHERE email = :email"), {"email": email})
    response = client.post("/auth/login", json={"email": email, "password": "password123"})
    return response.json()["token"]


def _service_token(engine, email):
    """Bypass HTTP rate limits while still using the real identity service."""
    service = IdentityService(PostgresIdentityRepository(engine))
    service.register(email, "password123")
    _, token = service.login(email, "password123")
    return token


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


def test_operator_publishes_common_terms_for_participants(
    authed_client, clean_postgres_engine
):
    operator_token = _admin_token(authed_client, clean_postgres_engine)
    participant_a = _service_token(clean_postgres_engine, "participant-a@example.com")
    participant_b = _service_token(clean_postgres_engine, "participant-b@example.com")

    imported = authed_client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-003", "content": _official_content()},
        headers=_auth(operator_token),
    )
    assert imported.status_code == 201, imported.text
    terms = authed_client.get(
        "/catalog/deposit-terms", headers=_auth(operator_token)
    ).json()
    assert len(terms) == 1
    terms_id = terms[0]["value"]["id"]

    publication = authed_client.post(
        "/catalog/deposit-publications",
        json={"deposit_terms_id": terms_id},
        headers=_auth(operator_token),
    )
    assert publication.status_code == 201, publication.text
    assert publication.json()["status"] == "active"

    repeat = authed_client.post(
        "/catalog/deposit-publications",
        json={"deposit_terms_id": terms_id},
        headers=_auth(operator_token),
    )
    assert repeat.status_code == 201
    assert repeat.json()["id"] == publication.json()["id"]

    for token in (participant_a, participant_b):
        points = authed_client.get(
            "/catalog/pilot/deposit-terms",
            params={"on_date": "2026-01-20"},
            headers=_auth(token),
        )
        assert points.status_code == 200, points.text
        assert len(points.json()) == 1
        assert points.json()[0]["value"]["variant_code"] == "bank-a-standard-181"


def test_only_administrator_can_publish_and_unpublish(authed_client, clean_postgres_engine):
    operator_token = _admin_token(authed_client, clean_postgres_engine)
    user_token = _service_token(clean_postgres_engine, "user@example.com")

    authed_client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-003", "content": _official_content()},
        headers=_auth(operator_token),
    )
    terms_id = authed_client.get(
        "/catalog/deposit-terms", headers=_auth(operator_token)
    ).json()[0]["value"]["id"]

    forbidden = authed_client.post(
        "/catalog/deposit-publications",
        json={"deposit_terms_id": terms_id},
        headers=_auth(user_token),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"] == "catalog operator role required"

    publication = authed_client.post(
        "/catalog/deposit-publications",
        json={"deposit_terms_id": terms_id},
        headers=_auth(operator_token),
    ).json()
    forbidden_unpublish = authed_client.post(
        f"/catalog/deposit-publications/{publication['id']}/unpublish",
        json={"reason": "user attempt"},
        headers=_auth(user_token),
    )
    assert forbidden_unpublish.status_code == 403

    unpublished = authed_client.post(
        f"/catalog/deposit-publications/{publication['id']}/unpublish",
        json={"reason": "operator rollback"},
        headers=_auth(operator_token),
    )
    assert unpublished.status_code == 200, unpublished.text
    assert unpublished.json()["status"] == "retired"
    points = authed_client.get(
        "/catalog/pilot/deposit-terms",
        params={"on_date": "2026-01-20"},
        headers=_auth(user_token),
    )
    assert points.json() == []


def test_private_participant_offer_is_not_visible_to_other_participant(
    authed_client, clean_postgres_engine
):
    token_a = _service_token(clean_postgres_engine, "private-a@example.com")
    token_b = _service_token(clean_postgres_engine, "private-b@example.com")
    payload = json.loads(_official_content())
    payload["document"] = {"date": "2026-01-16", "version": "personal"}
    payload["deposit_terms"][0]["product"] = "Продление"

    created = authed_client.post(
        "/catalog/snapshots",
        json={"source_code": "SRC-010", "content": json.dumps(payload, ensure_ascii=False)},
        headers=_auth(token_a),
    )
    assert created.status_code == 201, created.text

    own = authed_client.get(
        "/catalog/pilot/deposit-terms",
        params={"on_date": "2026-01-20"},
        headers=_auth(token_a),
    )
    other = authed_client.get(
        "/catalog/pilot/deposit-terms",
        params={"on_date": "2026-01-20"},
        headers=_auth(token_b),
    )
    assert len(own.json()) == 1
    assert other.json() == []

    anonymous = authed_client.get("/catalog/pilot/deposit-terms")
    assert anonymous.status_code == 401
