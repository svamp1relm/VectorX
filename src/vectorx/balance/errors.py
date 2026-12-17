"""Domain errors of the target-balance contour (stage 5).

Every error carries a machine-readable `reason` code; HTTP adapters map
them to 400, missing entities to 404 (AGENTS.md). `ActivationValidationError`
carries the structured issues of a failed activation (S3.1).
"""

FIELD_REQUIRED = "FIELD_REQUIRED"
INVALID_AMOUNT = "INVALID_AMOUNT"
DUPLICATE_VALUE = "DUPLICATE_VALUE"
CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
CONFIG_ARCHIVED = "CONFIG_ARCHIVED"
ACTIVATION_INVALID = "ACTIVATION_INVALID"
CLASS_NAME_INVALID = "CLASS_NAME_INVALID"
CLASS_DUPLICATE = "CLASS_DUPLICATE"
SHARE_INVALID = "SHARE_INVALID"
SHARE_SUM_INVALID = "SHARE_SUM_INVALID"
TOLERANCE_NEGATIVE = "TOLERANCE_NEGATIVE"
SCOPE_EMPTY = "SCOPE_EMPTY"
POSITION_UNCLASSIFIED = "POSITION_UNCLASSIFIED"
CLASS_UNKNOWN = "CLASS_UNKNOWN"
VERSION_SUPERSEDED = "VERSION_SUPERSEDED"
UNKNOWN_CONSTRAINT = "UNKNOWN_CONSTRAINT"
NO_ACTIVE_VERSION = "NO_ACTIVE_VERSION"
DECISION_INVALID = "DECISION_INVALID"
COMMENT_REQUIRED = "COMMENT_REQUIRED"
UNKNOWN_NOTIFICATION_KIND = "UNKNOWN_NOTIFICATION_KIND"


class BalanceError(Exception):
    """A domain violation in the target-balance contour."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class BalanceNotFoundError(BalanceError):
    """A missing (or invisible to the caller) entity; HTTP maps it to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__("NOT_FOUND", detail)


class ActivationValidationError(BalanceError):
    """Activation is blocked by validation issues (S3.1): every issue has a
    machine code and points at the offending field/position."""

    def __init__(self, issues: tuple[dict, ...]) -> None:
        detail = "; ".join(f"{issue['code']} ({issue['field']})" for issue in issues)
        super().__init__(ACTIVATION_INVALID, f"activation blocked: {detail}")
        self.issues = issues
