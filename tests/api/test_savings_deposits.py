"""Savings-pilot deposit HTTP contract tests."""

from datetime import UTC, datetime, timedelta

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient

from vectorx.savings.comparison import PILOT_TIMEZONE
from vectorx.savings.notifications import SavingsNotificationService
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.savings_repository import (
    PostgresSavingsNotificationRepository,
)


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


def _payload(**overrides):
    values = {
        "request_key": "api-savings-key-001",
        "bank_name": "Bank A",
        "product_name": "Срочный вклад",
        "amount": "100000.50",
        "opening_date": "2025-12-20",
        "maturity_date": "2026-06-20",
    }
    return {**values, **overrides}


def test_deposit_record_roundtrip_and_idempotency(client):
    created = client.post("/savings-pilot/deposits", json=_payload())
    assert created.status_code == 201, created.text
    deposit = created.json()
    assert deposit["bank_name"] == "Bank A"
    assert deposit["amount"] == "100000.500000000000000000"
    assert deposit["currency"] == "RUB"
    assert deposit["status"] == "active"

    repeated = client.post("/savings-pilot/deposits", json=_payload())
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["id"] == deposit["id"]
    assert len(client.get("/savings-pilot/deposits").json()) == 1

    listed = client.get("/savings-pilot/deposits", params={"include_closed": "true"})
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == deposit["id"]

    correction = client.post(
        f"/savings-pilot/deposits/{deposit['id']}/corrections",
        json={
            "bank_name": "Bank A",
            "product_name": "Срочный вклад",
            "amount": "95000",
            "opening_date": "2025-12-20",
            "maturity_date": "2026-07-20",
            "note": "исправление",
        },
    )
    assert correction.status_code == 201, correction.text
    assert correction.json()["maturity_date"] == "2026-07-20"
    history = client.get(f"/savings-pilot/deposits/{deposit['id']}/history")
    assert [item["version"] for item in history.json()] == [2, 1]

    unconfirmed = client.post(
        f"/savings-pilot/deposits/{deposit['id']}/close", json={}
    )
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["reason"] == "CONFIRMATION_REQUIRED"
    closed = client.post(
        f"/savings-pilot/deposits/{deposit['id']}/close",
        json={"confirm": True, "closed_on": "2026-01-19", "reason": "снял"},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"
    assert client.get("/savings-pilot/deposits").json() == []
    assert client.get(f"/savings-pilot/deposits/{deposit['id']}").json()["status"] == "closed"


def test_extension_creates_new_record_and_preserves_old(client):
    old = client.post(
        "/savings-pilot/deposits",
        json=_payload(request_key="api-savings-old"),
    ).json()
    response = client.post(
        f"/savings-pilot/deposits/{old['id']}/extension",
        json={
            "confirm": True,
            "request_key": "api-savings-new",
            "bank_name": "Bank B",
            "product_name": "Продление",
            "amount": "110000",
            "opening_date": "2026-06-20",
            "maturity_date": "2027-06-20",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["old"]["status"] == "extended"
    assert body["new"]["status"] == "active"
    assert body["created"] is True
    active = client.get("/savings-pilot/deposits").json()
    assert [item["id"] for item in active] == [body["new"]["id"]]


def test_deposit_domain_and_schema_errors(client):
    invalid_amount = client.post(
        "/savings-pilot/deposits", json=_payload(amount="-1")
    )
    assert invalid_amount.status_code == 400
    assert invalid_amount.json()["reason"] == "INVALID_AMOUNT"

    unpublished_offer = client.post(
        "/savings-pilot/deposits", json=_payload(deposit_terms_id=999)
    )
    assert unpublished_offer.status_code == 400
    assert unpublished_offer.json()["reason"] == "FIELD_REQUIRED"

    schema = client.post("/savings-pilot/deposits", json={"bank_name": "Bank A"})
    assert schema.status_code == 422
    missing = client.get("/savings-pilot/deposits/999")
    assert missing.status_code == 404


def test_deposit_owner_isolation(authed_client):
    token_a = _register_and_token(authed_client, "deposit-a@example.com")
    token_b = _register_and_token(authed_client, "deposit-b@example.com")
    created = authed_client.post(
        "/savings-pilot/deposits",
        json=_payload(),
        headers=_auth(token_a),
    )
    assert created.status_code == 201, created.text
    deposit_id = created.json()["id"]

    assert authed_client.get("/savings-pilot/deposits", headers=_auth(token_b)).json() == []
    assert authed_client.get(
        f"/savings-pilot/deposits/{deposit_id}", headers=_auth(token_b)
    ).status_code == 404


def test_notification_preferences_and_read_history(client, clean_postgres_engine):
    assert client.get("/savings-pilot/notifications/preferences").json() == {
        "enabled": False,
        "updated_at": None,
    }
    enabled = client.put(
        "/savings-pilot/notifications/preferences", json={"enabled": True}
    )
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True

    today = datetime.now(UTC).astimezone(PILOT_TIMEZONE).date()
    created = client.post(
        "/savings-pilot/deposits",
        json=_payload(
            request_key="notification-api-key",
            maturity_date=(today + timedelta(days=3)).isoformat(),
        ),
    )
    assert created.status_code == 201, created.text

    active = client.get("/savings-pilot/notifications").json()
    assert len(active) == 1
    assert active[0]["deposit"]["id"] == created.json()["id"]
    assert active[0]["status"] == "active"

    notification_service = SavingsNotificationService(
        PostgresSavingsNotificationRepository(clean_postgres_engine),
        PostgresAccountsRepository(clean_postgres_engine),
    )
    first = notification_service.evaluate_all()
    second = notification_service.evaluate_all()
    assert first["notifications_created"] == 0
    assert second["notifications_created"] == 0

    assert active[0]["deposit"]["amount"] == "100000.500000000000000000"

    read = client.post(f"/savings-pilot/notifications/{active[0]['id']}/read")
    assert read.status_code == 200
    assert read.json()["status"] == "read"
    assert client.get("/savings-pilot/notifications").json() == []
    history = client.get(
        "/savings-pilot/notifications", params={"include_history": "true"}
    ).json()
    assert [item["status"] for item in history] == ["read"]

    disabled = client.put(
        "/savings-pilot/notifications/preferences", json={"enabled": False}
    )
    assert disabled.json()["enabled"] is False
    assert client.get("/savings-pilot/notifications").json() == []


def test_enabling_reminders_evaluates_an_existing_deposit_immediately(client):
    today = datetime.now(UTC).astimezone(PILOT_TIMEZONE).date()
    created = client.post(
        "/savings-pilot/deposits",
        json=_payload(
            request_key="notification-enable-existing-key",
            maturity_date=(today + timedelta(days=3)).isoformat(),
        ),
    )
    assert created.status_code == 201, created.text
    assert client.get("/savings-pilot/notifications").json() == []

    enabled = client.put(
        "/savings-pilot/notifications/preferences", json={"enabled": True}
    )
    assert enabled.status_code == 200

    active = client.get("/savings-pilot/notifications").json()
    assert [item["deposit"]["id"] for item in active] == [created.json()["id"]]
    assert active[0]["status"] == "active"


def test_notifications_are_isolated_by_owner(authed_client, clean_postgres_engine):
    token_a = _register_and_token(authed_client, "notify-a@example.com")
    token_b = _register_and_token(authed_client, "notify-b@example.com")
    auth_a = _auth(token_a)
    auth_b = _auth(token_b)

    enabled = authed_client.put(
        "/savings-pilot/notifications/preferences",
        json={"enabled": True},
        headers=auth_a,
    )
    assert enabled.status_code == 200

    today = datetime.now(UTC).astimezone(PILOT_TIMEZONE).date()
    created = authed_client.post(
        "/savings-pilot/deposits",
        json=_payload(
            request_key="notification-isolation-key",
            maturity_date=(today + timedelta(days=2)).isoformat(),
        ),
        headers=auth_a,
    )
    assert created.status_code == 201, created.text

    SavingsNotificationService(
        PostgresSavingsNotificationRepository(clean_postgres_engine),
        PostgresAccountsRepository(clean_postgres_engine),
    ).evaluate_all()

    mine = authed_client.get("/savings-pilot/notifications", headers=auth_a).json()
    assert [item["deposit_id"] for item in mine] == [created.json()["id"]]
    assert authed_client.get("/savings-pilot/notifications", headers=auth_b).json() == []
    assert (
        authed_client.post(
            f"/savings-pilot/notifications/{mine[0]['id']}/read", headers=auth_b
        ).status_code
        == 404
    )
