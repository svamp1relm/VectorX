"""Closed savings-pilot domain (rub deposits only)."""

from vectorx.savings.comparison import (
    ManualDepositOffer,
    SavingsComparisonRequest,
    SavingsComparisonResult,
    SavingsComparisonRow,
    SavingsComparisonService,
    SavingsMaturityGroup,
)
from vectorx.savings.notifications import (
    SavingsNotification,
    SavingsNotificationPreference,
    SavingsNotificationService,
    SavingsNotificationStatus,
    SavingsNotificationView,
)

__all__ = [
    "ManualDepositOffer",
    "SavingsComparisonRequest",
    "SavingsComparisonResult",
    "SavingsComparisonRow",
    "SavingsComparisonService",
    "SavingsMaturityGroup",
    "SavingsNotification",
    "SavingsNotificationPreference",
    "SavingsNotificationService",
    "SavingsNotificationStatus",
    "SavingsNotificationView",
]
