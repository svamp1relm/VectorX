"""Storage protocol of the research product contour (stage 6)."""

from typing import Protocol

from vectorx.marketdata.types import MarketData
from vectorx.research.models import MarketDataSnapshot, MarketKind, StrategySelection


class ResearchRepository(Protocol):
    def find_market_snapshot(
        self,
        *,
        owner_id: int | None,
        content_hash: str,
        symbol: str,
        timeframe: str,
        market: MarketKind,
        source_code: str,
        calendar_id: str,
    ) -> MarketDataSnapshot | None: ...

    def insert_market_snapshot(
        self,
        *,
        owner_id: int | None,
        symbol: str,
        timeframe: str,
        market: MarketKind,
        source_code: str,
        calendar_id: str,
        content_hash: str,
        as_of,
        candles,
        now,
        note: str,
    ) -> MarketDataSnapshot: ...

    def list_market_snapshots(
        self, *, owner_scope: int | None
    ) -> tuple[MarketDataSnapshot, ...]: ...

    def get_market_snapshot(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> MarketDataSnapshot | None: ...

    def get_market_data(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> tuple[MarketDataSnapshot, MarketData] | None: ...

    def insert_strategy_selection(
        self,
        *,
        owner_id: int | None,
        strategy_type: str,
        strategy_version: int,
        now,
    ) -> StrategySelection: ...

    def get_latest_strategy_selection(
        self, *, owner_scope: int | None
    ) -> StrategySelection | None: ...
