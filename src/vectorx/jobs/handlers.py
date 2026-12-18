"""Built-in job types of stage 1 and the default runner assembly.

`audit_retention` enforces the 12-month audit log retention from
`docs/stage-1/02-security-model.md`; `session_cleanup` purges expired
sessions and password reset tokens. Both handlers are idempotent: a repeated
run for the same window deletes zero rows.

Stage 4 adds `connection_sync` (S2.4): an hourly pass over non-revoked
read-only connections. It is registered only when a `ConnectionsService`
is provided (the CLI wires it when `VECTORX_SECRET_KEY` is configured);
the sync itself is idempotent and revoked connections are never synced.

Stage 5 adds `balance_eval` (S3.2): a daily deviation evaluation of every
active target-balance config. Registered only when a `BalanceService` is
provided; idempotent by the signal dedup key, and a signal never creates a
trade.

The savings pilot adds `savings_notification_eval`: a daily pass that creates
one in-app maturity reminder per owner, deposit and current maturity date, and
deactivates stale events. It is registered when the CLI provides the service.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from vectorx.identity.models import utc_now
from vectorx.jobs.models import Job, PeriodicJobSpec
from vectorx.jobs.repository import JobRepository
from vectorx.jobs.runner import JobRunner

if TYPE_CHECKING:
    from vectorx.accounts.connections import ConnectionsService
    from vectorx.balance.service import BalanceService
    from vectorx.savings.notifications import SavingsNotificationService

AUDIT_RETENTION = "audit_retention"
SESSION_CLEANUP = "session_cleanup"
CONNECTION_SYNC = "connection_sync"
BALANCE_EVAL = "balance_eval"
SAVINGS_NOTIFICATION_EVAL = "savings_notification_eval"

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


def _connection_sync_handler(connections: "ConnectionsService") -> Callable[[Job], dict]:
    def handle(job: Job) -> dict:
        summaries = connections.sync_all_active()
        return {
            "synced": sum(1 for s in summaries if s.status.value == "active"),
            "failed": sum(1 for s in summaries if s.status.value != "active"),
        }

    return handle


def _balance_eval_handler(balance: "BalanceService") -> Callable[[Job], dict]:
    """Daily deviation evaluation of every active config (stage 5, S3.2).
    Idempotent: a repeated pass over an unchanged snapshot is a no-op by the
    signal dedup key."""

    def handle(job: Job) -> dict:
        return balance.evaluate_all_active()

    return handle


def _savings_notification_handler(
    service: "SavingsNotificationService",
) -> Callable[[Job], dict]:
    """Daily maturity-reminder evaluation of the savings pilot."""

    def handle(job: Job) -> dict:
        return service.evaluate_all()

    return handle


def build_default_runner(
    repository: JobRepository,
    now: Callable[[], datetime] = utc_now,
    connections: "ConnectionsService | None" = None,
    balance: "BalanceService | None" = None,
    savings_notifications: "SavingsNotificationService | None" = None,
) -> JobRunner:
    handlers = {
        AUDIT_RETENTION: _audit_retention_handler(repository, now),
        SESSION_CLEANUP: _session_cleanup_handler(repository, now),
    }
    periodic = list(PERIODIC_JOBS)
    if connections is not None:
        handlers[CONNECTION_SYNC] = _connection_sync_handler(connections)
        periodic.append(
            PeriodicJobSpec(job_type=CONNECTION_SYNC, period=timedelta(hours=1))
        )
    if balance is not None:
        handlers[BALANCE_EVAL] = _balance_eval_handler(balance)
        periodic.append(PeriodicJobSpec(job_type=BALANCE_EVAL, period=timedelta(days=1)))
    if savings_notifications is not None:
        handlers[SAVINGS_NOTIFICATION_EVAL] = _savings_notification_handler(
            savings_notifications
        )
        periodic.append(
            PeriodicJobSpec(
                job_type=SAVINGS_NOTIFICATION_EVAL, period=timedelta(days=1)
            )
        )
    return JobRunner(repository, handlers=handlers, periodic=tuple(periodic), now=now)
