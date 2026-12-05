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
