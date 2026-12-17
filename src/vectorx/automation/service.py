"""Application service for explicit sandbox automation (stage 7)."""

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from vectorx.automation.broker import BrokerAdapter, BrokerOrderRequest
from vectorx.automation.errors import (
    CONFIG_STATUS_INVALID,
    CONFIRMATION_REQUIRED,
    DATA_STALE,
    FIELD_REQUIRED,
    GLOBAL_STOP_ACTIVE,
    INVALID_AMOUNT,
    LIMIT_EXCEEDED,
    MARKET_NOT_SUPPORTED,
    NO_EXECUTABLE_SIGNAL,
    ORDER_NOT_CANCELLABLE,
    PROVIDER_NOT_ALLOWED,
    STRATEGY_SELECTION_MISMATCH,
    STRATEGY_VERSION_UNKNOWN,
    SYMBOL_NOT_ALLOWED,
    AutomationError,
    AutomationForbiddenError,
    AutomationNotFoundError,
)
from vectorx.automation.models import (
    AutomationCommandResult,
    AutomationConfig,
    AutomationGate,
    AutomationLimits,
    AutomationReadiness,
    AutomationSignal,
    ConfigStatus,
    GateStatus,
    OrderSide,
    OrderStatus,
)
from vectorx.automation.repository import AutomationRepository
from vectorx.experiments.runner import build_strategy
from vectorx.research.catalog import get_strategy_version
from vectorx.research.models import LoadedMarketDataSnapshot
from vectorx.research.service import ResearchService
from vectorx.strategy.signal import Signal

SANDBOX_PROVIDER = "sandbox"


def _decimal(value: str, field: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise AutomationError(INVALID_AMOUNT, f"{field} must be a decimal number") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise AutomationError(INVALID_AMOUNT, f"{field} must be finite and > 0")
    return parsed


def _strategy_identity(strategy_spec) -> tuple[str, int]:
    return strategy_spec.type, strategy_spec.version


class AutomationService:
    """Coordinates explicit signals, pre-trade checks, and sandbox commands."""

    def __init__(
        self,
        repository: AutomationRepository,
        research: ResearchService,
        adapter: BrokerAdapter,
    ) -> None:
        self._repository = repository
        self._research = research
        self._adapter = adapter

    def readiness(self) -> AutomationReadiness:
        return AutomationReadiness(
            provider=SANDBOX_PROVIDER,
            sandbox_available=True,
            production_available=False,
            global_stop_active=self._repository.global_stop_active(),
            gates=(
                AutomationGate(
                    kind="product",
                    status=GateStatus.APPROVED,
                    detail="Sandbox automation approved by the product owner on 2026-12-15.",
                ),
                AutomationGate(
                    kind="regulatory",
                    status=GateStatus.APPROVED,
                    detail="Sandbox-only execution approved; external trading requires a separate decision.",
                ),
                AutomationGate(
                    kind="architecture",
                    status=GateStatus.APPROVED,
                    detail="Library-first adapter contract approved for the local sandbox provider.",
                ),
                AutomationGate(
                    kind="security",
                    status=GateStatus.SANDBOX_ONLY,
                    detail="Independent security review and penetration test remain mandatory before pilot/production.",
                ),
            ),
            risks=(
                "Sandbox only: no real order, external account, or funds transfer is possible",
                "Signals are generated from a user-owned historical snapshot, not live data",
                "Backtest or sandbox execution is not a forecast of future returns",
                "Production rollout is blocked until separate security sign-off",
            ),
        )

    def create_config(
        self,
        *,
        owner_id: int | None,
        owner_scope: int | None,
        name: str,
        provider: str,
        account_ref: str,
        strategy_spec,
        snapshot_id: int,
        allowed_symbols: tuple[str, ...],
        order_quantity: str,
        max_order_notional: str,
        daily_notional_limit: str,
        gross_exposure_limit: str,
        daily_order_limit: int,
        max_data_age_minutes: int,
        now: datetime | None = None,
    ) -> AutomationConfig:
        if not name.strip():
            raise AutomationError(FIELD_REQUIRED, "name is required")
        if provider != SANDBOX_PROVIDER:
            raise AutomationForbiddenError(
                PROVIDER_NOT_ALLOWED,
                "only the local sandbox provider is enabled; production adapters are blocked",
            )
        if not account_ref.strip():
            raise AutomationError(FIELD_REQUIRED, "account_ref is required")
        if snapshot_id < 1:
            raise AutomationError(FIELD_REQUIRED, "snapshot_id must be >= 1")
        if not allowed_symbols or any(not symbol.strip() for symbol in allowed_symbols):
            raise AutomationError(FIELD_REQUIRED, "at least one allowed symbol is required")
        if len(set(allowed_symbols)) != len(allowed_symbols):
            raise AutomationError(FIELD_REQUIRED, "allowed symbols must be unique")
        if daily_order_limit < 1:
            raise AutomationError(INVALID_AMOUNT, "daily_order_limit must be >= 1")
        if max_data_age_minutes < 1:
            raise AutomationError(INVALID_AMOUNT, "max_data_age_minutes must be >= 1")

        limits = AutomationLimits(
            order_quantity=_decimal(order_quantity, "order_quantity"),
            max_order_notional=_decimal(max_order_notional, "max_order_notional"),
            daily_notional_limit=_decimal(daily_notional_limit, "daily_notional_limit"),
            gross_exposure_limit=_decimal(gross_exposure_limit, "gross_exposure_limit"),
            daily_order_limit=daily_order_limit,
            max_data_age_minutes=max_data_age_minutes,
        )

        strategy_type, strategy_version = _strategy_identity(strategy_spec)
        try:
            catalog_version = get_strategy_version(strategy_type, strategy_version)
        except ValueError as exc:
            raise AutomationError(STRATEGY_VERSION_UNKNOWN, str(exc)) from exc

        snapshot = self._research.load_market_snapshot(snapshot_id, owner_scope=owner_scope).snapshot
        if snapshot.symbol not in allowed_symbols:
            raise AutomationError(
                SYMBOL_NOT_ALLOWED,
                f"snapshot symbol {snapshot.symbol} is not in allowed_symbols",
            )
        if snapshot.market.value not in catalog_version.supported_markets:
            raise AutomationError(
                MARKET_NOT_SUPPORTED,
                f"strategy {strategy_type} v{strategy_version} does not support market {snapshot.market.value}",
            )

        config = self._repository.insert_config(
            owner_id=owner_id,
            name=name.strip(),
            provider=provider,
            account_ref=account_ref.strip(),
            strategy_type=strategy_type,
            strategy_version=strategy_version,
            strategy_spec=strategy_spec,
            snapshot_id=snapshot_id,
            allowed_symbols=allowed_symbols,
            limits=limits,
            now=now or datetime.now(UTC),
        )
        return config

    def get_config(
        self, config_id: int, *, owner_scope: int | None
    ) -> AutomationConfig:
        config = self._repository.get_config(config_id, owner_scope=owner_scope)
        if config is None:
            raise AutomationNotFoundError(f"automation config {config_id} not found")
        return config

    def list_configs(
        self, *, owner_scope: int | None
    ) -> tuple[AutomationConfig, ...]:
        return self._repository.list_configs(owner_scope=owner_scope)

    def activate_config(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        confirmed: bool,
        now: datetime | None = None,
    ) -> AutomationConfig:
        config = self.get_config(config_id, owner_scope=owner_scope)
        if not confirmed:
            raise AutomationError(CONFIRMATION_REQUIRED, "activation requires explicit confirmation")
        if config.status not in {ConfigStatus.DRAFT, ConfigStatus.PAUSED}:
            raise AutomationError(
                CONFIG_STATUS_INVALID,
                f"config in status {config.status.value} cannot be activated",
            )
        if self._repository.global_stop_active():
            raise AutomationForbiddenError(
                GLOBAL_STOP_ACTIVE, "global stop is active; automation cannot be enabled"
            )
        self._require_selected_version(config, owner_scope=owner_scope)
        self._require_fresh_snapshot(
            config, owner_scope=owner_scope, now=now or datetime.now(UTC)
        )

        activated_at = now or datetime.now(UTC)
        updated = self._repository.set_config_status(
            config_id,
            status=ConfigStatus.ACTIVE,
            now=activated_at,
            event_kind="config_activated",
            event_payload={
                "confirmed": True,
                "strategy_type": config.strategy_type,
                "strategy_version": config.strategy_version,
                "snapshot_id": config.snapshot_id,
            },
            activated_at=activated_at,
        )
        if updated is None:
            raise AutomationNotFoundError(f"automation config {config_id} not found")
        return updated

    def pause_config(
        self, config_id: int, *, owner_scope: int | None, now: datetime | None = None
    ) -> AutomationConfig:
        config = self.get_config(config_id, owner_scope=owner_scope)
        if config.status != ConfigStatus.ACTIVE:
            raise AutomationError(
                CONFIG_STATUS_INVALID, f"config in status {config.status.value} cannot be paused"
            )
        return self._transition(
            config,
            ConfigStatus.PAUSED,
            "config_paused",
            {"reason": "user requested pause"},
            now=now,
        )

    def resume_config(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        confirmed: bool,
        now: datetime | None = None,
    ) -> AutomationConfig:
        config = self.get_config(config_id, owner_scope=owner_scope)
        if not confirmed:
            raise AutomationError(CONFIRMATION_REQUIRED, "resume requires explicit confirmation")
        if config.status not in {ConfigStatus.PAUSED, ConfigStatus.STOPPED}:
            raise AutomationError(
                CONFIG_STATUS_INVALID, f"config in status {config.status.value} cannot be resumed"
            )
        if self._repository.global_stop_active():
            raise AutomationForbiddenError(
                GLOBAL_STOP_ACTIVE, "global stop is active; automation cannot be resumed"
            )
        self._require_selected_version(config, owner_scope=owner_scope)
        self._require_fresh_snapshot(
            config, owner_scope=owner_scope, now=now or datetime.now(UTC)
        )
        return self._transition(
            config,
            ConfigStatus.ACTIVE,
            "config_resumed",
            {"confirmed": True},
            now=now,
        )

    def stop_config(
        self, config_id: int, *, owner_scope: int | None, now: datetime | None = None
    ) -> AutomationConfig:
        config = self.get_config(config_id, owner_scope=owner_scope)
        if config.status == ConfigStatus.STOPPED:
            return config
        return self._transition(
            config,
            ConfigStatus.STOPPED,
            "personal_stop",
            {"new_commands_blocked": True},
            now=now,
            stopped=True,
        )

    def set_global_stop(
        self, *, actor: str, now: datetime | None = None
    ) -> bool:
        return self._repository.set_global_stop(
            active=True, actor=actor, now=now or datetime.now(UTC)
        )

    def global_stop_active(self) -> bool:
        return self._repository.global_stop_active()

    def submit_signal(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        idempotency_key: str,
        now: datetime | None = None,
    ) -> AutomationCommandResult:
        config = self.get_config(config_id, owner_scope=owner_scope)
        if not idempotency_key.strip():
            raise AutomationError(FIELD_REQUIRED, "idempotency_key is required")

        existing = self._repository.find_order(
            config_id=config_id,
            idempotency_key=idempotency_key.strip(),
            owner_scope=owner_scope,
        )
        if existing is not None:
            return AutomationCommandResult(
                config=config,
                signal=None,
                order=existing,
                command_created=False,
                reason="idempotent replay",
            )

        if config.status != ConfigStatus.ACTIVE:
            raise AutomationError(
                CONFIG_STATUS_INVALID,
                f"config in status {config.status.value} cannot submit commands",
            )
        if self._repository.global_stop_active():
            raise AutomationForbiddenError(
                GLOBAL_STOP_ACTIVE, "global stop blocks new commands"
            )

        current_time = now or datetime.now(UTC)
        loaded = self._research.load_market_snapshot(config.snapshot_id, owner_scope=owner_scope)
        self._require_fresh_snapshot(
            config, owner_scope=owner_scope, loaded=loaded, now=current_time
        )
        signal = self._generate_signal(config, loaded)
        if signal is None:
            self._repository.insert_event(
                config_id=config.id,
                order_id=None,
                owner_id=config.owner_id,
                kind="signal_received",
                payload={
                    "source_data_version": loaded.snapshot.content_hash,
                    "signal": "HOLD",
                    "reason": "No actionable strategy signal with a next-open execution price.",
                },
                now=current_time,
            )
            return AutomationCommandResult(
                config=config,
                signal=None,
                order=None,
                command_created=False,
                reason="strategy signal is HOLD",
            )

        notional = (config.limits.order_quantity * signal.execution_price).quantize(Decimal("0.01"))
        self._pretrade(config, signal=signal, notional=notional, now=current_time)

        order = self._repository.insert_order(
            config=config,
            idempotency_key=idempotency_key.strip(),
            signal_id=signal.signal_id,
            symbol=signal.symbol,
            side=signal.side,
            quantity=config.limits.order_quantity,
            price=signal.execution_price,
            notional=notional,
            signal=signal.to_json(),
            now=current_time,
        )
        request = self._broker_request(order)
        try:
            state = self._adapter.submit(request)
        except Exception as exc:
            failed = self._repository.update_order(
                order.id,
                status=OrderStatus.FAILED,
                external_order_id=order.external_order_id,
                filled_quantity=Decimal(0),
                average_price=None,
                now=current_time,
                event_kind="adapter_error",
                event_payload={"error": str(exc), "provider": config.provider},
            )
            if failed is None:
                raise AutomationNotFoundError(f"automation order {order.id} not found") from exc
            raise AutomationError("ADAPTER_ERROR", str(exc)) from exc

        updated = self._repository.update_order(
            order.id,
            status=state.status,
            external_order_id=state.external_order_id,
            filled_quantity=state.filled_quantity,
            average_price=state.average_price,
            now=current_time,
            event_kind="command_submitted",
            event_payload={
                "provider": config.provider,
                "external_order_id": state.external_order_id,
                "status": state.status.value,
                "filled_quantity": str(state.filled_quantity),
                "average_price": str(state.average_price) if state.average_price else None,
                "detail": state.detail,
            },
        )
        if updated is None:
            raise AutomationNotFoundError(f"automation order {order.id} not found")
        return AutomationCommandResult(
            config=config,
            signal=signal,
            order=updated,
            command_created=True,
            reason="sandbox command submitted",
        )

    def list_orders(
        self, config_id: int, *, owner_scope: int | None
    ):
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_orders(config_id, owner_scope=owner_scope)

    def get_order(self, order_id: int, *, owner_scope: int | None):
        order = self._repository.get_order(order_id, owner_scope=owner_scope)
        if order is None:
            raise AutomationNotFoundError(f"automation order {order_id} not found")
        return order

    def reconcile_order(
        self, order_id: int, *, owner_scope: int | None, now: datetime | None = None
    ):
        order = self.get_order(order_id, owner_scope=owner_scope)
        config = self.get_config(order.config_id, owner_scope=owner_scope)
        state = self._adapter.status(self._broker_request(order))
        current_time = now or datetime.now(UTC)
        updated = self._repository.update_order(
            order.id,
            status=state.status,
            external_order_id=state.external_order_id,
            filled_quantity=state.filled_quantity,
            average_price=state.average_price,
            now=current_time,
            event_kind="order_reconciled",
            event_payload={
                "provider": config.provider,
                "external_order_id": state.external_order_id,
                "local_status": order.status.value,
                "adapter_status": state.status.value,
                "detail": state.detail,
            },
            reconciled_at=current_time,
        )
        if updated is None:
            raise AutomationNotFoundError(f"automation order {order_id} not found")
        return updated

    def cancel_order(
        self,
        order_id: int,
        *,
        owner_scope: int | None,
        confirmed: bool,
        now: datetime | None = None,
    ):
        if not confirmed:
            raise AutomationError(CONFIRMATION_REQUIRED, "cancel requires explicit confirmation")
        order = self.get_order(order_id, owner_scope=owner_scope)
        if order.status in {
            OrderStatus.FILLED,
            OrderStatus.CANCELED,
            OrderStatus.FAILED,
        }:
            self._repository.insert_event(
                config_id=order.config_id,
                order_id=order.id,
                owner_id=order.owner_id,
                kind="order_cancel_rejected",
                payload={
                    "status": order.status.value,
                    "reason": ORDER_NOT_CANCELLABLE,
                },
                now=now or datetime.now(UTC),
            )
            raise AutomationError(
                ORDER_NOT_CANCELLABLE,
                f"order in status {order.status.value} cannot be canceled",
            )
        config = self.get_config(order.config_id, owner_scope=owner_scope)
        state = self._adapter.cancel(self._broker_request(order))
        current_time = now or datetime.now(UTC)
        updated = self._repository.update_order(
            order.id,
            status=state.status,
            external_order_id=state.external_order_id,
            filled_quantity=state.filled_quantity,
            average_price=state.average_price,
            now=current_time,
            event_kind="order_canceled" if state.status == OrderStatus.CANCELED else "order_cancel_failed",
            event_payload={
                "provider": config.provider,
                "external_order_id": state.external_order_id,
                "status": state.status.value,
                "detail": state.detail,
            },
        )
        if updated is None:
            raise AutomationNotFoundError(f"automation order {order_id} not found")
        return updated

    def list_events(self, config_id: int, *, owner_scope: int | None):
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_events(config_id, owner_scope=owner_scope)

    def _transition(
        self,
        config: AutomationConfig,
        status: ConfigStatus,
        event_kind: str,
        payload: dict,
        *,
        now: datetime | None,
        stopped: bool = False,
    ) -> AutomationConfig:
        current_time = now or datetime.now(UTC)
        updated = self._repository.set_config_status(
            config.id,
            status=status,
            now=current_time,
            event_kind=event_kind,
            event_payload=payload,
            activated_at=current_time if status == ConfigStatus.ACTIVE else None,
            stopped_at=current_time if stopped else None,
        )
        if updated is None:
            raise AutomationNotFoundError(f"automation config {config.id} not found")
        return updated

    def _require_selected_version(
        self, config: AutomationConfig, *, owner_scope: int | None
    ) -> None:
        selection = self._research.get_latest_strategy_selection(owner_scope=owner_scope)
        if selection is None:
            raise AutomationError(
                STRATEGY_SELECTION_MISMATCH,
                "explicit strategy version selection is required before automation",
            )
        if (
            selection.strategy_type != config.strategy_type
            or selection.strategy_version != config.strategy_version
        ):
            raise AutomationError(
                STRATEGY_SELECTION_MISMATCH,
                (
                    f"selected {selection.strategy_type} v{selection.strategy_version}, "
                    f"but config uses {config.strategy_type} v{config.strategy_version}"
                ),
            )

    def _require_fresh_snapshot(
        self,
        config: AutomationConfig,
        *,
        owner_scope: int | None,
        loaded: LoadedMarketDataSnapshot | None = None,
        now: datetime,
    ) -> None:
        snapshot = (
            loaded.snapshot
            if loaded is not None
            else self._research.load_market_snapshot(
                config.snapshot_id, owner_scope=owner_scope
            ).snapshot
        )
        age = now - snapshot.as_of
        if age > timedelta(minutes=config.limits.max_data_age_minutes):
            raise AutomationError(
                DATA_STALE,
                (
                    f"snapshot age {int(age.total_seconds() / 60)} minutes exceeds "
                    f"max_data_age_minutes={config.limits.max_data_age_minutes}"
                ),
            )

    def _generate_signal(
        self, config: AutomationConfig, loaded: LoadedMarketDataSnapshot
    ) -> AutomationSignal | None:
        candles = loaded.market_data.candles
        if len(candles) < 2:
            raise AutomationError(NO_EXECUTABLE_SIGNAL, "snapshot needs two candles for next-open execution")

        strategy = build_strategy(config.strategy_spec, seed=0)
        signal = Signal.HOLD
        signal_candle = None
        for candle in candles[:-1]:
            signal = strategy.on_candle(candle)
            signal_candle = candle
        if signal_candle is None or signal == Signal.HOLD:
            return None

        execution_candle = candles[-1]
        side = OrderSide.BUY if signal == Signal.BUY else OrderSide.SELL
        execution_price = Decimal(str(execution_candle.open))
        identity = "|".join(
            (
                str(config.id),
                config.strategy_type,
                str(config.strategy_version),
                loaded.snapshot.content_hash,
                signal_candle.timestamp.isoformat(),
                side.value,
                str(execution_price),
            )
        )
        return AutomationSignal(
            signal_id=hashlib.sha256(identity.encode("utf-8")).hexdigest(),
            config_id=config.id,
            strategy_type=config.strategy_type,
            strategy_version=config.strategy_version,
            symbol=loaded.snapshot.symbol,
            side=side,
            signal_timestamp=signal_candle.timestamp,
            execution_timestamp=execution_candle.timestamp,
            execution_price=execution_price,
            source_data_version=loaded.snapshot.content_hash,
            reason="Latest strategy signal with an available next-open execution price",
        )

    def _pretrade(
        self,
        config: AutomationConfig,
        *,
        signal: AutomationSignal,
        notional: Decimal,
        now: datetime,
    ) -> None:
        if signal.symbol not in config.allowed_symbols:
            raise AutomationError(
                SYMBOL_NOT_ALLOWED, f"signal symbol {signal.symbol} is not allowed"
            )
        if notional > config.limits.max_order_notional:
            raise AutomationError(
                LIMIT_EXCEEDED,
                f"order notional {notional} exceeds max_order_notional {config.limits.max_order_notional}",
            )
        usage = self._repository.usage(config.id, now=now)
        if usage.order_count + 1 > config.limits.daily_order_limit:
            raise AutomationError(
                LIMIT_EXCEEDED,
                f"daily order count {usage.order_count + 1} exceeds limit {config.limits.daily_order_limit}",
            )
        if usage.daily_notional + notional > config.limits.daily_notional_limit:
            raise AutomationError(
                LIMIT_EXCEEDED,
                (
                    f"daily notional {usage.daily_notional + notional} exceeds limit "
                    f"{config.limits.daily_notional_limit}"
                ),
            )
        if usage.gross_notional + notional > config.limits.gross_exposure_limit:
            raise AutomationError(
                LIMIT_EXCEEDED,
                (
                    f"gross notional {usage.gross_notional + notional} exceeds limit "
                    f"{config.limits.gross_exposure_limit}"
                ),
            )

    def _broker_request(self, order) -> BrokerOrderRequest:
        return BrokerOrderRequest(
            config_id=order.config_id,
            order_id=order.id,
            idempotency_key=order.idempotency_key,
            symbol=order.symbol,
            side=order.side,
            quantity=order.quantity,
            price=order.price,
            notional=order.notional,
            current_status=order.status,
            external_order_id=order.external_order_id,
            submitted_at=order.created_at,
            signal=order.signal,
        )
