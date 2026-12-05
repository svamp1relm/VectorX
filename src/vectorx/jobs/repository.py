"""Storage contract for the jobs domain (stage 1, step 7).

The domain runner depends only on this protocol; the PostgreSQL adapter lives
in `vectorx.storage.postgres.job_repository`. All methods are synchronous to
match the existing repositories. Retention deletions are part of the same
contract because the built-in handlers operate on identity tables.
"""

from datetime import datetime
from typing import Protocol

from vectorx.jobs.models import Job


class JobRepository(Protocol):
    def enqueue(
        self,
        job_type: str,
        idempotency_key: str,
        scheduled_at: datetime,
        payload: dict,
        max_attempts: int,
    ) -> bool:
        """Insert a pending job unless the idempotency key already exists.
        Returns True when a new row was created."""
        ...

    def claim_due(self, now: datetime, limit: int) -> tuple[Job, ...]:
        """Atomically move due pending jobs to running (`FOR UPDATE SKIP
        LOCKED` in the SQL adapter) and increment attempts."""
        ...

    def requeue_stuck(self, threshold: datetime) -> int:
        """Return jobs stuck in running (started before `threshold`) to
        pending. Returns the number of requeued jobs."""
        ...

    def mark_done(self, job_id: int, finished_at: datetime, result: dict) -> None: ...

    def mark_retry(self, job_id: int, scheduled_at: datetime, error: str) -> None: ...

    def mark_failed(self, job_id: int, finished_at: datetime, error: str) -> None: ...

    def delete_audit_events_before(self, cutoff: datetime) -> int: ...
    def delete_expired_sessions(self, now: datetime) -> int: ...
    def delete_expired_password_resets(self, now: datetime) -> int: ...
