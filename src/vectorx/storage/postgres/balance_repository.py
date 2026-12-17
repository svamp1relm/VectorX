"""PostgreSQL persistence for the target-balance contour (stage 5).

Implements `vectorx.balance.repository.BalanceRepository`. Rule versions
are append-only: `insert_version` never updates an existing row, and
activation flips statuses in one transaction so a config never holds two
active versions. Scoped reads follow the stage-1 `_owned` convention.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from vectorx.balance.models import (
    BalanceConfig,
    Classification,
    ClassTarget,
    ConfigConstraints,
    ConfigStatus,
    ConfigVersion,
    ConstraintCode,
    VersionStatus,
)
from vectorx.balance.repository import ClassTargetInput
from vectorx.balance.signals import (
    BalanceNotification,
    BalanceSignal,
    DecisionKind,
    NotificationPrefs,
    SignalDecision,
    SignalStatus,
)
from vectorx.balance.whatif import (
    BalancePlan,
    WhatIfInputs,
    WhatIfOperation,
    WhatIfResult,
    inputs_from_json,
    inputs_to_json,
    operation_from_json,
    operation_to_json,
    result_from_json,
    result_to_json,
)
from vectorx.storage.postgres.balance_models import (
    BalanceClassificationRow,
    BalanceConfigRow,
    BalanceConfigVersionRow,
    BalanceNotificationPrefsRow,
    BalanceNotificationRow,
    BalancePlanRow,
    BalanceScopeAccountRow,
    BalanceSignalDecisionRow,
    BalanceSignalRow,
    BalanceTargetRow,
)


def _owned(row_owner_id: int | None, scope_owner_id: int | None) -> bool:
    return scope_owner_id is None or row_owner_id == scope_owner_id


def _config_from_row(row: BalanceConfigRow) -> BalanceConfig:
    return BalanceConfig(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        note=row.note,
        status=ConfigStatus(row.status),
        created_at=row.created_at,
        archived_at=row.archived_at,
    )


def _version_from_row(
    row: BalanceConfigVersionRow, targets: Sequence[BalanceTargetRow]
) -> ConfigVersion:
    return ConfigVersion(
        id=row.id,
        config_id=row.config_id,
        version=row.version,
        supersedes_id=row.supersedes_id,
        status=VersionStatus(row.status),
        targets=tuple(
            ClassTarget(
                class_name=target.class_name,
                target_share=target.target_share,
                tolerance_pp=target.tolerance_pp,
            )
            for target in sorted(targets, key=lambda target: target.id)
        ),
        review_horizon_days=row.review_horizon_days,
        constraints=ConfigConstraints(
            codes=tuple(
                code for code in row.constraint_codes
                if code in {member.value for member in ConstraintCode}
            ),
            expense_limit=row.expense_limit,
        ),
        created_at=row.created_at,
        activated_at=row.activated_at,
    )


def _classification_from_row(row: BalanceClassificationRow) -> Classification:
    return Classification(
        id=row.id,
        config_id=row.config_id,
        position_id=row.position_id,
        class_name=row.class_name,
        created_at=row.created_at,
    )


def _plan_from_row(row: BalancePlanRow) -> BalancePlan:
    return BalancePlan(
        id=row.id,
        config_id=row.config_id,
        version_id=row.version_id,
        owner_id=row.owner_id,
        name=row.name,
        as_of=row.as_of,
        target_currency=row.target_currency,
        operations=tuple(operation_from_json(item) for item in row.operations),
        inputs=inputs_from_json(row.inputs),
        result=result_from_json(row.result),
        created_at=row.created_at,
    )


def _signal_from_row(row: BalanceSignalRow) -> BalanceSignal:
    return BalanceSignal(
        id=row.id,
        config_id=row.config_id,
        version_id=row.version_id,
        owner_id=row.owner_id,
        class_name=row.class_name,
        as_of=row.as_of,
        revision=row.revision,
        status=SignalStatus(row.status),
        detail=row.detail,
        created_at=row.created_at,
    )


def _decision_from_row(row: BalanceSignalDecisionRow) -> SignalDecision:
    return SignalDecision(
        id=row.id,
        signal_id=row.signal_id,
        owner_id=row.owner_id,
        decision=DecisionKind(row.decision),
        comment=row.comment,
        created_at=row.created_at,
    )


def _notification_from_row(row: BalanceNotificationRow) -> BalanceNotification:
    return BalanceNotification(
        id=row.id,
        owner_id=row.owner_id,
        kind=row.kind,
        signal_id=row.signal_id,
        payload=row.payload,
        created_at=row.created_at,
        read_at=row.read_at,
    )


class PostgresBalanceRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ---- configs -----------------------------------------------------------

    def insert_config(
        self, *, owner_id: int | None, name: str, note: str, now: datetime
    ) -> BalanceConfig:
        with Session(self._engine) as session:
            row = BalanceConfigRow(owner_id=owner_id, name=name, note=note, created_at=now)
            session.add(row)
            session.commit()
            return _config_from_row(row)

    def get_config(self, config_id: int, *, owner_scope: int | None) -> BalanceConfig | None:
        with Session(self._engine) as session:
            row = session.get(BalanceConfigRow, config_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            return _config_from_row(row)

    def list_configs(
        self, *, owner_scope: int | None, include_archived: bool
    ) -> tuple[BalanceConfig, ...]:
        with Session(self._engine) as session:
            statement = select(BalanceConfigRow).order_by(BalanceConfigRow.id)
            if not include_archived:
                statement = statement.where(
                    BalanceConfigRow.status == ConfigStatus.OPEN.value
                )
            return tuple(
                _config_from_row(row)
                for row in session.scalars(statement).all()
                if _owned(row.owner_id, owner_scope)
            )

    def archive_config(self, config_id: int, *, now: datetime) -> BalanceConfig | None:
        with Session(self._engine) as session:
            row = session.get(BalanceConfigRow, config_id)
            if row is None:
                return None
            row.status = ConfigStatus.ARCHIVED.value
            row.archived_at = now
            session.commit()
            return _config_from_row(row)

    # ---- versions ----------------------------------------------------------

    def insert_version(
        self,
        *,
        config_id: int,
        version: int,
        supersedes_id: int | None,
        targets: Sequence[ClassTargetInput],
        review_horizon_days: int | None,
        constraint_codes: Sequence[str],
        expense_limit: Decimal | None,
        now: datetime,
    ) -> ConfigVersion:
        with Session(self._engine) as session:
            row = BalanceConfigVersionRow(
                config_id=config_id,
                version=version,
                supersedes_id=supersedes_id,
                review_horizon_days=review_horizon_days,
                constraint_codes=list(constraint_codes),
                expense_limit=expense_limit,
                created_at=now,
            )
            session.add(row)
            session.flush()
            session.add_all(
                BalanceTargetRow(
                    version_id=row.id,
                    class_name=target.class_name,
                    target_share=target.target_share,
                    tolerance_pp=target.tolerance_pp,
                )
                for target in targets
            )
            session.commit()
            return self._read_version(session, row.id)

    def _read_version(self, session: Session, version_id: int) -> ConfigVersion | None:
        row = session.get(BalanceConfigVersionRow, version_id)
        if row is None:
            return None
        targets = session.scalars(
            select(BalanceTargetRow).where(BalanceTargetRow.version_id == row.id)
        ).all()
        return _version_from_row(row, targets)

    def get_version(self, version_id: int) -> ConfigVersion | None:
        with Session(self._engine) as session:
            return self._read_version(session, version_id)

    def get_active_version(self, config_id: int) -> ConfigVersion | None:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceConfigVersionRow).where(
                    BalanceConfigVersionRow.config_id == config_id,
                    BalanceConfigVersionRow.status == VersionStatus.ACTIVE.value,
                )
            ).first()
            if row is None:
                return None
            return self._read_version(session, row.id)

    def list_versions(self, config_id: int) -> tuple[ConfigVersion, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceConfigVersionRow)
                .where(BalanceConfigVersionRow.config_id == config_id)
                .order_by(BalanceConfigVersionRow.version.desc())
            ).all()
            return tuple(self._read_version(session, row.id) for row in rows)

    def activate_version(
        self, version_id: int, *, supersede_ids: Sequence[int], now: datetime
    ) -> ConfigVersion | None:
        with Session(self._engine) as session:
            row = session.get(BalanceConfigVersionRow, version_id)
            if row is None:
                return None
            for supersede_id in supersede_ids:
                previous = session.get(BalanceConfigVersionRow, supersede_id)
                if previous is not None:
                    previous.status = VersionStatus.SUPERSEDED.value
            row.status = VersionStatus.ACTIVE.value
            row.activated_at = now
            session.commit()
            return self._read_version(session, row.id)

    # ---- scope and classification -------------------------------------------

    def replace_scope(self, config_id: int, account_ids: Sequence[int]) -> None:
        with Session(self._engine) as session:
            session.execute(
                delete(BalanceScopeAccountRow).where(
                    BalanceScopeAccountRow.config_id == config_id
                )
            )
            session.add_all(
                BalanceScopeAccountRow(config_id=config_id, account_id=account_id)
                for account_id in account_ids
            )
            session.commit()

    def list_scope(self, config_id: int) -> tuple[int, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceScopeAccountRow)
                .where(BalanceScopeAccountRow.config_id == config_id)
                .order_by(BalanceScopeAccountRow.account_id)
            ).all()
            return tuple(row.account_id for row in rows)

    def set_classification(
        self, *, config_id: int, position_id: int, class_name: str, now: datetime
    ) -> Classification:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceClassificationRow).where(
                    BalanceClassificationRow.config_id == config_id,
                    BalanceClassificationRow.position_id == position_id,
                )
            ).first()
            if row is None:
                row = BalanceClassificationRow(
                    config_id=config_id,
                    position_id=position_id,
                    class_name=class_name,
                    created_at=now,
                )
                session.add(row)
            else:
                row.class_name = class_name
            session.commit()
            return _classification_from_row(row)

    def delete_classification(self, *, config_id: int, position_id: int) -> None:
        with Session(self._engine) as session:
            session.execute(
                delete(BalanceClassificationRow).where(
                    BalanceClassificationRow.config_id == config_id,
                    BalanceClassificationRow.position_id == position_id,
                )
            )
            session.commit()

    def list_classifications(self, config_id: int) -> tuple[Classification, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceClassificationRow)
                .where(BalanceClassificationRow.config_id == config_id)
                .order_by(BalanceClassificationRow.position_id)
            ).all()
            return tuple(_classification_from_row(row) for row in rows)

    # ---- what-if plans (step 3) ----------------------------------------------

    def insert_plan(
        self,
        *,
        config_id: int,
        version_id: int,
        owner_id: int | None,
        name: str,
        as_of: date,
        target_currency: str,
        operations: Sequence[WhatIfOperation],
        inputs: WhatIfInputs,
        result: WhatIfResult,
        now: datetime,
    ) -> BalancePlan:
        with Session(self._engine) as session:
            row = BalancePlanRow(
                config_id=config_id,
                version_id=version_id,
                owner_id=owner_id,
                name=name,
                as_of=as_of,
                target_currency=target_currency,
                operations=[operation_to_json(operation) for operation in operations],
                inputs=inputs_to_json(inputs),
                result=result_to_json(result),
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _plan_from_row(row)

    def list_plans(self, config_id: int, *, owner_scope: int | None) -> tuple[BalancePlan, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalancePlanRow)
                .where(BalancePlanRow.config_id == config_id)
                .order_by(BalancePlanRow.id)
            ).all()
            return tuple(
                _plan_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    # ---- deviation signals (step 4) ------------------------------------------

    def insert_signal(
        self,
        *,
        config_id: int,
        version_id: int,
        owner_id: int | None,
        class_name: str,
        as_of: date,
        revision: int,
        detail: dict,
        now: datetime,
    ) -> BalanceSignal:
        with Session(self._engine) as session:
            row = BalanceSignalRow(
                config_id=config_id,
                version_id=version_id,
                owner_id=owner_id,
                class_name=class_name,
                as_of=as_of,
                revision=revision,
                status=SignalStatus.OPEN.value,
                detail=detail,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _signal_from_row(row)

    def get_latest_signal(
        self, *, config_id: int, version_id: int, class_name: str, as_of: date
    ) -> BalanceSignal | None:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceSignalRow)
                .where(
                    BalanceSignalRow.config_id == config_id,
                    BalanceSignalRow.version_id == version_id,
                    BalanceSignalRow.class_name == class_name,
                    BalanceSignalRow.as_of == as_of,
                )
                .order_by(BalanceSignalRow.revision.desc())
            ).first()
            return _signal_from_row(row) if row is not None else None

    def mark_signal_recalculated(self, signal_id: int, *, now: datetime) -> None:
        with Session(self._engine) as session:
            row = session.get(BalanceSignalRow, signal_id)
            if row is not None and row.status == SignalStatus.OPEN.value:
                row.status = SignalStatus.RECALCULATED.value
                session.commit()

    def list_signals(self, config_id: int, *, owner_scope: int | None) -> tuple[BalanceSignal, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceSignalRow)
                .where(BalanceSignalRow.config_id == config_id)
                .order_by(BalanceSignalRow.id)
            ).all()
            return tuple(
                _signal_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def get_signal(self, signal_id: int) -> BalanceSignal | None:
        with Session(self._engine) as session:
            row = session.get(BalanceSignalRow, signal_id)
            return _signal_from_row(row) if row is not None else None

    # ---- decisions and in-app notifications (step 5) --------------------------

    def insert_decision(
        self,
        *,
        signal_id: int,
        owner_id: int | None,
        decision: str,
        comment: str,
        now: datetime,
    ) -> SignalDecision:
        with Session(self._engine) as session:
            row = BalanceSignalDecisionRow(
                signal_id=signal_id,
                owner_id=owner_id,
                decision=decision,
                comment=comment,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _decision_from_row(row)

    def get_latest_decision(self, signal_id: int) -> SignalDecision | None:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceSignalDecisionRow)
                .where(BalanceSignalDecisionRow.signal_id == signal_id)
                .order_by(BalanceSignalDecisionRow.id.desc())
            ).first()
            return _decision_from_row(row) if row is not None else None

    def list_decisions(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[SignalDecision, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceSignalDecisionRow)
                .join(
                    BalanceSignalRow,
                    BalanceSignalDecisionRow.signal_id == BalanceSignalRow.id,
                )
                .where(BalanceSignalRow.config_id == config_id)
                .order_by(BalanceSignalDecisionRow.id)
            ).all()
            return tuple(
                _decision_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def insert_notification(
        self,
        *,
        owner_id: int | None,
        kind: str,
        signal_id: int,
        payload: dict,
        now: datetime,
    ) -> tuple[BalanceNotification, bool]:
        with Session(self._engine) as session:
            existing = session.scalars(
                select(BalanceNotificationRow).where(
                    BalanceNotificationRow.kind == kind,
                    BalanceNotificationRow.signal_id == signal_id,
                )
            ).first()
            if existing is not None:
                return _notification_from_row(existing), False
            row = BalanceNotificationRow(
                owner_id=owner_id,
                kind=kind,
                signal_id=signal_id,
                payload=payload,
                created_at=now,
            )
            session.add(row)
            session.commit()
            return _notification_from_row(row), True

    def list_notifications(self, *, owner_scope: int | None) -> tuple[BalanceNotification, ...]:
        with Session(self._engine) as session:
            rows = session.scalars(
                select(BalanceNotificationRow).order_by(BalanceNotificationRow.id.desc())
            ).all()
            return tuple(
                _notification_from_row(row)
                for row in rows
                if _owned(row.owner_id, owner_scope)
            )

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None, now: datetime
    ) -> BalanceNotification | None:
        with Session(self._engine) as session:
            row = session.get(BalanceNotificationRow, notification_id)
            if row is None or not _owned(row.owner_id, owner_scope):
                return None
            if row.read_at is None:
                row.read_at = now
                session.commit()
            return _notification_from_row(row)

    def get_notification_prefs(self, owner_id: int | None) -> NotificationPrefs | None:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceNotificationPrefsRow).where(
                    BalanceNotificationPrefsRow.owner_id.is_(None)
                    if owner_id is None
                    else BalanceNotificationPrefsRow.owner_id == owner_id
                )
            ).first()
            if row is None:
                return None
            return NotificationPrefs(
                owner_id=row.owner_id,
                enabled_kinds=tuple(str(kind) for kind in row.enabled_kinds),
                updated_at=row.updated_at,
            )

    def upsert_notification_prefs(
        self, *, owner_id: int | None, enabled_kinds: Sequence[str], now: datetime
    ) -> NotificationPrefs:
        with Session(self._engine) as session:
            row = session.scalars(
                select(BalanceNotificationPrefsRow).where(
                    BalanceNotificationPrefsRow.owner_id.is_(None)
                    if owner_id is None
                    else BalanceNotificationPrefsRow.owner_id == owner_id
                )
            ).first()
            if row is None:
                row = BalanceNotificationPrefsRow(
                    owner_id=owner_id, enabled_kinds=list(enabled_kinds), updated_at=now
                )
                session.add(row)
            else:
                row.enabled_kinds = list(enabled_kinds)
                row.updated_at = now
            session.commit()
            return NotificationPrefs(
                owner_id=row.owner_id,
                enabled_kinds=tuple(str(kind) for kind in row.enabled_kinds),
                updated_at=row.updated_at,
            )
