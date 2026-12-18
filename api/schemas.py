"""Pydantic request models shared by HTTP routers."""

from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from vectorx.experiments.spec import (
    HistoricalBacktestExperimentSpec,
    HistoricalStrategySpec,
)
from vectorx.identity.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH


class ExpectancyComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    monte_carlo_experiment_id: int
    historical_experiment_id: int
    reference_risk_fraction: float = Field(default=0.01, gt=0.0, le=1.0)


class WalkForwardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    base: HistoricalBacktestExperimentSpec
    start: AwareDatetime
    end: AwareDatetime
    train_window_days: float = Field(gt=0.0)
    test_window_days: float = Field(gt=0.0)
    step_days: float = Field(gt=0.0)
    reference_risk_fraction: float = Field(default=0.01, gt=0.0, le=1.0)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class PasswordResetRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)


class PasswordResetConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=255)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class SnapshotImportRequest(BaseModel):
    """Import of one raw source snapshot (stage 2); `content` is the raw JSON
    document/series exactly as received — hashing and normalization are
    deterministic for a given content."""

    model_config = ConfigDict(extra="forbid")

    source_code: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=2, max_length=1_000_000)
    description: str = Field(default="", max_length=500)


class QuarantineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=255)


class DepositPublicationRequest(BaseModel):
    """Explicit operator publication of one immutable deposit version."""

    model_config = ConfigDict(extra="forbid")

    deposit_terms_id: int = Field(ge=1)


class DepositUnpublicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="", max_length=255)


class SavingsManualOfferRequest(BaseModel):
    """Participant-entered renewal offer; comparison does not persist it."""

    model_config = ConfigDict(extra="forbid")

    bank_name: str = Field(min_length=1, max_length=255)
    product_name: str = Field(min_length=1, max_length=255)
    annual_rate: str = Field(min_length=1, max_length=64)
    year_basis: int = Field(ge=1)
    term_days: int = Field(ge=1)
    accrual_method: Literal["simple", "monthly_capitalization"]
    payout_date_rule: Literal["maturity_date", "next_business_day"]
    fee_amount: str | None = Field(default=None, min_length=1, max_length=64)
    capitalization: dict | None = None
    rounding: dict | None = None
    early_redemption_terms: dict | None = None


class SavingsComparisonRequest(BaseModel):
    """One amount, opening date and latest availability date (pilot semantics)."""

    model_config = ConfigDict(extra="forbid")

    amount: str = Field(min_length=1, max_length=64)
    opening_date: date
    available_by: date
    manual_offer: SavingsManualOfferRequest | None = None


class SavingsDepositCreateRequest(BaseModel):
    """A participant-confirmed deposit record. The request key is client-generated."""

    model_config = ConfigDict(extra="forbid")

    request_key: str = Field(min_length=8, max_length=64, pattern=r"^\S+$")
    bank_name: str = Field(min_length=1, max_length=255)
    product_name: str = Field(default="", max_length=255)
    amount: str = Field(min_length=1, max_length=64)
    opening_date: date | None = None
    maturity_date: date
    deposit_terms_id: int | None = Field(default=None, ge=1)
    note: str = Field(default="", max_length=1000)


class SavingsDepositCorrectionRequest(BaseModel):
    """Correction of a recorded deposit; history is appended, never rewritten."""

    model_config = ConfigDict(extra="forbid")

    bank_name: str = Field(min_length=1, max_length=255)
    product_name: str = Field(default="", max_length=255)
    amount: str = Field(min_length=1, max_length=64)
    opening_date: date | None = None
    maturity_date: date | None = None
    deposit_terms_id: int | None = Field(default=None, ge=1)
    note: str = Field(default="", max_length=1000)


class SavingsDepositCloseRequest(BaseModel):
    """Explicit confirmation that the participant closed the deposit."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    closed_on: date | None = None
    reason: str = Field(default="", max_length=1000)


class SavingsDepositExtensionRequest(BaseModel):
    """One confirmed renewal: old history is preserved, a new record is created."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    request_key: str = Field(min_length=8, max_length=64, pattern=r"^\S+$")
    bank_name: str = Field(min_length=1, max_length=255)
    product_name: str = Field(default="", max_length=255)
    amount: str = Field(min_length=1, max_length=64)
    opening_date: date | None = None
    maturity_date: date
    deposit_terms_id: int | None = Field(default=None, ge=1)
    note: str = Field(default="", max_length=1000)


class SavingsNotificationPreferenceRequest(BaseModel):
    """One in-app reminder switch; external channels are out of pilot scope."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool


class TaxRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(min_length=1, max_length=64)
    jurisdiction: str = Field(min_length=1, max_length=16)
    rule_version: str = Field(min_length=1, max_length=64)
    valid_from: date
    valid_to: date | None = None
    payload: dict
    snapshot_id: int = Field(ge=1)


class TariffRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_kind: str = Field(min_length=1, max_length=64)
    subject_ref: str = Field(min_length=1, max_length=255)
    rule_version: str = Field(min_length=1, max_length=64)
    valid_from: date
    valid_to: date | None = None
    payload: dict
    snapshot_id: int = Field(ge=1)


class AccountCreateRequest(BaseModel):
    """Manual account creation (stage 4, S2.1). A duplicate identity is
    rejected unless the user explicitly asks for a separate record."""

    model_config = ConfigDict(extra="forbid")

    organization: str = Field(default="", max_length=255)
    kind: Literal["cash", "deposit", "brokerage", "metal", "crypto", "other"]
    name: str = Field(min_length=1, max_length=255)
    currency: str = Field(min_length=3, max_length=3)
    note: str = Field(default="", max_length=1000)
    allow_duplicate: bool = False


class AccountArchiveRequest(BaseModel):
    """Archiving requires an explicit confirmation (S2.1)."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class PositionCreateRequest(BaseModel):
    """Manual position entry (stage 4, S2.1). Decimals arrive as strings;
    `price=None` means the valuation price is unknown — never a zero. A draft
    is saved but excluded from aggregates."""

    model_config = ConfigDict(extra="forbid")

    asset_kind: Literal["currency", "deposit", "security", "metal", "crypto", "unsupported"]
    asset_ref: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=32)
    quantity: str = Field(min_length=1, max_length=64)
    price: str | None = Field(default=None, max_length=64)
    price_currency: str | None = Field(default=None, min_length=3, max_length=3)
    price_as_of: date | None = None
    status: Literal["draft", "confirmed"] = "confirmed"
    note: str = Field(default="", max_length=1000)


class PositionCorrectionRequest(BaseModel):
    """A correction appends a new version; the previous one stays in history."""

    model_config = ConfigDict(extra="forbid")

    quantity: str = Field(min_length=1, max_length=64)
    price: str | None = Field(default=None, max_length=64)
    price_currency: str | None = Field(default=None, min_length=3, max_length=3)
    price_as_of: date | None = None
    note: str = Field(default="", max_length=1000)


class FxRateCreateRequest(BaseModel):
    """A confirmed conversion rate entered by the owner (stage 4, S2.1);
    only such rates are ever used for valuation."""

    model_config = ConfigDict(extra="forbid")

    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: str = Field(min_length=1, max_length=64)
    as_of: date


class ImportCreateRequest(BaseModel):
    """Positions-file import (stage 4, S2.2): the CSV content plus an optional
    column mapping (canonical name -> file header). Nothing is applied before
    an explicit confirm."""

    model_config = ConfigDict(extra="forbid")

    account_id: int = Field(ge=1)
    filename: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=1_000_000)
    mapping: dict[str, str] = Field(default_factory=dict)


class ImportConfirmRequest(BaseModel):
    """`all` requires an error-free file; `valid_only` imports the valid
    subset. Duplicates are skipped and reported, never merged."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["all", "valid_only"]


class FlowCreateRequest(BaseModel):
    """A money flow of an account (stage 4, S2.3): an external deposit or
    withdrawal. The amount arrives as a string and must be positive."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["deposit", "withdrawal"]
    amount: str = Field(min_length=1, max_length=64)
    currency: str = Field(min_length=3, max_length=3)
    occurred_on: date
    note: str = Field(default="", max_length=1000)


class TransferLinkRequest(BaseModel):
    """Explicitly link a withdrawal on one own account with a deposit on
    another (double-counting exclusion). Ambiguous pairs are rejected,
    never guessed."""

    model_config = ConfigDict(extra="forbid")

    outflow_id: int = Field(ge=1)
    inflow_id: int = Field(ge=1)
    note: str = Field(default="", max_length=1000)


class TransferCancelRequest(BaseModel):
    """Cancelling a transfer keeps the record and requires an explicit
    confirmation (append-only audit)."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class ConnectionCreateRequest(BaseModel):
    """Read-only provider connection (stage 4, S2.4): the token is accepted
    once, stored only as Fernet ciphertext and never returned. Scopes outside
    the read-only set block the connect (400 TRADING_SCOPE_FORBIDDEN)."""

    model_config = ConfigDict(extra="forbid")

    account_id: int = Field(ge=1)
    provider: str = Field(min_length=1, max_length=64)
    token: str = Field(min_length=1, max_length=1000)
    scopes: list[str] = Field(
        default_factory=lambda: ["balances:read", "positions:read"]
    )


class ConnectionRevokeRequest(BaseModel):
    """Revoking stops all updates and wipes the stored token; the record
    stays. Requires an explicit confirmation."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class ReconciliationCheckRequest(BaseModel):
    """Reconciliation check (stage 4, S2.3): the statement value against the
    recorded one. A mismatch stays visible until explicitly resolved."""

    model_config = ConfigDict(extra="forbid")

    position_id: int = Field(ge=1)
    expected_quantity: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=1000)


class ReconciliationResolveRequest(BaseModel):
    """Resolve a mismatch by choosing the truth version; `statement` applies
    the expected value as a new correction version. No automatic resolution."""

    model_config = ConfigDict(extra="forbid")

    resolution: Literal["statement", "current"]
    confirm: bool = False


class ComparisonRequestBody(BaseModel):
    """Comparison request (stage 3, step 5): amount, horizon, RUB and the tax
    regime are shared by every instrument. Decimals arrive as strings —
    binary float is rejected in the domain (`parse_decimal`). An inflation
    rate always carries its kind: forecast is never presented as fact."""

    model_config = ConfigDict(extra="forbid")

    amount: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date
    kinds: list[Literal["deposit", "ofz", "metal"]] | None = None
    inflation_rate: str | None = Field(default=None, max_length=64)
    inflation_kind: Literal["actual", "forecast"] | None = None
    metric: Literal["net_return", "net_result", "ytm"] = "net_return"

    @model_validator(mode="after")
    def _inflation_kind_required(self):
        if self.inflation_rate is not None and self.inflation_kind is None:
            raise ValueError("inflation_kind is required with inflation_rate")
        return self


class EarlyExitRequestBody(BaseModel):
    """Early-exit scenario inputs (stage 3, S1.3). All numbers are decimal
    strings; scenario prices are what-if inputs — no sale or closure is ever
    executed. `tax_amount=None` means the tax is unknown: the net result is
    then null, never zero."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["deposit", "ofz", "metal"]
    tax_amount: str | None = Field(default=None, max_length=64)
    fee_amount: str | None = Field(default=None, max_length=64)
    principal: str | None = Field(default=None, max_length=64)
    early_redemption_amount: str | None = Field(default=None, max_length=64)
    quantity: str | None = Field(default=None, max_length=64)
    remaining_face: str | None = Field(default=None, max_length=64)
    scenario_clean_price_percent: str | None = Field(default=None, max_length=64)
    scenario_accrued_per_unit: str | None = Field(default=None, max_length=64)
    initial_outflow: str | None = Field(default=None, max_length=64)
    buy_ask: str | None = Field(default=None, max_length=64)
    scenario_bid: str | None = Field(default=None, max_length=64)
# ---- target balance (stage 5, S3.1) -----------------------------------------


class BalanceConfigCreateRequest(BaseModel):
    """Create a target-balance configuration. Every rule is defined and
    confirmed by the user; VectorX never proposes shares (REG-03)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    note: str = Field(default="", max_length=1000)


class BalanceConfigArchiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class BalanceClassTargetBody(BaseModel):
    """One class of the target structure: share as a fraction string (`0.70`
    means 70%), tolerance in percentage points. Decimals arrive as strings —
    binary float is never accepted (ADR-NEXT-04)."""

    model_config = ConfigDict(extra="forbid")

    class_name: str = Field(min_length=1, max_length=64)
    target_share: str = Field(min_length=1, max_length=64)
    tolerance_pp: str = Field(min_length=1, max_length=64)


class BalanceVersionCreateRequest(BaseModel):
    """Append a new draft version of the rules. An inconsistent share sum is
    allowed in a draft and blocks activation instead (S3.1)."""

    model_config = ConfigDict(extra="forbid")

    targets: list[BalanceClassTargetBody] = Field(min_length=1, max_length=64)
    review_horizon_days: int | None = Field(default=None, ge=1)
    constraint_codes: list[Literal["no_new_trades", "expense_limit", "deposit_dates"]] = (
        Field(default_factory=list, max_length=16)
    )
    expense_limit: str | None = Field(default=None, max_length=64)


class BalanceScopeRequest(BaseModel):
    """Replace the covered accounts of a configuration."""

    model_config = ConfigDict(extra="forbid")

    account_ids: list[int] = Field(min_length=0, max_length=256)


class BalanceClassificationBody(BaseModel):
    """One position→class assignment; `class_name=None` removes the mapping."""

    model_config = ConfigDict(extra="forbid")

    position_id: int = Field(ge=1)
    class_name: str | None = Field(default=None, max_length=64)


class BalanceClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mappings: list[BalanceClassificationBody] = Field(min_length=1, max_length=1024)


class BalanceActivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class BalanceWhatIfOperationBody(BaseModel):
    """One scenario flow of a what-if variant (S3.3): buy adds external cash
    to a class, sell removes value, early_close is a deposit closed before
    its date. Amounts are decimal strings in the target currency."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["buy", "sell", "early_close"]
    class_name: str = Field(min_length=1, max_length=64)
    amount: str = Field(min_length=1, max_length=64)


class BalanceWhatIfInputsBody(BaseModel):
    """Explicit user inputs of a variant. Omitted expense fields mean "not
    confirmed" — the backend never substitutes a zero (TAX_UNKNOWN)."""

    model_config = ConfigDict(extra="forbid")

    available_cash: str = Field(min_length=1, max_length=64)
    fee: str | None = Field(default=None, max_length=64)
    spread: str | None = Field(default=None, max_length=64)
    taxable_income: str | None = Field(default=None, max_length=64)
    early_close_penalty: str | None = Field(default=None, max_length=64)


class BalanceWhatIfRequest(BaseModel):
    """Evaluate one variant on the current snapshot. Pure modelling — no
    order is created and the ledger is never touched."""

    model_config = ConfigDict(extra="forbid")

    operations: list[BalanceWhatIfOperationBody] = Field(min_length=1, max_length=256)
    inputs: BalanceWhatIfInputsBody
    target_currency: str = Field(default="RUB", min_length=3, max_length=8)
    on_date: date | None = None


class BalancePlanCreateRequest(BalanceWhatIfRequest):
    """Save the evaluated variant as an append-only scenario record."""

    name: str = Field(min_length=1, max_length=255)


class BalanceDecisionRequest(BaseModel):
    """The explicit decision on one signal revision (S3.2): `confirmed` and
    `dismissed` are final (a repeat is a no-op), `later` postpones.
    Dismissal requires a comment."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["confirmed", "dismissed", "later"]
    comment: str = Field(default="", max_length=1000)


class BalanceNotificationPrefsRequest(BaseModel):
    """In-app notification switches (REG-10 v1); unknown kinds are rejected."""

    model_config = ConfigDict(extra="forbid")

    enabled_kinds: list[str] = Field(max_length=16)


# ---- research product contour (stage 6, S4) ---------------------------------


class ResearchMarketDataCreateRequest(BaseModel):
    """Import one verified OHLCV snapshot as CSV text. No external source is
    contacted; source, market and calendar are explicit user input."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(min_length=1, max_length=64)
    timeframe: str = Field(min_length=1, max_length=32)
    market: Literal["equities", "crypto"]
    source_code: Literal["SRC-010", "SRC-011"]
    calendar_id: str = Field(min_length=1, max_length=64)
    as_of: AwareDatetime
    content: str = Field(min_length=2, max_length=1_000_000)
    note: str = Field(default="", max_length=500)


class ResearchStrategySelectionRequest(BaseModel):
    """Explicitly select one published strategy version. The choice is a
    research preference only and never authorizes automation."""

    model_config = ConfigDict(extra="forbid")

    strategy_type: str = Field(min_length=1, max_length=64)
    strategy_version: int = Field(ge=1)
    confirm: bool = False


# ---- sandbox automation (stage 7, S5) ---------------------------------------


class AutomationConfigCreateRequest(BaseModel):
    """Create a sandbox automation draft. Activation is a separate explicit
    confirmation and never follows from strategy selection alone."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    provider: Literal["sandbox"]
    account_ref: str = Field(min_length=1, max_length=128)
    strategy: HistoricalStrategySpec
    snapshot_id: int = Field(ge=1)
    allowed_symbols: list[str] = Field(min_length=1, max_length=64)
    order_quantity: str = Field(min_length=1, max_length=64)
    max_order_notional: str = Field(min_length=1, max_length=64)
    daily_notional_limit: str = Field(min_length=1, max_length=64)
    gross_exposure_limit: str = Field(min_length=1, max_length=64)
    daily_order_limit: int = Field(ge=1, le=10_000)
    max_data_age_minutes: int = Field(ge=1, le=1_000_000)


class AutomationActionRequest(BaseModel):
    """Explicit confirmation for activation, resume, cancel, or global stop."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


class AutomationCommandRequest(BaseModel):
    """Run the backend-generated sandbox signal once. The same key replays
    the stored command and never calls the adapter again."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128)
