"""Pydantic request models shared by HTTP routers."""

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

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
