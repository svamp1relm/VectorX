"""Target-balance routes (stage 5, step 1): user-defined target rules,
classification and activation (S3.1).

Thin HTTP adapter only: domain errors map to 400, missing/invisible entities
to 404, schema errors to 422 (AGENTS.md). Decimals are serialized as strings
(ADR-NEXT-04); shares are fractions, tolerances are percentage points. The
rules are defined and confirmed by the user — VectorX never proposes shares
and a signal never creates a trade (REG-03).
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import AuthContext, get_auth_context, get_balance_service
from api.schemas import (
    BalanceActivateRequest,
    BalanceClassificationRequest,
    BalanceConfigArchiveRequest,
    BalanceConfigCreateRequest,
    BalanceDecisionRequest,
    BalanceNotificationPrefsRequest,
    BalancePlanCreateRequest,
    BalanceScopeRequest,
    BalanceVersionCreateRequest,
    BalanceWhatIfRequest,
)
from vectorx.balance.deviation import BalanceSnapshot
from vectorx.balance.models import BalanceConfig, ConfigDetail, ConfigVersion
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.service import BalanceService
from vectorx.balance.signals import (
    BalanceNotification,
    BalanceSignal,
    NotificationPrefs,
    SignalDecision,
)
from vectorx.balance.whatif import (
    BalancePlan,
    OperationKind,
    WhatIfEvaluation,
    WhatIfInputs,
    WhatIfOperation,
    inputs_to_json,
    operation_to_json,
    result_to_json,
)

router = APIRouter(prefix="/balance/configs", tags=["balance"])


def _decimal(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _snapshot(snapshot: BalanceSnapshot) -> dict[str, Any]:
    return {
        "config_id": snapshot.config_id,
        "version_id": snapshot.version_id,
        "as_of": snapshot.as_of.isoformat(),
        "target_currency": snapshot.target_currency,
        "status": snapshot.status.value,
        "complete": snapshot.complete,
        "total": _decimal(snapshot.total),
        "classes": [
            {
                "class_name": item.class_name,
                "target_share": str(item.target_share),
                "tolerance_pp": str(item.tolerance_pp),
                "value": str(item.value),
                "share": _decimal(item.share),
                "deviation_pp": _decimal(item.deviation_pp),
                "breached": item.breached,
            }
            for item in snapshot.classes
        ],
        "limitations": list(snapshot.limitations),
        "stale_positions": snapshot.stale_positions,
    }


@router.get("/{config_id}/current")
def current_balance(
    config_id: int,
    target_currency: str = "RUB",
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Current shares and deviations against the active rules (S3.2). An
    incomplete or stale valuation is `degraded`/`unavailable` with machine
    limitations — never a false deviation and never a substituted zero."""
    return _snapshot(
        service.current_balance(
            config_id,
            owner_scope=auth.owner_scope,
            target_currency=target_currency,
            on_date=on_date,
        )
    )


def _config(config: BalanceConfig) -> dict[str, Any]:
    return {
        "id": config.id,
        "name": config.name,
        "note": config.note,
        "status": config.status.value,
        "created_at": config.created_at.isoformat(),
        "archived_at": config.archived_at.isoformat() if config.archived_at else None,
    }


def _version(version: ConfigVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "config_id": version.config_id,
        "version": version.version,
        "supersedes_id": version.supersedes_id,
        "status": version.status.value,
        "targets": [
            {
                "class_name": target.class_name,
                "target_share": str(target.target_share),
                "tolerance_pp": str(target.tolerance_pp),
            }
            for target in version.targets
        ],
        "review_horizon_days": version.review_horizon_days,
        "constraints": {
            "codes": list(version.constraints.codes),
            "expense_limit": _decimal(version.constraints.expense_limit),
        },
        "created_at": version.created_at.isoformat(),
        "activated_at": version.activated_at.isoformat() if version.activated_at else None,
    }


def _detail(detail: ConfigDetail) -> dict[str, Any]:
    return {
        "config": _config(detail.config),
        "versions": [_version(v) for v in detail.versions],
        "account_ids": list(detail.account_ids),
        "classifications": [
            {
                "id": item.id,
                "position_id": item.position_id,
                "class_name": item.class_name,
                "created_at": item.created_at.isoformat(),
            }
            for item in detail.classifications
        ],
    }


@router.post("", status_code=201)
def create_config(
    payload: BalanceConfigCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    config = service.create_config(
        owner_id=auth.owner_id_on_create, name=payload.name, note=payload.note
    )
    return _config(config)


@router.get("")
def list_configs(
    include_archived: bool = False,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> list[dict]:
    return [
        _config(c)
        for c in service.list_configs(
            owner_scope=auth.owner_scope, include_archived=include_archived
        )
    ]


@router.get("/{config_id}")
def get_config(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    return _detail(service.get_detail(config_id, owner_scope=auth.owner_scope))


@router.post("/{config_id}/archive")
def archive_config(
    config_id: int,
    payload: BalanceConfigArchiveRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    config = service.archive_config(
        config_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
    )
    return _config(config)


@router.post("/{config_id}/versions", status_code=201)
def create_version(
    config_id: int,
    payload: BalanceVersionCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    version = service.create_version(
        config_id=config_id,
        owner_scope=auth.owner_scope,
        targets=[
            ClassTargetInput(
                class_name=target.class_name,
                target_share=Decimal(target.target_share),
                tolerance_pp=Decimal(target.tolerance_pp),
            )
            for target in payload.targets
        ],
        review_horizon_days=payload.review_horizon_days,
        constraint_codes=payload.constraint_codes,
        expense_limit=Decimal(payload.expense_limit) if payload.expense_limit else None,
    )
    return _version(version)


@router.post("/{config_id}/scope")
def set_scope(
    config_id: int,
    payload: BalanceScopeRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    account_ids = service.set_scope(
        config_id, owner_scope=auth.owner_scope, account_ids=payload.account_ids
    )
    return {"account_ids": list(account_ids)}


@router.post("/{config_id}/classifications")
def set_classification(
    config_id: int,
    payload: BalanceClassificationRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    classifications = service.set_classification(
        config_id=config_id,
        owner_scope=auth.owner_scope,
        mappings=[
            (mapping.position_id, mapping.class_name) for mapping in payload.mappings
        ],
    )
    return {
        "classifications": [
            {
                "id": item.id,
                "position_id": item.position_id,
                "class_name": item.class_name,
                "created_at": item.created_at.isoformat(),
            }
            for item in classifications
        ]
    }


@router.get("/{config_id}/versions/{version_id}/validate")
def validate_version(
    config_id: int,
    version_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """The activation checklist (S3.1): machine-readable issues; an empty
    list means activation is allowed."""
    return {
        "issues": list(
            service.validate(config_id, version_id, owner_scope=auth.owner_scope)
        )
    }


@router.post("/{config_id}/versions/{version_id}/activate")
def activate_version(
    config_id: int,
    version_id: int,
    payload: BalanceActivateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Activation is an explicit confirmation; the previous active version is
    superseded atomically — the prior rules stay active until replacement."""
    version = service.activate(
        config_id, version_id, owner_scope=auth.owner_scope, confirmed=payload.confirm
    )
    return _version(version)


# ---- what-if variants (stage 5, step 3, S3.3) ---------------------------------


def _operations(payload: BalanceWhatIfRequest) -> list[WhatIfOperation]:
    return [
        WhatIfOperation(
            kind=OperationKind(operation.kind),
            class_name=operation.class_name,
            amount=Decimal(operation.amount),
        )
        for operation in payload.operations
    ]


def _inputs(payload: BalanceWhatIfRequest) -> WhatIfInputs:
    return WhatIfInputs(
        available_cash=Decimal(payload.inputs.available_cash),
        fee=Decimal(payload.inputs.fee) if payload.inputs.fee is not None else None,
        spread=Decimal(payload.inputs.spread) if payload.inputs.spread is not None else None,
        taxable_income=(
            Decimal(payload.inputs.taxable_income)
            if payload.inputs.taxable_income is not None
            else None
        ),
        early_close_penalty=(
            Decimal(payload.inputs.early_close_penalty)
            if payload.inputs.early_close_penalty is not None
            else None
        ),
    )


def _evaluation(evaluation: WhatIfEvaluation) -> dict[str, Any]:
    return {
        "config_id": evaluation.config_id,
        "version_id": evaluation.version_id,
        "as_of": evaluation.as_of.isoformat(),
        "target_currency": evaluation.target_currency,
        "result": result_to_json(evaluation.result),
    }


def _plan(plan: BalancePlan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "config_id": plan.config_id,
        "version_id": plan.version_id,
        "name": plan.name,
        "as_of": plan.as_of.isoformat(),
        "target_currency": plan.target_currency,
        "operations": [operation_to_json(operation) for operation in plan.operations],
        "inputs": inputs_to_json(plan.inputs),
        "result": result_to_json(plan.result),
        "created_at": plan.created_at.isoformat(),
    }


@router.post("/{config_id}/what-if")
def evaluate_whatif(
    config_id: int,
    payload: BalanceWhatIfRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Evaluate one user-edited variant on the current snapshot (S3.3). Pure
    modelling: no order, no ledger change, no "best" variant is chosen. A
    variant without confirmed expense inputs shows no numeric net result."""
    evaluation = service.simulate_whatif(
        config_id,
        owner_scope=auth.owner_scope,
        operations=_operations(payload),
        inputs=_inputs(payload),
        target_currency=payload.target_currency,
        on_date=payload.on_date,
    )
    return _evaluation(evaluation)


@router.post("/{config_id}/plans", status_code=201)
def save_plan(
    config_id: int,
    payload: BalancePlanCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Persist the evaluated variant as an append-only scenario record with
    explicit assumptions. Saving a plan is not an execution (S3.3)."""
    plan = service.save_plan(
        config_id,
        owner_scope=auth.owner_scope,
        owner_id=auth.owner_id_on_create,
        name=payload.name,
        operations=_operations(payload),
        inputs=_inputs(payload),
        target_currency=payload.target_currency,
        on_date=payload.on_date,
    )
    return _plan(plan)


@router.get("/{config_id}/plans")
def list_plans(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> list[dict]:
    return [
        _plan(plan)
        for plan in service.list_plans(config_id, owner_scope=auth.owner_scope)
    ]


# ---- deviation signals (stage 5, step 4, S3.2) --------------------------------


def _signal(signal: BalanceSignal) -> dict[str, Any]:
    return {
        "id": signal.id,
        "config_id": signal.config_id,
        "version_id": signal.version_id,
        "class_name": signal.class_name,
        "as_of": signal.as_of.isoformat(),
        "revision": signal.revision,
        "status": signal.status.value,
        "detail": signal.detail,
        "created_at": signal.created_at.isoformat(),
    }


@router.get("/{config_id}/signals")
def list_signals(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> list[dict]:
    """The append-only signal history — recalculated revisions stay visible.
    A signal never creates a trade (S3.2)."""
    return [
        _signal(signal)
        for signal in service.list_signals(config_id, owner_scope=auth.owner_scope)
    ]


@router.post("/{config_id}/signals/evaluate")
def evaluate_signals(
    config_id: int,
    target_currency: str = "RUB",
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Manual recheck: create signals for classes breaching their tolerance
    on the new snapshot. Repeating the same unchanged snapshot is a no-op;
    incomplete data yields no signal — never a false one."""
    created = service.evaluate_signals(
        config_id,
        owner_scope=auth.owner_scope,
        target_currency=target_currency,
        on_date=on_date,
    )
    return {"created": [_signal(signal) for signal in created]}


# ---- decisions and in-app notifications (stage 5, step 5) -----------------------


def _decision(decision: SignalDecision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "signal_id": decision.signal_id,
        "decision": decision.decision.value,
        "comment": decision.comment,
        "created_at": decision.created_at.isoformat(),
    }


def _notification(notification: BalanceNotification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "kind": notification.kind,
        "signal_id": notification.signal_id,
        "payload": notification.payload,
        "created_at": notification.created_at.isoformat(),
        "read_at": notification.read_at.isoformat() if notification.read_at else None,
    }


def _prefs(prefs: NotificationPrefs) -> dict[str, Any]:
    return {
        "enabled_kinds": list(prefs.enabled_kinds),
        "updated_at": prefs.updated_at.isoformat(),
    }


signals_router = APIRouter(prefix="/balance/signals", tags=["balance"])


@signals_router.post("/{signal_id}/decisions", status_code=201)
def decide_signal(
    signal_id: int,
    payload: BalanceDecisionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """The explicit decision on one signal revision; a repeated decision on
    an already decided signal is a no-op returning the stored record. A
    decision never changes the rules and never initiates an operation."""
    decision = service.decide_signal(
        signal_id,
        owner_scope=auth.owner_scope,
        owner_id=auth.owner_id_on_create,
        decision=payload.decision,
        comment=payload.comment,
    )
    return _decision(decision)


@router.get("/{config_id}/decisions")
def list_decisions(
    config_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> list[dict]:
    """The append-only decision history of the config."""
    return [
        _decision(decision)
        for decision in service.list_decisions(config_id, owner_scope=auth.owner_scope)
    ]


notifications_router = APIRouter(prefix="/balance/notifications", tags=["balance"])


@notifications_router.get("")
def list_notifications(
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> list[dict]:
    """Local in-app messages (REG-10 v1); external channels are not
    implemented — they require a separate consent (C-003)."""
    return [
        _notification(notification)
        for notification in service.list_notifications(owner_scope=auth.owner_scope)
    ]


@notifications_router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    return _notification(
        service.mark_notification_read(notification_id, owner_scope=auth.owner_scope)
    )


@notifications_router.get("/prefs")
def get_notification_prefs(
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    return _prefs(service.notification_prefs(owner_id=auth.owner_scope))


@notifications_router.put("/prefs")
def set_notification_prefs(
    payload: BalanceNotificationPrefsRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: BalanceService = Depends(get_balance_service),
) -> dict:
    """Update the in-app switches; unsubscribing stops new messages without
    deleting the history."""
    return _prefs(
        service.set_notification_prefs(
            owner_id=auth.owner_scope, enabled_kinds=payload.enabled_kinds
        )
    )
