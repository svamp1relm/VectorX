"""What-if rebalancing variants with explicit expenses (stage 5, step 3, S3.3).

A variant is a user-edited list of money flows — buy, sell or an early
deposit close — modelled on the current snapshot (step 2). Nothing here
executes anything: the result is a scenario with explicit assumptions, and
saving it never touches the ledger (S3.3). There is no "best" variant:
VectorX never picks or ranks variants (REG-03/REG-06).

Expenses are explicit user inputs: commission (fee) and spread are taken
only from the user's confirmed entries; the tax uses the versioned stage-3
rule (`personal_income/RU`, D-303) over the user-entered taxable base, or is
`TAX_UNKNOWN` — a zero is never substituted. A variant without confirmed
expense inputs shows no numeric net result (UX-S3-02). Constraint codes of
the active rules block inapplicable variants explicitly instead of hiding
them. The computation is a pure function of (snapshot, operations, inputs,
tax rule) — a repeated run on the same snapshot is deterministic.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from vectorx.balance.deviation import (
    BalanceSnapshot,
    ClassDeviation,
    compute_deviations,
)
from vectorx.balance.models import ConfigVersion, ConstraintCode
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX

TAX_RULE_KIND = "personal_income"
TAX_RULE_JURISDICTION = "RU"

TAX_UNKNOWN = "TAX_UNKNOWN"
EXPENSES_UNKNOWN = "EXPENSES_UNKNOWN"
INSUFFICIENT_CASH = "INSUFFICIENT_CASH"
SELL_EXCEEDS_CLASS = "SELL_EXCEEDS_CLASS"
CLASS_UNKNOWN = "CLASS_UNKNOWN"
CONSTRAINT_NO_NEW_TRADES = "CONSTRAINT_NO_NEW_TRADES"
CONSTRAINT_DEPOSIT_DATES = "CONSTRAINT_DEPOSIT_DATES"
EXPENSE_LIMIT_EXCEEDED = "EXPENSE_LIMIT_EXCEEDED"
SNAPSHOT_UNAVAILABLE = "SNAPSHOT_UNAVAILABLE"


class OperationKind(str, Enum):
    """Buy adds external cash to a class; sell removes value from a class and
    the proceeds may fund buys; early close is a sell of a deposit before its
    date with an explicit user-entered penalty (S3.3)."""

    BUY = "buy"
    SELL = "sell"
    EARLY_CLOSE = "early_close"


@dataclass(frozen=True, slots=True)
class WhatIfOperation:
    """One scenario flow in the target currency. Amounts are positive."""

    kind: OperationKind
    class_name: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class WhatIfInputs:
    """Explicit user inputs of one variant. `available_cash` is the money the
    user confirms as spendable; fee/spread/taxable_income/penalty are
    confirmed entries — `None` means "not confirmed", never zero."""

    available_cash: Decimal
    fee: Decimal | None
    spread: Decimal | None
    taxable_income: Decimal | None
    early_close_penalty: Decimal | None


@dataclass(frozen=True, slots=True)
class WhatIfExpenses:
    """Expense composition of a variant. `tax=None` is `TAX_UNKNOWN`; the
    total is None unless every component is confirmed — a variant with
    unknown expenses is never shown as net/clean (UX-S3-02)."""

    fee: Decimal | None
    spread: Decimal | None
    penalty: Decimal | None
    tax: Decimal | None
    tax_rule_version: str | None
    total: Decimal | None
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WhatIfResult:
    """The scenario outcome: per-class deviations after the flows, the
    expense composition and machine codes of every blocking constraint.
    `applicable` is False when any blocking code is present — the variant is
    shown as inapplicable, never silently adjusted."""

    classes: tuple[ClassDeviation, ...]
    total_after: Decimal | None
    cash_needed: Decimal
    expenses: WhatIfExpenses
    blocked: tuple[str, ...]
    applicable: bool
    limitations: tuple[str, ...]
    assumptions: tuple[str, ...]


ASSUMPTION_STRUCTURE_ONLY = (
    "Отклонение после операций считается по стоимости классов до вычета расходов; "
    "расходы показаны отдельно и уменьшают доступные деньги, а не структуру."
)
ASSUMPTION_SCENARIO_PRICES = (
    "Операции используют введённые суммы в валюте цели; сценарные суммы не являются "
    "фактическими ценами сделок."
)


@dataclass(frozen=True, slots=True)
class WhatIfEvaluation:
    """The result of one variant with its provenance: the rules version and
    the snapshot date it was computed on (S3.3)."""

    config_id: int
    version_id: int
    as_of: date
    target_currency: str
    result: WhatIfResult


@dataclass(frozen=True, slots=True)
class BalancePlan:
    """A saved what-if scenario (S3.3): explicit operations, confirmed inputs
    and the computed result with provenance (rules version, snapshot date).
    Saving a plan never creates an order and never changes the ledger; the
    history is append-only."""

    id: int
    config_id: int
    version_id: int
    owner_id: int | None
    name: str
    as_of: date
    target_currency: str
    operations: tuple[WhatIfOperation, ...]
    inputs: WhatIfInputs
    result: WhatIfResult
    created_at: datetime


# ---- JSON payloads (decimals as strings, ADR-NEXT-04) ------------------------


def _decimal_json(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def operation_to_json(operation: WhatIfOperation) -> dict[str, Any]:
    return {
        "kind": operation.kind.value,
        "class_name": operation.class_name,
        "amount": str(operation.amount),
    }


def operation_from_json(payload: dict[str, Any]) -> WhatIfOperation:
    return WhatIfOperation(
        kind=OperationKind(payload["kind"]),
        class_name=str(payload["class_name"]),
        amount=Decimal(str(payload["amount"])),
    )


def inputs_to_json(inputs: WhatIfInputs) -> dict[str, Any]:
    return {
        "available_cash": str(inputs.available_cash),
        "fee": _decimal_json(inputs.fee),
        "spread": _decimal_json(inputs.spread),
        "taxable_income": _decimal_json(inputs.taxable_income),
        "early_close_penalty": _decimal_json(inputs.early_close_penalty),
    }


def _optional_decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def inputs_from_json(payload: dict[str, Any]) -> WhatIfInputs:
    return WhatIfInputs(
        available_cash=Decimal(str(payload["available_cash"])),
        fee=_optional_decimal(payload.get("fee")),
        spread=_optional_decimal(payload.get("spread")),
        taxable_income=_optional_decimal(payload.get("taxable_income")),
        early_close_penalty=_optional_decimal(payload.get("early_close_penalty")),
    )


def deviation_to_json(item: ClassDeviation) -> dict[str, Any]:
    return {
        "class_name": item.class_name,
        "target_share": str(item.target_share),
        "tolerance_pp": str(item.tolerance_pp),
        "value": str(item.value),
        "share": _decimal_json(item.share),
        "deviation_pp": _decimal_json(item.deviation_pp),
        "breached": item.breached,
    }


def deviation_from_json(payload: dict[str, Any]) -> ClassDeviation:
    return ClassDeviation(
        class_name=str(payload["class_name"]),
        target_share=Decimal(str(payload["target_share"])),
        tolerance_pp=Decimal(str(payload["tolerance_pp"])),
        value=Decimal(str(payload["value"])),
        share=_optional_decimal(payload.get("share")),
        deviation_pp=_optional_decimal(payload.get("deviation_pp")),
        breached=payload.get("breached"),
    )


def result_to_json(result: WhatIfResult) -> dict[str, Any]:
    return {
        "classes": [deviation_to_json(item) for item in result.classes],
        "total_after": _decimal_json(result.total_after),
        "cash_needed": str(result.cash_needed),
        "expenses": {
            "fee": _decimal_json(result.expenses.fee),
            "spread": _decimal_json(result.expenses.spread),
            "penalty": _decimal_json(result.expenses.penalty),
            "tax": _decimal_json(result.expenses.tax),
            "tax_rule_version": result.expenses.tax_rule_version,
            "total": _decimal_json(result.expenses.total),
            "reasons": list(result.expenses.reasons),
        },
        "blocked": list(result.blocked),
        "applicable": result.applicable,
        "limitations": list(result.limitations),
        "assumptions": list(result.assumptions),
    }


def result_from_json(payload: dict[str, Any]) -> WhatIfResult:
    expenses = payload["expenses"]
    return WhatIfResult(
        classes=tuple(deviation_from_json(item) for item in payload["classes"]),
        total_after=_optional_decimal(payload.get("total_after")),
        cash_needed=Decimal(str(payload["cash_needed"])),
        expenses=WhatIfExpenses(
            fee=_optional_decimal(expenses.get("fee")),
            spread=_optional_decimal(expenses.get("spread")),
            penalty=_optional_decimal(expenses.get("penalty")),
            tax=_optional_decimal(expenses.get("tax")),
            tax_rule_version=expenses.get("tax_rule_version"),
            total=_optional_decimal(expenses.get("total")),
            reasons=tuple(str(reason) for reason in expenses.get("reasons", [])),
        ),
        blocked=tuple(str(code) for code in payload.get("blocked", [])),
        applicable=bool(payload["applicable"]),
        limitations=tuple(str(code) for code in payload.get("limitations", [])),
        assumptions=tuple(str(item) for item in payload.get("assumptions", [])),
    )


def _sum(amounts: list[Decimal]) -> Decimal:
    total = Decimal(0)
    for amount in amounts:
        total = CTX.add(total, amount)
    return total


def simulate(
    *,
    snapshot: BalanceSnapshot,
    version: ConfigVersion,
    operations: tuple[WhatIfOperation, ...],
    inputs: WhatIfInputs,
    tax_rate: Decimal | None,
    tax_rule_version: str | None,
) -> WhatIfResult:
    """Pure what-if evaluation. `tax_rate`/`tax_rule_version` come from the
    versioned stage-3 rule effective on the snapshot date; `None` means the
    tax is unknown (`TAX_UNKNOWN`) and never becomes zero."""
    blocked: list[str] = []
    if snapshot.total is None:
        blocked.append(SNAPSHOT_UNAVAILABLE)
    class_names = {target.class_name for target in version.targets}
    current_values = {item.class_name: item.value for item in snapshot.classes}

    buys: list[Decimal] = []
    sells: list[Decimal] = []
    adjustments: dict[str, Decimal] = {}
    has_early_close = False
    for operation in operations:
        if operation.class_name not in class_names:
            if CLASS_UNKNOWN not in blocked:
                blocked.append(CLASS_UNKNOWN)
            continue
        sign = Decimal(1) if operation.kind == OperationKind.BUY else Decimal(-1)
        adjustments[operation.class_name] = CTX.add(
            adjustments.get(operation.class_name, Decimal(0)),
            CTX.multiply(sign, operation.amount),
        )
        if operation.kind == OperationKind.BUY:
            buys.append(operation.amount)
        else:
            sells.append(operation.amount)
        if operation.kind == OperationKind.EARLY_CLOSE:
            has_early_close = True

    for class_name, delta in sorted(adjustments.items()):
        new_value = CTX.add(current_values.get(class_name, Decimal(0)), delta)
        if new_value < 0 and SELL_EXCEEDS_CLASS not in blocked:
            blocked.append(SELL_EXCEEDS_CLASS)

    total_buy = _sum(buys)
    total_sell = _sum(sells)
    cash_needed = CTX.subtract(total_buy, total_sell)
    if cash_needed > inputs.available_cash:
        blocked.append(INSUFFICIENT_CASH)

    codes = set(version.constraints.codes)
    if ConstraintCode.NO_NEW_TRADES.value in codes and operations:
        blocked.append(CONSTRAINT_NO_NEW_TRADES)
    if (
        ConstraintCode.DEPOSIT_DATES.value in codes
        and has_early_close
        and CONSTRAINT_DEPOSIT_DATES not in blocked
    ):
        blocked.append(CONSTRAINT_DEPOSIT_DATES)

    expense_reasons: list[str] = []
    if inputs.taxable_income is None or tax_rate is None:
        tax = None
        expense_reasons.append(TAX_UNKNOWN)
    else:
        base = inputs.taxable_income if inputs.taxable_income > 0 else Decimal(0)
        tax = CTX.multiply(base, tax_rate)
    penalty = inputs.early_close_penalty if has_early_close else None
    if has_early_close and penalty is None:
        expense_reasons.append(EXPENSES_UNKNOWN)
    if inputs.fee is None or inputs.spread is None:
        expense_reasons.append(EXPENSES_UNKNOWN)
    known_components = [
        component
        for component in (inputs.fee, inputs.spread, penalty, tax)
        if component is not None
    ]
    expenses_total: Decimal | None = None
    if not expense_reasons:
        expenses_total = _sum(known_components)
    if version.constraints.expense_limit is not None:
        if expenses_total is None:
            blocked.append(EXPENSES_UNKNOWN)
        elif expenses_total > version.constraints.expense_limit:
            blocked.append(EXPENSE_LIMIT_EXCEEDED)

    total_after: Decimal | None = None
    if snapshot.total is not None:
        total_after = CTX.add(CTX.subtract(snapshot.total, total_sell), total_buy)
    class_values_after = {
        class_name: CTX.add(current_values.get(class_name, Decimal(0)), delta)
        for class_name, delta in adjustments.items()
    }
    classes = compute_deviations(version.targets, class_values_after, total_after)
    return WhatIfResult(
        classes=classes,
        total_after=total_after,
        cash_needed=cash_needed,
        expenses=WhatIfExpenses(
            fee=inputs.fee,
            spread=inputs.spread,
            penalty=penalty,
            tax=tax,
            tax_rule_version=tax_rule_version if tax is not None else None,
            total=expenses_total,
            reasons=tuple(dict.fromkeys(expense_reasons)),
        ),
        blocked=tuple(dict.fromkeys(blocked)),
        applicable=not blocked,
        limitations=snapshot.limitations,
        assumptions=(ASSUMPTION_STRUCTURE_ONLY, ASSUMPTION_SCENARIO_PRICES),
    )
