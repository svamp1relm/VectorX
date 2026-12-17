"""Savings-pilot HTTP adapter.

The contract is separate from the legacy `/compare` endpoint: this route uses
one amount, opening date and availability date, and never invents a common
place for different maturity dates.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import (
    AuthContext,
    get_auth_context,
    get_savings_comparison_service,
)
from api.schemas import SavingsComparisonRequest
from vectorx.catalog.money import parse_decimal
from vectorx.savings.comparison import (
    ManualDepositOffer,
    SavingsComparisonRow,
    SavingsComparisonService,
)
from vectorx.savings.comparison import (
    SavingsComparisonRequest as SavingsComparisonRequestDomain,
)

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


@router.post("/compare")
def compare(
    payload: SavingsComparisonRequest,
    service: SavingsComparisonService = Depends(get_savings_comparison_service),
    auth: AuthContext = Depends(get_auth_context),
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
