"""Calculation result contract (stage 3, step 1).

Every method returns a `CalculationResult` with a stable `method_id`, an
independent `method_version`, a machine status and Decimal values
(`04-methods.md` section 1). Missing inputs never become zeros:
`unavailable` keeps the computable values and nulls the rest with a reason
(`TAX_UNKNOWN`, `INFLATION_UNKNOWN`); `error` returns no values.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class CalcStatus(str, Enum):
    OK = "ok"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class CalculationResult:
    method_id: str
    method_version: str
    status: CalcStatus
    reason: str | None
    field: str | None
    values: dict[str, Decimal | None]

    @staticmethod
    def ok(method_id: str, method_version: str, values: dict[str, Decimal | None]):
        return CalculationResult(method_id, method_version, CalcStatus.OK, None, None, values)

    @staticmethod
    def unavailable(
        method_id: str,
        method_version: str,
        reason: str,
        values: dict[str, Decimal | None],
    ):
        return CalculationResult(
            method_id, method_version, CalcStatus.UNAVAILABLE, reason, None, values
        )

    @staticmethod
    def error(method_id: str, method_version: str, reason: str, field: str | None = None):
        return CalculationResult(method_id, method_version, CalcStatus.ERROR, reason, field, {})
