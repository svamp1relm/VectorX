"""Domain errors of the research product contour (stage 6)."""

MARKET_UNKNOWN = "MARKET_UNKNOWN"
SOURCE_NOT_SUPPORTED = "SOURCE_NOT_SUPPORTED"
CALENDAR_NOT_SUPPORTED = "CALENDAR_NOT_SUPPORTED"
CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
FIELD_REQUIRED = "FIELD_REQUIRED"
STRATEGY_VERSION_UNKNOWN = "STRATEGY_VERSION_UNKNOWN"


class ResearchError(Exception):
    """A domain violation in strategy or market-data research metadata."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class ResearchNotFoundError(ResearchError):
    """A missing (or invisible to the caller) entity; HTTP maps it to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__("NOT_FOUND", detail)
