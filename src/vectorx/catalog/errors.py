"""Domain errors of the data catalog (stage 2).

Every error carries a machine-readable `reason` code from
`docs/stage-0/04-methods.md` section 1 / `docs/stage-2/01-data-model.md`;
HTTP adapters map them to 400, missing entities to 404 (AGENTS.md).
"""

FIELD_REQUIRED = "FIELD_REQUIRED"
TAX_UNKNOWN = "TAX_UNKNOWN"
INFLATION_UNKNOWN = "INFLATION_UNKNOWN"
INCOMPARABLE_FLOWS = "INCOMPARABLE_FLOWS"
NO_UNIQUE_YTM = "NO_UNIQUE_YTM"
INVALID_PERIOD = "INVALID_PERIOD"
INVALID_AMOUNT = "INVALID_AMOUNT"
SOURCE_NOT_ADMITTED = "SOURCE_NOT_ADMITTED"
DOCUMENT_INCOMPLETE = "DOCUMENT_INCOMPLETE"
DUPLICATE_VALUE = "DUPLICATE_VALUE"
CONTRADICTORY_VALUES = "CONTRADICTORY_VALUES"
VALUE_OUT_OF_RANGE = "VALUE_OUT_OF_RANGE"
ASK_BID_REVERSED = "ASK_BID_REVERSED"
STALE = "STALE"
QUARANTINED = "QUARANTINED"
SNAPSHOT_INVALID = "SNAPSHOT_INVALID"
PERSONAL_SOURCE_NOT_PUBLISHABLE = "PERSONAL_SOURCE_NOT_PUBLISHABLE"
DEMO_NOT_PUBLISHABLE = "DEMO_NOT_PUBLISHABLE"
SNAPSHOT_NOT_VERIFIED = "SNAPSHOT_NOT_VERIFIED"


class CatalogError(Exception):
    """A domain violation in the catalog contour."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class CatalogNotFoundError(CatalogError):
    """A missing (or invisible to the caller) entity; HTTP maps it to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__("NOT_FOUND", detail)
