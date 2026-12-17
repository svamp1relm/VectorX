"""Provider-independent broker adapter contract and the local sandbox adapter."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from vectorx.automation.models import OrderSide, OrderStatus


@dataclass(frozen=True, slots=True)
class BrokerOrderRequest:
    config_id: int
    order_id: int
    idempotency_key: str
    symbol: str
    side: OrderSide
    quantity: Decimal
    price: Decimal
    notional: Decimal
    current_status: OrderStatus
    external_order_id: str | None
    submitted_at: datetime
    signal: dict


@dataclass(frozen=True, slots=True)
class BrokerOrderState:
    external_order_id: str
    status: OrderStatus
    filled_quantity: Decimal
    average_price: Decimal | None
    detail: str


class BrokerAdapter(Protocol):
    def submit(self, request: BrokerOrderRequest) -> BrokerOrderState: ...

    def status(self, request: BrokerOrderRequest) -> BrokerOrderState: ...

    def cancel(self, request: BrokerOrderRequest) -> BrokerOrderState: ...


class SandboxBrokerAdapter:
    """Deterministic local adapter; it never contacts an external account."""

    provider = "sandbox"

    def submit(self, request: BrokerOrderRequest) -> BrokerOrderState:
        return BrokerOrderState(
            external_order_id=self._external_id(request),
            status=OrderStatus.FILLED,
            filled_quantity=request.quantity,
            average_price=request.price,
            detail="Local sandbox fill; no external order was created.",
        )

    def status(self, request: BrokerOrderRequest) -> BrokerOrderState:
        if request.current_status in {
            OrderStatus.FILLED,
            OrderStatus.PARTIALLY_FILLED,
            OrderStatus.CANCELED,
            OrderStatus.FAILED,
        }:
            return BrokerOrderState(
                external_order_id=request.external_order_id or self._external_id(request),
                status=request.current_status,
                filled_quantity=Decimal(0)
                if request.current_status in {OrderStatus.CANCELED, OrderStatus.FAILED}
                else request.quantity,
                average_price=request.price,
                detail="Local sandbox state confirmed without an external call.",
            )
        return BrokerOrderState(
            external_order_id=request.external_order_id or self._external_id(request),
            status=OrderStatus.UNKNOWN,
            filled_quantity=Decimal(0),
            average_price=None,
            detail="Local sandbox state is not confirmed.",
        )

    def cancel(self, request: BrokerOrderRequest) -> BrokerOrderState:
        if request.current_status in {OrderStatus.CREATED, OrderStatus.SUBMITTED}:
            return BrokerOrderState(
                external_order_id=request.external_order_id or self._external_id(request),
                status=OrderStatus.CANCELED,
                filled_quantity=Decimal(0),
                average_price=None,
                detail="Local sandbox order canceled.",
            )
        return BrokerOrderState(
            external_order_id=request.external_order_id or self._external_id(request),
            status=request.current_status,
            filled_quantity=Decimal(0)
            if request.current_status in {OrderStatus.CANCELED, OrderStatus.FAILED}
            else request.quantity,
            average_price=request.price,
            detail="Cancel failed: the local sandbox order is no longer open.",
        )

    def _external_id(self, request: BrokerOrderRequest) -> str:
        return f"sandbox:{request.idempotency_key}"
