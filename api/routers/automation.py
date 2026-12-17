"""HTTP adapters for sandbox automation (stage 7, S5)."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from api.dependencies import AuthContext, get_auth_context, get_automation_service
from api.schemas import (
    AutomationActionRequest,
    AutomationCommandRequest,
    AutomationConfigCreateRequest,
)
from vectorx.automation.models import AutomationConfig
from vectorx.automation.service import AutomationService
from vectorx.identity.models import Role

router = APIRouter(prefix="/automation")


def _readiness(readiness) -> dict[str, Any]:
    return {
        "provider": readiness.provider,
        "sandbox_available": readiness.sandbox_available,
        "production_available": readiness.production_available,
        "global_stop_active": readiness.global_stop_active,
        "gates": [
            {
                "kind": gate.kind,
                "status": gate.status.value,
                "detail": gate.detail,
            }
            for gate in readiness.gates
        ],
        "risks": list(readiness.risks),
        "note": "Sandbox only: no real order, external API call, withdrawal right, or funds transfer.",
    }


def _config(config: AutomationConfig) -> dict[str, Any]:
    return {
        "id": config.id,
        "name": config.name,
        "provider": config.provider,
        "account_ref": config.account_ref,
        "status": config.status.value,
        "strategy_type": config.strategy_type,
        "strategy_version": config.strategy_version,
        "strategy": config.strategy_spec.model_dump(mode="json"),
        "snapshot_id": config.snapshot_id,
        "allowed_symbols": list(config.allowed_symbols),
        "limits": {
            "order_quantity": str(config.limits.order_quantity),
            "max_order_notional": str(config.limits.max_order_notional),
            "daily_notional_limit": str(config.limits.daily_notional_limit),
            "gross_exposure_limit": str(config.limits.gross_exposure_limit),
            "daily_order_limit": config.limits.daily_order_limit,
            "max_data_age_minutes": config.limits.max_data_age_minutes,
        },
        "created_at": config.created_at.isoformat(),
        "activated_at": config.activated_at.isoformat() if config.activated_at else None,
        "stopped_at": config.stopped_at.isoformat() if config.stopped_at else None,
        "sandbox_only": True,
        "real_orders_enabled": False,
    }


def _order(order) -> dict[str, Any]:
    return {
        "id": order.id,
        "config_id": order.config_id,
        "idempotency_key": order.idempotency_key,
        "signal_id": order.signal_id,
        "symbol": order.symbol,
        "side": order.side.value,
        "quantity": str(order.quantity),
        "price": str(order.price),
        "notional": str(order.notional),
        "status": order.status.value,
        "external_order_id": order.external_order_id,
        "filled_quantity": str(order.filled_quantity),
        "average_price": str(order.average_price) if order.average_price else None,
        "signal": order.signal,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "reconciled_at": order.reconciled_at.isoformat() if order.reconciled_at else None,
        "sandbox_only": True,
    }


def _event(event) -> dict[str, Any]:
    return {
        "id": event.id,
        "config_id": event.config_id,
        "order_id": event.order_id,
        "kind": event.kind,
        "payload": event.payload,
        "created_at": event.created_at.isoformat(),
    }


@router.get("/readiness")
def get_readiness(service: AutomationService = Depends(get_automation_service)) -> dict:
    return _readiness(service.readiness())


@router.post("/configs", status_code=201)
def create_config(
    payload: AutomationConfigCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    config = service.create_config(
        owner_id=auth.owner_id_on_create,
        owner_scope=auth.owner_scope,
        name=payload.name,
        provider=payload.provider,
        account_ref=payload.account_ref,
        strategy_spec=payload.strategy,
        snapshot_id=payload.snapshot_id,
        allowed_symbols=tuple(payload.allowed_symbols),
        order_quantity=payload.order_quantity,
        max_order_notional=payload.max_order_notional,
        daily_notional_limit=payload.daily_notional_limit,
        gross_exposure_limit=payload.gross_exposure_limit,
        daily_order_limit=payload.daily_order_limit,
        max_data_age_minutes=payload.max_data_age_minutes,
    )
    return _config(config)


@router.get("/configs")
def list_configs(
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> list[dict]:
    return [
        _config(config)
        for config in service.list_configs(owner_scope=auth.owner_scope)
    ]


@router.get("/configs/{config_id}")
def get_config(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _config(service.get_config(config_id, owner_scope=auth.owner_scope))


@router.post("/configs/{config_id}/activate")
def activate_config(
    config_id: int,
    payload: AutomationActionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _config(
        service.activate_config(
            config_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
        )
    )


@router.post("/configs/{config_id}/pause")
def pause_config(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _config(service.pause_config(config_id, owner_scope=auth.owner_scope))


@router.post("/configs/{config_id}/resume")
def resume_config(
    config_id: int,
    payload: AutomationActionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _config(
        service.resume_config(
            config_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
        )
    )


@router.post("/configs/{config_id}/stop")
def stop_config(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _config(service.stop_config(config_id, owner_scope=auth.owner_scope))


@router.post("/global-stop")
def global_stop(
    payload: AutomationActionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    if auth.required and (auth.user is None or auth.user.role != Role.ADMIN):
        raise HTTPException(status_code=403, detail="global stop requires an admin session")
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="global stop requires confirmation")
    changed = service.set_global_stop(
        actor=auth.user.email if auth.user else "local-operator"
    )
    return {
        "active": True,
        "changed": changed,
        "new_commands_blocked": True,
        "note": "Existing statuses remain available for reconciliation; no external cancellation is implied.",
    }


@router.get("/configs/{config_id}/orders")
def list_orders(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> list[dict]:
    return [
        _order(order)
        for order in service.list_orders(config_id, owner_scope=auth.owner_scope)
    ]


@router.post("/configs/{config_id}/commands", status_code=201)
def submit_command(
    config_id: int,
    payload: AutomationCommandRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    result = service.submit_signal(
        config_id,
        owner_scope=auth.owner_scope,
        idempotency_key=payload.idempotency_key,
    )
    return {
        "config": _config(result.config),
        "signal": result.signal.to_json() if result.signal else None,
        "order": _order(result.order) if result.order else None,
        "command_created": result.command_created,
        "reason": result.reason,
    }


@router.get("/orders/{order_id}")
def get_order(
    order_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _order(service.get_order(order_id, owner_scope=auth.owner_scope))


@router.post("/orders/{order_id}/reconcile")
def reconcile_order(
    order_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _order(service.reconcile_order(order_id, owner_scope=auth.owner_scope))


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: int,
    payload: AutomationActionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> dict:
    return _order(
        service.cancel_order(
            order_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
        )
    )


@router.get("/configs/{config_id}/journal")
def list_journal(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: AutomationService = Depends(get_automation_service),
) -> list[dict]:
    return [
        _event(event)
        for event in service.list_events(config_id, owner_scope=auth.owner_scope)
    ]
