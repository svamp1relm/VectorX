"""Domain errors of the capital-accounts contour (stage 4).

Every error carries a machine-readable `reason` code; HTTP adapters map
them to 400, missing entities to 404 (AGENTS.md).
"""

FIELD_REQUIRED = "FIELD_REQUIRED"
INVALID_AMOUNT = "INVALID_AMOUNT"
INVALID_CURRENCY = "INVALID_CURRENCY"
INVALID_PERIOD = "INVALID_PERIOD"
DUPLICATE_VALUE = "DUPLICATE_VALUE"
CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
ACCOUNT_ARCHIVED = "ACCOUNT_ARCHIVED"
IMPORT_INVALID = "IMPORT_INVALID"
IMPORT_HAS_ERRORS = "IMPORT_HAS_ERRORS"
CONTRADICTORY_VALUES = "CONTRADICTORY_VALUES"
FLOW_ALREADY_LINKED = "FLOW_ALREADY_LINKED"
IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
TRADING_SCOPE_FORBIDDEN = "TRADING_SCOPE_FORBIDDEN"
UNKNOWN_PROVIDER = "UNKNOWN_PROVIDER"
CONNECTION_REVOKED = "CONNECTION_REVOKED"
SECRET_KEY_NOT_CONFIGURED = "SECRET_KEY_NOT_CONFIGURED"


class AccountsError(Exception):
    """A domain violation in the capital-accounts contour."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class AccountsNotFoundError(AccountsError):
    """A missing (or invisible to the caller) entity; HTTP maps it to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__("NOT_FOUND", detail)
