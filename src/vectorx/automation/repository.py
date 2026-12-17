"""Storage protocol of the sandbox automation contour (stage 7)."""

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from vectorx.automation.models import (
    AutomationConfig,
    AutomationEvent,
    AutomationLimits,
    AutomationOrder,
    AutomationUsage,
    ConfigStatus,
    OrderStatus,
)


class AutomationRepository(Protocol):
    def insert_config(
        self,
        *,
        owner_id: int | None,
        name: str,
        provider: str,
        account_ref: str,
        strategy_type: str,
        strategy_version: int,
        strategy_spec,
        snapshot_id: int,
        allowed_symbols: tuple[str, ...],
        limits: AutomationLimits,
        now: datetime,
    ) -> AutomationConfig: ...

    def get_config(
        self, config_id: int, *, owner_scope: int | None
    ) -> AutomationConfig | None: ...

    def list_configs(
        self, *, owner_scope: int | None
    ) -> tuple[AutomationConfig, ...]: ...

    def set_config_status(
        self,
        config_id: int,
        *,
        status: ConfigStatus,
        now: datetime,
        event_kind: str,
        event_payload: dict,
        activated_at: datetime | None = None,
        stopped_at: datetime | None = None,
    ) -> AutomationConfig | None: ...

    def find_order(
        self,
        *,
        config_id: int,
        idempotency_key: str,
        owner_scope: int | None,
    ) -> AutomationOrder | None: ...

    def insert_order(
        self,
        *,
        config: AutomationConfig,
        idempotency_key: str,
        signal_id: str,
        symbol: str,
        side,
        quantity: Decimal,
        price: Decimal,
        notional: Decimal,
        signal: dict,
        now: datetime,
    ) -> AutomationOrder: ...

    def get_order(
        self, order_id: int, *, owner_scope: int | None
    ) -> AutomationOrder | None: ...

    def list_orders(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[AutomationOrder, ...]: ...

    def update_order(
        self,
        order_id: int,
        *,
        status: OrderStatus,
        external_order_id: str | None,
        filled_quantity: Decimal,
        average_price: Decimal | None,
        now: datetime,
        event_kind: str,
        event_payload: dict,
        reconciled_at: datetime | None = None,
    ) -> AutomationOrder | None: ...

    def insert_event(
        self,
        *,
        config_id: int,
        order_id: int | None,
        owner_id: int | None,
        kind: str,
        payload: dict,
        now: datetime,
    ) -> AutomationEvent: ...

    def list_events(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[AutomationEvent, ...]: ...

    def usage(self, config_id: int, *, now: datetime) -> AutomationUsage: ...

    def global_stop_active(self) -> bool: ...

    def set_global_stop(
        self, *, active: bool, actor: str, now: datetime
    ) -> bool:
        """Set or clear the operator stop; return whether state changed."""
