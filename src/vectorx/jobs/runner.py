"""Job execution: claim due jobs, run handlers, retry with backoff.

Idempotency is layered (`docs/stage-1/03-background-jobs.md`): enqueue is
keyed by a natural `idempotency_key`, claiming is atomic per row, and handlers
are written so a repeated execution is a no-op (DELETE ... WHERE past cutoff
removes zero rows on rerun).
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from vectorx.identity.models import utc_now
from vectorx.jobs.models import Job, PeriodicJobSpec, RunDueSummary
from vectorx.jobs.repository import JobRepository

RETRY_BACKOFF_BASE = timedelta(minutes=1)
STUCK_TIMEOUT = timedelta(minutes=10)
DEFAULT_RUN_LIMIT = 10
_MAX_ERROR_LENGTH = 500

JobHandler = Callable[[Job], dict]


def _period_key(job_type: str, moment: datetime, period: timedelta) -> str:
    if period >= timedelta(days=1):
        return f"{job_type}:{moment:%Y-%m-%d}"
    return f"{job_type}:{moment:%Y-%m-%dT%H}"


def _next_period_start(moment: datetime, period: timedelta) -> datetime:
    if period >= timedelta(days=1):
        day = moment.date() + timedelta(days=1)
        return datetime(day.year, day.month, day.day, tzinfo=moment.tzinfo)
    return moment.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


class JobRunner:
    def __init__(
        self,
        repository: JobRepository,
        handlers: dict[str, JobHandler],
        periodic: tuple[PeriodicJobSpec, ...] = (),
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repository = repository
        self._handlers = handlers
        self._periodic = periodic
        self._now = now

    def ensure_periodic(self) -> None:
        """Make sure the current period's instance of every periodic job is
        enqueued; duplicates collapse on the idempotency key."""
        moment = self._now()
        for spec in self._periodic:
            self._repository.enqueue(
                spec.job_type,
                _period_key(spec.job_type, moment, spec.period),
                moment,
                {},
                spec.max_attempts,
            )

    def run_due(self, limit: int = DEFAULT_RUN_LIMIT) -> RunDueSummary:
        self.ensure_periodic()
        self._repository.requeue_stuck(self._now() - STUCK_TIMEOUT)
        jobs = self._repository.claim_due(self._now(), limit)

        done = retried = failed = 0
        errors: list[str] = []
        for job in jobs:
            handler = self._handlers.get(job.job_type)
            if handler is None:
                error = f"unknown job type: {job.job_type}"
                self._repository.mark_failed(job.id, self._now(), error)
                failed += 1
                errors.append(error)
                continue
            try:
                result = handler(job)
            except Exception as exc:  # noqa: BLE001 — any handler failure follows the retry policy
                error = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR_LENGTH]
                if job.attempts >= job.max_attempts:
                    self._repository.mark_failed(job.id, self._now(), error)
                    failed += 1
                else:
                    backoff = RETRY_BACKOFF_BASE * (2 ** (job.attempts - 1))
                    self._repository.mark_retry(job.id, self._now() + backoff, error)
                    retried += 1
                errors.append(error)
                continue
            self._repository.mark_done(job.id, self._now(), result)
            done += 1
            spec = next((s for s in self._periodic if s.job_type == job.job_type), None)
            if spec is not None:
                next_start = _next_period_start(self._now(), spec.period)
                self._repository.enqueue(
                    spec.job_type,
                    _period_key(spec.job_type, next_start, spec.period),
                    next_start,
                    {},
                    spec.max_attempts,
                )

        return RunDueSummary(
            claimed=len(jobs), done=done, retried=retried, failed=failed, errors=tuple(errors)
        )
