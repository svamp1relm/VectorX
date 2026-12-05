"""Catalog contour routes (stage 2): owner-scoped source snapshots, versioned
terms/rules and the read model with data statuses.

Thin HTTP adapter only (`docs/stage-1/01-architecture.md` rule 3): domain
errors map to 400, missing/invisible entities to 404, schema errors to 422
(AGENTS.md). Decimals are serialized as strings (ADR-NEXT-04) and `null`
plus a machine reason represents an unavailable value — never a zero.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import AuthContext, get_auth_context, get_catalog_service
from api.schemas import (
    QuarantineRequest,
    SnapshotImportRequest,
    TariffRuleRequest,
    TaxRuleRequest,
)
from vectorx.catalog.models import (
    Account,
    DataSource,
    DepositTerms,
    FieldValue,
    MetalTerms,
    OfzTerms,
    Provenance,
    Quote,
    Snapshot,
    TariffRule,
    TaxRule,
)
from vectorx.catalog.quality import DataPoint
from vectorx.catalog.service import CatalogService

router = APIRouter(prefix="/catalog", tags=["catalog"])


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


def _point(point: DataPoint, value_json: Any) -> dict:
    return {
        "value": value_json if point.value is not None else None,
        "status": point.status.value,
        "reason": point.reason or None,
        "provenance": _provenance(point.provenance),
    }


def _source(source: DataSource) -> dict:
    return {
        "id": source.id,
        "code": source.code,
        "name": source.name,
        "admission": source.admission,
        "created_at": source.created_at.isoformat(),
    }


def _snapshot(snapshot: Snapshot) -> dict:
    return {
        "id": snapshot.id,
        "source_id": snapshot.source_id,
        "document_id": snapshot.document_id,
        "content_hash": snapshot.content_hash,
        "as_of": snapshot.as_of.isoformat(),
        "received_at": snapshot.received_at.isoformat(),
        "status": snapshot.status.value,
        "status_reason": snapshot.status_reason or None,
        "normalization_version": snapshot.normalization_version,
        "created_at": snapshot.created_at.isoformat(),
    }


def _field_value(value: FieldValue) -> dict:
    return {
        "id": value.id,
        "entity_kind": value.entity_kind,
        "entity_ref": value.entity_ref,
        "field_code": value.field_code,
        "value_numeric": _decimal(value.value_numeric),
        "value_text": value.value_text,
        "value_date": value.value_date.isoformat() if value.value_date else None,
        "currency": value.currency,
        "status": value.status.value,
        "status_reason": value.status_reason or None,
    }


def _deposit_terms(terms: DepositTerms) -> dict:
    return {
        "id": terms.id,
        "bank_id": terms.bank_id,
        "product_name": terms.product_name,
        "currency": terms.currency,
        "annual_rate": _decimal(terms.annual_rate),
        "year_basis": terms.year_basis,
        "capitalization": terms.capitalization,
        "early_redemption_terms": terms.early_redemption_terms,
        "insurance_status": terms.insurance_status.value,
        "valid_from": terms.valid_from.isoformat(),
        "valid_to": terms.valid_to.isoformat() if terms.valid_to else None,
        "version": terms.version,
        "snapshot_id": terms.snapshot_id,
    }


def _metal_terms(terms: MetalTerms) -> dict:
    return {
        "id": terms.id,
        "provider_name": terms.provider_name,
        "metal": terms.metal,
        "unit": terms.unit,
        "asset_form": terms.asset_form.value,
        "ask": _decimal(terms.ask),
        "bid": _decimal(terms.bid),
        "currency": terms.currency,
        "valid_from": terms.valid_from.isoformat(),
        "valid_to": terms.valid_to.isoformat() if terms.valid_to else None,
        "version": terms.version,
        "snapshot_id": terms.snapshot_id,
    }


def _ofz_terms(terms: OfzTerms) -> dict:
    return {
        "id": terms.id,
        "instrument_id": terms.instrument_id,
        "face_value": _decimal(terms.face_value),
        "currency": terms.currency,
        "issue_date": terms.issue_date.isoformat(),
        "maturity_date": terms.maturity_date.isoformat(),
        "redemption_amount": _decimal(terms.redemption_amount),
        "coupon_schedule": [
            {"date": coupon.date.isoformat(), "amount": str(coupon.amount)}
            for coupon in terms.coupon_schedule
        ],
        "amortization_schedule": [
            {"date": flow.date.isoformat(), "amount": str(flow.amount)}
            for flow in terms.amortization_schedule
        ],
        "valid_from": terms.valid_from.isoformat(),
        "valid_to": terms.valid_to.isoformat() if terms.valid_to else None,
        "version": terms.version,
        "snapshot_id": terms.snapshot_id,
    }


def _quote(quote: Quote) -> dict:
    return {
        "id": quote.id,
        "instrument_id": quote.instrument_id,
        "metal": quote.metal,
        "unit": quote.unit,
        "price_kind": quote.price_kind.value,
        "price": str(quote.price),
        "currency": quote.currency,
        "as_of": quote.as_of.isoformat(),
        "snapshot_id": quote.snapshot_id,
    }


def _account(account: Account) -> dict:
    return {
        "id": account.id,
        "kind": account.kind,
        "name": account.name,
        "currency": account.currency,
        "created_at": account.created_at.isoformat(),
    }


def _tax_rule(rule: TaxRule) -> dict:
    return {
        "id": rule.id,
        "kind": rule.kind,
        "jurisdiction": rule.jurisdiction,
        "rule_version": rule.rule_version,
        "valid_from": rule.valid_from.isoformat(),
        "valid_to": rule.valid_to.isoformat() if rule.valid_to else None,
        "payload": rule.payload,
        "snapshot_id": rule.snapshot_id,
    }


def _tariff_rule(rule: TariffRule) -> dict:
    return {
        "id": rule.id,
        "subject_kind": rule.subject_kind,
        "subject_ref": rule.subject_ref,
        "rule_version": rule.rule_version,
        "valid_from": rule.valid_from.isoformat(),
        "valid_to": rule.valid_to.isoformat() if rule.valid_to else None,
        "payload": rule.payload,
        "snapshot_id": rule.snapshot_id,
    }


@router.get("/sources")
def list_sources(service: CatalogService = Depends(get_catalog_service)) -> list[dict]:
    return [_source(source) for source in service.list_sources()]


@router.post("/snapshots", status_code=201)
def import_snapshot(
    payload: SnapshotImportRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    snapshot = service.import_snapshot(
        payload.source_code,
        payload.content,
        owner_id=auth.owner_id_on_create,
        description=payload.description,
    )
    return _snapshot(snapshot)


@router.get("/snapshots")
def list_snapshots(
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [_snapshot(s) for s in service.list_snapshots(owner_scope=auth.owner_scope)]


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(
    snapshot_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    snapshot = service.get_snapshot(snapshot_id, owner_scope=auth.owner_scope)
    result = _snapshot(snapshot)
    result["field_values"] = [
        _field_value(v) for v in service.list_field_values(snapshot_id, owner_scope=auth.owner_scope)
    ]
    return result


@router.post("/snapshots/{snapshot_id}/quarantine")
def quarantine_snapshot(
    snapshot_id: int,
    payload: QuarantineRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    service.get_snapshot(snapshot_id, owner_scope=auth.owner_scope)
    service.quarantine_snapshot(snapshot_id, payload.reason)
    return _snapshot(service.get_snapshot(snapshot_id, owner_scope=auth.owner_scope))


@router.get("/deposit-terms")
def list_deposit_terms(
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [
        _point(point, _deposit_terms(point.value) if point.value is not None else None)
        for point in service.list_deposit_terms(owner_scope=auth.owner_scope, on_date=on_date)
    ]


@router.get("/metal-terms")
def list_metal_terms(
    on_date: date | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [
        _point(point, _metal_terms(point.value) if point.value is not None else None)
        for point in service.list_metal_terms(owner_scope=auth.owner_scope, on_date=on_date)
    ]


@router.get("/ofz-terms")
def list_ofz_terms(
    on_date: date | None = None,
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [
        _point(point, _ofz_terms(point.value) if point.value is not None else None)
        for point in service.list_ofz_terms(on_date=on_date)
    ]


@router.get("/quotes")
def list_quotes(
    price_kind: str | None = None,
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [
        _point(point, _quote(point.value) if point.value is not None else None)
        for point in service.list_quotes(owner_scope=auth.owner_scope, price_kind=price_kind)
    ]


@router.get("/accounts")
def list_accounts(
    auth: AuthContext = Depends(get_auth_context),
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [_account(a) for a in service.list_accounts(owner_scope=auth.owner_scope)]


@router.get("/key-rate")
def get_key_rate(service: CatalogService = Depends(get_catalog_service)) -> dict:
    return {
        "series": [
            {"date": point.day.isoformat(), "rate": str(point.rate)}
            for point in service.get_key_rate_series()
        ]
    }


@router.get("/tax-rules")
def get_tax_rule(
    kind: str,
    jurisdiction: str,
    on_date: date,
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    rule = service.get_tax_rule(kind, jurisdiction, on_date)
    return {"rule": _tax_rule(rule) if rule else None, "reason": None if rule else "TAX_UNKNOWN"}


@router.post("/tax-rules", status_code=201)
def insert_tax_rule(
    payload: TaxRuleRequest,
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    rule = service.insert_tax_rule(
        kind=payload.kind,
        jurisdiction=payload.jurisdiction,
        rule_version=payload.rule_version,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
        payload=payload.payload,
        snapshot_id=payload.snapshot_id,
    )
    return _tax_rule(rule)


@router.get("/tariff-rules")
def get_tariff_rule(
    subject_kind: str,
    subject_ref: str,
    on_date: date,
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    rule = service.get_tariff_rule(subject_kind, subject_ref, on_date)
    return {"rule": _tariff_rule(rule) if rule else None, "reason": None if rule else "FIELD_REQUIRED"}


@router.post("/tariff-rules", status_code=201)
def insert_tariff_rule(
    payload: TariffRuleRequest,
    service: CatalogService = Depends(get_catalog_service),
) -> dict:
    rule = service.insert_tariff_rule(
        subject_kind=payload.subject_kind,
        subject_ref=payload.subject_ref,
        rule_version=payload.rule_version,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
        payload=payload.payload,
        snapshot_id=payload.snapshot_id,
    )
    return _tariff_rule(rule)


@router.get("/calendar/{calendar_id}")
def get_calendar(
    calendar_id: str,
    service: CatalogService = Depends(get_catalog_service),
) -> list[dict]:
    return [
        {"day": entry.day.isoformat(), "kind": entry.kind.value}
        for entry in service.get_calendar(calendar_id)
    ]
