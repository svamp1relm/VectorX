"""Comparison route (stage 3, steps 5–7): one POST computes comparable
yields after taxes/fees/spreads for the requested horizon and returns the
deterministic backend-computed order plus the insufficient-data block.

Thin HTTP adapter only (`docs/stage-1/01-architecture.md` rule 3): the
ranking and every number come from `vectorx.calculation`; the frontend never
sorts or recalculates. Decimals are serialized as strings (ADR-NEXT-04);
null + a machine reason represents an unavailable value — never a zero.
"""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import AuthContext, get_auth_context, get_catalog_service
from api.schemas import ComparisonRequestBody, EarlyExitRequestBody
from vectorx.calculation.compare import (
    ComparisonRequest,
    ComparisonRow,
    ComparisonService,
    Explanation,
    InflationKind,
    InstrumentKind,
)
from vectorx.calculation.methods.deposit import early_redemption
from vectorx.calculation.methods.metal import metal_round_trip
from vectorx.calculation.methods.ofz import early_sale
from vectorx.calculation.result import CalculationResult
from vectorx.catalog.errors import FIELD_REQUIRED
from vectorx.catalog.models import Provenance
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.service import CatalogService

router = APIRouter(prefix="/compare", tags=["compare"])


def _decimal(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _provenance(provenance: Provenance | None) -> dict | None:
    if provenance is None:
        return None
    return {
        "source_code": provenance.source_code,
        "as_of": provenance.as_of.isoformat(),
        "received_at": provenance.received_at.isoformat(),
        "snapshot_version": provenance.snapshot_version,
        "normalization_version": provenance.normalization_version,
    }


def _explanation(explanation: Explanation) -> dict[str, Any]:
    costs = explanation.costs
    return {
        "conditions": explanation.conditions,
        "method_id": explanation.method_id,
        "method_version": explanation.method_version,
        "costs": None
        if costs is None
        else {
            "fees": _decimal(costs.fees),
            "tax": _decimal(costs.tax),
            "spread": _decimal(costs.spread),
            "total": _decimal(costs.total()),
        },
        "assumptions": list(explanation.assumptions),
        "risks": list(explanation.risks),
        "provenance": _provenance(explanation.provenance),
        "provenance_complete": explanation.provenance_complete,
        "tax_rule_version": explanation.tax_rule_version,
        "updated_at": explanation.updated_at.isoformat() if explanation.updated_at else None,
    }


def _row(row: ComparisonRow, rank: int | None) -> dict[str, Any]:
    return {
        "rank": rank,
        "instrument_key": row.instrument_key,
        "kind": row.kind.value,
        "title": row.title,
        "status": row.status.value,
        "reasons": list(row.reasons),
        "horizon_days": row.horizon_days,
        "scenario": row.scenario,
        "values": {name: _decimal(value) for name, value in row.values.items()},
        "guaranteed": {name: _decimal(value) for name, value in row.guaranteed.items()},
        "inflation_kind": row.inflation_kind.value if row.inflation_kind else None,
        "explanation": _explanation(row.explanation),
    }


@router.post("")
def compare(
    payload: ComparisonRequestBody,
    service: CatalogService = Depends(get_catalog_service),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    kinds = (
        frozenset(InstrumentKind(kind) for kind in payload.kinds)
        if payload.kinds is not None
        else frozenset(InstrumentKind)
    )
    request = ComparisonRequest(
        amount=parse_decimal(payload.amount),
        start_date=payload.start_date,
        end_date=payload.end_date,
        kinds=kinds,
        inflation_rate=parse_decimal(payload.inflation_rate)
        if payload.inflation_rate is not None
        else None,
        inflation_kind=InflationKind(payload.inflation_kind) if payload.inflation_kind else None,
        metric=payload.metric,
    )
    result = ComparisonService(service).compare(request, owner_scope=auth.owner_scope)
    return {
        "request": {
            "amount": str(request.amount),
            "currency": "RUB",
            "start_date": request.start_date.isoformat(),
            "end_date": request.end_date.isoformat(),
            "kinds": sorted(kind.value for kind in request.kinds),
            "inflation_rate": _decimal(request.inflation_rate),
            "inflation_kind": request.inflation_kind.value if request.inflation_kind else None,
        },
        "metric": result.rating.metric,
        "ranked": [_row(row, rank) for rank, row in enumerate(result.rating.ranked, start=1)],
        "insufficient": [_row(row, None) for row in result.rating.insufficient],
    }


def _optional_decimal(raw: str | None) -> Decimal | None:
    return parse_decimal(raw) if raw is not None else None


@router.post("/early-exit")
def early_exit(payload: EarlyExitRequestBody) -> dict[str, Any]:
    """S1.3: a what-if early-exit scenario. Scenario prices never become
    market facts and no sale/closure is executed; unknown inputs stay null
    with a machine reason (the methods enforce it)."""
    tax_amount = _optional_decimal(payload.tax_amount)
    result: CalculationResult
    if payload.kind == "deposit":
        result = early_redemption(
            principal=_optional_decimal(payload.principal) or Decimal(0),
            early_redemption_amount=_optional_decimal(payload.early_redemption_amount),
            fee_amount=_optional_decimal(payload.fee_amount) or Decimal(0),
            tax_amount=tax_amount,
        )
    elif payload.kind == "ofz":
        price_percent = _optional_decimal(payload.scenario_clean_price_percent)
        result = early_sale(
            quantity=_optional_decimal(payload.quantity) or Decimal(0),
            remaining_face=_optional_decimal(payload.remaining_face) or Decimal(0),
            scenario_clean_price_fraction=None
            if price_percent is None
            else price_percent / Decimal(100),
            scenario_accrued_per_unit=_optional_decimal(payload.scenario_accrued_per_unit),
            sale_fee=_optional_decimal(payload.fee_amount) or Decimal(0),
            initial_outflow=_optional_decimal(payload.initial_outflow) or Decimal(0),
            tax_amount=tax_amount,
        )
    else:
        scenario_bid = _optional_decimal(payload.scenario_bid)
        buy_ask = _optional_decimal(payload.buy_ask)
        if scenario_bid is None or buy_ask is None:
            result = CalculationResult.error(
                "MTH-MET-001",
                "1.0.0",
                FIELD_REQUIRED,
                "scenario_bid" if scenario_bid is None else "buy_ask",
            )
        else:
            result = metal_round_trip(
                quantity=_optional_decimal(payload.quantity) or Decimal(0),
                buy_ask=buy_ask,
                sell_bid=scenario_bid,
                buy_fee=Decimal(0),
                sell_fee=_optional_decimal(payload.fee_amount) or Decimal(0),
                tax_amount=tax_amount,
            )
    return {
        "scenario": True,
        "method_id": result.method_id,
        "method_version": result.method_version,
        "status": result.status.value,
        "reason": result.reason,
        "field": result.field,
        "values": {name: _decimal(value) for name, value in result.values.items()},
    }
