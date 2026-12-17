"""PostgreSQL implementation of the stage-6 research repository."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from vectorx.marketdata.types import MarketCandle, MarketData
from vectorx.research.models import (
    MarketDataSnapshot,
    MarketKind,
    StrategySelection,
)
from vectorx.storage.postgres.research_models import (
    ResearchMarketDataRow,
    ResearchStrategySelectionRow,
)


def _owner_clause(row, owner_scope: int | None):
    return None if owner_scope is None else row.owner_id == owner_scope


def _scoped(statement, row, owner_scope: int | None):
    condition = _owner_clause(row, owner_scope)
    return statement if condition is None else statement.where(condition)


def _snapshot_from_row(row: ResearchMarketDataRow) -> MarketDataSnapshot:
    candles = row.candles
    return MarketDataSnapshot(
        id=row.id,
        owner_id=row.owner_id,
        symbol=row.symbol,
        timeframe=row.timeframe,
        market=MarketKind(row.market),
        source_code=row.source_code,
        calendar_id=row.calendar_id,
        content_hash=row.content_hash,
        as_of=row.as_of,
        created_at=row.created_at,
        candle_count=len(candles),
        start=datetime.fromisoformat(candles[0]["timestamp"]) if candles else None,
        end=datetime.fromisoformat(candles[-1]["timestamp"]) if candles else None,
        note=row.note,
    )


def _market_data_from_row(row: ResearchMarketDataRow) -> MarketData:
    return MarketData(
        symbol=row.symbol,
        timeframe=row.timeframe,
        candles=tuple(
            MarketCandle(
                timestamp=datetime.fromisoformat(candle["timestamp"]),
                open=candle["open"],
                high=candle["high"],
                low=candle["low"],
                close=candle["close"],
                volume=candle["volume"],
            )
            for candle in row.candles
        ),
    )


class PostgresResearchRepository:
    """Research snapshot storage backed by SQLAlchemy."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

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
    ) -> MarketDataSnapshot | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(ResearchMarketDataRow).where(
                    ResearchMarketDataRow.owner_id == owner_id,
                    ResearchMarketDataRow.content_hash == content_hash,
                    ResearchMarketDataRow.symbol == symbol,
                    ResearchMarketDataRow.timeframe == timeframe,
                    ResearchMarketDataRow.market == market.value,
                    ResearchMarketDataRow.source_code == source_code,
                    ResearchMarketDataRow.calendar_id == calendar_id,
                )
            )
            return _snapshot_from_row(row) if row is not None else None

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
        as_of: datetime,
        candles: list,
        now: datetime,
        note: str,
    ) -> MarketDataSnapshot:
        with Session(self._engine) as session:
            row = ResearchMarketDataRow(
                owner_id=owner_id,
                symbol=symbol,
                timeframe=timeframe,
                market=market.value,
                source_code=source_code,
                calendar_id=calendar_id,
                content_hash=content_hash,
                as_of=as_of,
                candles=candles,
                created_at=now,
                note=note,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return _snapshot_from_row(row)

    def list_market_snapshots(
        self, *, owner_scope: int | None
    ) -> tuple[MarketDataSnapshot, ...]:
        with Session(self._engine) as session:
            statement = _scoped(
                select(ResearchMarketDataRow), ResearchMarketDataRow, owner_scope
            ).order_by(
                ResearchMarketDataRow.created_at.desc(), ResearchMarketDataRow.id.desc()
            )
            rows = session.scalars(statement).all()
            return tuple(_snapshot_from_row(row) for row in rows)

    def get_market_snapshot(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> MarketDataSnapshot | None:
        with Session(self._engine) as session:
            statement = _scoped(
                select(ResearchMarketDataRow), ResearchMarketDataRow, owner_scope
            ).where(ResearchMarketDataRow.id == snapshot_id)
            row = session.scalar(statement)
            return _snapshot_from_row(row) if row is not None else None

    def get_market_data(
        self, snapshot_id: int, *, owner_scope: int | None
    ) -> tuple[MarketDataSnapshot, MarketData] | None:
        with Session(self._engine) as session:
            statement = _scoped(
                select(ResearchMarketDataRow), ResearchMarketDataRow, owner_scope
            ).where(ResearchMarketDataRow.id == snapshot_id)
            row = session.scalar(statement)
            if row is None:
                return None
            return _snapshot_from_row(row), _market_data_from_row(row)

    def insert_strategy_selection(
        self,
        *,
        owner_id: int | None,
        strategy_type: str,
        strategy_version: int,
        now: datetime,
    ) -> StrategySelection:
        with Session(self._engine) as session:
            row = ResearchStrategySelectionRow(
                owner_id=owner_id,
                strategy_type=strategy_type,
                strategy_version=strategy_version,
                selected_at=now,
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return StrategySelection(
                id=row.id,
                owner_id=row.owner_id,
                strategy_type=row.strategy_type,
                strategy_version=row.strategy_version,
                selected_at=row.selected_at,
                automation_authorized=False,
            )

    def get_latest_strategy_selection(
        self, *, owner_scope: int | None
    ) -> StrategySelection | None:
        with Session(self._engine) as session:
            statement = _scoped(
                select(ResearchStrategySelectionRow),
                ResearchStrategySelectionRow,
                owner_scope,
            ).order_by(
                ResearchStrategySelectionRow.selected_at.desc(),
                ResearchStrategySelectionRow.id.desc(),
            )
            row = session.scalar(statement.limit(1))
            if row is None:
                return None
            return StrategySelection(
                id=row.id,
                owner_id=row.owner_id,
                strategy_type=row.strategy_type,
                strategy_version=row.strategy_version,
                selected_at=row.selected_at,
                automation_authorized=False,
            )
