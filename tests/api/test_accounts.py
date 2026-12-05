"""Capital-accounts HTTP tests (stage 4, step 1): manual entry roundtrip,
domain error mapping (400/404/422), corrections history and owner isolation
in auth-required mode."""

from datetime import date
from decimal import Decimal

import pytest
from api.dependencies import get_engine
from api.main import app
from fastapi.testclient import TestClient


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


def test_account_and_position_roundtrip(client):
    response = client.post(
        "/accounts",
        json={"organization": "Банк", "kind": "cash", "name": "Основной", "currency": "rub"},
    )
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["currency"] == "RUB"
    assert account["status"] == "active"

    position = client.post(
        f"/accounts/{account['id']}/positions",
        json={
            "asset_kind": "currency",
            "asset_ref": "RUB",
            "unit": "currency",
            "quantity": "100000",
        },
    )
    assert position.status_code == 201, position.text
    view = position.json()
    assert view["current"]["quantity"] == "100000.000000000000000000"
    assert view["current"]["price"] is None
    assert view["current"]["source_code"] == "SRC-010"

    correction = client.post(
        f"/positions/{view['id']}/corrections",
        json={"quantity": "95000.5", "note": "сверка"},
    )
    assert correction.status_code == 201, correction.text
    assert correction.json()["version"] == 2

    history = client.get(f"/positions/{view['id']}/history")
    assert [v["version"] for v in history.json()] == [2, 1]

    listed = client.get(f"/accounts/{account['id']}/positions")
    assert listed.status_code == 200
    assert listed.json()[0]["current"]["version"] == 2


def test_domain_error_maps_to_400_with_reason(client):
    response = client.post(
        "/accounts",
        json={"kind": "cash", "name": "X", "currency": "R1B"},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_CURRENCY"


def test_unknown_account_maps_to_404(client):
    response = client.get("/accounts/9999")
    assert response.status_code == 404


def test_schema_error_maps_to_422(client):
    response = client.post("/accounts", json={"kind": "cash", "name": "X"})
    assert response.status_code == 422


def test_archive_requires_confirmation(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    response = client.post(f"/accounts/{account['id']}/archive", json={})
    assert response.status_code == 400
    assert response.json()["reason"] == "CONFIRMATION_REQUIRED"
    confirmed = client.post(f"/accounts/{account['id']}/archive", json={"confirm": True})
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "archived"
    assert confirmed.json()["archived_at"] is not None


def test_owner_isolation_in_auth_mode(authed_client):
    token_a = _register_and_token(authed_client, "a@example.com")
    token_b = _register_and_token(authed_client, "b@example.com")

    created = authed_client.post(
        "/accounts",
        json={"kind": "cash", "name": "A", "currency": "RUB"},
        headers=_auth(token_a),
    )
    assert created.status_code == 201, created.text
    account_id = created.json()["id"]

    assert authed_client.get("/accounts", headers=_auth(token_a)).json()
    assert authed_client.get("/accounts", headers=_auth(token_b)).json() == []
    assert authed_client.get(f"/accounts/{account_id}", headers=_auth(token_b)).status_code == 404

    denied = authed_client.post(
        f"/accounts/{account_id}/positions",
        json={
            "asset_kind": "currency",
            "asset_ref": "RUB",
            "unit": "currency",
            "quantity": "1",
        },
        headers=_auth(token_b),
    )
    assert denied.status_code == 404


CSV_IMPORT = """asset_kind,asset_ref,unit,quantity,price,price_currency,price_as_of,note
currency,RUB,currency,100000,,,,
metal,XAU,gram,12.5,8500.123,rub,2026-01-15,из выписки
"""


def test_import_preview_confirm_flow(client):
    account = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    preview = client.post(
        "/accounts/imports",
        json={"account_id": account["id"], "filename": "stmt.csv", "content": CSV_IMPORT},
    )
    assert preview.status_code == 201, preview.text
    body = preview.json()
    assert body["session"]["status"] == "preview"
    assert [row["status"] for row in body["rows"]] == ["valid", "valid"]
    assert client.get(f"/accounts/{account['id']}/positions").json() == []

    confirmed = client.post(
        f"/accounts/imports/{body['session']['id']}/confirm", json={"mode": "all"}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["session"]["report"]["added"] == 2

    positions = client.get(f"/accounts/{account['id']}/positions").json()
    assert len(positions) == 2
    metal = next(p for p in positions if p["asset_ref"] == "XAU")
    assert metal["current"]["import_id"] == body["session"]["id"]

    # повторная загрузка того же файла — та же сессия, без дубликатов
    reimport = client.post(
        "/accounts/imports",
        json={"account_id": account["id"], "filename": "stmt.csv", "content": CSV_IMPORT},
    )
    assert reimport.status_code == 201
    assert reimport.json()["session"]["id"] == body["session"]["id"]
    assert reimport.json()["session"]["status"] == "confirmed"
    assert len(client.get(f"/accounts/{account['id']}/positions").json()) == 2


def test_import_full_mode_blocked_by_errors(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    content = "asset_kind,asset_ref,unit,quantity\ncurrency,RUB,currency,nope\n"
    preview = client.post(
        "/accounts/imports",
        json={"account_id": account["id"], "filename": "bad.csv", "content": content},
    ).json()
    assert preview["rows"][0]["status"] == "error"

    blocked = client.post(
        f"/accounts/imports/{preview['session']['id']}/confirm", json={"mode": "all"}
    )
    assert blocked.status_code == 400
    assert blocked.json()["reason"] == "IMPORT_HAS_ERRORS"


def test_import_of_foreign_account_invisible(authed_client):
    token_a = _register_and_token(authed_client, "import-a@example.com")
    token_b = _register_and_token(authed_client, "import-b@example.com")
    account = authed_client.post(
        "/accounts",
        json={"kind": "cash", "name": "A", "currency": "RUB"},
        headers=_auth(token_a),
    ).json()
    response = authed_client.post(
        "/accounts/imports",
        json={"account_id": account["id"], "filename": "x.csv", "content": CSV_IMPORT},
        headers=_auth(token_b),
    )
    assert response.status_code == 404


def test_fx_rates_and_valuation_endpoints(client):
    account = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    client.post(
        f"/accounts/{account['id']}/positions",
        json={
            "asset_kind": "currency", "asset_ref": "USD", "unit": "currency",
            "quantity": "100", "price": "1", "price_currency": "USD",
            "price_as_of": "2026-01-15",
        },
    )
    rate = client.post(
        "/accounts/fx-rates",
        json={"base_currency": "USD", "quote_currency": "RUB", "rate": "90.5",
              "as_of": "2026-01-10"},
    )
    assert rate.status_code == 201, rate.text
    assert rate.json()["base_currency"] == "USD"

    valuation = client.get(f"/accounts/{account['id']}/valuation")
    assert valuation.status_code == 200, valuation.text
    body = valuation.json()
    assert body["complete"] is True
    assert Decimal(body["total"]) == Decimal(9050)
    assert body["positions"][0]["fx_rate"] == "90.500000000000"

    without_rate = client.get(
        f"/accounts/{account['id']}/valuation", params={"on_date": "2026-01-09"}
    )
    assert without_rate.status_code == 200
    past = without_rate.json()
    assert past["complete"] is False
    assert past["total"] is None
    assert past["positions"][0]["reason"] == "FX_UNKNOWN"


def test_fx_rate_domain_error_maps_to_400(client):
    response = client.post(
        "/accounts/fx-rates",
        json={"base_currency": "USD", "quote_currency": "USD", "rate": "1",
              "as_of": "2026-01-10"},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_CURRENCY"


def _add_flow(client, account_id, kind, amount="1000", currency="RUB"):
    response = client.post(
        f"/accounts/{account_id}/flows",
        json={
            "kind": kind,
            "amount": amount,
            "currency": currency,
            "occurred_on": "2026-01-18",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_flows_and_transfer_roundtrip(client):
    first = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    second = client.post(
        "/accounts", json={"kind": "cash", "name": "Карта", "currency": "RUB"}
    ).json()
    outflow = _add_flow(client, first["id"], "withdrawal")
    inflow = _add_flow(client, second["id"], "deposit")
    assert Decimal(outflow["amount"]) == Decimal(1000)
    assert outflow["transfer_id"] is None

    transfer = client.post(
        "/accounts/transfers",
        json={"outflow_id": outflow["id"], "inflow_id": inflow["id"]},
    )
    assert transfer.status_code == 201, transfer.text
    assert transfer.json()["status"] == "active"

    flows = client.get(f"/accounts/{first['id']}/flows").json()
    assert flows[0]["transfer_id"] == transfer.json()["id"]
    listed = client.get("/accounts/transfers").json()
    assert [t["id"] for t in listed] == [transfer.json()["id"]]

    refused = client.post(f"/accounts/transfers/{transfer.json()['id']}/cancel", json={})
    assert refused.status_code == 400
    assert refused.json()["reason"] == "CONFIRMATION_REQUIRED"
    cancelled = client.post(
        f"/accounts/transfers/{transfer.json()['id']}/cancel", json={"confirm": True}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancelled_at"] is not None


def test_transfer_domain_errors_map_to_400(client):
    first = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    second = client.post(
        "/accounts", json={"kind": "cash", "name": "Карта", "currency": "RUB"}
    ).json()
    outflow = _add_flow(client, first["id"], "withdrawal")
    mismatched = _add_flow(client, second["id"], "deposit", amount="999")

    response = client.post(
        "/accounts/transfers",
        json={"outflow_id": outflow["id"], "inflow_id": mismatched["id"]},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "CONTRADICTORY_VALUES"

    inflow = _add_flow(client, second["id"], "deposit")
    unknown = client.post(
        "/accounts/transfers",
        json={"outflow_id": outflow["id"], "inflow_id": 99999},
    )
    assert unknown.status_code == 404

    linked = client.post(
        "/accounts/transfers",
        json={"outflow_id": outflow["id"], "inflow_id": inflow["id"]},
    )
    assert linked.status_code == 201
    repeated = client.post(
        "/accounts/transfers",
        json={"outflow_id": outflow["id"], "inflow_id": inflow["id"]},
    )
    assert repeated.status_code == 400
    assert repeated.json()["reason"] == "FLOW_ALREADY_LINKED"


def test_flow_validation_maps_to_400(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    response = client.post(
        f"/accounts/{account['id']}/flows",
        json={
            "kind": "deposit",
            "amount": "-5",
            "currency": "RUB",
            "occurred_on": "2026-01-18",
        },
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "INVALID_AMOUNT"


def test_valuation_history_endpoint(client):
    account = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    client.post(
        f"/accounts/{account['id']}/positions",
        json={
            "asset_kind": "security", "asset_ref": "RU000A0", "unit": "piece",
            "quantity": "10", "price": "100", "price_currency": "RUB",
            "price_as_of": "2026-01-15",
        },
    )
    today = date.today().isoformat()
    history = client.get(
        f"/accounts/{account['id']}/valuation-history",
        params={"dates": today},
    )
    assert history.status_code == 200, history.text
    body = history.json()
    assert [item["as_of"] for item in body] == [today]
    assert Decimal(body[0]["total"]) == Decimal(1000)
    assert body[0]["complete"] is True

    invalid = client.get(
        f"/accounts/{account['id']}/valuation-history", params={"dates": "soon"}
    )
    assert invalid.status_code == 400
    assert invalid.json()["reason"] == "INVALID_PERIOD"


def test_dashboard_endpoint(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    client.post(
        f"/accounts/{account['id']}/positions",
        json={
            "asset_kind": "currency", "asset_ref": "RUB", "unit": "currency",
            "quantity": "700", "price": "1", "price_currency": "RUB",
            "price_as_of": "2026-01-15",
        },
    )
    _add_flow(client, account["id"], "deposit", amount="5000")

    response = client.get("/accounts/dashboard")
    assert response.status_code == 200, response.text
    body = response.json()
    assert Decimal(body["total"]) == Decimal(700)
    # price_as_of далеко в прошлом относительно «сегодня» — оценка устарела
    assert body["complete"] is False
    assert Decimal(body["accounts"][0]["share"]) == Decimal(1)
    assert Decimal(body["movements"][0]["deposits"]) == Decimal(5000)
    completeness = body["completeness"]
    assert completeness["positions_valued"] == 1
    assert completeness["stale_prices"] == 1


def test_dashboard_unknown_total_is_null(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    client.post(
        f"/accounts/{account['id']}/positions",
        json={"asset_kind": "security", "asset_ref": "RU000A0", "unit": "piece",
              "quantity": "10"},
    )
    body = client.get("/accounts/dashboard").json()
    assert body["total"] is None
    assert body["complete"] is False
    assert body["completeness"]["price_unknown"] == 1


@pytest.fixture
def connections_client(client, monkeypatch):
    from vectorx.security.secrets import generate_secret_key

    monkeypatch.setenv("VECTORX_SECRET_KEY", generate_secret_key())
    return client


def test_connection_lifecycle_endpoint(connections_client):
    account = connections_client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    created = connections_client.post(
        "/accounts/connections",
        json={"account_id": account["id"], "provider": "demo-broker", "token": "demo-ok"},
    )
    assert created.status_code == 201, created.text
    connection = created.json()
    assert connection["status"] == "active"
    assert "token" not in created.text  # сырой токен никогда не возвращается

    sync = connections_client.post(f"/accounts/connections/{connection['id']}/sync")
    assert sync.status_code == 200, sync.text
    assert sync.json()["positions_added"] == 2
    assert sync.json()["status"] == "active"
    repeat = connections_client.post(f"/accounts/connections/{connection['id']}/sync")
    assert repeat.json()["positions_unchanged"] == 2
    positions = connections_client.get(f"/accounts/{account['id']}/positions").json()
    assert {p["current"]["source_code"] for p in positions} == {"SRC-013"}

    listed = connections_client.get("/accounts/connections").json()
    assert [c["id"] for c in listed] == [connection["id"]]
    assert listed[0]["last_synced_at"] is not None

    refused = connections_client.post(
        f"/accounts/connections/{connection['id']}/revoke", json={}
    )
    assert refused.status_code == 400
    assert refused.json()["reason"] == "CONFIRMATION_REQUIRED"
    revoked = connections_client.post(
        f"/accounts/connections/{connection['id']}/revoke", json={"confirm": True}
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    sync_revoked = connections_client.post(f"/accounts/connections/{connection['id']}/sync")
    assert sync_revoked.status_code == 400
    assert sync_revoked.json()["reason"] == "CONNECTION_REVOKED"


def test_connection_trading_scope_blocked(connections_client):
    account = connections_client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    response = connections_client.post(
        "/accounts/connections",
        json={
            "account_id": account["id"],
            "provider": "demo-broker",
            "token": "demo-ok",
            "scopes": ["positions:read", "trade"],
        },
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "TRADING_SCOPE_FORBIDDEN"


def test_connection_without_secret_key_fails_closed(client, monkeypatch):
    monkeypatch.delenv("VECTORX_SECRET_KEY", raising=False)
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    response = client.post(
        "/accounts/connections",
        json={"account_id": account["id"], "provider": "demo-broker", "token": "demo-ok"},
    )
    assert response.status_code == 400
    assert response.json()["reason"] == "SECRET_KEY_NOT_CONFIGURED"


def test_reconciliation_roundtrip(client):
    account = client.post(
        "/accounts", json={"kind": "brokerage", "name": "ИИС", "currency": "RUB"}
    ).json()
    position = client.post(
        f"/accounts/{account['id']}/positions",
        json={"asset_kind": "security", "asset_ref": "RU000A0", "unit": "piece",
              "quantity": "10"},
    ).json()

    match = client.post(
        f"/accounts/{account['id']}/reconciliations",
        json={"position_id": position["id"], "expected_quantity": "10"},
    )
    assert match.status_code == 201, match.text
    assert match.json()["status"] == "match"

    mismatch = client.post(
        f"/accounts/{account['id']}/reconciliations",
        json={"position_id": position["id"], "expected_quantity": "12"},
    )
    assert mismatch.json()["status"] == "mismatch"
    listed = client.get(f"/accounts/{account['id']}/reconciliations").json()
    assert [r["status"] for r in listed] == ["mismatch", "match"]

    refused = client.post(
        f"/accounts/reconciliations/{mismatch.json()['id']}/resolve",
        json={"resolution": "statement"},
    )
    assert refused.status_code == 400
    assert refused.json()["reason"] == "CONFIRMATION_REQUIRED"

    resolved = client.post(
        f"/accounts/reconciliations/{mismatch.json()['id']}/resolve",
        json={"resolution": "statement", "confirm": True},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolution"] == "statement"
    current = client.get(f"/accounts/{account['id']}/positions").json()[0]["current"]
    assert Decimal(current["quantity"]) == Decimal(12)
    assert current["version"] == 2


def test_reconciliation_errors_map(client):
    account = client.post(
        "/accounts", json={"kind": "cash", "name": "A", "currency": "RUB"}
    ).json()
    position = client.post(
        f"/accounts/{account['id']}/positions",
        json={"asset_kind": "currency", "asset_ref": "RUB", "unit": "currency",
              "quantity": "100"},
    ).json()
    bad = client.post(
        f"/accounts/{account['id']}/reconciliations",
        json={"position_id": position["id"], "expected_quantity": "-1"},
    )
    assert bad.status_code == 400
    assert bad.json()["reason"] == "INVALID_AMOUNT"
    missing = client.post(
        f"/accounts/{account['id']}/reconciliations",
        json={"position_id": 99999, "expected_quantity": "1"},
    )
    assert missing.status_code == 404
    unknown = client.post(
        "/accounts/reconciliations/99999/resolve",
        json={"resolution": "current", "confirm": True},
    )
    assert unknown.status_code == 404
