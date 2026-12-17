"""Savings-pilot comparison: one amount, one opening and availability date.

The old `/compare` contract remains untouched. This module is the pilot's
specialized backend read model: all monetary arithmetic uses Decimal, rows are
grouped by maturity date, and no cross-date ranking is invented.
"""

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from zoneinfo import ZoneInfo

from vectorx.calculation.compare import CostBreakdown, Explanation
from vectorx.calculation.methods.deposit import (
    CapitalizationPeriod,
    RoundingPolicy,
    capitalizing_deposit,
    simple_deposit,
)
from vectorx.calculation.result import CalcStatus
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    INVALID_AMOUNT,
    INVALID_PERIOD,
    CatalogError,
)
from vectorx.catalog.models import DepositTerms, Provenance, utc_now
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX
from vectorx.catalog.money import parse_decimal
from vectorx.catalog.quality import DataPoint

PILOT_CURRENCY = "RUB"
PILOT_TIMEZONE = ZoneInfo("Europe/Moscow")
COMPARISON_METHOD_ID = "MTH-SAV-CMP-001"
COMPARISON_METHOD_VERSION = "1.0.0"

TAX_NOT_CALCULATED = "TAX_NOT_CALCULATED"
AMOUNT_OUT_OF_RANGE = "AMOUNT_OUT_OF_RANGE"
MATURITY_AFTER_AVAILABLE_BY = "MATURITY_AFTER_AVAILABLE_BY"
PAYOUT_DATE_UNKNOWN = "PAYOUT_DATE_UNKNOWN"
PAYOUT_RULE_UNSUPPORTED = "PAYOUT_RULE_UNSUPPORTED"
UNSUPPORTED_TERMS = "UNSUPPORTED_TERMS"

_RISK_NOT_A_PROMISE = "Расчёт не гарантирует будущую ставку или выплату банка."


class SavingsOfferSource(str, Enum):
    CATALOG = "catalog"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class ManualDepositOffer:
    """A renewal offer entered by the participant; never stored by comparison."""

    bank_name: str
    product_name: str
    annual_rate: Decimal
    year_basis: int
    term_days: int
    accrual_method: str
    payout_date_rule: str
    fee_amount: Decimal | None
    capitalization: dict | None = None
    rounding: dict | None = None
    early_redemption_terms: dict | None = None


@dataclass(frozen=True, slots=True)
class SavingsComparisonRequest:
    amount: Decimal
    opening_date: date
    available_by: date
    manual_offer: ManualDepositOffer | None = None


@dataclass(frozen=True, slots=True)
class SavingsComparisonRow:
    offer_key: str
    deposit_terms_id: int | None
    source: SavingsOfferSource
    bank_name: str
    product_name: str
    variant_code: str | None
    status: CalcStatus
    reasons: tuple[str, ...]
    comparable: bool
    maturity_date: date | None
    funds_available_date: date | None
    values: dict[str, Decimal | None]
    early_redemption_terms: dict | None
    explanation: Explanation
    provenance: Provenance | None
    entered_by_user: bool
    checked_at: date | None


@dataclass(frozen=True, slots=True)
class SavingsMaturityGroup:
    """One maturity date. There is deliberately no rank across groups."""

    maturity_date: date
    rows: tuple[SavingsComparisonRow, ...]

    @property
    def rank(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class SavingsComparisonResult:
    request: SavingsComparisonRequest
    checked_at: date
    groups: tuple[SavingsMaturityGroup, ...]
    unavailable: tuple[SavingsComparisonRow, ...]
    notes: tuple[str, ...]


class SavingsComparisonService:
    def __init__(
        self,
        catalog,
        *,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._catalog = catalog
        self._now = now

    def compare(
        self, request: SavingsComparisonRequest, *, owner_scope: int | None
    ) -> SavingsComparisonResult:
        """Compare applicable published offers and one optional manual offer."""
        if request.amount <= 0:
            raise CatalogError(INVALID_AMOUNT, "amount must be positive")
        if request.available_by < request.opening_date:
            raise CatalogError(
                INVALID_PERIOD, "available_by must not be before opening_date"
            )

        checked_at = self._now().astimezone(PILOT_TIMEZONE).date()
        points = self._catalog.list_pilot_deposit_terms(
            owner_scope=owner_scope, on_date=request.opening_date
        )
        rows = [self._catalog_row(point, request, checked_at) for point in points]
        if request.manual_offer is not None:
            rows.append(self._manual_row(request.manual_offer, request, checked_at))

        grouped: dict[date, list[SavingsComparisonRow]] = {}
        unavailable: list[SavingsComparisonRow] = []
        for row in rows:
            if row.maturity_date is None:
                unavailable.append(row)
            else:
                grouped.setdefault(row.maturity_date, []).append(row)

        groups = []
        for maturity_date in sorted(grouped):
            group_rows = grouped[maturity_date]
            comparable = sorted(
                (row for row in group_rows if row.comparable),
                key=lambda row: (
                    -row.values["ending_amount_before_tax"],  # type: ignore[arg-type]
                    row.offer_key,
                ),
            )
            rest = sorted(
                (row for row in group_rows if not row.comparable),
                key=lambda row: (tuple(row.reasons), row.offer_key),
            )
            groups.append(
                SavingsMaturityGroup(maturity_date=maturity_date, rows=(*comparable, *rest))
            )

        notes = [
            "Налог не рассчитывается: основная цифра — сумма до налога.",
            "Группы по разным датам окончания не имеют общего места.",
        ]
        if request.opening_date > checked_at:
            notes.append(
                "Условия известны на дату проверки; банк может изменить их к открытию."
            )
        return SavingsComparisonResult(
            request=request,
            checked_at=checked_at,
            groups=tuple(groups),
            unavailable=tuple(sorted(unavailable, key=lambda row: row.offer_key)),
            notes=tuple(notes),
        )

    # ---- rows ---------------------------------------------------------------

    def _catalog_row(
        self,
        point: DataPoint[DepositTerms],
        request: SavingsComparisonRequest,
        checked_at: date,
    ) -> SavingsComparisonRow:
        terms = point.value
        if terms is None:
            return SavingsComparisonRow(
                offer_key=f"deposit:snapshot:{point.provenance.snapshot_version if point.provenance else 'unknown'}",
                deposit_terms_id=None,
                source=SavingsOfferSource.CATALOG,
                bank_name="—",
                product_name="Условия недоступны",
                variant_code=None,
                status=CalcStatus.UNAVAILABLE,
                reasons=(point.reason or FIELD_REQUIRED,),
                comparable=False,
                maturity_date=None,
                funds_available_date=None,
                values={},
                early_redemption_terms=None,
                explanation=self._explanation(
                    request,
                    None,
                    None,
                    None,
                    (),
                    point.provenance,
                    method_id=COMPARISON_METHOD_ID,
                    method_version=COMPARISON_METHOD_VERSION,
                ),
                provenance=point.provenance,
                entered_by_user=False,
                checked_at=point.provenance.as_of.date()
                if point.provenance
                else None,
            )
        return self._offer_row(
            offer_key=f"deposit:{terms.id}",
            deposit_terms_id=terms.id,
            source=SavingsOfferSource.CATALOG,
            bank_name=terms.bank_name,
            product_name=terms.product_name,
            variant_code=terms.variant_code,
            annual_rate=terms.annual_rate,
            year_basis=terms.year_basis,
            term_days=terms.term_days,
            accrual_method=terms.accrual_method,
            payout_date_rule=terms.payout_date_rule,
            capitalization=terms.capitalization,
            fees=terms.fees,
            fee_amount=None,
            rounding=terms.rounding,
            min_amount=terms.min_amount,
            max_amount=terms.max_amount,
            early_redemption_terms=terms.early_redemption_terms,
            request=request,
            provenance=point.provenance,
            checked_at=point.provenance.as_of.date() if point.provenance else checked_at,
            entered_by_user=False,
        )

    def _manual_row(
        self,
        offer: ManualDepositOffer,
        request: SavingsComparisonRequest,
        checked_at: date,
    ) -> SavingsComparisonRow:
        return self._offer_row(
            offer_key="manual:1",
            deposit_terms_id=None,
            source=SavingsOfferSource.MANUAL,
            bank_name=offer.bank_name,
            product_name=offer.product_name,
            variant_code=None,
            annual_rate=offer.annual_rate,
            year_basis=offer.year_basis,
            term_days=offer.term_days,
            accrual_method=offer.accrual_method,
            payout_date_rule=offer.payout_date_rule,
            capitalization=offer.capitalization,
            fees=None,
            fee_amount=offer.fee_amount,
            rounding=offer.rounding,
            min_amount=None,
            max_amount=None,
            early_redemption_terms=offer.early_redemption_terms,
            request=request,
            provenance=None,
            checked_at=checked_at,
            entered_by_user=True,
        )

    def _offer_row(
        self,
        *,
        offer_key: str,
        deposit_terms_id: int | None,
        source: SavingsOfferSource,
        bank_name: str,
        product_name: str,
        variant_code: str | None,
        annual_rate: Decimal | None,
        year_basis: int | None,
        term_days: int | None,
        accrual_method: str | None,
        payout_date_rule: str | None,
        capitalization: dict | None,
        fees: dict | None,
        fee_amount: Decimal | None,
        rounding: dict | None,
        min_amount: Decimal | None,
        max_amount: Decimal | None,
        early_redemption_terms: dict | None,
        request: SavingsComparisonRequest,
        provenance: Provenance | None,
        checked_at: date,
        entered_by_user: bool,
    ) -> SavingsComparisonRow:
        reasons: list[str] = [TAX_NOT_CALCULATED]
        maturity_date = None
        funds_available_date: date | None = None
        ending: Decimal | None = None
        income: Decimal | None = None
        method_id = COMPARISON_METHOD_ID
        method_version = COMPARISON_METHOD_VERSION
        confirmed_fee: Decimal | None = fee_amount if fee_amount is not None else _fee_amount(fees)

        if term_days is None:
            reasons.append(FIELD_REQUIRED)
        else:
            maturity_date = request.opening_date + timedelta(days=term_days)
            if payout_date_rule == "maturity_date":
                funds_available_date = maturity_date
            elif payout_date_rule == "next_business_day":
                reasons.append(PAYOUT_DATE_UNKNOWN)
            else:
                reasons.append(PAYOUT_RULE_UNSUPPORTED)

        if maturity_date is not None and funds_available_date is None:
            # A later payout is visible, but cannot be declared suitable.
            pass

        amount_applicable = _amount_applicable(
            request.amount, min_amount, max_amount
        )
        if not amount_applicable:
            reasons.append(AMOUNT_OUT_OF_RANGE)

        if maturity_date is not None and maturity_date > request.available_by:
            reasons.append(MATURITY_AFTER_AVAILABLE_BY)

        if (
            amount_applicable
            and confirmed_fee is not None
            and annual_rate is not None
            and year_basis is not None
            and term_days is not None
        ):
            policy = _rounding_policy(rounding)
            if policy is None:
                reasons.append(FIELD_REQUIRED if rounding is None else UNSUPPORTED_TERMS)
            elif accrual_method == "simple":
                result = simple_deposit(
                    principal=request.amount,
                    annual_rate=annual_rate,
                    actual_days=term_days,
                    year_basis=year_basis,
                    fee_amount=confirmed_fee,
                    tax_amount=None,
                    rounding=policy,
                )
                # The pilot deliberately requests the gross result: passing
                # `tax_amount=None` marks tax unknown, but keeps gross interest.
                if result.values.get("gross_interest") is None:
                    if result.reason is not None:
                        reasons.append(result.reason)
                else:
                    income = CTX.subtract(result.values["gross_interest"], confirmed_fee)
                    ending = CTX.add(request.amount, income)
                    method_id = result.method_id
                    method_version = result.method_version
            elif accrual_method == "monthly_capitalization":
                periods = _capitalization_periods(
                    opening_date=request.opening_date,
                    maturity_date=maturity_date,
                    annual_rate=annual_rate,
                    capitalization=capitalization,
                    fee_amount=confirmed_fee,
                )
                if periods is None:
                    reasons.append(UNSUPPORTED_TERMS)
                else:
                    result = capitalizing_deposit(
                        principal=request.amount,
                        year_basis=year_basis,
                        periods=periods,
                        rounding=policy,
                    )
                    if result.status != CalcStatus.OK or result.values.get("ending_balance") is None:
                        if result.reason is not None:
                            reasons.append(result.reason)
                    else:
                        ending = result.values["ending_balance"]
                        income = CTX.subtract(ending, request.amount)
                        method_id = result.method_id
                        method_version = result.method_version
            else:
                reasons.append(UNSUPPORTED_TERMS)
        else:
            for name, value in (
                ("annual_rate", annual_rate),
                ("year_basis", year_basis),
                ("term_days", term_days),
                ("fee_amount", confirmed_fee),
            ):
                if value is None and name not in reasons:
                    reasons.append(FIELD_REQUIRED)

        calculation_ok = ending is not None and income is not None
        blocking = {
            AMOUNT_OUT_OF_RANGE,
            MATURITY_AFTER_AVAILABLE_BY,
            PAYOUT_DATE_UNKNOWN,
            PAYOUT_RULE_UNSUPPORTED,
        }
        comparable = calculation_ok and not any(reason in blocking for reason in reasons)

        values: dict[str, Decimal | None] = {
            "ending_amount_before_tax": ending,
            "income_before_tax": income,
            "fees": confirmed_fee,
            "tax_amount": None,
        }
        assumptions = [
            "Один первоначальный взнос без пополнений и частичных снятий.",
            "Ставка фиксирована на весь срок и подтверждена источником.",
        ]
        if accrual_method == "monthly_capitalization":
            assumptions.append(
                "Капитализация по календарным месяцам с округлением процентов по договору."
            )
        else:
            assumptions.append("Проценты выплачиваются к окончанию срока.")

        explanation = self._explanation(
            request,
            maturity_date,
            funds_available_date,
            confirmed_fee,
            tuple(assumptions),
            provenance,
            method_id,
            method_version,
        )
        return SavingsComparisonRow(
            offer_key=offer_key,
            deposit_terms_id=deposit_terms_id,
            source=source,
            bank_name=bank_name,
            product_name=product_name,
            variant_code=variant_code,
            status=CalcStatus.OK if calculation_ok else CalcStatus.UNAVAILABLE,
            reasons=tuple(dict.fromkeys(reasons)),
            comparable=comparable,
            maturity_date=maturity_date,
            funds_available_date=funds_available_date,
            values=values,
            early_redemption_terms=early_redemption_terms,
            explanation=explanation,
            provenance=provenance,
            entered_by_user=entered_by_user,
            checked_at=checked_at,
        )

    def _explanation(
        self,
        request: SavingsComparisonRequest,
        maturity_date: date | None,
        funds_available_date: date | None,
        fee_amount: Decimal | None,
        assumptions: tuple[str, ...],
        provenance: Provenance | None,
        method_id: str,
        method_version: str,
    ) -> Explanation:
        return Explanation(
            conditions={
                "amount": str(request.amount),
                "currency": PILOT_CURRENCY,
                "opening_date": request.opening_date.isoformat(),
                "available_by": request.available_by.isoformat(),
                "maturity_date": maturity_date.isoformat() if maturity_date else "unknown",
                "funds_available_date": funds_available_date.isoformat()
                if funds_available_date
                else "unknown",
                "tax_regime": "не рассчитывается — результат до налога",
            },
            method_id=method_id,
            method_version=method_version,
            costs=None
            if fee_amount is None
            else CostBreakdown(fees=fee_amount, tax=None, spread=None),
            assumptions=assumptions or ("Условия недостаточны для расчёта.",),
            risks=(
                _RISK_NOT_A_PROMISE,
                "Досрочное закрытие показывается только по подтверждённому условию банка.",
            ),
            provenance=provenance,
            tax_rule_version=None,
            updated_at=provenance.received_at if provenance else None,
        )


def _amount_applicable(
    amount: Decimal, min_amount: Decimal | None, max_amount: Decimal | None
) -> bool:
    if min_amount is None and max_amount is None:
        return True
    if min_amount is not None and amount < min_amount:
        return False
    return max_amount is None or amount <= max_amount


def _fee_amount(fees: dict | None) -> Decimal | None:
    """Confirmed fees only; unknown never becomes zero."""
    if not fees or fees.get("confirmed") is not True:
        return None
    if isinstance(fees.get("total"), str):
        return parse_decimal(fees["total"])
    values: list[Decimal] = []
    for key, value in fees.items():
        if key == "confirmed":
            continue
        if not isinstance(value, str):
            return None
        values.append(parse_decimal(value))
    if not values:
        return None
    return sum(values, Decimal(0))


def _rounding_policy(rounding: dict | None) -> RoundingPolicy | None:
    if rounding is None:
        return None
    places = rounding.get("decimal_places")
    mode = rounding.get("mode")
    if not isinstance(places, int) or isinstance(places, bool) or places < 0:
        return None
    if mode != "half_up":
        return None
    return RoundingPolicy(decimal_places=places, mode=str(mode))


def _capitalization_periods(
    *,
    opening_date: date,
    maturity_date: date,
    annual_rate: Decimal,
    capitalization: dict | None,
    fee_amount: Decimal,
) -> tuple[CapitalizationPeriod, ...] | None:
    if not capitalization:
        return None
    if (
        capitalization.get("frequency") != "monthly"
        or capitalization.get("calendar_rule") != "calendar_month"
        or capitalization.get("month_end_rule") != "clamp_to_month_end"
        or capitalization.get("last_partial_period") != "actual_days"
    ):
        return None

    periods: list[CapitalizationPeriod] = []
    current = opening_date
    month_index = 1
    while current < maturity_date:
        boundary = _add_months(opening_date, month_index)
        period_end = min(maturity_date, boundary)
        periods.append(
            CapitalizationPeriod(
                actual_days=(period_end - current).days,
                annual_rate=annual_rate,
                fees=fee_amount if period_end == maturity_date else Decimal(0),
            )
        )
        current = period_end
        month_index += 1
    return tuple(periods)


def _add_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day = monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))
