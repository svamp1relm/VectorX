"""Application service for research snapshots and strategy selections."""

import hashlib
from datetime import UTC, datetime

from vectorx.experiments.runner import MAX_HISTORICAL_CANDLES
from vectorx.marketdata.csv_source import parse_market_data_csv
from vectorx.marketdata.validation import validate_market_data
from vectorx.research.catalog import get_strategy_version
from vectorx.research.errors import (
    CALENDAR_NOT_SUPPORTED,
    CONFIRMATION_REQUIRED,
    FIELD_REQUIRED,
    MARKET_UNKNOWN,
    SOURCE_NOT_SUPPORTED,
    STRATEGY_VERSION_UNKNOWN,
    ResearchError,
    ResearchNotFoundError,
)
from vectorx.research.models import (
    MARKET_PROFILES,
    LoadedMarketDataSnapshot,
    MarketDataSnapshot,
    MarketKind,
    StrategySelection,
)
from vectorx.research.repository import ResearchRepository


class ResearchService:
    """Coordinates explicit imports and selections without execution concerns."""

    def __init__(self, repository: ResearchRepository) -> None:
        self._repository = repository

    def import_market_snapshot(
        self,
        *,
        owner_id: int | None,
        symbol: str,
        timeframe: str,
        market: MarketKind,
        source_code: str,
        calendar_id: str,
        as_of: datetime,
        content: str,
        now: datetime | None = None,
        note: str = "",
    ) -> MarketDataSnapshot:
        if not symbol.strip():
            raise ResearchError(FIELD_REQUIRED, "symbol is required")
        if not timeframe.strip():
            raise ResearchError(FIELD_REQUIRED, "timeframe is required")
        if not content:
            raise ResearchError(FIELD_REQUIRED, "CSV content is required")
        if as_of.tzinfo is None:
            raise ResearchError(FIELD_REQUIRED, "as_of must be timezone-aware")

        try:
            profile = MARKET_PROFILES[market]
        except KeyError as exc:
            raise ResearchError(MARKET_UNKNOWN, f"unsupported market: {market}") from exc
        if source_code not in profile.source_codes:
            raise ResearchError(
                SOURCE_NOT_SUPPORTED,
                f"source {source_code} is not supported for market {market.value}",
            )
        if calendar_id not in profile.calendar_ids:
            raise ResearchError(
                CALENDAR_NOT_SUPPORTED,
                f"calendar {calendar_id} is not supported for market {market.value}",
            )

        market_data = parse_market_data_csv(
            content,
            symbol=symbol,
            timeframe=timeframe,
            max_candles=MAX_HISTORICAL_CANDLES,
            origin="market-data snapshot",
        )
        validate_market_data(market_data)
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        existing = self._repository.find_market_snapshot(
            owner_id=owner_id,
            content_hash=content_hash,
            symbol=symbol,
            timeframe=timeframe,
            market=market,
            source_code=source_code,
            calendar_id=calendar_id,
        )
        if existing is not None:
            return existing

        return self._repository.insert_market_snapshot(
            owner_id=owner_id,
            symbol=symbol,
            timeframe=timeframe,
            market=market,
            source_code=source_code,
            calendar_id=calendar_id,
            content_hash=content_hash,
            as_of=as_of,
            candles=[
                {
                    "timestamp": candle.timestamp.isoformat(),
                    "open": candle.open,
                    "high": candle.high,
                    "low": candle.low,
                    "close": candle.close,
                    "volume": candle.volume,
                }
                for candle in market_data.candles
            ],
            now=now or datetime.now(UTC),
            note=note,
        )

    def list_market_snapshots(
        self, *, owner_scope: int | None
    ) -> tuple[MarketDataSnapshot, ...]:
        return self._repository.list_market_snapshots(owner_scope=owner_scope)

    def load_market_snapshot(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> LoadedMarketDataSnapshot:
        loaded = self._repository.get_market_data(snapshot_id, owner_scope=owner_scope)
        if loaded is None:
            raise ResearchNotFoundError(f"market data snapshot {snapshot_id} not found")
        snapshot, market_data = loaded
        validate_market_data(market_data)
        return LoadedMarketDataSnapshot(snapshot=snapshot, market_data=market_data)

    def select_strategy_version(
        self,
        *,
        owner_id: int | None,
        strategy_type: str,
        strategy_version: int,
        confirmed: bool,
        now: datetime | None = None,
    ) -> StrategySelection:
        if not confirmed:
            raise ResearchError(
                CONFIRMATION_REQUIRED,
                "strategy version selection requires explicit confirmation",
            )
        try:
            get_strategy_version(strategy_type, strategy_version)
        except ValueError as exc:
            raise ResearchError(STRATEGY_VERSION_UNKNOWN, str(exc)) from exc
        return self._repository.insert_strategy_selection(
            owner_id=owner_id,
            strategy_type=strategy_type,
            strategy_version=strategy_version,
            now=now or datetime.now(UTC),
        )

    def get_latest_strategy_selection(
        self, *, owner_scope: int | None
    ) -> StrategySelection | None:
        return self._repository.get_latest_strategy_selection(owner_scope=owner_scope)
