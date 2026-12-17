"""Application service of the target-balance contour (stage 5, step 1).

The user defines and confirms every rule (REG-03): VectorX never proposes
"recommended" shares. A configuration may be saved as an inconsistent draft
without signals; activation is a separate explicit action blocked by
validation issues (S3.1): the share sum must be 100%, tolerances
non-negative, rules unambiguous and every covered position classified.
New editions append versions — history is never rewritten.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

logger = logging.getLogger(__name__)

from vectorx.accounts.dashboard import is_stale
from vectorx.accounts.models import AssetKind, EntryStatus
from vectorx.accounts.repository import AccountsRepository
from vectorx.accounts.valuation import valuate_position
from vectorx.balance.deviation import (
    BalanceSnapshot,
    SnapshotStatus,
    build_snapshot,
)
from vectorx.balance.errors import (
    CLASS_DUPLICATE,
    CLASS_NAME_INVALID,
    CLASS_UNKNOWN,
    COMMENT_REQUIRED,
    CONFIG_ARCHIVED,
    CONFIRMATION_REQUIRED,
    DECISION_INVALID,
    DUPLICATE_VALUE,
    FIELD_REQUIRED,
    INVALID_AMOUNT,
    NO_ACTIVE_VERSION,
    POSITION_UNCLASSIFIED,
    SCOPE_EMPTY,
    SHARE_INVALID,
    SHARE_SUM_INVALID,
    TOLERANCE_NEGATIVE,
    UNKNOWN_CONSTRAINT,
    UNKNOWN_NOTIFICATION_KIND,
    VERSION_SUPERSEDED,
    ActivationValidationError,
    BalanceError,
    BalanceNotFoundError,
)
from vectorx.balance.models import (
    BalanceConfig,
    Classification,
    ConfigDetail,
    ConfigStatus,
    ConfigVersion,
    ConstraintCode,
    VersionStatus,
    utc_now,
)
from vectorx.balance.repository import BalanceRepository, ClassTargetInput
from vectorx.balance.signals import (
    NOTIFICATION_KINDS,
    NOTIFICATION_SIGNAL_CREATED,
    BalanceNotification,
    BalanceSignal,
    DecisionKind,
    NotificationPrefs,
    SignalDecision,
    SignalStatus,
    notification_payload,
    same_signal_payload,
    signal_detail,
)
from vectorx.balance.whatif import (
    TAX_RULE_JURISDICTION,
    TAX_RULE_KIND,
    BalancePlan,
    WhatIfEvaluation,
    WhatIfInputs,
    WhatIfOperation,
    simulate,
)
from vectorx.catalog.models import TaxRule
from vectorx.catalog.money import CALCULATION_CONTEXT

ONE = Decimal(1)


class TaxRuleProvider(Protocol):
    """Read access to the versioned tax rules of stage 3 (D-303); the
    catalog service satisfies this protocol structurally."""

    def get_tax_rule(self, kind: str, jurisdiction: str, on_date: date) -> TaxRule | None: ...


class BalanceService:
    def __init__(
        self,
        repository: BalanceRepository,
        accounts: AccountsRepository,
        now: Callable[[], datetime] = utc_now,
        tax_rules: TaxRuleProvider | None = None,
    ) -> None:
        self._repository = repository
        self._accounts = accounts
        self._now = now
        self._tax_rules = tax_rules

    # ---- configs -----------------------------------------------------------

    def create_config(
        self, *, owner_id: int | None, name: str, note: str = ""
    ) -> BalanceConfig:
        if not name.strip():
            raise BalanceError(FIELD_REQUIRED, "config name is required")
        return self._repository.insert_config(
            owner_id=owner_id, name=name.strip(), note=note, now=self._now()
        )

    def get_config(self, config_id: int, *, owner_scope: int | None) -> BalanceConfig:
        config = self._repository.get_config(config_id, owner_scope=owner_scope)
        if config is None:
            raise BalanceNotFoundError(f"balance config {config_id} not found")
        return config

    def list_configs(
        self, *, owner_scope: int | None, include_archived: bool = False
    ) -> tuple[BalanceConfig, ...]:
        return self._repository.list_configs(
            owner_scope=owner_scope, include_archived=include_archived
        )

    def archive_config(
        self, config_id: int, *, owner_scope: int | None, confirmed: bool
    ) -> BalanceConfig:
        """Archiving needs an explicit confirmation and preserves the record
        with its full history; an archived config produces no signals."""
        config = self.get_config(config_id, owner_scope=owner_scope)
        if config.status == ConfigStatus.ARCHIVED:
            return config
        if not confirmed:
            raise BalanceError(
                CONFIRMATION_REQUIRED,
                f"archiving balance config {config_id} requires an explicit confirmation",
            )
        archived = self._repository.archive_config(config_id, now=self._now())
        if archived is None:  # pragma: no cover - guarded by get_config
            raise BalanceNotFoundError(f"balance config {config_id} not found")
        return archived

    # ---- versions ----------------------------------------------------------

    def create_version(
        self,
        *,
        config_id: int,
        owner_scope: int | None,
        targets: Sequence[ClassTargetInput],
        review_horizon_days: int | None = None,
        constraint_codes: Sequence[str] = (),
        expense_limit: Decimal | None = None,
    ) -> ConfigVersion:
        """Append a new draft version; an inconsistent sum of shares is
        allowed here and blocks activation instead (S3.1). Class names must
        be non-empty and unique within the version."""
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        if not targets:
            raise BalanceError(FIELD_REQUIRED, "at least one class target is required")
        seen: set[str] = set()
        for target in targets:
            if not target.class_name.strip():
                raise BalanceError(CLASS_NAME_INVALID, "class name must be non-empty")
            if target.class_name in seen:
                raise BalanceError(
                    CLASS_DUPLICATE, f"duplicate class name {target.class_name!r}"
                )
            seen.add(target.class_name)
        for code in constraint_codes:
            if code not in {member.value for member in ConstraintCode}:
                raise BalanceError(UNKNOWN_CONSTRAINT, f"unknown constraint code {code!r}")
        if review_horizon_days is not None and review_horizon_days <= 0:
            raise BalanceError(
                FIELD_REQUIRED, "review_horizon_days must be positive when set"
            )
        if expense_limit is not None and expense_limit <= 0:
            raise BalanceError(
                SHARE_INVALID, f"expense_limit must be positive, got {expense_limit}"
            )
        versions = self._repository.list_versions(config_id)
        latest = versions[0] if versions else None
        return self._repository.insert_version(
            config_id=config_id,
            version=(latest.version + 1) if latest else 1,
            supersedes_id=latest.id if latest else None,
            targets=targets,
            review_horizon_days=review_horizon_days,
            constraint_codes=constraint_codes,
            expense_limit=expense_limit,
            now=self._now(),
        )

    def get_version(
        self, config_id: int, version_id: int, *, owner_scope: int | None
    ) -> ConfigVersion:
        self.get_config(config_id, owner_scope=owner_scope)
        version = self._repository.get_version(version_id)
        if version is None or version.config_id != config_id:
            raise BalanceNotFoundError(f"balance config version {version_id} not found")
        return version

    def list_versions(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[ConfigVersion, ...]:
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_versions(config_id)

    def active_version(
        self, config_id: int, *, owner_scope: int | None
    ) -> ConfigVersion | None:
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.get_active_version(config_id)

    # ---- scope and classification -------------------------------------------

    def set_scope(
        self, config_id: int, *, owner_scope: int | None, account_ids: Sequence[int]
    ) -> tuple[int, ...]:
        """Replace the covered accounts. Every account must exist, be visible
        to the caller and be active; duplicates are rejected."""
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        unique_ids = list(dict.fromkeys(account_ids))
        if len(unique_ids) != len(account_ids):
            raise BalanceError(DUPLICATE_VALUE, "duplicate account ids in the scope")
        for account_id in unique_ids:
            account = self._accounts.get_account(account_id, owner_scope=owner_scope)
            if account is None:
                raise BalanceNotFoundError(f"account {account_id} not found")
            if account.status.value != "active":
                raise BalanceError(
                    CONFIG_ARCHIVED, f"account {account_id} is archived and cannot be covered"
                )
        self._repository.replace_scope(config_id, unique_ids)
        return tuple(unique_ids)

    def set_classification(
        self,
        *,
        config_id: int,
        owner_scope: int | None,
        mappings: Sequence[tuple[int, str | None]],
    ) -> tuple[Classification, ...]:
        """Upsert position→class assignments; `class_name=None` removes the
        mapping. Every position must exist in the caller's accounts; the
        assignment is always explicit, never guessed (S3.1)."""
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        for position_id, class_name in mappings:
            position = self._accounts.get_position(position_id)
            if position is None:
                raise BalanceNotFoundError(f"position {position_id} not found")
            account = self._accounts.get_account(position.account_id, owner_scope=owner_scope)
            if account is None:
                raise BalanceNotFoundError(f"position {position_id} not found")
            if class_name is None:
                self._repository.delete_classification(
                    config_id=config_id, position_id=position_id
                )
            else:
                if not class_name.strip():
                    raise BalanceError(CLASS_NAME_INVALID, "class name must be non-empty")
                self._repository.set_classification(
                    config_id=config_id,
                    position_id=position_id,
                    class_name=class_name.strip(),
                    now=self._now(),
                )
        return self._repository.list_classifications(config_id)

    def get_detail(self, config_id: int, *, owner_scope: int | None) -> ConfigDetail:
        config = self.get_config(config_id, owner_scope=owner_scope)
        return ConfigDetail(
            config=config,
            versions=self._repository.list_versions(config_id),
            account_ids=self._repository.list_scope(config_id),
            classifications=self._repository.list_classifications(config_id),
        )

    # ---- current deviations (stage 5, step 2) --------------------------------

    def current_balance(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> BalanceSnapshot:
        """The current shares and deviations against the ACTIVE version of
        the rules (S3.2). The valuation reuses the stage-4 semantics: only
        confirmed prices and FX rates, no substituted zeros. An incomplete
        or stale valuation yields `degraded`/`unavailable` — never a false
        deviation. Drafts and unsupported assets stay excluded."""
        self.get_config(config_id, owner_scope=owner_scope)
        version = self._repository.get_active_version(config_id)
        if version is None:
            raise BalanceError(
                NO_ACTIVE_VERSION,
                f"balance config {config_id} has no active rule version",
            )
        target = target_currency.upper()
        as_of = on_date or self._now().date()
        account_ids = self._repository.list_scope(config_id)
        classifications = {
            item.position_id: item.class_name
            for item in self._repository.list_classifications(config_id)
        }
        fx_rates = self._accounts.list_fx_rates(owner_scope=owner_scope)
        valuations = []
        positions = []
        for account_id in account_ids:
            account_positions = self._accounts.list_positions(account_id)
            current_versions = {
                version_.position_id: version_
                for version_ in self._accounts.list_current_versions(
                    [position.id for position in account_positions]
                )
            }
            for position in account_positions:
                current = current_versions.get(position.id)
                if current is None:
                    continue
                positions.append(position)
                valuations.append(
                    valuate_position(
                        position,
                        current,
                        target_currency=target,
                        fx_rates=fx_rates,
                        on_date=as_of,
                    )
                )
        stale_ids = {
            item.position.id
            for item in valuations
            if is_stale(item.version.price_as_of, as_of)
        }
        return build_snapshot(
            version=version,
            valuations=tuple(valuations),
            positions=tuple(positions),
            classifications=classifications,
            as_of=as_of,
            target_currency=target,
            stale_ids=stale_ids,
        )

    # ---- what-if variants (stage 5, step 3) ----------------------------------

    def simulate_whatif(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        operations: Sequence[WhatIfOperation],
        inputs: WhatIfInputs,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> WhatIfEvaluation:
        """Evaluate one user-edited variant on the current snapshot (S3.3).
        Pure modelling: no order, no ledger change, no automatic choice of a
        "best" variant. The tax comes from the versioned stage-3 rule or is
        `TAX_UNKNOWN` — never a substituted zero."""
        version, snapshot = self._whatif_context(
            config_id, owner_scope=owner_scope, target_currency=target_currency, on_date=on_date
        )
        self._validate_whatif(operations, inputs)
        tax_rate, tax_rule_version = self._tax_rule(snapshot.as_of)
        result = simulate(
            snapshot=snapshot,
            version=version,
            operations=tuple(operations),
            inputs=inputs,
            tax_rate=tax_rate,
            tax_rule_version=tax_rule_version,
        )
        return WhatIfEvaluation(
            config_id=config_id,
            version_id=version.id,
            as_of=snapshot.as_of,
            target_currency=snapshot.target_currency,
            result=result,
        )

    def save_plan(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        owner_id: int | None,
        name: str,
        operations: Sequence[WhatIfOperation],
        inputs: WhatIfInputs,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> BalancePlan:
        """Persist the evaluated variant as an append-only scenario record
        with explicit assumptions. Saving a plan is not an execution: no
        order is created and the ledger is untouched (S3.3)."""
        if not name.strip():
            raise BalanceError(FIELD_REQUIRED, "plan name is required")
        evaluation = self.simulate_whatif(
            config_id,
            owner_scope=owner_scope,
            operations=operations,
            inputs=inputs,
            target_currency=target_currency,
            on_date=on_date,
        )
        return self._repository.insert_plan(
            config_id=config_id,
            version_id=evaluation.version_id,
            owner_id=owner_id,
            name=name.strip(),
            as_of=evaluation.as_of,
            target_currency=evaluation.target_currency,
            operations=operations,
            inputs=inputs,
            result=evaluation.result,
            now=self._now(),
        )

    def list_plans(self, config_id: int, *, owner_scope: int | None) -> tuple[BalancePlan, ...]:
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_plans(config_id, owner_scope=owner_scope)

    def _whatif_context(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        target_currency: str,
        on_date: date | None,
    ) -> tuple[ConfigVersion, BalanceSnapshot]:
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        snapshot = self.current_balance(
            config_id,
            owner_scope=owner_scope,
            target_currency=target_currency,
            on_date=on_date,
        )
        version = self._repository.get_active_version(config_id)
        if version is None:  # pragma: no cover - current_balance raises first
            raise BalanceError(
                NO_ACTIVE_VERSION,
                f"balance config {config_id} has no active rule version",
            )
        return version, snapshot

    @staticmethod
    def _validate_whatif(
        operations: Sequence[WhatIfOperation], inputs: WhatIfInputs
    ) -> None:
        if not operations:
            raise BalanceError(FIELD_REQUIRED, "at least one operation is required")
        for operation in operations:
            if not operation.class_name.strip():
                raise BalanceError(CLASS_NAME_INVALID, "operation class name must be non-empty")
            if operation.amount <= 0:
                raise BalanceError(
                    INVALID_AMOUNT,
                    f"operation amount must be positive, got {operation.amount}",
                )
        if inputs.available_cash < 0:
            raise BalanceError(INVALID_AMOUNT, "available_cash must be non-negative")
        for value in (
            inputs.fee,
            inputs.spread,
            inputs.taxable_income,
            inputs.early_close_penalty,
        ):
            if value is not None and value < 0:
                raise BalanceError(INVALID_AMOUNT, "expense inputs must be non-negative")

    def _tax_rule(self, on_date: date) -> tuple[Decimal | None, str | None]:
        """The confirmed personal-income rule effective on the snapshot date
        (D-303); None means the tax context is unknown."""
        if self._tax_rules is None:
            return None, None
        rule = self._tax_rules.get_tax_rule(TAX_RULE_KIND, TAX_RULE_JURISDICTION, on_date)
        if rule is None:
            return None, None
        raw_rate = rule.payload.get("income_rate")
        if raw_rate is None:
            return None, None
        return Decimal(str(raw_rate)), rule.rule_version

    # ---- deviation signals (stage 5, step 4) ---------------------------------

    def evaluate_signals(
        self,
        config_id: int,
        *,
        owner_scope: int | None,
        target_currency: str = "RUB",
        on_date: date | None = None,
    ) -> tuple[BalanceSignal, ...]:
        """Create signals for classes breaching their tolerance on the new
        snapshot (S3.2). Dedup by (config, version, class, as_of): an
        unchanged recompute is a no-op; changed inputs mark the previous
        revision `recalculated` and append a new one. A non-`ok` snapshot
        produces no signal — «оценка недоступна», never a false signal.
        A signal never creates a trade or initiates any operation."""
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        version = self._repository.get_active_version(config_id)
        if version is None:
            raise BalanceError(
                NO_ACTIVE_VERSION,
                f"balance config {config_id} has no active rule version",
            )
        snapshot = self.current_balance(
            config_id,
            owner_scope=owner_scope,
            target_currency=target_currency,
            on_date=on_date,
        )
        if snapshot.status != SnapshotStatus.OK:
            return ()
        created: list[BalanceSignal] = []
        for item in snapshot.classes:
            if item.breached is not True:
                continue
            detail = signal_detail(item, snapshot)
            latest = self._repository.get_latest_signal(
                config_id=config_id,
                version_id=version.id,
                class_name=item.class_name,
                as_of=snapshot.as_of,
            )
            if latest is not None:
                if latest.status == SignalStatus.OPEN and same_signal_payload(
                    latest.detail, detail
                ):
                    continue
                self._repository.mark_signal_recalculated(latest.id, now=self._now())
            created.append(
                self._repository.insert_signal(
                    config_id=config_id,
                    version_id=version.id,
                    owner_id=config.owner_id,
                    class_name=item.class_name,
                    as_of=snapshot.as_of,
                    revision=(latest.revision + 1) if latest else 1,
                    detail=detail,
                    now=self._now(),
                )
            )
        for signal in created:
            self._notify_signal_created(signal)
        return tuple(created)

    def list_signals(self, config_id: int, *, owner_scope: int | None) -> tuple[BalanceSignal, ...]:
        """The full append-only signal history, recalculated revisions
        included (S3.2)."""
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_signals(config_id, owner_scope=owner_scope)

    def evaluate_all_active(self, *, on_date: date | None = None) -> dict:
        """The periodic `balance_eval` pass (D-111, по образцу
        `connection_sync` D-407): every open config with an active version is
        evaluated once. Idempotent — a repeated pass over an unchanged
        snapshot creates nothing."""
        configs_evaluated = 0
        signals_created = 0
        for config in self._repository.list_configs(owner_scope=None, include_archived=False):
            if self._repository.get_active_version(config.id) is None:
                continue
            created = self.evaluate_signals(
                config.id, owner_scope=None, on_date=on_date
            )
            configs_evaluated += 1
            signals_created += len(created)
        return {"configs_evaluated": configs_evaluated, "signals_created": signals_created}

    # ---- decisions and in-app notifications (stage 5, step 5) ------------------

    def decide_signal(
        self,
        signal_id: int,
        *,
        owner_scope: int | None,
        owner_id: int | None,
        decision: str,
        comment: str = "",
    ) -> SignalDecision:
        """The explicit user decision on one signal revision (S3.2):
        `confirmed`/`dismissed` are final (a repeat is a no-op returning the
        stored record), `later` postpones. Dismissal requires a comment.
        A decision never changes the rules and never initiates an operation."""
        try:
            kind = DecisionKind(decision)
        except ValueError:
            raise BalanceError(
                DECISION_INVALID, f"unknown decision {decision!r}"
            ) from None
        if kind == DecisionKind.DISMISSED and not comment.strip():
            raise BalanceError(COMMENT_REQUIRED, "dismissing a signal requires a comment")
        signal = self._require_signal(signal_id, owner_scope=owner_scope)
        latest = self._repository.get_latest_decision(signal.id)
        if latest is not None and latest.decision.final:
            return latest
        return self._repository.insert_decision(
            signal_id=signal.id,
            owner_id=owner_id,
            decision=kind.value,
            comment=comment.strip(),
            now=self._now(),
        )

    def get_signal(self, signal_id: int, *, owner_scope: int | None) -> BalanceSignal:
        return self._require_signal(signal_id, owner_scope=owner_scope)

    def list_decisions(
        self, config_id: int, *, owner_scope: int | None
    ) -> tuple[SignalDecision, ...]:
        """The append-only decision history of one config."""
        self.get_config(config_id, owner_scope=owner_scope)
        return self._repository.list_decisions(config_id, owner_scope=owner_scope)

    def list_notifications(
        self, *, owner_scope: int | None
    ) -> tuple[BalanceNotification, ...]:
        """Local in-app messages of the caller (REG-10 v1); unsubscribing
        stops new messages but never deletes this history."""
        return self._repository.list_notifications(owner_scope=owner_scope)

    def mark_notification_read(
        self, notification_id: int, *, owner_scope: int | None
    ) -> BalanceNotification:
        notification = self._repository.mark_notification_read(
            notification_id, owner_scope=owner_scope, now=self._now()
        )
        if notification is None:
            raise BalanceNotFoundError(f"notification {notification_id} not found")
        return notification

    def notification_prefs(self, *, owner_id: int | None) -> NotificationPrefs:
        stored = self._repository.get_notification_prefs(owner_id)
        if stored is not None:
            return stored
        return NotificationPrefs(
            owner_id=owner_id, enabled_kinds=NOTIFICATION_KINDS, updated_at=self._now()
        )

    def set_notification_prefs(
        self, *, owner_id: int | None, enabled_kinds: Sequence[str]
    ) -> NotificationPrefs:
        """Update the in-app switches; unknown kinds are rejected. Disabling
        a kind stops new messages of that kind — the history stays."""
        for kind in enabled_kinds:
            if kind not in NOTIFICATION_KINDS:
                raise BalanceError(
                    UNKNOWN_NOTIFICATION_KIND, f"unknown notification kind {kind!r}"
                )
        return self._repository.upsert_notification_prefs(
            owner_id=owner_id, enabled_kinds=tuple(dict.fromkeys(enabled_kinds)),
            now=self._now(),
        )

    def _require_signal(self, signal_id: int, *, owner_scope: int | None) -> BalanceSignal:
        signal = self._repository.get_signal(signal_id)
        if signal is None:
            raise BalanceNotFoundError(f"balance signal {signal_id} not found")
        # ownership is enforced through the parent config
        self.get_config(signal.config_id, owner_scope=owner_scope)
        return signal

    def _notify_signal_created(self, signal: BalanceSignal) -> None:
        """Deliver the local in-app message when the kind is enabled. A
        delivery failure never cancels the signal (S3.2); a retry dedups by
        (kind, signal_id)."""
        prefs = self._repository.get_notification_prefs(signal.owner_id)
        if prefs is not None and NOTIFICATION_SIGNAL_CREATED not in prefs.enabled_kinds:
            return
        try:
            self._repository.insert_notification(
                owner_id=signal.owner_id,
                kind=NOTIFICATION_SIGNAL_CREATED,
                signal_id=signal.id,
                payload=notification_payload(signal),
                now=self._now(),
            )
        except Exception:  # noqa: BLE001 — notification failure never cancels the signal
            logger.warning("in-app notification for signal %s failed", signal.id)

    # ---- validation and activation ------------------------------------------

    def validate(
        self, config_id: int, version_id: int, *, owner_scope: int | None
    ) -> tuple[dict, ...]:
        """The activation checklist (S3.1): sum of shares is exactly 100%,
        tolerances are non-negative, the scope is non-empty and every covered
        position is classified into a class of the version. Returns machine-
        readable issues; an empty tuple means activation is allowed."""
        version = self.get_version(config_id, version_id, owner_scope=owner_scope)
        issues: list[dict] = []
        if version.status == VersionStatus.SUPERSEDED:
            issues.append(
                _issue(VERSION_SUPERSEDED, "version", "a superseded version is never reactivated")
            )
        total: Decimal | None = None
        class_names = {target.class_name for target in version.targets}
        for target in version.targets:
            if target.target_share <= 0 or target.target_share > ONE:
                issues.append(
                    _issue(
                        SHARE_INVALID,
                        f"targets[{target.class_name}].target_share",
                        f"share must be in (0, 1], got {target.target_share}",
                    )
                )
            if target.tolerance_pp < 0:
                issues.append(
                    _issue(
                        TOLERANCE_NEGATIVE,
                        f"targets[{target.class_name}].tolerance_pp",
                        f"tolerance must be non-negative, got {target.tolerance_pp}",
                    )
                )
            total = target.target_share if total is None else CALCULATION_CONTEXT.add(
                total, target.target_share
            )
        if total != ONE:
            issues.append(
                _issue(
                    SHARE_SUM_INVALID,
                    "targets",
                    f"sum of shares must be exactly 1 (100%), got {total}",
                )
            )
        account_ids = self._repository.list_scope(config_id)
        if not account_ids:
            issues.append(
                _issue(SCOPE_EMPTY, "scope", "at least one covered account is required")
            )
        classifications = {
            item.position_id: item.class_name
            for item in self._repository.list_classifications(config_id)
        }
        for position_id, class_name in sorted(classifications.items()):
            if class_name not in class_names:
                issues.append(
                    _issue(
                        CLASS_UNKNOWN,
                        f"classifications[{position_id}]",
                        f"class {class_name!r} is not among the version targets",
                    )
                )
        for account_id in account_ids:
            positions = self._accounts.list_positions(account_id)
            current_versions = {
                version_.position_id: version_
                for version_ in self._accounts.list_current_versions(
                    [position.id for position in positions]
                )
            }
            for position in positions:
                current = current_versions.get(position.id)
                if current is None:
                    continue
                if current.status == EntryStatus.DRAFT:
                    continue
                if position.asset_kind == AssetKind.UNSUPPORTED:
                    continue
                if position.id not in classifications:
                    issues.append(
                        _issue(
                            POSITION_UNCLASSIFIED,
                            f"classifications[{position.id}]",
                            f"position #{position.id} ({position.asset_ref!r}) has no class",
                        )
                    )
        return tuple(issues)

    def activate(
        self,
        config_id: int,
        version_id: int,
        *,
        owner_scope: int | None,
        confirmed: bool,
    ) -> ConfigVersion:
        """Activation is an explicit action: validation issues block it, and
        the previously active version becomes superseded atomically — the
        prior approved rules stay active until an explicit replacement (S3.1).
        """
        config = self.get_config(config_id, owner_scope=owner_scope)
        self._require_open(config)
        version = self.get_version(config_id, version_id, owner_scope=owner_scope)
        if version.status == VersionStatus.ACTIVE:
            return version
        issues = self.validate(config_id, version_id, owner_scope=owner_scope)
        if issues:
            raise ActivationValidationError(issues)
        if not confirmed:
            raise BalanceError(
                CONFIRMATION_REQUIRED,
                f"activating balance config version {version_id} requires an explicit "
                "confirmation",
            )
        active = self._repository.get_active_version(config_id)
        activated = self._repository.activate_version(
            version_id,
            supersede_ids=[active.id] if active else [],
            now=self._now(),
        )
        if activated is None:  # pragma: no cover - guarded above
            raise BalanceNotFoundError(f"balance config version {version_id} not found")
        return activated

    # ---- internals ----------------------------------------------------------

    @staticmethod
    def _require_open(config: BalanceConfig) -> None:
        if config.status == ConfigStatus.ARCHIVED:
            raise BalanceError(
                CONFIG_ARCHIVED,
                f"balance config {config.id} is archived; changes are forbidden",
            )


def _issue(code: str, field: str, detail: str) -> dict:
    return {"code": code, "field": field, "detail": detail}
