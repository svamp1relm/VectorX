"""Stage 7 API: explicit sandbox automation, idempotency, and stop controls."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from api.dependencies import get_automation_service, get_engine
from api.main import app
from api.routers import auth as auth_router
from fastapi.testclient import TestClient

from vectorx.automation.broker import BrokerOrderRequest, BrokerOrderState
from vectorx.automation.models import OrderStatus
from vectorx.automation.service import AutomationService
from vectorx.research.service import ResearchService
from vectorx.storage.postgres.automation_repository import PostgresAutomationRepository
from vectorx.storage.postgres.research_repository import PostgresResearchRepository

SIGNAL_CSV = """timestamp,open,high,low,close,volume
2024-01-01T00:00:00Z,100,100,100,100,1000
2024-01-01T01:00:00Z,100,100,100,100,1000
2024-01-01T02:00:00Z,100,100,100,100,1000
2024-01-01T03:00:00Z,100,101,100,101,1000
2024-01-01T04:00:00Z,110,111,110,111,1000
"""

STRATEGY = {
    "type": "moving_average_crossover",
    "version": 1,
    "fast_period": 2,
    "slow_period": 3,
    "stop_loss_pct": 0.01,
}


def _snapshot_payload(as_of=None):
    return {
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "market": "crypto",
        "source_code": "SRC-010",
        "calendar_id": "24x7",
        "as_of": as_of or datetime.now(UTC).isoformat(),
        "content": SIGNAL_CSV,
        "note": "automation signal fixture",
    }


def _config_payload(snapshot_id, **overrides):
    payload = {
        "name": "sandbox ma",
        "provider": "sandbox",
        "account_ref": "sandbox:local",
        "strategy": STRATEGY,
        "snapshot_id": snapshot_id,
        "allowed_symbols": ["BTCUSDT"],
        "order_quantity": "2",
        "max_order_notional": "1000",
        "daily_notional_limit": "1000",
        "gross_exposure_limit": "1000",
        "daily_order_limit": 3,
        "max_data_age_minutes": 60,
    }
    payload.update(overrides)
    return payload


def _prepare(client, **snapshot_overrides):
    imported = client.post("/research/market-data", json=_snapshot_payload(**snapshot_overrides))
    assert imported.status_code == 201, imported.text
    selection = client.post(
        "/research/strategy-selections",
        json={
            "strategy_type": "moving_average_crossover",
            "strategy_version": 1,
            "confirm": True,
        },
    )
    assert selection.status_code == 201, selection.text
    return imported.json()["id"]


@pytest.fixture(autouse=True)
def reset_rate_limiters():
    auth_router._register_limiter.reset()
    auth_router._login_limiter.reset()


@pytest.fixture
def client(clean_postgres_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("VECTORX_DATA_ROOT", str(tmp_path))
    app.dependency_overrides[get_engine] = lambda: clean_postgres_engine
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_readiness_exposes_sandbox_gate_and_blocks_production(client):
    response = client.get("/automation/readiness")

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "sandbox"
    assert body["sandbox_available"] is True
    assert body["production_available"] is False
    assert body["global_stop_active"] is False
    gates = {gate["kind"]: gate for gate in body["gates"]}
    assert gates["security"]["status"] == "sandbox_only"
    assert "no real order" in body["note"]


def test_explicit_activation_command_idempotency_and_reconciliation(client):
    snapshot_id = _prepare(client)
    created = client.post("/automation/configs", json=_config_payload(snapshot_id))
    assert created.status_code == 201, created.text
    config_id = created.json()["id"]
    assert created.json()["status"] == "draft"
    assert created.json()["real_orders_enabled"] is False

    unconfirmed = client.post(f"/automation/configs/{config_id}/activate", json={"confirm": False})
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["reason"] == "CONFIRMATION_REQUIRED"

    activated = client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"

    command = client.post(
        f"/automation/configs/{config_id}/commands",
        json={"idempotency_key": "stable-key"},
    )
    assert command.status_code == 201, command.text
    result = command.json()
    assert result["command_created"] is True
    assert result["signal"]["side"] == "buy"
    assert result["signal"]["execution_timestamp"] == "2024-01-01T04:00:00+00:00"
    assert result["order"]["status"] == "filled"
    assert result["order"]["external_order_id"] == "sandbox:stable-key"
    assert Decimal(result["order"]["notional"]) == Decimal(220)
    order_id = result["order"]["id"]

    replay = client.post(
        f"/automation/configs/{config_id}/commands",
        json={"idempotency_key": "stable-key"},
    )
    assert replay.status_code == 201
    assert replay.json()["command_created"] is False
    assert replay.json()["order"]["id"] == order_id
    assert client.get(f"/automation/configs/{config_id}/orders").json() == [
        replay.json()["order"]
    ]

    reconciled = client.post(f"/automation/orders/{order_id}/reconcile")
    assert reconciled.status_code == 200
    assert reconciled.json()["status"] == "filled"
    assert reconciled.json()["reconciled_at"] is not None

    cancel = client.post(f"/automation/orders/{order_id}/cancel", json={"confirm": True})
    assert cancel.status_code == 400
    assert cancel.json()["reason"] == "ORDER_NOT_CANCELLABLE"

    journal = client.get(f"/automation/configs/{config_id}/journal")
    kinds = [event["kind"] for event in journal.json()]
    assert kinds == [
        "config_created",
        "config_activated",
        "command_created",
        "command_submitted",
        "order_reconciled",
        "order_cancel_rejected",
    ]


def test_stale_snapshot_and_order_limit_block_commands(client):
    stale_as_of = datetime(2024, 1, 1, tzinfo=UTC).isoformat()
    snapshot_id = _prepare(client, as_of=stale_as_of)
    created = client.post("/automation/configs", json=_config_payload(snapshot_id))
    assert created.status_code == 201
    config_id = created.json()["id"]

    response = client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})
    assert response.status_code == 400
    assert response.json()["reason"] == "DATA_STALE"


def test_limit_exceeded_is_rejected_before_adapter_submission(client):
    snapshot_id = _prepare(client)
    created = client.post(
        "/automation/configs",
        json=_config_payload(snapshot_id, max_order_notional="100"),
    )
    activated = client.post(
        f"/automation/configs/{created.json()['id']}/activate", json={"confirm": True}
    )
    assert activated.status_code == 200

    response = client.post(
        f"/automation/configs/{created.json()['id']}/commands",
        json={"idempotency_key": "too-large"},
    )

    assert response.status_code == 400
    assert response.json()["reason"] == "LIMIT_EXCEEDED"
    assert client.get(f"/automation/configs/{created.json()['id']}/orders").json() == []


def test_personal_stop_blocks_new_commands_and_is_idempotent(client):
    snapshot_id = _prepare(client)
    config_id = client.post(
        "/automation/configs", json=_config_payload(snapshot_id)
    ).json()["id"]
    client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})
    client.post(
        f"/automation/configs/{config_id}/commands", json={"idempotency_key": "before-stop"}
    )

    stopped = client.post(f"/automation/configs/{config_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    repeated = client.post(f"/automation/configs/{config_id}/stop")
    assert repeated.status_code == 200
    assert repeated.json()["stopped_at"] == stopped.json()["stopped_at"]

    response = client.post(
        f"/automation/configs/{config_id}/commands", json={"idempotency_key": "after-stop"}
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "CONFIG_STATUS_INVALID"


def test_global_stop_blocks_commands_and_preserves_journal(client):
    snapshot_id = _prepare(client)
    config_id = client.post(
        "/automation/configs", json=_config_payload(snapshot_id)
    ).json()["id"]
    client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})

    stop = client.post("/automation/global-stop", json={"confirm": True})
    assert stop.status_code == 200
    assert stop.json()["new_commands_blocked"] is True
    repeated = client.post("/automation/global-stop", json={"confirm": True})
    assert repeated.json()["changed"] is False

    response = client.post(
        f"/automation/configs/{config_id}/commands", json={"idempotency_key": "global"}
    )
    assert response.status_code == 403
    assert response.json()["reason"] == "GLOBAL_STOP_ACTIVE"
    assert client.get(f"/automation/configs/{config_id}/journal").json() != []


def test_automation_configs_are_owner_scoped(client, monkeypatch):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    client.post("/auth/register", json={"email": "a@example.com", "password": "password123"})
    token_a = client.post(
        "/auth/login", json={"email": "a@example.com", "password": "password123"}
    ).json()["token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}
    client.post("/auth/register", json={"email": "b@example.com", "password": "password123"})
    token_b = client.post(
        "/auth/login", json={"email": "b@example.com", "password": "password123"}
    ).json()["token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    imported = client.post(
        "/research/market-data", json=_snapshot_payload(), headers=headers_a
    )
    assert imported.status_code == 201
    client.post(
        "/research/strategy-selections",
        json={
            "strategy_type": "moving_average_crossover",
            "strategy_version": 1,
            "confirm": True,
        },
        headers=headers_a,
    )
    created = client.post(
        "/automation/configs",
        json=_config_payload(imported.json()["id"]),
        headers=headers_a,
    )
    assert created.status_code == 201

    assert client.get("/automation/configs", headers=headers_b).json() == []
    assert (
        client.get(
            f"/automation/configs/{created.json()['id']}", headers=headers_b
        ).status_code
        == 404
    )


def test_normal_user_cannot_set_global_stop_in_auth_mode(client, monkeypatch):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    client.post("/auth/register", json={"email": "user@example.com", "password": "password123"})
    token = client.post(
        "/auth/login", json={"email": "user@example.com", "password": "password123"}
    ).json()["token"]

    response = client.post(
        "/automation/global-stop",
        json={"confirm": True},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_partial_and_unknown_adapter_states_are_preserved(client):
    class PartialAdapter:
        def submit(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return BrokerOrderState(
                external_order_id=f"partial:{request.idempotency_key}",
                status=OrderStatus.PARTIALLY_FILLED,
                filled_quantity=Decimal(1),
                average_price=request.price,
                detail="fixture partial fill",
            )

        def status(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return BrokerOrderState(
                external_order_id=request.external_order_id or "",
                status=OrderStatus.PARTIALLY_FILLED,
                filled_quantity=Decimal(1),
                average_price=request.price,
                detail="fixture partial status",
            )

        def cancel(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return BrokerOrderState(
                external_order_id=request.external_order_id or "",
                status=OrderStatus.PARTIALLY_FILLED,
                filled_quantity=Decimal(1),
                average_price=request.price,
                detail="fixture cancel failed",
            )

    engine = app.dependency_overrides[get_engine]()
    app.dependency_overrides[get_automation_service] = lambda: AutomationService(
        PostgresAutomationRepository(engine),
        ResearchService(PostgresResearchRepository(engine)),
        PartialAdapter(),
    )
    snapshot_id = _prepare(client)
    config_id = client.post(
        "/automation/configs", json=_config_payload(snapshot_id)
    ).json()["id"]
    client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})

    command = client.post(
        f"/automation/configs/{config_id}/commands", json={"idempotency_key": "partial"}
    )
    assert command.status_code == 201, command.text
    order = command.json()["order"]
    assert order["status"] == "partially_filled"
    assert Decimal(order["filled_quantity"]) == Decimal(1)
    order_id = order["id"]

    reconciled = client.post(f"/automation/orders/{order_id}/reconcile")
    assert reconciled.json()["status"] == "partially_filled"
    assert Decimal(reconciled.json()["filled_quantity"]) == Decimal(1)

    canceled = client.post(f"/automation/orders/{order_id}/cancel", json={"confirm": True})
    assert canceled.json()["status"] == "partially_filled"
    journal = client.get(f"/automation/configs/{config_id}/journal")
    assert "order_cancel_failed" in [event["kind"] for event in journal.json()]


def test_unknown_adapter_state_is_not_treated_as_success(client):
    class UnknownAdapter:
        def submit(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return BrokerOrderState(
                external_order_id=f"unknown:{request.idempotency_key}",
                status=OrderStatus.UNKNOWN,
                filled_quantity=Decimal(0),
                average_price=None,
                detail="fixture unknown state",
            )

        def status(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return self.submit(request)

        def cancel(self, request: BrokerOrderRequest) -> BrokerOrderState:
            return self.submit(request)

    engine = app.dependency_overrides[get_engine]()
    app.dependency_overrides[get_automation_service] = lambda: AutomationService(
        PostgresAutomationRepository(engine),
        ResearchService(PostgresResearchRepository(engine)),
        UnknownAdapter(),
    )
    snapshot_id = _prepare(client)
    config_id = client.post(
        "/automation/configs", json=_config_payload(snapshot_id)
    ).json()["id"]
    client.post(f"/automation/configs/{config_id}/activate", json={"confirm": True})

    command = client.post(
        f"/automation/configs/{config_id}/commands", json={"idempotency_key": "unknown"}
    )
    order = command.json()["order"]
    assert order["status"] == "unknown"
    assert Decimal(order["filled_quantity"]) == Decimal(0)

    reconciled = client.post(f"/automation/orders/{order['id']}/reconcile")
    assert reconciled.json()["status"] == "unknown"
