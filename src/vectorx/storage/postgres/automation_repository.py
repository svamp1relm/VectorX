"""PostgreSQL persistence for sandbox automation (stage 7)."""

from datetime import datetime
from decimal import Decimal

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vectorx.automation.models import (
    AutomationConfig,
    AutomationEvent,
    AutomationLimits,
    AutomationOrder,
    AutomationUsage,
    ConfigStatus,
    OrderSide,
    OrderStatus,
)
from vectorx.experiments.spec import HistoricalStrategySpec

_strategy_spec_adapter = TypeAdapter(HistoricalStrategySpec)
from vectorx.storage.postgres.automation_models import (
    AutomationConfigRow,
    AutomationEventRow,
    AutomationGlobalStopRow,
    AutomationOrderRow,
)


def _owned(row_owner_id: int | None, owner_scope: int | None) -> bool:
    return owner_scope is None or row_owner_id == owner_scope


def _config_from_row(row: AutomationConfigRow) -> AutomationConfig:
    return AutomationConfig(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        provider=row.provider,
        account_ref=row.account_ref,
        status=ConfigStatus(row.status),
        strategy_type=row.strategy_type,
        strategy_version=row.strategy_version,
        strategy_spec=_strategy_spec_adapter.validate_python(row.strategy_spec),
        snapshot_id=row.snapshot_id,
        allowed_symbols=tuple(row.allowed_symbols),
        limits=AutomationLimits(
            order_quantity=row.order_quantity,
            max_order_notional=row.max_order_notional,
            daily_notional_limit=row.daily_notional_limit,
            gross_exposure_limit=row.gross_exposure_limit,
            daily_order_limit=row.daily_order_limit,
            max_data_age_minutes=row.max_data_age_minutes,
        ),
        created_at=row.created_at,
        activated_at=row.activated_at,
        stopped_at=row.stopped_at,
    )


def _order_from_row(row: AutomationOrderRow) -> AutomationOrder:
    return AutomationOrder(
        id=row.id,
        config_id=row.config_id,
        owner_id=row.owner_id,
        idempotency_key=row.idempotency_key,
        signal_id=row.signal_id,
        symbol=row.symbol,
        side=OrderSide(row.side),
        quantity=row.quantity,
        price=row.price,
        notional=row.notional,
        status=OrderStatus(row.status),
        external_order_id=row.external_order_id,
        filled_quantity=row.filled_quantity,
        average_price=row.average_price,
        signal=row.signal,
        created_at=row.created_at,
        updated_at=row.updated_at,
        reconciled_at=row.reconciled_at,
    )


def _event_from_row(row: AutomationEventRow) -> AutomationEvent:
    return AutomationEvent(
        id=row.id,
        config_id=row.config_id,
        order_id=row.order_id,
        owner_id=row.owner_id,
        kind=row.kind,
        payload=row.payload,
        created_at=row.created_at,
    )


class PostgresAutomationRepository:
    """Automation storage backed by SQLAlchemy."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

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
    ) -> AutomationConfig:
        with Session(self._engine) as session:
            row = AutomationConfigRow(
                owner_id=owner_id,
                name=name,
                provider=provider,
                account_ref=account_ref,
                status=ConfigStatus.DRAFT.value,
                strategy_type=strategy_type,
                strategy_version=strategy_version,
                strategy_spec=strategy_spec.model_dump(mode="json"),
                snapshot_id=snapshot_id,
                allowed_symbols=list(allowed_symbols),
                order_quantity=limits.order_quantity,
                max_order_notional=limits.max_order_notional,
                daily_notional_limit=limits.daily_notional_limit,
                gross_exposure_limit=limits.gross_exposure_limit,
                daily_order_limit=limits.daily_order_limit,
                max_data_age_minutes=limits.max_data_age_minutes,
                created_at=now,
            )
            session.add(row)
            session.flush()
            session.add(
                AutomationEventRow(
                    config_id=row.id,
                    order_id=None,
                    owner_id=owner_id,
                    kind="config_created",
                    payload={
                        "provider": provider,
                        "snapshot_id": snapshot_id,
                        "strategy_type": strategy_type,
                        "strategy_version": strategy_version,
                        "allowed_symbols": list(allowed_symbols),
                    },
                    created_at=now,
                )
            )
            session.commit()
            return _config_from_row(row)

    def get_config(
        self, config_id: int, *, owner_scope: int | None
    ) -> AutomationConfig | None:
        with Session(self._engine) as session:
            row = session.get(AutomationConfigRow, config_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _config_from_row(row)

    def list_configs(
        self, *, owner_scope: int | None
    ) -> tuple[AutomationConfig, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(AutomationConfigRow).order_by(AutomationConfigRow.id)
            ).all()
            return tuple(
                _config_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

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
    ) -> AutomationConfig | None:
        with Session(self._engine) as session:
            row = session.get(AutomationConfigRow, config_id)
            if row is None:
                return None
            previous_status = row.status
            row.status = status.value
            if activated_at is not None:
                row.activated_at = activated_at
            if stopped_at is not None:
                row.stopped_at = stopped_at
            session.add(
                AutomationEventRow(
                    config_id=config_id,
                    order_id=None,
                    owner_id=row.owner_id,
                    kind=event_kind,
                    payload={
                        **event_payload,
                        "from_status": previous_status,
                        "to_status": status.value,
                    },
                    created_at=now,
                )
            )
            session.commit()
            return _config_from_row(row)

    def find_order(
        self,
        *,
        config_id: int,
        idempotency_key: str,
        owner_scope: int | None,
    ) -> AutomationOrder | None:
        with Session(self._engine) as session:
            row = session.scalar(
                select(AutomationOrderRow).where(
                    AutomationOrderRow.config_id == config_id,
                    AutomationOrderRow.idempotency_key == idempotency_key,
                )
            )
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _order_from_row(row)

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
    ) -> AutomationOrder:
        with Session(self._engine) as session:
            row = AutomationOrderRow(
                config_id=config.id,
                owner_id=config.owner_id,
                idempotency_key=idempotency_key,
                signal_id=signal_id,
                symbol=symbol,
                side=side.value,
                quantity=quantity,
                price=price,
                notional=notional,
                status=OrderStatus.CREATED.value,
                external_order_id=None,
                filled_quantity=Decimal(0),
                average_price=None,
                signal=signal,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
            session.flush()
            session.add(
                AutomationEventRow(
                    config_id=config.id,
                    order_id=row.id,
                    owner_id=config.owner_id,
                    kind="command_created",
                    payload={
                        "idempotency_key": idempotency_key,
                        "signal_id": signal_id,
                        "symbol": symbol,
                        "side": side.value,
                        "quantity": str(quantity),
                        "price": str(price),
                        "notional": str(notional),
                    },
                    created_at=now,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = self.find_order(
                    config_id=config.id,
                    idempotency_key=idempotency_key,
                    owner_scope=config.owner_id,
                )
                if existing is None:
                    raise
                return existing
            return _order_from_row(row)

    def get_order(
        self, order_id: int, *, owner_scope: int | None
    ) -> AutomationOrder | None:
        with Session(self._engine) as session:
            row = session.get(AutomationOrderRow, order_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _order_from_row(row)

    def list_orders(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[AutomationOrder, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(AutomationOrderRow)
                .where(AutomationOrderRow.config_id == config_id)
                .order_by(AutomationOrderRow.id)
            ).all()
            return tuple(
                _order_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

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
    ) -> AutomationOrder | None:
        with Session(self._engine) as session:
            row = session.get(AutomationOrderRow, order_id)
            if row is None:
                return None
            previous_status = row.status
            row.status = status.value
            row.external_order_id = external_order_id
            row.filled_quantity = filled_quantity
            row.average_price = average_price
            row.updated_at = now
            if reconciled_at is not None:
                row.reconciled_at = reconciled_at
            session.add(
                AutomationEventRow(
                    config_id=row.config_id,
                    order_id=row.id,
                    owner_id=row.owner_id,
                    kind=event_kind,
                    payload={
                        **event_payload,
                        "from_status": previous_status,
                        "to_status": status.value,
                    },
                    created_at=now,
                )
            )
            session.commit()
            return _order_from_row(row)

    def insert_event(
        self,
        *,
        config_id: int,
        order_id: int | None,
        owner_id: int | None,
        kind: str,
        payload: dict,
        now: datetime,
    ) -> AutomationEvent:
        with Session(self._engine) as session:
            row = AutomationEventRow(
                config_id=config_id,
                order_id=order_id,
                owner_id=owner_id,
                kind=kind,
                payload=payload,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _event_from_row(row)

    def list_events(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[AutomationEvent, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(AutomationEventRow)
                .where(AutomationEventRow.config_id == config_id)
                .order_by(AutomationEventRow.id)
            ).all()
            return tuple(
                _event_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def usage(self, config_id: int, *, now: datetime) -> AutomationUsage:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(AutomationOrderRow).where(AutomationOrderRow.config_id == config_id)
            ).all()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        order_count = sum(1 for row in rows if row.created_at >= day_start)
        daily_notional = sum(
            (
                row.notional
                for row in rows
                if row.created_at >= day_start and row.status != OrderStatus.FAILED.value
            ),
            Decimal(0),
        )
        gross_notional = sum(
            (
                row.notional
                for row in rows
                if row.status
                not in {OrderStatus.FAILED.value, OrderStatus.CANCELED.value}
            ),
            Decimal(0),
        )
        return AutomationUsage(
            order_count=order_count,
            daily_notional=daily_notional,
            gross_notional=gross_notional,
        )

    def global_stop_active(self) -> bool:
        with Session(self._engine) as session:
            row = session.get(AutomationGlobalStopRow, 1)
            return bool(row is not None and row.active)

    def set_global_stop(
        self, *, active: bool, actor: str, now: datetime
    ) -> bool:
        with Session(self._engine) as session:
            row = session.get(AutomationGlobalStopRow, 1)
            if row is None:
                row = AutomationGlobalStopRow(
                    id=1, active=active, actor=actor, updated_at=now
                )
                session.add(row)
                changed = True
            else:
                changed = row.active != active
                row.active = active
                row.actor = actor
                row.updated_at = now
            session.commit()
            return changed
