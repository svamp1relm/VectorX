"""Built-in job types of stage 1 and the default runner assembly.

`audit_retention` enforces the 12-month audit log retention from
`docs/stage-1/02-security-model.md`; `session_cleanup` purges expired
sessions and password reset tokens. Both handlers are idempotent: a repeated
run for the same window deletes zero rows.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from vectorx.identity.models import utc_now
from vectorx.jobs.models import Job, PeriodicJobSpec
from vectorx.jobs.repository import JobRepository
from vectorx.jobs.runner import JobRunner

AUDIT_RETENTION = "audit_retention"
SESSION_CLEANUP = "session_cleanup"

AUDIT_RETENTION_AGE = timedelta(days=365)

PERIODIC_JOBS: tuple[PeriodicJobSpec, ...] = (
    PeriodicJobSpec(job_type=AUDIT_RETENTION, period=timedelta(days=1)),
    PeriodicJobSpec(job_type=SESSION_CLEANUP, period=timedelta(hours=1)),
)


def _audit_retention_handler(
    repository: JobRepository, now: Callable[[], datetime]
) -> Callable[[Job], dict]:
    def handle(job: Job) -> dict:
        cutoff = now() - AUDIT_RETENTION_AGE
        deleted = repository.delete_audit_events_before(cutoff)
        return {"cutoff": cutoff.isoformat(), "deleted": deleted}

    return handle


def _session_cleanup_handler(
    repository: JobRepository, now: Callable[[], datetime]
) -> Callable[[Job], dict]:
    def handle(job: Job) -> dict:
        sessions = repository.delete_expired_sessions(now())
        resets = repository.delete_expired_password_resets(now())
        return {"sessions_deleted": sessions, "password_resets_deleted": resets}

    return handle


def build_default_runner(
    repository: JobRepository, now: Callable[[], datetime] = utc_now
) -> JobRunner:
    handlers = {
        AUDIT_RETENTION: _audit_retention_handler(repository, now),
        SESSION_CLEANUP: _session_cleanup_handler(repository, now),
    }
    return JobRunner(repository, handlers=handlers, periodic=PERIODIC_JOBS, now=now)
