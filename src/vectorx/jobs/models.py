"""Background job containers (stage 1, step 7).

Frozen dataclasses only — no storage or HTTP dependencies (library-first).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    job_type: str
    payload: dict
    idempotency_key: str
    status: JobStatus
    attempts: int
    max_attempts: int
    scheduled_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    last_error: str
    result: dict
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PeriodicJobSpec:
    """A self-rescheduling job: one instance per calendar period, keyed by
    `<job_type>:<period>` so duplicate enqueue is a no-op."""

    job_type: str
    period: timedelta
    max_attempts: int = 3


@dataclass(frozen=True, slots=True)
class RunDueSummary:
    claimed: int = 0
    done: int = 0
    retried: int = 0
    failed: int = 0
    errors: tuple[str, ...] = field(default=())
