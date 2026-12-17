"""Frozen domain containers for sandbox automation (stage 7)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum

from vectorx.experiments.spec import HistoricalStrategySpec


class ConfigStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(str, Enum):
    CREATED = "created"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELED = "canceled"
    FAILED = "failed"
    UNKNOWN = "unknown"


class GateStatus(str, Enum):
    APPROVED = "approved"
    SANDBOX_ONLY = "sandbox_only"
    PENDING = "pending"


@dataclass(frozen=True, slots=True)
class AutomationGate:
    kind: str
    status: GateStatus
    detail: str


@dataclass(frozen=True, slots=True)
class AutomationReadiness:
    provider: str
    sandbox_available: bool
    production_available: bool
    global_stop_active: bool
    gates: tuple[AutomationGate, ...]
    risks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AutomationLimits:
    order_quantity: Decimal
    max_order_notional: Decimal
    daily_notional_limit: Decimal
    gross_exposure_limit: Decimal
    daily_order_limit: int
    max_data_age_minutes: int


@dataclass(frozen=True, slots=True)
class AutomationConfig:
    id: int
    owner_id: int | None
    name: str
    provider: str
    account_ref: str
    status: ConfigStatus
    strategy_type: str
    strategy_version: int
    strategy_spec: HistoricalStrategySpec
    snapshot_id: int
    allowed_symbols: tuple[str, ...]
    limits: AutomationLimits
    created_at: datetime
    activated_at: datetime | None
    stopped_at: datetime | None


@dataclass(frozen=True, slots=True)
class AutomationSignal:
    signal_id: str
    config_id: int
    strategy_type: str
    strategy_version: int
    symbol: str
    side: OrderSide
    signal_timestamp: datetime
    execution_timestamp: datetime
    execution_price: Decimal
    source_data_version: str
    reason: str

    def to_json(self) -> dict:
        return {
            "signal_id": self.signal_id,
            "config_id": self.config_id,
            "strategy_type": self.strategy_type,
            "strategy_version": self.strategy_version,
            "symbol": self.symbol,
            "side": self.side.value,
            "signal_timestamp": self.signal_timestamp.isoformat(),
            "execution_timestamp": self.execution_timestamp.isoformat(),
            "execution_price": str(self.execution_price),
            "source_data_version": self.source_data_version,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class AutomationOrder:
    id: int
    config_id: int
    owner_id: int | None
    idempotency_key: str
    signal_id: str
    symbol: str
    side: OrderSide
    quantity: Decimal
    price: Decimal
    notional: Decimal
    status: OrderStatus
    external_order_id: str | None
    filled_quantity: Decimal
    average_price: Decimal | None
    signal: dict
    created_at: datetime
    updated_at: datetime
    reconciled_at: datetime | None


@dataclass(frozen=True, slots=True)
class AutomationEvent:
    id: int
    config_id: int
    order_id: int | None
    owner_id: int | None
    kind: str
    payload: dict
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AutomationUsage:
    order_count: int
    daily_notional: Decimal
    gross_notional: Decimal


@dataclass(frozen=True, slots=True)
class AutomationCommandResult:
    config: AutomationConfig
    signal: AutomationSignal | None
    order: AutomationOrder | None
    command_created: bool
    reason: str
