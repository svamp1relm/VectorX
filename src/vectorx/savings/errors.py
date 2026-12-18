"""Domain errors of the savings-pilot contour."""

NOT_FOUND = "NOT_FOUND"


class SavingsError(Exception):
    """A domain violation in the savings pilot."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class SavingsNotFoundError(SavingsError):
    """A missing (or invisible to the caller) savings entity; HTTP maps to 404."""

    def __init__(self, detail: str) -> None:
        super().__init__(NOT_FOUND, detail)
