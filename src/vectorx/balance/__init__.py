"""Target-balance contour (stage 5): user-defined target shares, tolerated
deviations and explicit classification rules (S3.1); explainable signals
without any automatic trade and what-if rebalancing variants (S3.2–S3.3).
Library-first: no FastAPI/SQLAlchemy imports outside `vectorx.storage`.
"""

from vectorx.balance.deviation import BalanceSnapshot, ClassDeviation, SnapshotStatus
from vectorx.balance.errors import (
    ActivationValidationError,
    BalanceError,
    BalanceNotFoundError,
)
from vectorx.balance.models import (
    BalanceConfig,
    Classification,
    ClassTarget,
    ConfigConstraints,
    ConfigDetail,
    ConfigStatus,
    ConfigVersion,
    ConstraintCode,
    VersionStatus,
)
from vectorx.balance.service import BalanceService
from vectorx.balance.signals import (
    BalanceNotification,
    BalanceSignal,
    DecisionKind,
    NotificationPrefs,
    SignalDecision,
    SignalStatus,
)
from vectorx.balance.whatif import (
    BalancePlan,
    OperationKind,
    WhatIfEvaluation,
    WhatIfExpenses,
    WhatIfInputs,
    WhatIfOperation,
    WhatIfResult,
)

__all__ = [
    "ActivationValidationError",
    "BalanceConfig",
    "BalanceError",
    "BalanceNotFoundError",
    "BalanceNotification",
    "BalancePlan",
    "BalanceService",
    "BalanceSignal",
    "BalanceSnapshot",
    "ClassDeviation",
    "ClassTarget",
    "Classification",
    "ConfigConstraints",
    "ConfigDetail",
    "ConfigStatus",
    "ConfigVersion",
    "ConstraintCode",
    "DecisionKind",
    "NotificationPrefs",
    "OperationKind",
    "SignalDecision",
    "SignalStatus",
    "SnapshotStatus",
    "VersionStatus",
    "WhatIfEvaluation",
    "WhatIfExpenses",
    "WhatIfInputs",
    "WhatIfOperation",
    "WhatIfResult",
]
