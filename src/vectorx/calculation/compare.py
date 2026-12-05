"""Comparison read model and explanation (stage 3, steps 5 and 7).

`ComparisonService` reads the stage-2 catalog, runs the published methods
(MTH-DEP-001, MTH-OFZ-001, MTH-MET-001, MTH-CORE-001) for one request —
amount, horizon, RUB, tax regime — and returns rows that the deterministic
rating (`rating.py`) orders. Every row carries a full explanation: request
conditions, formula version, cost composition, assumptions, risks and
provenance. Missing inputs never become zeros: the row keeps a machine
reason and lands in the `insufficient` block instead of the ranking.

Known limits of this version (recorded per row, never hidden):
- deposit capitalization schedules are not modelled (`UNSUPPORTED_TERMS`);
- the OFZ quote price is interpreted as percent of face value, and accrued
  interest is derived linearly from the confirmed coupon schedule;
- the metal result is a round trip at the current snapshot — price movement
  over the horizon is not modelled and the row is marked as a scenario.
"""

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from vectorx.calculation.methods.core import nominal_and_real_return
from vectorx.calculation.methods.deposit import simple_deposit
from vectorx.calculation.methods.metal import metal_round_trip
from vectorx.calculation.methods.ofz import DatedCashFlow, hold_to_maturity
from vectorx.calculation.rating import DEFAULT_METRIC, RatingResult, rank_rows
from vectorx.calculation.result import CalcStatus
from vectorx.catalog.errors import (
    FIELD_REQUIRED,
    INFLATION_UNKNOWN,
    INVALID_AMOUNT,
    INVALID_PERIOD,
    CatalogError,
)
from vectorx.catalog.models import (
    Coupon,
    DepositTerms,
    MetalTerms,
    OfzTerms,
    Provenance,
)
from vectorx.catalog.money import CALCULATION_CONTEXT as CTX
from vectorx.catalog.quality import DataPoint
from vectorx.catalog.service import CatalogService

CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
HORIZON_MISMATCH = "HORIZON_MISMATCH"
UNSUPPORTED_TERMS = "UNSUPPORTED_TERMS"

REQUEST_CURRENCY = "RUB"
TAX_RULE_KIND = "personal_income"
TAX_RULE_JURISDICTION = "RU"

RISK_NOT_A_PROMISE = "Расчёт при указанных допущениях не гарантирует будущую доходность."


class InstrumentKind(str, Enum):
    DEPOSIT = "deposit"
    OFZ = "ofz"
    METAL = "metal"


class InflationKind(str, Enum):
    ACTUAL = "actual"
    FORECAST = "forecast"


@dataclass(frozen=True, slots=True)
class ComparisonRequest:
    """One comparable request (`01-rating-policy.md` section 3): amount,
    horizon, RUB and the tax regime are fixed for every instrument."""

    amount: Decimal
    start_date: date
    end_date: date
    kinds: frozenset[InstrumentKind]
    inflation_rate: Decimal | None = None
    inflation_kind: InflationKind | None = None
    metric: str = DEFAULT_METRIC


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    """Explicit costs in RUB. `tax=None` means the tax is unknown — never
    zero; the total is then unknown as well."""

    fees: Decimal
    tax: Decimal | None
    spread: Decimal | None

    def total(self) -> Decimal | None:
        if self.tax is None:
            return None
        total = self.fees
        if self.spread is not None:
            total = CTX.add(total, self.spread)
        return CTX.add(total, self.tax)


@dataclass(frozen=True, slots=True)
class Explanation:
    """Everything needed to verify a result without a closed service
    (`01-rating-policy.md` section 5). Missing provenance marks the row as
    incomplete via `provenance_complete` instead of being hidden."""

    conditions: dict[str, str]
    method_id: str | None
    method_version: str | None
    costs: CostBreakdown | None
    assumptions: tuple[str, ...]
    risks: tuple[str, ...]
    provenance: Provenance | None
    tax_rule_version: str | None
    updated_at: datetime | None

    @property
    def provenance_complete(self) -> bool:
        return self.provenance is not None


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    instrument_key: str
    kind: InstrumentKind
    title: str
    status: CalcStatus
    reasons: tuple[str, ...]
    horizon_days: int
    scenario: bool
    values: dict[str, Decimal | None]
    guaranteed: dict[str, Decimal | None]
    inflation_kind: InflationKind | None
    explanation: Explanation


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    request: ComparisonRequest
    rating: RatingResult


def _conditions(request: ComparisonRequest, tax_rule_version: str | None) -> dict[str, str]:
    return {
        "amount": str(request.amount),
        "currency": REQUEST_CURRENCY,
        "start_date": request.start_date.isoformat(),
        "end_date": request.end_date.isoformat(),
        "tax_regime": tax_rule_version or "не задан — чистый результат недоступен",
    }


class ComparisonService:
    def __init__(self, catalog: CatalogService) -> None:
        self._catalog = catalog

    def compare(self, request: ComparisonRequest, *, owner_scope: int | None) -> ComparisonResult:
        """Runs the same request for every admitted instrument and applies
        the deterministic rating. Raises `CatalogError` on an invalid request."""
        if request.amount <= 0:
            raise CatalogError(INVALID_AMOUNT, "amount must be positive")
        if request.end_date <= request.start_date:
            raise CatalogError(INVALID_PERIOD, "end_date must be after start_date")
        if request.inflation_rate is not None and request.inflation_kind is None:
            raise CatalogError(FIELD_REQUIRED, "inflation_kind is required with inflation_rate")

        rows: list[ComparisonRow] = []
        if InstrumentKind.DEPOSIT in request.kinds:
            rows.extend(self._deposit_rows(request, owner_scope))
        if InstrumentKind.OFZ in request.kinds:
            rows.extend(self._ofz_rows(request, owner_scope))
        if InstrumentKind.METAL in request.kinds:
            rows.extend(self._metal_rows(request, owner_scope))
        return ComparisonResult(request=request, rating=rank_rows(rows, request.metric))

    # ---- shared helpers ----------------------------------------------------

    def _tax(self, income: Decimal, on_date: date) -> tuple[Decimal | None, str | None]:
        """Confirmed personal-income rule effective on the calculation date;
        `None` means the tax is unknown and the net result must stay null."""
        rule = self._catalog.get_tax_rule(TAX_RULE_KIND, TAX_RULE_JURISDICTION, on_date)
        if rule is None:
            return None, None
        raw_rate = rule.payload.get("income_rate")
        if raw_rate is None:
            return None, None
        rate = Decimal(str(raw_rate))
        base = income if income > 0 else Decimal(0)
        return CTX.multiply(base, rate), rule.rule_version

    def _data_row(
        self,
        request: ComparisonRequest,
        point: DataPoint,
        kind: InstrumentKind,
        instrument_key: str,
        title: str,
    ) -> ComparisonRow:
        """A row for data the read model does not serve as current (stale,
        quarantined, invisible snapshot): no value, status + reason only."""
        explanation = Explanation(
            conditions=_conditions(request, None),
            method_id=None,
            method_version=None,
            costs=None,
            assumptions=(),
            risks=(RISK_NOT_A_PROMISE,),
            provenance=point.provenance,
            tax_rule_version=None,
            updated_at=point.provenance.received_at if point.provenance else None,
        )
        return ComparisonRow(
            instrument_key=instrument_key,
            kind=kind,
            title=title,
            status=CalcStatus.UNAVAILABLE,
            reasons=(point.reason or point.status.value,),
            horizon_days=(request.end_date - request.start_date).days,
            scenario=False,
            values={},
            guaranteed={},
            inflation_kind=request.inflation_kind,
            explanation=explanation,
        )

    def _finish(
        self,
        request: ComparisonRequest,
        *,
        kind: InstrumentKind,
        instrument_key: str,
        title: str,
        result,
        values: dict[str, Decimal | None],
        costs: CostBreakdown,
        guaranteed: dict[str, Decimal | None],
        assumptions: tuple[str, ...],
        risks: tuple[str, ...],
        provenance: Provenance | None,
        tax_rule_version: str | None,
        scenario: bool,
        extra_reasons: tuple[str, ...] = (),
    ) -> ComparisonRow:
        reasons = tuple(
            dict.fromkeys((*extra_reasons, *(() if result.reason is None else (result.reason,))))
        )
        return ComparisonRow(
            instrument_key=instrument_key,
            kind=kind,
            title=title,
            status=result.status,
            reasons=reasons,
            horizon_days=(request.end_date - request.start_date).days,
            scenario=scenario,
            values=values,
            guaranteed=guaranteed,
            inflation_kind=request.inflation_kind,
            explanation=Explanation(
                conditions=_conditions(request, tax_rule_version),
                method_id=result.method_id,
                method_version=result.method_version,
                costs=costs,
                assumptions=assumptions,
                risks=risks,
                provenance=provenance,
                tax_rule_version=tax_rule_version,
                updated_at=provenance.received_at if provenance else None,
            ),
        )

    # ---- deposits ----------------------------------------------------------

    def _deposit_rows(
        self, request: ComparisonRequest, owner_scope: int | None
    ) -> list[ComparisonRow]:
        rows = []
        for point in self._catalog.list_deposit_terms(
            owner_scope=owner_scope, on_date=request.start_date
        ):
            rows.append(self._deposit_row(request, point))
        return rows

    def _deposit_row(
        self, request: ComparisonRequest, point: DataPoint[DepositTerms]
    ) -> ComparisonRow:
        terms = point.value
        if terms is None:
            version = point.provenance.snapshot_version if point.provenance else "unknown"
            return self._data_row(
                request, point, InstrumentKind.DEPOSIT, f"deposit:snapshot:{version}", "Вклад"
            )
        key = f"deposit:{terms.id}"
        if terms.currency != REQUEST_CURRENCY:
            return self._uncomputable(
                request, point, InstrumentKind.DEPOSIT, key, terms.product_name, CURRENCY_MISMATCH
            )
        if terms.capitalization:
            return self._uncomputable(
                request, point, InstrumentKind.DEPOSIT, key, terms.product_name, UNSUPPORTED_TERMS
            )
        if terms.annual_rate is None or terms.year_basis is None:
            return self._uncomputable(
                request, point, InstrumentKind.DEPOSIT, key, terms.product_name, FIELD_REQUIRED
            )

        actual_days = (request.end_date - request.start_date).days
        gross_probe = simple_deposit(
            principal=request.amount,
            annual_rate=terms.annual_rate,
            actual_days=actual_days,
            year_basis=terms.year_basis,
            fee_amount=Decimal(0),
            tax_amount=None,
        )
        tax_amount, tax_rule_version = self._tax(
            gross_probe.values["gross_interest"], request.end_date
        )
        result = simple_deposit(
            principal=request.amount,
            annual_rate=terms.annual_rate,
            actual_days=actual_days,
            year_basis=terms.year_basis,
            fee_amount=Decimal(0),
            tax_amount=tax_amount,
        )
        values: dict[str, Decimal | None] = dict(result.values)
        if result.values.get("net_result") is not None:
            core = nominal_and_real_return(
                net_money_result=result.values["net_result"],
                invested_capital=request.amount,
                inflation_rate=request.inflation_rate,
            )
            values["real_return"] = core.values.get("real_return")
        else:
            values["real_return"] = None
        return self._finish(
            request,
            kind=InstrumentKind.DEPOSIT,
            instrument_key=key,
            title=terms.product_name,
            result=result,
            values=values,
            costs=CostBreakdown(fees=Decimal(0), tax=tax_amount, spread=None),
            guaranteed={"principal": request.amount},
            assumptions=(
                f"Простые проценты ACT/{terms.year_basis} без капитализации.",
                "Комиссии не заданы — приняты равными 0.",
            ),
            risks=(
                RISK_NOT_A_PROMISE,
                "Досрочное закрытие считается только по подтверждённой сумме банка.",
                "Страховой лимит — справочный остаток, а не гарантия выплаты.",
            ),
            provenance=point.provenance,
            tax_rule_version=tax_rule_version,
            scenario=False,
            extra_reasons=(INFLATION_UNKNOWN,) if request.inflation_rate is None else (),
        )

    # ---- OFZ ---------------------------------------------------------------

    def _ofz_rows(self, request: ComparisonRequest, owner_scope: int | None) -> list[ComparisonRow]:
        quotes = tuple(
            point.value
            for point in self._catalog.list_quotes(owner_scope=owner_scope, price_kind="actual")
            if point.value is not None and point.value.currency == REQUEST_CURRENCY
        )
        rows = []
        for point in self._catalog.list_ofz_terms(on_date=request.start_date):
            rows.append(self._ofz_row(request, point, quotes))
        return rows

    def _ofz_row(
        self,
        request: ComparisonRequest,
        point: DataPoint[OfzTerms],
        quotes: tuple,
    ) -> ComparisonRow:
        terms = point.value
        if terms is None:
            version = point.provenance.snapshot_version if point.provenance else "unknown"
            return self._data_row(
                request, point, InstrumentKind.OFZ, f"ofz:snapshot:{version}", "ОФЗ"
            )
        key = f"ofz:{terms.instrument_id}"
        title = f"ОФЗ #{terms.instrument_id}"
        if terms.currency != REQUEST_CURRENCY:
            return self._uncomputable(request, point, InstrumentKind.OFZ, key, title, CURRENCY_MISMATCH)
        if terms.maturity_date > request.end_date:
            return self._uncomputable(request, point, InstrumentKind.OFZ, key, title, HORIZON_MISMATCH)
        if terms.redemption_amount is None:
            return self._uncomputable(request, point, InstrumentKind.OFZ, key, title, FIELD_REQUIRED)

        instrument_quotes = [q for q in quotes if q.instrument_id == terms.instrument_id]
        if not instrument_quotes:
            return self._uncomputable(request, point, InstrumentKind.OFZ, key, title, FIELD_REQUIRED)
        quote = max(instrument_quotes, key=lambda q: q.as_of)
        clean_price_fraction = CTX.divide(quote.price, Decimal(100))

        accrued = _accrued_per_unit(
            terms.issue_date, terms.coupon_schedule, request.start_date
        )
        unit_cost = CTX.add(
            CTX.multiply(terms.face_value, clean_price_fraction), accrued
        )
        quantity = int(CTX.divide(request.amount, unit_cost))
        if quantity < 1:
            return self._uncomputable(request, point, InstrumentKind.OFZ, key, title, INVALID_AMOUNT)

        coupon_flows = tuple(
            DatedCashFlow(coupon.date, CTX.multiply(coupon.amount, Decimal(quantity)))
            for coupon in terms.coupon_schedule
            if coupon.date > request.start_date
        )
        redemption = CTX.multiply(terms.redemption_amount, Decimal(quantity))
        common = {
            "quantity": Decimal(quantity),
            "face_value": terms.face_value,
            "clean_price_fraction": clean_price_fraction,
            "accrued_per_unit": accrued,
            "purchase_fee": Decimal(0),
            "coupon_flows": coupon_flows,
            "redemption_amount": redemption,
            "redemption_date": terms.maturity_date,
            "purchase_date": request.start_date,
        }
        gross_probe = hold_to_maturity(**common, tax_amount=None)
        tax_amount, tax_rule_version = self._tax(
            gross_probe.values["gross_result"], request.end_date
        )
        result = hold_to_maturity(
            **common, tax_amount=tax_amount, inflation_rate=request.inflation_rate
        )
        values = dict(result.values)
        values["invested_capital"] = result.values.get("initial_outflow")
        return self._finish(
            request,
            kind=InstrumentKind.OFZ,
            instrument_key=key,
            title=title,
            result=result,
            values=values,
            costs=CostBreakdown(fees=Decimal(0), tax=tax_amount, spread=None),
            guaranteed={"redemption_amount": redemption},
            assumptions=(
                "Цена котировки интерпретирована как процент от номинала.",
                "НКД рассчитан линейно по подтверждённому купонному графику.",
                "Комиссия покупки не задана — принята равной 0.",
                "Удержание до погашения; купоны не реинвестируются.",
            ),
            risks=(
                RISK_NOT_A_PROMISE,
                "YTM описывает только сценарий удержания до погашения.",
                "Цена досрочной продажи может отличаться от расчётной.",
            ),
            provenance=point.provenance,
            tax_rule_version=tax_rule_version,
            scenario=False,
        )

    # ---- metals ------------------------------------------------------------

    def _metal_rows(
        self, request: ComparisonRequest, owner_scope: int | None
    ) -> list[ComparisonRow]:
        rows = []
        for point in self._catalog.list_metal_terms(
            owner_scope=owner_scope, on_date=request.start_date
        ):
            rows.append(self._metal_row(request, point))
        return rows

    def _metal_row(
        self, request: ComparisonRequest, point: DataPoint[MetalTerms]
    ) -> ComparisonRow:
        terms = point.value
        if terms is None:
            version = point.provenance.snapshot_version if point.provenance else "unknown"
            return self._data_row(
                request, point, InstrumentKind.METAL, f"metal:snapshot:{version}", "Металл"
            )
        key = f"metal:{terms.id}"
        title = f"{terms.provider_name} · {terms.metal}"
        if terms.currency != REQUEST_CURRENCY:
            return self._uncomputable(request, point, InstrumentKind.METAL, key, title, CURRENCY_MISMATCH)
        if terms.ask is None or terms.bid is None:
            return self._uncomputable(request, point, InstrumentKind.METAL, key, title, FIELD_REQUIRED)

        quantity = CTX.divide(request.amount, terms.ask)
        common = {
            "quantity": quantity,
            "buy_ask": terms.ask,
            "sell_bid": terms.bid,
            "buy_fee": Decimal(0),
            "sell_fee": Decimal(0),
        }
        gross_probe = metal_round_trip(**common, tax_amount=None)
        tax_amount, tax_rule_version = self._tax(
            gross_probe.values["gross_price_result"], request.end_date
        )
        result = metal_round_trip(**common, tax_amount=tax_amount)
        values: dict[str, Decimal | None] = dict(result.values)
        if result.values.get("net_result") is not None:
            core = nominal_and_real_return(
                net_money_result=result.values["net_result"],
                invested_capital=result.values["invested_capital"],
                inflation_rate=request.inflation_rate,
            )
            values["real_return"] = core.values.get("real_return")
        else:
            values["real_return"] = None
        spread = CTX.multiply(CTX.subtract(terms.ask, terms.bid), quantity)
        return self._finish(
            request,
            kind=InstrumentKind.METAL,
            instrument_key=key,
            title=title,
            result=result,
            values=values,
            costs=CostBreakdown(fees=Decimal(0), tax=tax_amount, spread=spread),
            guaranteed={},
            assumptions=(
                ("Round trip по текущему снимку провайдера; изменение цены металла "
                "за горизонт не моделируется."),
                "Комиссии не заданы — приняты равными 0.",
            ),
            risks=(
                RISK_NOT_A_PROMISE,
                "Сценарный расчёт: продажа не исполняется, котировки могут измениться.",
            ),
            provenance=point.provenance,
            tax_rule_version=tax_rule_version,
            scenario=True,
            extra_reasons=(INFLATION_UNKNOWN,) if request.inflation_rate is None else (),
        )

    def _uncomputable(
        self,
        request: ComparisonRequest,
        point: DataPoint,
        kind: InstrumentKind,
        instrument_key: str,
        title: str,
        reason: str,
    ) -> ComparisonRow:
        row = self._data_row(request, point, kind, instrument_key, title)
        return replace(row, status=CalcStatus.UNAVAILABLE, reasons=(reason,))


def _accrued_per_unit(
    issue_date: date, coupons: tuple[Coupon, ...], purchase_date: date
) -> Decimal:
    """Linear accrued interest from the confirmed coupon schedule; zero when
    no future coupon exists. The schedule comes from a confirmed snapshot —
    the value is derived, never invented."""
    future = sorted((c for c in coupons if c.date >= purchase_date), key=lambda c: c.date)
    if not future:
        return Decimal(0)
    next_coupon = future[0]
    past_dates = [issue_date, *(c.date for c in coupons if c.date < next_coupon.date)]
    period_start = max(d for d in past_dates if d < next_coupon.date)
    period_days = (next_coupon.date - period_start).days
    if period_days <= 0:
        return Decimal(0)
    elapsed = (purchase_date - period_start).days
    if elapsed <= 0:
        return Decimal(0)
    return CTX.multiply(next_coupon.amount, CTX.divide(Decimal(elapsed), Decimal(period_days)))
