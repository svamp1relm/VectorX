"""Frozen domain containers for the research product contour (stage 6)."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from vectorx.marketdata.types import MarketData


class MarketKind(str, Enum):
    EQUITIES = "equities"
    CRYPTO = "crypto"


@dataclass(frozen=True, slots=True)
class MarketProfile:
    """Explicit market assumptions attached to imported research data."""

    market: MarketKind
    calendar_ids: tuple[str, ...]
    source_codes: tuple[str, ...]
    experimental: bool
    risks: tuple[str, ...]


MARKET_PROFILES: dict[MarketKind, MarketProfile] = {
    MarketKind.EQUITIES: MarketProfile(
        market=MarketKind.EQUITIES,
        calendar_ids=("MOEX", "user-managed"),
        source_codes=("SRC-010", "SRC-011"),
        experimental=False,
        risks=("Exchange calendar and corporate actions must be confirmed by the user",),
    ),
    MarketKind.CRYPTO: MarketProfile(
        market=MarketKind.CRYPTO,
        calendar_ids=("24x7", "user-managed"),
        source_codes=("SRC-010", "SRC-011"),
        experimental=True,
        risks=("Experimental crypto contour", "Continuous trading calendar", "Liquidity and venue costs can differ sharply"),
    ),
}


@dataclass(frozen=True, slots=True)
class MarketDataSnapshot:
    """A stored, content-hashed OHLCV snapshot owned by one user."""

    id: int
    owner_id: int | None
    symbol: str
    timeframe: str
    market: MarketKind
    source_code: str
    calendar_id: str
    content_hash: str
    as_of: datetime
    created_at: datetime
    candle_count: int
    start: datetime | None
    end: datetime | None
    note: str


@dataclass(frozen=True, slots=True)
class LoadedMarketDataSnapshot:
    """A stored snapshot resolved into the marketdata contract used by the runner."""

    snapshot: MarketDataSnapshot
    market_data: MarketData

    @property
    def data_version(self) -> str:
        return self.snapshot.content_hash


@dataclass(frozen=True, slots=True)
class StrategySelection:
    """The latest explicit user choice of one strategy version."""

    id: int
    owner_id: int | None
    strategy_type: str
    strategy_version: int
    selected_at: datetime
    automation_authorized: bool
