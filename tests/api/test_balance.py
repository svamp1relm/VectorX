"""Target-balance HTTP tests (stage 5, step 1): config roundtrip, versioning,
scope/classification, activation issues as structured 400s, error mapping
(400/404/422) and owner isolation in auth-required mode."""

from decimal import Decimal

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient

from vectorx.identity.service import IdentityService
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository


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


def _service_token(engine, email):
    """Register via the identity service directly — the HTTP register route
    is rate-limited per IP (stage 1), which a long test file would exhaust."""
    service = IdentityService(PostgresIdentityRepository(engine))
    service.register(email, "password123")
    _, token = service.login(email, "password123")
    return token


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _account(client, name="Текущий"):
    response = client.post(
        "/accounts",
        json={"organization": "Банк", "kind": "cash", "name": name, "currency": "RUB"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _position(client, account_id, asset_ref="RUB", asset_kind="currency"):
    response = client.post(
        f"/accounts/{account_id}/positions",
        json={
            "asset_kind": asset_kind,
            "asset_ref": asset_ref,
            "unit": "currency",
            "quantity": "100",
            "price": "1",
            "price_currency": "RUB",
            "price_as_of": "2026-01-01",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _ready_config(client):
    config = client.post("/balance/configs", json={"name": "Основной баланс"}).json()
    account = _account(client)
    cash = _position(client, account["id"])
    metal = _position(client, account["id"], asset_ref="XAU", asset_kind="metal")
    scope = client.post(
        f"/balance/configs/{config['id']}/scope", json={"account_ids": [account["id"]]}
    )
    assert scope.status_code == 200, scope.text
    mapping = client.post(
        f"/balance/configs/{config['id']}/classifications",
        json={
            "mappings": [
                {"position_id": cash["id"], "class_name": "protective"},
                {"position_id": metal["id"], "class_name": "growth"},
            ]
        },
    )
    assert mapping.status_code == 200, mapping.text
    version = client.post(
        f"/balance/configs/{config['id']}/versions",
        json={
            "targets": [
                {"class_name": "protective", "target_share": "0.7", "tolerance_pp": "5"},
                {"class_name": "growth", "target_share": "0.3", "tolerance_pp": "5"},
            ],
            "review_horizon_days": 90,
        },
    )
    assert version.status_code == 201, version.text
    return config, version.json()


def test_config_version_activation_roundtrip(client):
    config, version = _ready_config(client)

    detail = client.get(f"/balance/configs/{config['id']}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["config"]["status"] == "open"
    assert len(body["account_ids"]) == 1
    assert len(body["classifications"]) == 2
    assert body["versions"][0]["status"] == "draft"
    assert body["versions"][0]["review_horizon_days"] == 90

    validation = client.get(
        f"/balance/configs/{config['id']}/versions/{version['id']}/validate"
    )
    assert validation.status_code == 200
    assert validation.json()["issues"] == []

    rejected = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": False},
    )
    assert rejected.status_code == 400
    assert rejected.json()["reason"] == "CONFIRMATION_REQUIRED"

    activated = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    assert activated.json()["activated_at"] is not None


def test_activation_issues_are_structured(client):
    config, _ = _ready_config(client)
    bad = client.post(
        f"/balance/configs/{config['id']}/versions",
        json={
            "targets": [
                {"class_name": "protective", "target_share": "0.9", "tolerance_pp": "5"},
                {"class_name": "growth", "target_share": "0.3", "tolerance_pp": "5"},
            ],
        },
    ).json()
    response = client.post(
        f"/balance/configs/{config['id']}/versions/{bad['id']}/activate",
        json={"confirm": True},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["reason"] == "ACTIVATION_INVALID"
    assert any(issue["code"] == "SHARE_SUM_INVALID" for issue in body["issues"])


def test_current_balance_roundtrip(client):
    config, version = _ready_config(client)
    activated = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
    )
    assert activated.status_code == 200, activated.text

    response = client.get(
        f"/balance/configs/{config['id']}/current", params={"on_date": "2026-01-10"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["config_id"] == config["id"]
    assert body["version_id"] == version["id"]
    assert body["target_currency"] == "RUB"
    assert body["status"] == "ok"
    assert body["as_of"] == "2026-01-10"
    assert body["complete"] is True
    assert Decimal(body["total"]) == Decimal(200)
    classes = {item["class_name"]: item for item in body["classes"]}
    assert Decimal(classes["protective"]["share"]) == Decimal("0.5")
    assert Decimal(classes["protective"]["deviation_pp"]) == Decimal(-20)
    assert classes["protective"]["breached"] is True
    assert classes["growth"]["breached"] is True
    assert body["limitations"] == []


def test_current_balance_requires_active_version(client):
    config, _ = _ready_config(client)
    response = client.get(f"/balance/configs/{config['id']}/current")
    assert response.status_code == 400
    assert response.json()["reason"] == "NO_ACTIVE_VERSION"


def test_whatif_roundtrip_and_plan(client):
    config, version = _ready_config(client)
    activated = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
    )
    assert activated.status_code == 200, activated.text

    payload = {
        "operations": [{"kind": "buy", "class_name": "protective", "amount": "100"}],
        "inputs": {
            "available_cash": "100",
            "fee": "0",
            "spread": "0",
            "taxable_income": "0",
        },
        "on_date": "2026-01-10",
    }
    evaluation = client.post(f"/balance/configs/{config['id']}/what-if", json=payload)
    assert evaluation.status_code == 200, evaluation.text
    body = evaluation.json()
    assert body["version_id"] == version["id"]
    assert body["as_of"] == "2026-01-10"
    result = body["result"]
    assert result["applicable"] is True
    assert result["blocked"] == []
    assert Decimal(result["total_after"]) == Decimal(300)
    classes = {item["class_name"]: item for item in result["classes"]}
    assert classes["protective"]["breached"] is False
    # no confirmed tax rule in the catalog — no numeric net, never a zero
    assert result["expenses"]["tax"] is None
    assert result["expenses"]["total"] is None
    assert "TAX_UNKNOWN" in result["expenses"]["reasons"]

    blocked = client.post(
        f"/balance/configs/{config['id']}/what-if",
        json={**payload, "inputs": {**payload["inputs"], "available_cash": "50"}},
    )
    assert "INSUFFICIENT_CASH" in blocked.json()["result"]["blocked"]

    saved = client.post(
        f"/balance/configs/{config['id']}/plans", json={**payload, "name": "Вариант 1"}
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["name"] == "Вариант 1"
    assert saved.json()["result"] == result

    plans = client.get(f"/balance/configs/{config['id']}/plans")
    assert plans.status_code == 200
    assert len(plans.json()) == 1

    # saving a plan never changes the ledger
    current = client.get(
        f"/balance/configs/{config['id']}/current", params={"on_date": "2026-01-10"}
    )
    assert Decimal(current.json()["total"]) == Decimal(200)


def test_whatif_owner_isolation_in_auth_mode(authed_client, clean_postgres_engine):
    token_a = _service_token(clean_postgres_engine, "whatif-a@example.com")
    token_b = _service_token(clean_postgres_engine, "whatif-b@example.com")
    config = authed_client.post(
        "/balance/configs", json={"name": "Баланс A"}, headers=_auth(token_a)
    ).json()
    payload = {
        "operations": [{"kind": "buy", "class_name": "protective", "amount": "10"}],
        "inputs": {"available_cash": "10"},
    }
    response = authed_client.post(
        f"/balance/configs/{config['id']}/what-if", json=payload, headers=_auth(token_b)
    )
    assert response.status_code == 404
    plans = authed_client.get(
        f"/balance/configs/{config['id']}/plans", headers=_auth(token_b)
    )
    assert plans.status_code == 404


def test_signals_evaluate_and_history(client):
    config, version = _ready_config(client)
    activated = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
    )
    assert activated.status_code == 200, activated.text

    # 100/100 against 0.7/0.3 targets — both classes breach the 5 p.p. band
    created = client.post(
        f"/balance/configs/{config['id']}/signals/evaluate",
        params={"on_date": "2026-01-10"},
    )
    assert created.status_code == 200, created.text
    signals = created.json()["created"]
    assert len(signals) == 2
    protective = next(s for s in signals if s["class_name"] == "protective")
    assert protective["status"] == "open"
    assert protective["version_id"] == version["id"]
    detail = protective["detail"]
    assert Decimal(detail["current_share"]) == Decimal("0.5")
    assert detail["no_trade"] is True
    assert detail["actions"] == ["what_if"]

    # a repeated evaluation of the unchanged snapshot is a no-op
    repeat = client.post(
        f"/balance/configs/{config['id']}/signals/evaluate",
        params={"on_date": "2026-01-10"},
    )
    assert repeat.status_code == 200
    assert repeat.json()["created"] == []

    history = client.get(f"/balance/configs/{config['id']}/signals")
    assert history.status_code == 200
    assert len(history.json()) == 2

    # stale prices make the evaluation unavailable — no false signal
    stale = client.post(
        f"/balance/configs/{config['id']}/signals/evaluate",
        params={"on_date": "2026-03-01"},
    )
    assert stale.status_code == 200
    assert stale.json()["created"] == []


def test_signals_require_active_version(client):
    config, _ = _ready_config(client)
    response = client.post(f"/balance/configs/{config['id']}/signals/evaluate")
    assert response.status_code == 400
    assert response.json()["reason"] == "NO_ACTIVE_VERSION"


def _breached_signals(client, config, version):
    activated = client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
    )
    assert activated.status_code == 200, activated.text
    created = client.post(
        f"/balance/configs/{config['id']}/signals/evaluate",
        params={"on_date": "2026-01-10"},
    )
    assert created.status_code == 200, created.text
    return created.json()["created"]


def test_decisions_and_notifications_roundtrip(client):
    config, version = _ready_config(client)
    signals = _breached_signals(client, config, version)
    signal_id = signals[0]["id"]

    rejected = client.post(
        f"/balance/signals/{signal_id}/decisions", json={"decision": "dismissed"}
    )
    assert rejected.status_code == 400
    assert rejected.json()["reason"] == "COMMENT_REQUIRED"

    decided = client.post(
        f"/balance/signals/{signal_id}/decisions",
        json={"decision": "dismissed", "comment": "не актуально"},
    )
    assert decided.status_code == 201, decided.text
    body = decided.json()
    assert body["decision"] == "dismissed"
    assert body["comment"] == "не актуально"

    repeated = client.post(
        f"/balance/signals/{signal_id}/decisions", json={"decision": "confirmed"}
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == body["id"]
    assert repeated.json()["decision"] == "dismissed"

    history = client.get(f"/balance/configs/{config['id']}/decisions")
    assert history.status_code == 200
    assert len(history.json()) == 1

    notifications = client.get("/balance/notifications")
    assert notifications.status_code == 200
    messages = notifications.json()
    assert len(messages) == 2
    assert {m["kind"] for m in messages} == {"signal_created"}
    assert all(m["payload"]["no_trade"] for m in messages)

    read = client.post(f"/balance/notifications/{messages[0]['id']}/read")
    assert read.status_code == 200
    assert read.json()["read_at"] is not None

    prefs = client.get("/balance/notifications/prefs")
    assert prefs.status_code == 200
    assert prefs.json()["enabled_kinds"] == ["signal_created"]

    disabled = client.put("/balance/notifications/prefs", json={"enabled_kinds": []})
    assert disabled.status_code == 200
    assert disabled.json()["enabled_kinds"] == []
    # history is not deleted by unsubscribing
    assert len(client.get("/balance/notifications").json()) == 2

    unknown_kind = client.put("/balance/notifications/prefs", json={"enabled_kinds": ["email"]})
    assert unknown_kind.status_code == 400
    assert unknown_kind.json()["reason"] == "UNKNOWN_NOTIFICATION_KIND"


def test_decision_owner_isolation_in_auth_mode(authed_client, clean_postgres_engine):
    token_a = _service_token(clean_postgres_engine, "dec-a@example.com")
    token_b = _service_token(clean_postgres_engine, "dec-b@example.com")
    auth_a = _auth(token_a)
    config = authed_client.post(
        "/balance/configs", json={"name": "Баланс A"}, headers=auth_a
    ).json()
    account = authed_client.post(
        "/accounts",
        json={"organization": "Банк", "kind": "cash", "name": "Текущий", "currency": "RUB"},
        headers=auth_a,
    ).json()
    position_body = {
        "unit": "currency",
        "quantity": "100",
        "price": "1",
        "price_currency": "RUB",
        "price_as_of": "2026-01-01",
    }
    cash = authed_client.post(
        f"/accounts/{account['id']}/positions",
        json={**position_body, "asset_kind": "currency", "asset_ref": "RUB"},
        headers=auth_a,
    ).json()
    metal = authed_client.post(
        f"/accounts/{account['id']}/positions",
        json={**position_body, "asset_kind": "metal", "asset_ref": "XAU"},
        headers=auth_a,
    ).json()
    authed_client.post(
        f"/balance/configs/{config['id']}/scope",
        json={"account_ids": [account["id"]]},
        headers=auth_a,
    )
    authed_client.post(
        f"/balance/configs/{config['id']}/classifications",
        json={
            "mappings": [
                {"position_id": cash["id"], "class_name": "protective"},
                {"position_id": metal["id"], "class_name": "growth"},
            ]
        },
        headers=auth_a,
    )
    version = authed_client.post(
        f"/balance/configs/{config['id']}/versions",
        json={
            "targets": [
                {"class_name": "protective", "target_share": "0.7", "tolerance_pp": "5"},
                {"class_name": "growth", "target_share": "0.3", "tolerance_pp": "5"},
            ]
        },
        headers=auth_a,
    ).json()
    authed_client.post(
        f"/balance/configs/{config['id']}/versions/{version['id']}/activate",
        json={"confirm": True},
        headers=auth_a,
    )
    created = authed_client.post(
        f"/balance/configs/{config['id']}/signals/evaluate",
        params={"on_date": "2026-01-10"},
        headers=auth_a,
    )
    assert created.status_code == 200, created.text
    signals = created.json()["created"]
    assert len(signals) == 2
    signal_id = signals[0]["id"]

    forbidden = authed_client.post(
        f"/balance/signals/{signal_id}/decisions",
        json={"decision": "confirmed"},
        headers=_auth(token_b),
    )
    assert forbidden.status_code == 404

    notifications_b = authed_client.get("/balance/notifications", headers=_auth(token_b))
    assert notifications_b.status_code == 200
    assert notifications_b.json() == []

    decided = authed_client.post(
        f"/balance/signals/{signal_id}/decisions",
        json={"decision": "confirmed"},
        headers=auth_a,
    )
    assert decided.status_code == 201
    notifications_a = authed_client.get("/balance/notifications", headers=auth_a)
    assert len(notifications_a.json()) == 2


def test_unknown_config_maps_to_404(client):
    response = client.get("/balance/configs/999999")
    assert response.status_code == 404


def test_schema_error_maps_to_422(client):
    response = client.post("/balance/configs", json={"note": "без имени"})
    assert response.status_code == 422


def test_owner_isolation_in_auth_mode(authed_client):
    token_a = _register_and_token(authed_client, "a@example.com")
    token_b = _register_and_token(authed_client, "b@example.com")
    config = authed_client.post(
        "/balance/configs", json={"name": "Баланс A"}, headers=_auth(token_a)
    ).json()

    listed = authed_client.get("/balance/configs", headers=_auth(token_b))
    assert listed.status_code == 200
    assert listed.json() == []

    detail = authed_client.get(
        f"/balance/configs/{config['id']}", headers=_auth(token_b)
    )
    assert detail.status_code == 404
