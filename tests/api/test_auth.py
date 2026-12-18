"""Stage 1 HTTP auth tests: registration, sessions, recovery, rate limits,
and multi-user isolation of experiments/batches when auth is required."""

import pytest
from api.dependencies import get_engine
from api.main import app
from api.routers import auth as auth_router
from fastapi.testclient import TestClient
from sqlalchemy import text

from vectorx.identity.service import IdentityService
from vectorx.security.rate_limit import RateLimiter
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

VALID_SPEC = {
    "name": "isolation_test",
    "seed": 42,
    "runs": 3,
    "model": {"p_win": 0.55, "win_r": 2.0, "loss_r": -1.0, "n_trades": 10},
    "portfolio": {"initial_capital": 10_000.0, "risk_per_trade": 0.01},
}


@pytest.fixture(autouse=True)
def reset_rate_limiters():
    auth_router._login_limiter.reset()
    auth_router._register_limiter.reset()
    auth_router._reset_limiter.reset()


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


def _register(client, email, password="password123"):
    response = client.post("/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, email, password="password123"):
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_full_auth_flow(client):
    user = _register(client, "user@example.com")
    assert user["role"] == "user"

    token = _login(client, "user@example.com")
    me = client.get("/auth/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["email"] == "user@example.com"

    logout = client.post("/auth/logout", headers=_auth(token))
    assert logout.status_code == 204
    assert client.get("/auth/me", headers=_auth(token)).status_code == 401

    token_again = _login(client, "user@example.com")
    assert client.get("/auth/me", headers=_auth(token_again)).status_code == 200


def test_register_duplicate_email_returns_400(client):
    _register(client, "user@example.com")

    response = client.post(
        "/auth/register", json={"email": "user@example.com", "password": "password123"}
    )
    assert response.status_code == 400


def test_login_wrong_password_returns_401(client):
    _register(client, "user@example.com")

    response = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "wrong-password"}
    )
    assert response.status_code == 401


def test_password_reset_flow(client):
    _register(client, "user@example.com")

    requested = client.post("/auth/password-reset/request", json={"email": "user@example.com"})
    assert requested.status_code == 200
    token = requested.json()["reset_token"]

    confirmed = client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "new_password": "newpassword456"},
    )
    assert confirmed.status_code == 200

    old_login = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "password123"}
    )
    assert old_login.status_code == 401
    _login(client, "user@example.com", password="newpassword456")


def test_password_reset_unknown_email_does_not_leak(client):
    response = client.post("/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert response.status_code == 200
    assert "reset_token" not in response.json()


def test_password_reset_revokes_existing_sessions(client):
    _register(client, "user@example.com")
    old_token = _login(client, "user@example.com")

    requested = client.post("/auth/password-reset/request", json={"email": "user@example.com"})
    token = requested.json()["reset_token"]
    client.post(
        "/auth/password-reset/confirm",
        json={"token": token, "new_password": "newpassword456"},
    )

    me = client.get("/auth/me", headers=_auth(old_token))
    assert me.status_code == 401


def test_login_rate_limited(client, monkeypatch):
    monkeypatch.setattr(auth_router, "_login_limiter", RateLimiter(limit=2, window_seconds=60))
    _register(client, "user@example.com")

    for _ in range(2):
        client.post("/auth/login", json={"email": "user@example.com", "password": "nope-nope"})
    blocked = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "nope-nope"}
    )
    assert blocked.status_code == 429


def test_anonymous_access_rejected_when_auth_required(authed_client):
    assert authed_client.get("/experiments").status_code == 401


def test_closed_pilot_profile_exposes_only_participant_routes(
    client, clean_postgres_engine, monkeypatch
):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    monkeypatch.setenv("VECTORX_PILOT_PROFILE", "true")
    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    identity.bootstrap_admin("operator@example.com", "operator-password-123")
    identity.grant_access(
        "operator@example.com",
        "operator-password-123",
        "participant@example.com",
        "password123",
    )

    assert client.get("/savings-pilot/notifications/preferences").status_code == 401
    login = client.post(
        "/auth/login",
        json={"email": "participant@example.com", "password": "password123"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    operator_login = client.post(
        "/auth/login",
        json={"email": "operator@example.com", "password": "operator-password-123"},
    )
    assert operator_login.status_code == 200, operator_login.text
    operator_token = operator_login.json()["token"]

    assert client.get("/auth/me", headers=_auth(token)).status_code == 200
    assert (
        client.get("/savings-pilot/notifications/preferences", headers=_auth(token)).status_code
        == 200
    )
    assert client.get("/catalog/pilot/deposit-terms", headers=_auth(token)).status_code == 200
    assert (
        client.get(
            "/savings-pilot/notifications/preferences", headers=_auth(operator_token)
        ).status_code
        == 403
    )

    blocked_routes = (
        ("POST", "/auth/register", {"email": "new@example.com", "password": "password123"}),
        ("POST", "/auth/password-reset/request", {"email": "participant@example.com"}),
        (
            "POST",
            "/auth/password-reset/confirm",
            {"token": "token", "new_password": "password456"},
        ),
        ("POST", "/catalog/tax-rules", {"payload": {}}),
        ("POST", "/catalog/tariff-rules", {"payload": {}}),
        ("GET", "/experiments", None),
    )
    for method, path, payload in blocked_routes:
        response = client.request(method, path, json=payload, headers=_auth(token))
        assert response.status_code == 404, f"{method} {path}: {response.status_code}"


def test_user_isolation(authed_client):
    _register(authed_client, "a@example.com")
    token_a = _login(authed_client, "a@example.com")
    _register(authed_client, "b@example.com")
    token_b = _login(authed_client, "b@example.com")

    created = authed_client.post("/experiments", json=VALID_SPEC, headers=_auth(token_a))
    assert created.status_code == 201
    experiment_id = created.json()["id"]

    owner_list = authed_client.get("/experiments", headers=_auth(token_a))
    assert [item["id"] for item in owner_list.json()] == [experiment_id]

    other_list = authed_client.get("/experiments", headers=_auth(token_b))
    assert other_list.json() == []

    assert authed_client.get(f"/experiments/{experiment_id}", headers=_auth(token_b)).status_code == 404
    assert authed_client.get(f"/experiments/{experiment_id}", headers=_auth(token_a)).status_code == 200
    assert (
        authed_client.get(
            f"/experiments/{experiment_id}/results", headers=_auth(token_b)
        ).status_code
        == 404
    )
    assert (
        authed_client.get(
            f"/experiments/{experiment_id}/export", headers=_auth(token_b)
        ).status_code
        == 404
    )
    assert (
        authed_client.post(
            f"/experiments/{experiment_id}/run", headers=_auth(token_b)
        ).status_code
        == 404
    )


def test_batch_isolation(authed_client):
    _register(authed_client, "a@example.com")
    token_a = _login(authed_client, "a@example.com")
    _register(authed_client, "b@example.com")
    token_b = _login(authed_client, "b@example.com")

    sweep = {
        "hypothesis": "p_win sweep",
        "base": VALID_SPEC,
        "grid": {"model.p_win": [0.5, 0.55]},
    }
    created = authed_client.post("/batches", json=sweep, headers=_auth(token_a))
    assert created.status_code == 201, created.text
    batch_id = created.json()["id"]

    assert authed_client.get("/batches", headers=_auth(token_b)).json() == []
    assert authed_client.get(f"/batches/{batch_id}", headers=_auth(token_b)).status_code == 404
    assert authed_client.get(f"/batches/{batch_id}", headers=_auth(token_a)).status_code == 200


def test_admin_sees_all_and_legacy_rows_hidden_from_users(
    client, monkeypatch, clean_postgres_engine
):
    # Legacy row without an owner, created before auth was enabled.
    legacy_id = client.post("/experiments", json=VALID_SPEC).json()["id"]

    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    _register(client, "a@example.com")
    token_a = _login(client, "a@example.com")
    _register(client, "admin@example.com")
    with clean_postgres_engine.begin() as conn:
        conn.execute(text("UPDATE users SET role = 'admin' WHERE email = 'admin@example.com'"))
    token_admin = _login(client, "admin@example.com")

    created = client.post("/experiments", json=VALID_SPEC, headers=_auth(token_a))
    user_experiment_id = created.json()["id"]

    user_ids = [item["id"] for item in client.get("/experiments", headers=_auth(token_a)).json()]
    assert user_ids == [user_experiment_id]
    assert client.get(f"/experiments/{legacy_id}", headers=_auth(token_a)).status_code == 404

    admin_ids = [item["id"] for item in client.get("/experiments", headers=_auth(token_admin)).json()]
    assert user_experiment_id in admin_ids
    assert legacy_id in admin_ids


def test_auth_disabled_mode_keeps_anonymous_access(client):
    created = client.post("/experiments", json=VALID_SPEC)
    assert created.status_code == 201
    listed = client.get("/experiments")
    assert listed.status_code == 200
    assert created.json()["id"] in [item["id"] for item in listed.json()]
