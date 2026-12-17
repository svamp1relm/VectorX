"""Stage 6 API: market-data snapshots, strategy versions, and product runs."""

import pytest
from api.dependencies import get_engine
from api.main import app
from api.routers import auth as auth_router
from fastapi.testclient import TestClient

CSV_CONTENT = """timestamp,open,high,low,close,volume
2024-01-01T00:00:00Z,100,100,100,100,1000
2024-01-01T01:00:00Z,100,100,100,100,1000
2024-01-01T02:00:00Z,100,100,100,100,1000
2024-01-01T03:00:00Z,100,100,100,100,1000
2024-01-01T04:00:00Z,100,100,100,100,1000
"""

SNAPSHOT_PAYLOAD = {
    "symbol": "BTCUSDT",
    "timeframe": "1h",
    "market": "crypto",
    "source_code": "SRC-010",
    "calendar_id": "24x7",
    "as_of": "2024-01-01T05:00:00Z",
    "content": CSV_CONTENT,
    "note": "flat fixture",
}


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


def _register(client, email):
    response = client.post("/auth/register", json={"email": email, "password": "password123"})
    assert response.status_code == 201, response.text


def _login(client, email):
    response = client.post("/auth/login", json={"email": email, "password": "password123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _historical_spec(snapshot_id):
    return {
        "type": "historical_backtest",
        "name": "snapshot_backtest",
        "seed": 7,
        "data": {
            "source": "snapshot",
            "snapshot_id": snapshot_id,
            "symbol": "BTCUSDT",
            "timeframe": "1h",
        },
        "strategy": {
            "type": "moving_average_crossover",
            "version": 1,
            "fast_period": 2,
            "slow_period": 3,
            "stop_loss_pct": 0.01,
        },
        "portfolio": {"initial_capital": 10000, "risk_per_trade": 0.01},
        "storage": {"store_trades": True},
    }


def test_research_catalog_lists_versions_and_markets(client):
    strategies = client.get("/research/strategies")
    markets = client.get("/research/markets")

    assert strategies.status_code == 200
    assert strategies.json()["catalog_version"] == 1
    strategy_types = {item["strategy_type"] for item in strategies.json()["strategies"]}
    assert strategy_types == {
        "moving_average_crossover",
        "buy_and_hold",
        "random_entry",
        "breakout",
    }
    assert markets.status_code == 200
    market_map = {item["market"]: item for item in markets.json()}
    assert market_map["crypto"]["experimental"] is True
    assert market_map["equities"]["experimental"] is False


def test_import_snapshot_and_run_reproducible_historical_experiment(client):
    imported = client.post("/research/market-data", json=SNAPSHOT_PAYLOAD)
    assert imported.status_code == 201, imported.text
    snapshot = imported.json()
    assert snapshot["candle_count"] == 5
    assert snapshot["content_hash"]

    listed = client.get("/research/market-data")
    assert listed.json()[0]["id"] == snapshot["id"]

    created = client.post("/experiments", json=_historical_spec(snapshot["id"]))
    assert created.status_code == 201, created.text
    experiment = created.json()
    assert experiment["spec"]["data"]["source"] == "snapshot"
    assert experiment["spec"]["data"]["snapshot_id"] == snapshot["id"]
    assert experiment["spec"]["strategy"]["version"] == 1
    assert experiment["data_version"] == snapshot["content_hash"]
    assert experiment["summary"]["mean_total_return"] == 0.0

    report = client.get(f"/experiments/{experiment['id']}/export", params={"format": "json"})
    assert report.status_code == 200
    assert snapshot["content_hash"] in report.text


def test_snapshot_source_is_rejected_without_preloaded_data(client):
    response = client.post("/experiments", json=_historical_spec(999))
    assert response.status_code == 404
    assert "market data snapshot 999 not found" in response.text


def test_snapshot_import_validates_market_metadata(client):
    unsupported_source = client.post(
        "/research/market-data",
        json={**SNAPSHOT_PAYLOAD, "source_code": "SRC-002"},
    )
    unsupported_calendar = client.post(
        "/research/market-data",
        json={**SNAPSHOT_PAYLOAD, "calendar_id": "MOEX"},
    )

    assert unsupported_source.status_code == 422
    assert unsupported_calendar.status_code == 400
    assert unsupported_calendar.json()["reason"] == "CALENDAR_NOT_SUPPORTED"


def test_unknown_strategy_version_is_rejected_before_execution(client):
    imported = client.post("/research/market-data", json=SNAPSHOT_PAYLOAD).json()
    spec = _historical_spec(imported["id"])
    spec["strategy"]["version"] = 99

    response = client.post("/experiments", json=spec)

    assert response.status_code == 422
    assert "unknown strategy version" in response.text


def test_strategy_selection_requires_confirmation_and_never_authorizes_automation(client):
    unconfirmed = client.post(
        "/research/strategy-selections",
        json={"strategy_type": "moving_average_crossover", "strategy_version": 1},
    )
    invalid = client.post(
        "/research/strategy-selections",
        json={
            "strategy_type": "moving_average_crossover",
            "strategy_version": 99,
            "confirm": True,
        },
    )
    confirmed = client.post(
        "/research/strategy-selections",
        json={
            "strategy_type": "moving_average_crossover",
            "strategy_version": 1,
            "confirm": True,
        },
    )

    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["reason"] == "CONFIRMATION_REQUIRED"
    assert invalid.status_code == 400
    assert invalid.json()["reason"] == "STRATEGY_VERSION_UNKNOWN"
    assert confirmed.status_code == 201
    assert confirmed.json()["automation_authorized"] is False
    latest = client.get("/research/strategy-selections/latest")
    assert latest.json()["strategy_type"] == "moving_average_crossover"


def test_research_snapshots_are_owner_scoped(client, monkeypatch):
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    _register(client, "a@example.com")
    _register(client, "b@example.com")
    token_a = _login(client, "a@example.com")
    token_b = _login(client, "b@example.com")

    imported = client.post(
        "/research/market-data", json=SNAPSHOT_PAYLOAD, headers=token_a
    )
    assert imported.status_code == 201
    snapshot_id = imported.json()["id"]

    assert client.get("/research/market-data", headers=token_b).json() == []
    assert (
        client.get(f"/research/market-data/{snapshot_id}", headers=token_b).status_code
        == 404
    )
    response = client.post(
        "/experiments", json=_historical_spec(snapshot_id), headers=token_b
    )
    assert response.status_code == 404
    assert client.get(f"/research/market-data/{snapshot_id}", headers=token_a).status_code == 200


def test_oos_and_sensitivity_use_the_same_stored_snapshot(client):
    imported = client.post("/research/market-data", json=SNAPSHOT_PAYLOAD).json()
    created = client.post("/experiments", json=_historical_spec(imported["id"])).json()
    spec = created["spec"]

    oos = client.post(
        "/out-of-sample",
        json={
            "base": spec,
            "train_start": "2024-01-01T00:00:00Z",
            "train_end": "2024-01-01T02:00:00Z",
            "test_start": "2024-01-01T03:00:00Z",
            "test_end": "2024-01-01T04:00:00Z",
        },
    )
    assert oos.status_code == 200, oos.text
    assert oos.json()["source_data_version"] == imported["content_hash"]

    sensitivity = client.post(
        "/robustness/sensitivity",
        json={
            "hypothesis": "fast period sensitivity",
            "base": spec,
            "grid": {"strategy.fast_period": [1, 2]},
        },
    )
    assert sensitivity.status_code == 200, sensitivity.text
    assert len(sensitivity.json()["points"]) == 2
