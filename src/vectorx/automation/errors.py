"""Domain errors of the sandbox automation contour (stage 7)."""

FIELD_REQUIRED = "FIELD_REQUIRED"
INVALID_AMOUNT = "INVALID_AMOUNT"
CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
CONFIG_STATUS_INVALID = "CONFIG_STATUS_INVALID"
STRATEGY_SELECTION_MISMATCH = "STRATEGY_SELECTION_MISMATCH"
STRATEGY_VERSION_UNKNOWN = "STRATEGY_VERSION_UNKNOWN"
SYMBOL_NOT_ALLOWED = "SYMBOL_NOT_ALLOWED"
MARKET_NOT_SUPPORTED = "MARKET_NOT_SUPPORTED"
DATA_STALE = "DATA_STALE"
NO_EXECUTABLE_SIGNAL = "NO_EXECUTABLE_SIGNAL"
LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
ORDER_NOT_CANCELLABLE = "ORDER_NOT_CANCELLABLE"
PROVIDER_NOT_ALLOWED = "PROVIDER_NOT_ALLOWED"
PRODUCTION_DISABLED = "PRODUCTION_DISABLED"
GLOBAL_STOP_ACTIVE = "GLOBAL_STOP_ACTIVE"


class AutomationError(Exception):
    """A domain violation in sandbox automation."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class AutomationNotFoundError(AutomationError):
    """A missing (or invisible to the caller) entity; HTTP maps it to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__("NOT_FOUND", detail)


class AutomationForbiddenError(AutomationError):
    """An action outside the approved sandbox boundary; HTTP maps it to 403."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(reason, detail)
