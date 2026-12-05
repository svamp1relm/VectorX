"""Pydantic request models shared by HTTP routers."""

from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from vectorx.experiments.spec import HistoricalBacktestExperimentSpec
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
