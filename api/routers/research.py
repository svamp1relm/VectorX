"""Strategy catalog and versioned market-data snapshot routes."""

from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import AuthContext, get_auth_context, get_research_service
from api.schemas import (
    ResearchMarketDataCreateRequest,
    ResearchStrategySelectionRequest,
)
from vectorx.research.catalog import (
    STRATEGY_CATALOG_VERSION,
    list_strategy_versions,
)
from vectorx.research.models import MARKET_PROFILES, MarketDataSnapshot, MarketKind
from vectorx.research.service import ResearchService

router = APIRouter(prefix="/research")


def _market(profile) -> dict[str, Any]:
    return {
        "market": profile.market.value,
        "calendar_ids": list(profile.calendar_ids),
        "source_codes": list(profile.source_codes),
        "experimental": profile.experimental,
        "risks": list(profile.risks),
    }


def _strategy(strategy) -> dict[str, Any]:
    return {
        "strategy_type": strategy.strategy_type,
        "version": strategy.version,
        "title": strategy.title,
        "logic": strategy.logic,
        "parameters": list(strategy.parameters),
        "restrictions": list(strategy.restrictions),
        "supported_markets": list(strategy.supported_markets),
        "costs": strategy.costs,
        "benchmark": strategy.benchmark,
        "risks": list(strategy.risks),
    }


def _snapshot(snapshot: MarketDataSnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "symbol": snapshot.symbol,
        "timeframe": snapshot.timeframe,
        "market": snapshot.market.value,
        "source_code": snapshot.source_code,
        "calendar_id": snapshot.calendar_id,
        "content_hash": snapshot.content_hash,
        "as_of": snapshot.as_of.isoformat(),
        "created_at": snapshot.created_at.isoformat(),
        "candle_count": snapshot.candle_count,
        "start": snapshot.start.isoformat() if snapshot.start else None,
        "end": snapshot.end.isoformat() if snapshot.end else None,
        "note": snapshot.note,
    }


def _selection(selection) -> dict[str, Any]:
    return {
        "id": selection.id,
        "strategy_type": selection.strategy_type,
        "strategy_version": selection.strategy_version,
        "selected_at": selection.selected_at.isoformat(),
        "automation_authorized": selection.automation_authorized,
        "note": "Selection is a research preference only; it does not authorize trading or automation.",
    }


@router.get("/markets")
def list_markets() -> list[dict]:
    return [_market(profile) for profile in MARKET_PROFILES.values()]


@router.get("/strategies")
def list_strategies() -> dict:
    return {
        "catalog_version": STRATEGY_CATALOG_VERSION,
        "strategies": [_strategy(strategy) for strategy in list_strategy_versions()],
    }


@router.post("/market-data", status_code=201)
def create_market_snapshot(
    payload: ResearchMarketDataCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: ResearchService = Depends(get_research_service),
) -> dict:
    snapshot = service.import_market_snapshot(
        owner_id=auth.owner_id_on_create,
        symbol=payload.symbol,
        timeframe=payload.timeframe,
        market=MarketKind(payload.market),
        source_code=payload.source_code,
        calendar_id=payload.calendar_id,
        as_of=payload.as_of,
        content=payload.content,
        note=payload.note,
    )
    return _snapshot(snapshot)


@router.get("/market-data")
def list_market_snapshots(
    auth: AuthContext = Depends(get_auth_context),
    service: ResearchService = Depends(get_research_service),
) -> list[dict]:
    return [
        _snapshot(snapshot)
        for snapshot in service.list_market_snapshots(owner_scope=auth.owner_scope)
    ]


@router.get("/market-data/{snapshot_id}")
def get_market_snapshot(
    snapshot_id: int,
    auth: AuthContext = Depends(get_auth_context),
    service: ResearchService = Depends(get_research_service),
) -> dict:
    return _snapshot(service.load_market_snapshot(snapshot_id, owner_scope=auth.owner_scope).snapshot)


@router.post("/strategy-selections", status_code=201)
def select_strategy(
    payload: ResearchStrategySelectionRequest,
    auth: AuthContext = Depends(get_auth_context),
    service: ResearchService = Depends(get_research_service),
) -> dict:
    selection = service.select_strategy_version(
        owner_id=auth.owner_id_on_create,
        strategy_type=payload.strategy_type,
        strategy_version=payload.strategy_version,
        confirmed=payload.confirm,
    )
    return _selection(selection)


@router.get("/strategy-selections/latest")
def get_latest_strategy_selection(
    auth: AuthContext = Depends(get_auth_context),
    service: ResearchService = Depends(get_research_service),
) -> dict | None:
    selection = service.get_latest_strategy_selection(owner_scope=auth.owner_scope)
    return _selection(selection) if selection is not None else None
