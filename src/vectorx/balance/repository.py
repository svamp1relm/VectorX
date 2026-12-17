"""Storage protocol of the target-balance contour (stage 5).

The domain depends on this protocol only; the PostgreSQL implementation
lives in `vectorx.storage.postgres.balance_repository` (library-first).
Scoped reads follow the stage-1 convention: `owner_scope=None` is unscoped
(CLI / auth-disabled mode or admin), otherwise only rows of exactly that
owner are visible.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from vectorx.balance.models import BalanceConfig, Classification, ConfigVersion
from vectorx.balance.signals import (
    BalanceNotification,
    BalanceSignal,
    NotificationPrefs,
    SignalDecision,
)
from vectorx.balance.whatif import (
    BalancePlan,
    WhatIfInputs,
    WhatIfOperation,
    WhatIfResult,
)


@dataclass(frozen=True, slots=True)
class ClassTargetInput:
    class_name: str
    target_share: Decimal
    tolerance_pp: Decimal


class BalanceRepository(Protocol):
    # ---- configs -----------------------------------------------------------

    def insert_config(
        self, *, owner_id: int | None, name: str, note: str, now: datetime
    ) -> BalanceConfig: ...

    def get_config(self, config_id: int, *, owner_scope: int | None) -> BalanceConfig | None: ...

    def list_configs(
        self, *, owner_scope: int | None, include_archived: bool
    ) -> tuple[BalanceConfig, ...]: ...

    def archive_config(self, config_id: int, *, now: datetime) -> BalanceConfig | None: ...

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
    ) -> ConfigVersion: ...

    def get_version(self, version_id: int) -> ConfigVersion | None: ...

    def get_active_version(self, config_id: int) -> ConfigVersion | None: ...

    def list_versions(self, config_id: int) -> tuple[ConfigVersion, ...]: ...

    def activate_version(
        self, version_id: int, *, supersede_ids: Sequence[int], now: datetime
    ) -> ConfigVersion | None:
        """Mark the version ACTIVE and the given previous versions SUPERSEDED —
        one transaction, so a config never has two active versions."""
        ...

    # ---- scope and classification -------------------------------------------

    def replace_scope(self, config_id: int, account_ids: Sequence[int]) -> None: ...

    def list_scope(self, config_id: int) -> tuple[int, ...]: ...

    def set_classification(
        self, *, config_id: int, position_id: int, class_name: str, now: datetime
    ) -> Classification: ...

    def delete_classification(self, *, config_id: int, position_id: int) -> None: ...

    def list_classifications(self, config_id: int) -> tuple[Classification, ...]: ...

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
        """Append a saved what-if scenario; plans are never updated — the
        history stays append-only (S3.3)."""
        ...

    def list_plans(self, config_id: int, *, owner_scope: int | None) -> tuple[BalancePlan, ...]: ...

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
        detail: dict[str, Any],
        now: datetime,
    ) -> BalanceSignal:
        """Append one signal revision; rows are never updated in place except
        the `recalculated` mark — the history stays append-only (S3.2)."""
        ...

    def get_latest_signal(
        self, *, config_id: int, version_id: int, class_name: str, as_of: date
    ) -> BalanceSignal | None:
        """The highest-revision signal of one dedup key."""
        ...

    def mark_signal_recalculated(self, signal_id: int, *, now: datetime) -> None: ...

    def list_signals(self, config_id: int, *, owner_scope: int | None) -> tuple[BalanceSignal, ...]: ...

    def get_signal(self, signal_id: int) -> BalanceSignal | None: ...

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
        """Append a decision record; the history is never rewritten."""
        ...

    def get_latest_decision(self, signal_id: int) -> SignalDecision | None: ...

    def list_decisions(self, config_id: int, *, owner_scope: int | None) -> tuple[SignalDecision, ...]: ...

    def insert_notification(
        self,
        *,
        owner_id: int | None,
        kind: str,
        signal_id: int,
        payload: dict[str, Any],
        now: datetime,
    ) -> tuple[BalanceNotification, bool]:
        """Insert the in-app message or return the existing one — dedup by
        (kind, signal_id); the bool is True when a new row was created."""
        ...

    def list_notifications(self, *, owner_scope: int | None) -> tuple[BalanceNotification, ...]: ...

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None, now: datetime
    ) -> BalanceNotification | None: ...

    def get_notification_prefs(self, owner_id: int | None) -> NotificationPrefs | None: ...

    def upsert_notification_prefs(
        self, *, owner_id: int | None, enabled_kinds: Sequence[str], now: datetime
    ) -> NotificationPrefs: ...
