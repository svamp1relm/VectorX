"""Capital dashboard read model (stage 4, step 5, S2.3).

The dashboard aggregates per-account valuations into a single capital view:
total with an always-visible completeness measure, shares by asset kind and
organization, and capital movement from external flows only — a flow linked
to an active transfer is internal and never counts as income/expense.

No value is ever substituted with a zero: an unknown total is `None` with
the completeness block explaining why. A price older than
`STALE_PRICE_DAYS` before the valuation date is stale — it is shown as
stale, never as current.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from vectorx.accounts.models import Account, CashFlow, FlowKind
from vectorx.accounts.valuation import AccountValuation, ValuationStatus
from vectorx.catalog.money import CALCULATION_CONTEXT

STALE_PRICE_DAYS = 30


@dataclass(frozen=True, slots=True)
class DashboardShare:
    """One slice of a breakdown; `share` is the fraction of the valued total
    (None when nothing is valued — never a fabricated zero)."""

    key: str
    value: Decimal
    share: Decimal | None


@dataclass(frozen=True, slots=True)
class AccountDashboardEntry:
    account: Account
    valuation: AccountValuation
    share: Decimal | None


@dataclass(frozen=True, slots=True)
class CompletenessSummary:
    """The always-visible completeness/freshness measure (S2.3): what is
    missing from the total and why."""

    positions_total: int
    positions_valued: int
    price_unknown: int
    fx_unknown: int
    drafts: int
    unsupported: int
    stale_prices: int
    archived_accounts: int
    unconnected_accounts: int


@dataclass(frozen=True, slots=True)
class CapitalMovement:
    """External flows of one currency: deposits minus withdrawals. Flows of
    active transfers are excluded (internal, not income/expense)."""

    currency: str
    deposits: Decimal
    withdrawals: Decimal
    net: Decimal


@dataclass(frozen=True, slots=True)
class CapitalDashboard:
    target_currency: str
    as_of: date
    total: Decimal | None
    complete: bool
    accounts: tuple[AccountDashboardEntry, ...]
    shares_by_asset_kind: tuple[DashboardShare, ...]
    shares_by_organization: tuple[DashboardShare, ...]
    movements: tuple[CapitalMovement, ...]
    completeness: CompletenessSummary


def is_stale(valuation_price_as_of: date | None, as_of: date) -> bool:
    """A confirmed price older than STALE_PRICE_DAYS before the valuation
    date is stale — shown as stale, never as current."""
    if valuation_price_as_of is None:
        return False
    return valuation_price_as_of < as_of - timedelta(days=STALE_PRICE_DAYS)


def summarize_completeness(
    valuations: tuple[AccountValuation, ...],
    archived_accounts: int,
    unconnected_accounts: int = 0,
) -> CompletenessSummary:
    counts = {status: 0 for status in ValuationStatus}
    valued = 0
    total = 0
    stale = 0
    for account_valuation in valuations:
        for item in account_valuation.positions:
            total += 1
            counts[item.status] += 1
            if item.status == ValuationStatus.OK:
                valued += 1
                if is_stale(item.version.price_as_of, account_valuation.as_of):
                    stale += 1
    return CompletenessSummary(
        positions_total=total,
        positions_valued=valued,
        price_unknown=counts[ValuationStatus.PRICE_UNKNOWN],
        fx_unknown=counts[ValuationStatus.FX_UNKNOWN],
        drafts=counts[ValuationStatus.DRAFT_EXCLUDED],
        unsupported=counts[ValuationStatus.UNSUPPORTED],
        stale_prices=stale,
        archived_accounts=archived_accounts,
        unconnected_accounts=unconnected_accounts,
    )


def compute_shares(
    groups: dict[str, Decimal], total: Decimal | None
) -> tuple[DashboardShare, ...]:
    """Shares of the valued total per group key, sorted by value desc;
    `share` is None only when the total is unknown or zero."""
    shares: list[DashboardShare] = []
    for key in sorted(groups, key=lambda k: (-groups[k], k)):
        value = groups[key]
        share: Decimal | None = None
        if total is not None and total != 0:
            share = CALCULATION_CONTEXT.divide(value, total)
        shares.append(DashboardShare(key=key, value=value, share=share))
    return tuple(shares)


def summarize_movements(flows: tuple[CashFlow, ...]) -> tuple[CapitalMovement, ...]:
    """External flows grouped by currency; internal transfers are excluded
    upstream by the repository query."""
    deposits: dict[str, Decimal] = {}
    withdrawals: dict[str, Decimal] = {}
    for flow in flows:
        target = deposits if flow.kind == FlowKind.DEPOSIT else withdrawals
        current = target.get(flow.currency, Decimal(0))
        target[flow.currency] = CALCULATION_CONTEXT.add(current, flow.amount)
    movements: list[CapitalMovement] = []
    for currency in sorted(set(deposits) | set(withdrawals)):
        credit = deposits.get(currency, Decimal(0))
        debit = withdrawals.get(currency, Decimal(0))
        movements.append(
            CapitalMovement(
                currency=currency,
                deposits=credit,
                withdrawals=debit,
                net=CALCULATION_CONTEXT.subtract(credit, debit),
            )
        )
    return tuple(movements)
