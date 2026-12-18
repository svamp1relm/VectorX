"""Savings-pilot HTTP adapter.

The contract is separate from the legacy `/compare` endpoint: this route uses
one amount, opening date and availability date, and never invents a common
place for different maturity dates.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import (
    AuthContext,
    get_accounts_service,
    get_catalog_service,
    get_savings_comparison_service,
    get_savings_notification_service,
    get_savings_participant,
)
from api.schemas import (
    SavingsComparisonRequest,
    SavingsDepositCloseRequest,
    SavingsDepositCorrectionRequest,
    SavingsDepositCreateRequest,
    SavingsDepositExtensionRequest,
    SavingsNotificationPreferenceRequest,
)
from vectorx.accounts.models import SavingsDepositStatus, SavingsDepositView
from vectorx.accounts.service import AccountsService
from vectorx.catalog.errors import FIELD_REQUIRED, CatalogError
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.service import CatalogService
from vectorx.savings.comparison import (
    PILOT_TIMEZONE,
    ManualDepositOffer,
    SavingsComparisonRow,
    SavingsComparisonService,
)
from vectorx.savings.comparison import (
    SavingsComparisonRequest as SavingsComparisonRequestDomain,
)
from vectorx.savings.notifications import SavingsNotificationService

router = APIRouter(prefix="/savings-pilot", tags=["savings-pilot"])


def _decimal(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _costs(costs) -> dict | None:
    if costs is None:
        return None
    return {
        "fees": _decimal(costs.fees),
        "tax": _decimal(costs.tax),
        "spread": _decimal(costs.spread),
        "total": _decimal(costs.total()),
    }


def _explanation(explanation) -> dict[str, Any]:
    provenance = explanation.provenance
    return {
        "conditions": explanation.conditions,
        "method_id": explanation.method_id,
        "method_version": explanation.method_version,
        "costs": _costs(explanation.costs),
        "assumptions": list(explanation.assumptions),
        "risks": list(explanation.risks),
        "provenance": {
            "source_code": provenance.source_code,
            "as_of": provenance.as_of.isoformat(),
            "received_at": provenance.received_at.isoformat(),
            "snapshot_version": provenance.snapshot_version,
            "normalization_version": provenance.normalization_version,
        }
        if provenance
        else None,
        "tax_rule_version": explanation.tax_rule_version,
        "updated_at": explanation.updated_at.isoformat()
        if explanation.updated_at
        else None,
        "provenance_complete": explanation.provenance_complete,
    }


def _row(row: SavingsComparisonRow) -> dict[str, Any]:
    provenance = row.provenance
    return {
        "offer_key": row.offer_key,
        "deposit_terms_id": row.deposit_terms_id,
        "source": row.source.value,
        "bank_name": row.bank_name,
        "product_name": row.product_name,
        "variant_code": row.variant_code,
        "status": row.status.value,
        "reasons": list(row.reasons),
        "comparable": row.comparable,
        "maturity_date": _date(row.maturity_date),
        "funds_available_date": _date(row.funds_available_date),
        "values": {name: _decimal(value) for name, value in row.values.items()},
        "early_redemption_terms": row.early_redemption_terms,
        "explanation": _explanation(row.explanation),
        "provenance": {
            "source_code": provenance.source_code,
            "as_of": provenance.as_of.isoformat(),
            "received_at": provenance.received_at.isoformat(),
            "snapshot_version": provenance.snapshot_version,
            "normalization_version": provenance.normalization_version,
        }
        if provenance
        else None,
        "entered_by_user": row.entered_by_user,
        "checked_at": _date(row.checked_at),
    }


def _maturity_state(view: SavingsDepositView) -> str:
    if view.deposit.status != SavingsDepositStatus.ACTIVE:
        return view.deposit.status.value
    if view.deposit.maturity_date is None:
        return "unknown"
    today = datetime.now(PILOT_TIMEZONE).date()
    if view.deposit.maturity_date < today:
        return "overdue"
    if view.deposit.maturity_date == today:
        return "today"
    return "upcoming"


def _deposit(view: SavingsDepositView) -> dict[str, Any]:
    deposit = view.deposit
    return {
        "id": deposit.id,
        "bank_name": view.account.organization,
        "product_name": deposit.product_name,
        "amount": str(view.current.quantity),
        "currency": view.position.unit,
        "opening_date": _date(deposit.opening_date),
        "maturity_date": _date(deposit.maturity_date),
        "status": deposit.status.value,
        "maturity_state": _maturity_state(view),
        "deposit_terms_id": deposit.deposit_terms_id,
        "account_id": deposit.account_id,
        "position_id": deposit.position_id,
        "closed_at": (
            deposit.closed_at.isoformat() if deposit.closed_at else None
        ),
        "closed_on": _date(deposit.closed_on),
        "closed_reason": deposit.closed_reason or None,
        "created_at": deposit.created_at.isoformat(),
        "updated_at": deposit.updated_at.isoformat(),
    }


def _deposit_version(version) -> dict[str, Any]:
    return {
        "id": version.id,
        "deposit_id": version.deposit_id,
        "version": version.version,
        "supersedes_id": version.supersedes_id,
        "deposit_terms_id": version.deposit_terms_id,
        "product_name": version.product_name,
        "opening_date": _date(version.opening_date),
        "maturity_date": _date(version.maturity_date),
        "status": version.status.value,
        "closed_on": _date(version.closed_on),
        "reason": version.reason,
        "created_at": version.created_at.isoformat(),
    }


def _notification(view) -> dict[str, Any]:
    notification = view.notification
    return {
        "id": notification.id,
        "owner_id": notification.owner_id,
        "deposit_id": notification.deposit_id,
        "maturity_date": notification.maturity_date.isoformat(),
        "status": notification.status.value,
        "reason": notification.reason,
        "created_at": notification.created_at.isoformat(),
        "read_at": notification.read_at.isoformat()
        if notification.read_at is not None
        else None,
        "deactivated_at": notification.deactivated_at.isoformat()
        if notification.deactivated_at is not None
        else None,
        "deposit": _deposit(view.deposit),
    }


def _notification_preference(preference) -> dict[str, Any]:
    return {
        "enabled": preference.enabled,
        "updated_at": preference.updated_at.isoformat()
        if preference.updated_at is not None
        else None,
    }


def _require_published_offer(
    deposit_terms_id: int, catalog: CatalogService
) -> None:
    active = {
        publication.deposit_terms_id
        for publication in catalog.list_deposit_publications()
        if publication.status.value == "active"
    }
    if deposit_terms_id not in active:
        raise CatalogError(
            FIELD_REQUIRED,
            f"deposit_terms_id {deposit_terms_id} is not an active published offer",
        )


@router.post("/compare")
def compare(
    payload: SavingsComparisonRequest,
    service: SavingsComparisonService = Depends(get_savings_comparison_service),
    auth: AuthContext = Depends(get_savings_participant),
) -> dict[str, Any]:
    manual = None
    if payload.manual_offer is not None:
        offer = payload.manual_offer
        manual = ManualDepositOffer(
            bank_name=offer.bank_name,
            product_name=offer.product_name,
            annual_rate=parse_decimal(offer.annual_rate),
            year_basis=offer.year_basis,
            term_days=offer.term_days,
            accrual_method=offer.accrual_method,
            payout_date_rule=offer.payout_date_rule,
            fee_amount=parse_decimal(offer.fee_amount)
            if offer.fee_amount is not None
            else None,
            capitalization=offer.capitalization,
            rounding=offer.rounding,
            early_redemption_terms=offer.early_redemption_terms,
        )
    request = SavingsComparisonRequestDomain(
        amount=parse_decimal(payload.amount),
        opening_date=payload.opening_date,
        available_by=payload.available_by,
        manual_offer=manual,
    )
    result = service.compare(request, owner_scope=auth.owner_scope)
    return {
        "request": {
            "amount": str(request.amount),
            "currency": "RUB",
            "opening_date": request.opening_date.isoformat(),
            "available_by": request.available_by.isoformat(),
            "manual_offer_present": request.manual_offer is not None,
        },
        "method_id": "MTH-SAV-CMP-001",
        "method_version": "1.0.0",
        "checked_at": result.checked_at.isoformat(),
        "groups": [
            {
                "maturity_date": group.maturity_date.isoformat(),
                "rank": None,
                "rows": [_row(row) for row in group.rows],
            }
            for group in result.groups
        ],
        "unavailable": [_row(row) for row in result.unavailable],
        "notes": list(result.notes),
    }


@router.get("/deposits")
def list_savings_deposits(
    include_closed: bool = False,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict[str, Any]]:
    return [
        _deposit(view)
        for view in service.list_savings_deposits(
            owner_scope=auth.owner_scope, include_closed=include_closed
        )
    ]


@router.get("/notifications/preferences")
def get_savings_notification_preference(
    auth: AuthContext = Depends(get_savings_participant),
    service: SavingsNotificationService = Depends(get_savings_notification_service),
) -> dict[str, Any]:
    return _notification_preference(
        service.notification_preference(auth.owner_id_on_create)
    )


@router.put("/notifications/preferences")
def set_savings_notification_preference(
    payload: SavingsNotificationPreferenceRequest,
    auth: AuthContext = Depends(get_savings_participant),
    service: SavingsNotificationService = Depends(get_savings_notification_service),
) -> dict[str, Any]:
    preference = service.set_notification_preference(
        auth.owner_id_on_create, enabled=payload.enabled
    )
    if payload.enabled:
        service.evaluate_owner(auth.owner_id_on_create)
    return _notification_preference(preference)


@router.get("/notifications")
def list_savings_notifications(
    include_history: bool = False,
    auth: AuthContext = Depends(get_savings_participant),
    service: SavingsNotificationService = Depends(get_savings_notification_service),
) -> list[dict[str, Any]]:
    return [
        _notification(view)
        for view in service.list_notifications(
            owner_scope=auth.owner_scope, include_history=include_history
        )
    ]


@router.post("/notifications/{notification_id}/read")
def mark_savings_notification_read(
    notification_id: int,
    auth: AuthContext = Depends(get_savings_participant),
    service: SavingsNotificationService = Depends(get_savings_notification_service),
) -> dict[str, Any]:
    return _notification(
        service.mark_notification_read(
            notification_id, owner_scope=auth.owner_scope
        )
    )


@router.post("/deposits", status_code=201)
def create_savings_deposit(
    payload: SavingsDepositCreateRequest,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
    catalog: CatalogService = Depends(get_catalog_service),
    notifications: SavingsNotificationService = Depends(
        get_savings_notification_service
    ),
) -> dict[str, Any]:
    if payload.deposit_terms_id is not None:
        _require_published_offer(payload.deposit_terms_id, catalog)
    view = service.add_savings_deposit(
        owner_id=auth.owner_id_on_create,
        owner_scope=auth.owner_scope,
        request_key=payload.request_key,
        organization=payload.bank_name,
        product_name=payload.product_name,
        amount=payload.amount,
        maturity_date=payload.maturity_date,
        opening_date=payload.opening_date,
        deposit_terms_id=payload.deposit_terms_id,
        note=payload.note,
    )
    notifications.evaluate_owner(auth.owner_id_on_create)
    return _deposit(view)


@router.get("/deposits/{deposit_id}")
def get_savings_deposit(
    deposit_id: int,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
) -> dict[str, Any]:
    return _deposit(
        service.get_savings_deposit(deposit_id, owner_scope=auth.owner_scope)
    )


@router.post("/deposits/{deposit_id}/corrections", status_code=201)
def correct_savings_deposit(
    deposit_id: int,
    payload: SavingsDepositCorrectionRequest,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
    catalog: CatalogService = Depends(get_catalog_service),
    notifications: SavingsNotificationService = Depends(
        get_savings_notification_service
    ),
) -> dict[str, Any]:
    if payload.deposit_terms_id is not None:
        _require_published_offer(payload.deposit_terms_id, catalog)
    view = service.correct_savings_deposit(
        deposit_id,
        owner_scope=auth.owner_scope,
        organization=payload.bank_name,
        product_name=payload.product_name,
        amount=payload.amount,
        maturity_date=payload.maturity_date,
        opening_date=payload.opening_date,
        deposit_terms_id=payload.deposit_terms_id,
        note=payload.note,
    )
    notifications.invalidate_deposit(deposit_id, owner_scope=auth.owner_scope)
    notifications.evaluate_owner(auth.owner_id_on_create)
    return _deposit(view)


@router.post("/deposits/{deposit_id}/close")
def close_savings_deposit(
    deposit_id: int,
    payload: SavingsDepositCloseRequest,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
    notifications: SavingsNotificationService = Depends(
        get_savings_notification_service
    ),
) -> dict[str, Any]:
    view = service.close_savings_deposit(
        deposit_id,
        owner_scope=auth.owner_scope,
        confirmed=payload.confirm,
        closed_on=payload.closed_on,
        reason=payload.reason,
    )
    notifications.invalidate_deposit(deposit_id, owner_scope=auth.owner_scope)
    return _deposit(view)


@router.post("/deposits/{deposit_id}/extension", status_code=201)
def extend_savings_deposit(
    deposit_id: int,
    payload: SavingsDepositExtensionRequest,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
    catalog: CatalogService = Depends(get_catalog_service),
    notifications: SavingsNotificationService = Depends(
        get_savings_notification_service
    ),
) -> dict[str, Any]:
    if payload.deposit_terms_id is not None:
        _require_published_offer(payload.deposit_terms_id, catalog)
    result = service.extend_savings_deposit(
        deposit_id,
        owner_id=auth.owner_id_on_create,
        owner_scope=auth.owner_scope,
        request_key=payload.request_key,
        organization=payload.bank_name,
        product_name=payload.product_name,
        amount=payload.amount,
        maturity_date=payload.maturity_date,
        opening_date=payload.opening_date,
        deposit_terms_id=payload.deposit_terms_id,
        note=payload.note,
        confirmed=payload.confirm,
    )
    notifications.invalidate_deposit(deposit_id, owner_scope=auth.owner_scope)
    notifications.evaluate_owner(auth.owner_id_on_create)
    return {
        "old": _deposit(result.old),
        "new": _deposit(result.new.view),
        "created": result.new.created,
    }


@router.get("/deposits/{deposit_id}/history")
def savings_deposit_history(
    deposit_id: int,
    auth: AuthContext = Depends(get_savings_participant),
    service: AccountsService = Depends(get_accounts_service),
) -> list[dict[str, Any]]:
    return [
        _deposit_version(version)
        for version in service.savings_deposit_history(
            deposit_id, owner_scope=auth.owner_scope
        )
    ]
