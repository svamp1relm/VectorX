"""Capital-accounts routes (stage 4, step 1): manual entry of accounts and
versioned positions (S2.1).

Thin HTTP adapter only: domain errors map to 400, missing/invisible entities
to 404, schema errors to 422 (AGENTS.md). Decimals are serialized as strings
(ADR-NEXT-04); an unknown price is `null`, never a zero.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import (
    AuthContext,
    get_accounts_service,
    get_auth_context,
    get_connections_service,
)
from api.schemas import (
    AccountArchiveRequest,
    AccountCreateRequest,
    ConnectionCreateRequest,
    ConnectionRevokeRequest,
    FlowCreateRequest,
    FxRateCreateRequest,
    ImportConfirmRequest,
    ImportCreateRequest,
    PositionCorrectionRequest,
    PositionCreateRequest,
    ReconciliationCheckRequest,
    ReconciliationResolveRequest,
    TransferCancelRequest,
    TransferLinkRequest,
)
from vectorx.accounts.connections import ConnectionsService
from vectorx.accounts.errors import INVALID_PERIOD, AccountsError
from vectorx.accounts.models import (
    Account,
    CashFlow,
    Connection,
    ImportPreview,
    ImportRow,
    ImportSession,
    PositionVersion,
    PositionView,
    Reconciliation,
    Transfer,
)
from vectorx.accounts.service import AccountsService

router = APIRouter(prefix="/accounts", tags=["accounts"])
positions_router = APIRouter(prefix="/positions", tags=["accounts"])


def _decimal(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _account(account: Account) -> dict[str, Any]:
    return {
        "id": account.id,
        "organization": account.organization,
        "kind": account.kind.value,
        "name": account.name,
        "currency": account.currency,
        "status": account.status.value,
        "note": account.note,
        "created_at": account.created_at.isoformat(),
        "archived_at": account.archived_at.isoformat() if account.archived_at else None,
    }


def _version(version: PositionVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "position_id": version.position_id,
        "version": version.version,
        "supersedes_id": version.supersedes_id,
        "quantity": str(version.quantity),
        "price": _decimal(version.price),
        "price_currency": version.price_currency,
        "price_as_of": version.price_as_of.isoformat() if version.price_as_of else None,
        "source_code": version.source_code,
        "status": version.status.value,
        "note": version.note,
        "import_id": version.import_id,
        "created_at": version.created_at.isoformat(),
    }


def _position_view(view: PositionView) -> dict[str, Any]:
    return {
        "id": view.position.id,
        "account_id": view.position.account_id,
        "asset_kind": view.position.asset_kind.value,
        "asset_ref": view.position.asset_ref,
        "unit": view.position.unit,
        "created_at": view.position.created_at.isoformat(),
        "current": _version(view.current),
    }


@router.post("", status_code=201)
def create_account(
    payload: AccountCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    account = service.create_account(
        owner_id=auth.owner_id_on_create,
        organization=payload.organization,
        kind=payload.kind,
        name=payload.name,
        currency=payload.currency,
        note=payload.note,
        allow_duplicate=payload.allow_duplicate,
    )
    return _account(account)


@router.get("")
def list_accounts(
    include_archived: bool = False,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [
        _account(a)
        for a in service.list_accounts(
            owner_scope=auth.owner_scope, include_archived=include_archived
        )
    ]


def _fx_rate(rate) -> dict[str, Any]:
    return {
        "id": rate.id,
        "base_currency": rate.base_currency,
        "quote_currency": rate.quote_currency,
        "rate": str(rate.rate),
        "as_of": rate.as_of.isoformat(),
        "source_code": rate.source_code,
        "created_at": rate.created_at.isoformat(),
    }


@router.post("/fx-rates", status_code=201)
def add_fx_rate(
    payload: FxRateCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    rate = service.add_fx_rate(
        owner_id=auth.owner_id_on_create,
        base_currency=payload.base_currency,
        quote_currency=payload.quote_currency,
        rate=payload.rate,
        as_of=payload.as_of,
    )
    return _fx_rate(rate)


@router.get("/fx-rates")
def list_fx_rates(
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [_fx_rate(r) for r in service.list_fx_rates(owner_scope=auth.owner_scope)]


# ---- transfers (stage 4, step 4, S2.3) --------------------------------------
# Registered before /{account_id}: the static segment must win over the
# int path parameter.


def _share(share) -> dict[str, Any]:
    return {
        "key": share.key,
        "value": str(share.value),
        "share": _decimal(share.share),
    }


def _dashboard(dashboard) -> dict[str, Any]:
    completeness = dashboard.completeness
    return {
        "target_currency": dashboard.target_currency,
        "as_of": dashboard.as_of.isoformat(),
        "total": _decimal(dashboard.total),
        "complete": dashboard.complete,
        "accounts": [
            {
                "account": _account(entry.account),
                "valuation": _valuation(entry.valuation),
                "share": _decimal(entry.share),
            }
            for entry in dashboard.accounts
        ],
        "shares_by_asset_kind": [_share(s) for s in dashboard.shares_by_asset_kind],
        "shares_by_organization": [_share(s) for s in dashboard.shares_by_organization],
        "movements": [
            {
                "currency": m.currency,
                "deposits": str(m.deposits),
                "withdrawals": str(m.withdrawals),
                "net": str(m.net),
            }
            for m in dashboard.movements
        ],
        "completeness": {
            "positions_total": completeness.positions_total,
            "positions_valued": completeness.positions_valued,
            "price_unknown": completeness.price_unknown,
            "fx_unknown": completeness.fx_unknown,
            "drafts": completeness.drafts,
            "unsupported": completeness.unsupported,
            "stale_prices": completeness.stale_prices,
            "archived_accounts": completeness.archived_accounts,
            "unconnected_accounts": completeness.unconnected_accounts,
        },
    }


@router.get("/dashboard")
def capital_dashboard(
    target_currency: str = "RUB",
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    """The S2.3 capital view: total with the completeness measure, shares and
    external-flow movement. Unknown totals are null — never a zero."""
    return _dashboard(
        service.capital_dashboard(
            owner_scope=auth.owner_scope,
            target_currency=target_currency,
            on_date=on_date,
        )
    )


def _flow(flow: CashFlow) -> dict[str, Any]:
    return {
        "id": flow.id,
        "account_id": flow.account_id,
        "kind": flow.kind.value,
        "amount": str(flow.amount),
        "currency": flow.currency,
        "occurred_on": flow.occurred_on.isoformat(),
        "note": flow.note,
        "transfer_id": flow.transfer_id,
        "source_code": flow.source_code,
        "created_at": flow.created_at.isoformat(),
    }


def _transfer(transfer: Transfer) -> dict[str, Any]:
    return {
        "id": transfer.id,
        "outflow_id": transfer.outflow_id,
        "inflow_id": transfer.inflow_id,
        "status": transfer.status.value,
        "note": transfer.note,
        "created_at": transfer.created_at.isoformat(),
        "cancelled_at": (
            transfer.cancelled_at.isoformat() if transfer.cancelled_at else None
        ),
    }


@router.post("/transfers", status_code=201)
def link_transfer(
    payload: TransferLinkRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    transfer = service.link_transfer(
        owner_id=auth.owner_id_on_create,
        owner_scope=auth.owner_scope,
        outflow_id=payload.outflow_id,
        inflow_id=payload.inflow_id,
        note=payload.note,
    )
    return _transfer(transfer)


@router.get("/transfers")
def list_transfers(
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [_transfer(t) for t in service.list_transfers(owner_scope=auth.owner_scope)]


@router.post("/transfers/{transfer_id}/cancel")
def cancel_transfer(
    transfer_id: int,
    payload: TransferCancelRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    transfer = service.cancel_transfer(
        transfer_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
    )
    return _transfer(transfer)


# ---- read-only connections (stage 4, step 6, S2.4) ----------------------------
# The token is accepted once and never returned; sync state is explicit.


def _connection(connection: Connection) -> dict[str, Any]:
    return {
        "id": connection.id,
        "account_id": connection.account_id,
        "provider": connection.provider,
        "status": connection.status.value,
        "scopes": list(connection.scopes),
        "last_synced_at": (
            connection.last_synced_at.isoformat() if connection.last_synced_at else None
        ),
        "last_error": connection.last_error or None,
        "created_at": connection.created_at.isoformat(),
        "revoked_at": (
            connection.revoked_at.isoformat() if connection.revoked_at else None
        ),
    }


@router.post("/connections", status_code=201)
def connect(
    payload: ConnectionCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: ConnectionsService = Depends(get_connections_service),
) -> dict:
    connection = service.connect(
        owner_id=auth.owner_id_on_create,
        owner_scope=auth.owner_scope,
        account_id=payload.account_id,
        provider=payload.provider,
        token=payload.token,
        scopes=payload.scopes,
    )
    return _connection(connection)


@router.get("/connections")
def list_connections(
    auth: AuthContext = Depends(get_auth_context),
    service: ConnectionsService = Depends(get_connections_service),
) -> list[dict]:
    return [
        _connection(c) for c in service.list_connections(owner_scope=auth.owner_scope)
    ]


@router.post("/connections/{connection_id}/sync")
def sync_connection(
    connection_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: ConnectionsService = Depends(get_connections_service),
) -> dict:
    """Manual re-run of one connection. The summary reports added/updated/
    unchanged positions — a repeated sync changes nothing (idempotent)."""
    summary = service.sync_now(connection_id, owner_scope=auth.owner_scope)
    return {
        "connection_id": summary.connection_id,
        "status": summary.status.value,
        "positions_added": summary.positions_added,
        "versions_added": summary.versions_added,
        "positions_unchanged": summary.positions_unchanged,
    }


@router.post("/connections/{connection_id}/revoke")
def revoke_connection(
    connection_id: int,
    payload: ConnectionRevokeRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: ConnectionsService = Depends(get_connections_service),
) -> dict:
    connection = service.revoke(
        connection_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
    )
    return _connection(connection)


# ---- reconciliation (stage 4, step 7, S2.3) -----------------------------------


def _reconciliation(item: Reconciliation) -> dict[str, Any]:
    return {
        "id": item.id,
        "account_id": item.account_id,
        "position_id": item.position_id,
        "expected": str(item.expected),
        "actual": str(item.actual),
        "status": item.status.value,
        "resolution": item.resolution.value if item.resolution else None,
        "note": item.note,
        "source_code": item.source_code,
        "created_at": item.created_at.isoformat(),
        "resolved_at": item.resolved_at.isoformat() if item.resolved_at else None,
    }


@router.post("/reconciliations/{reconciliation_id}/resolve")
def resolve_reconciliation(
    reconciliation_id: int,
    payload: ReconciliationResolveRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    """Resolve a mismatch by an explicit choice of the truth version; there
    is no automatic resolution."""
    item = service.resolve_reconciliation(
        reconciliation_id,
        owner_scope=auth.owner_scope,
        resolution=payload.resolution,
        confirmed=payload.confirm,
    )
    return _reconciliation(item)


@router.get("/{account_id}")
def get_account(
    account_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    return _account(service.get_account(account_id, owner_scope=auth.owner_scope))


@router.post("/{account_id}/archive")
def archive_account(
    account_id: int,
    payload: AccountArchiveRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    account = service.archive_account(
        account_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
    )
    return _account(account)


@router.post("/{account_id}/positions", status_code=201)
def add_position(
    account_id: int,
    payload: PositionCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    view = service.add_position(
        account_id=account_id,
        owner_scope=auth.owner_scope,
        asset_kind=payload.asset_kind,
        asset_ref=payload.asset_ref,
        unit=payload.unit,
        quantity=payload.quantity,
        price=payload.price,
        price_currency=payload.price_currency,
        price_as_of=payload.price_as_of,
        status=payload.status,
        note=payload.note,
    )
    return _position_view(view)


@router.get("/{account_id}/positions")
def list_positions(
    account_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [
        _position_view(v)
        for v in service.list_positions(account_id, owner_scope=auth.owner_scope)
    ]


def _valuation(valuation) -> dict[str, Any]:
    return {
        "account_id": valuation.account_id,
        "target_currency": valuation.target_currency,
        "as_of": valuation.as_of.isoformat(),
        "total": str(valuation.total) if valuation.total is not None else None,
        "complete": valuation.complete,
        "positions": [
            {
                "position_id": item.position.id,
                "asset_kind": item.position.asset_kind.value,
                "asset_ref": item.position.asset_ref,
                "unit": item.position.unit,
                "quantity": str(item.version.quantity),
                "value_original": _decimal(item.value_original),
                "value_currency": item.value_currency,
                "value_target": _decimal(item.value_target),
                "fx_rate": _decimal(item.fx_rate),
                "fx_as_of": item.fx_as_of.isoformat() if item.fx_as_of else None,
                "fx_source": item.fx_source,
                "status": item.status.value,
                "reason": item.reason or None,
            }
            for item in valuation.positions
        ],
    }


@router.get("/{account_id}/valuation")
def valuate_account(
    account_id: int,
    target_currency: str = "RUB",
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    return _valuation(
        service.valuate_account(
            account_id,
            owner_scope=auth.owner_scope,
            target_currency=target_currency,
            on_date=on_date,
        )
    )


@router.get("/{account_id}/valuation-history")
def valuation_history(
    account_id: int,
    dates: str,
    target_currency: str = "RUB",
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    """Recorded-value history (S2.3): `dates` is a comma-separated list of
    YYYY-MM-DD; each date is valuated from the versions recorded at or
    before its end — future entries never leak into the past."""
    try:
        parsed_dates = [
            date.fromisoformat(item.strip()) for item in dates.split(",") if item.strip()
        ]
    except ValueError as exc:
        raise AccountsError(INVALID_PERIOD, f"invalid dates list {dates!r}") from exc
    if not parsed_dates:
        raise AccountsError(INVALID_PERIOD, "at least one date is required")
    return [
        _valuation(v)
        for v in service.valuation_history(
            account_id,
            owner_scope=auth.owner_scope,
            dates=parsed_dates,
            target_currency=target_currency,
        )
    ]


@router.post("/{account_id}/flows", status_code=201)
def add_flow(
    account_id: int,
    payload: FlowCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    flow = service.add_flow(
        account_id=account_id,
        owner_scope=auth.owner_scope,
        kind=payload.kind,
        amount=payload.amount,
        currency=payload.currency,
        occurred_on=payload.occurred_on,
        note=payload.note,
    )
    return _flow(flow)


@router.get("/{account_id}/flows")
def list_flows(
    account_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [
        _flow(f) for f in service.list_flows(account_id, owner_scope=auth.owner_scope)
    ]


@router.post("/{account_id}/reconciliations", status_code=201)
def check_position(
    account_id: int,
    payload: ReconciliationCheckRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    item = service.check_position(
        position_id=payload.position_id,
        owner_scope=auth.owner_scope,
        expected=payload.expected_quantity,
        note=payload.note,
    )
    return _reconciliation(item)


@router.get("/{account_id}/reconciliations")
def list_reconciliations(
    account_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [
        _reconciliation(r)
        for r in service.list_reconciliations(account_id, owner_scope=auth.owner_scope)
    ]


@positions_router.post("/{position_id}/corrections", status_code=201)
def correct_position(
    position_id: int,
    payload: PositionCorrectionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    version = service.correct_position(
        position_id=position_id,
        owner_scope=auth.owner_scope,
        quantity=payload.quantity,
        price=payload.price,
        price_currency=payload.price_currency,
        price_as_of=payload.price_as_of,
        note=payload.note,
    )
    return _version(version)


@positions_router.get("/{position_id}/history")
def position_history(
    position_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict]:
    return [
        _version(v)
        for v in service.position_history(position_id, owner_scope=auth.owner_scope)
    ]


# ---- imports (stage 4, step 2, S2.2) ---------------------------------------


def _import_session(session: ImportSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "account_id": session.account_id,
        "filename": session.filename,
        "format": session.format,
        "content_hash": session.content_hash,
        "mapping": session.mapping,
        "status": session.status.value,
        "report": session.report,
        "created_at": session.created_at.isoformat(),
        "confirmed_at": session.confirmed_at.isoformat() if session.confirmed_at else None,
    }


def _import_row(row: ImportRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "row_no": row.row_no,
        "status": row.status.value,
        "reason": row.reason or None,
        "payload": row.payload,
        "position_id": row.position_id,
    }


def _import_preview(preview: ImportPreview) -> dict[str, Any]:
    return {
        "session": _import_session(preview.session),
        "rows": [_import_row(row) for row in preview.rows],
    }


@router.post("/imports", status_code=201)
def create_import(
    payload: ImportCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    preview = service.create_import(
        owner_id=auth.owner_id_on_create,
        account_id=payload.account_id,
        owner_scope=auth.owner_scope,
        filename=payload.filename,
        content=payload.content,
        mapping=payload.mapping,
    )
    return _import_preview(preview)


@router.get("/imports/{import_id}")
def get_import(
    import_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    return _import_preview(service.get_import(import_id, owner_scope=auth.owner_scope))


@router.post("/imports/{import_id}/confirm")
def confirm_import(
    import_id: int,
    payload: ImportConfirmRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AccountsService = Depends(get_accounts_service),
) -> dict:
    preview = service.confirm_import(
        import_id, owner_scope=auth.owner_scope, mode=payload.mode
    )
    return _import_preview(preview)
