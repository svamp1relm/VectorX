"""JobRunner use-case tests against an in-memory repository."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from vectorx.jobs.handlers import (
    AUDIT_RETENTION,
    BALANCE_EVAL,
    SAVINGS_NOTIFICATION_EVAL,
    SESSION_CLEANUP,
    build_default_runner,
)
from vectorx.jobs.models import Job, JobStatus, PeriodicJobSpec
from vectorx.jobs.runner import RETRY_BACKOFF_BASE, STUCK_TIMEOUT, JobRunner


class InMemoryJobRepository:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.audit_events: list[dict] = []
        self.sessions: list[dict] = []
        self.password_resets: list[dict] = []
        self._next_id = 1

    def enqueue(self, job_type, idempotency_key, scheduled_at, payload, max_attempts):
        if idempotency_key in self.jobs:
            return False
        self.jobs[idempotency_key] = Job(
            id=self._next_id,
            job_type=job_type,
            payload=payload,
            idempotency_key=idempotency_key,
            status=JobStatus.PENDING,
            attempts=0,
            max_attempts=max_attempts,
            scheduled_at=scheduled_at,
            started_at=None,
            finished_at=None,
            last_error="",
            result={},
            created_at=scheduled_at,
        )
        self._next_id += 1
        return True

    def claim_due(self, now, limit):
        due = sorted(
            (j for j in self.jobs.values() if j.status == JobStatus.PENDING and j.scheduled_at <= now),
            key=lambda j: (j.scheduled_at, j.id),
        )[:limit]
        claimed = []
        for job in due:
            updated = replace(
                job, status=JobStatus.RUNNING, started_at=now, attempts=job.attempts + 1
            )
            self.jobs[job.idempotency_key] = updated
            claimed.append(updated)
        return tuple(claimed)

    def requeue_stuck(self, threshold):
        requeued = 0
        for key, job in self.jobs.items():
            if job.status == JobStatus.RUNNING and job.started_at < threshold:
                self.jobs[key] = replace(job, status=JobStatus.PENDING, started_at=None)
                requeued += 1
        return requeued

    def mark_done(self, job_id, finished_at, result):
        self._update(job_id, status=JobStatus.DONE, finished_at=finished_at, result=result)

    def mark_retry(self, job_id, scheduled_at, error):
        self._update(job_id, status=JobStatus.PENDING, scheduled_at=scheduled_at, last_error=error)

    def mark_failed(self, job_id, finished_at, error):
        self._update(job_id, status=JobStatus.FAILED, finished_at=finished_at, last_error=error)

    def _update(self, job_id, **changes):
        for key, job in self.jobs.items():
            if job.id == job_id:
                self.jobs[key] = replace(job, **changes)
                return
        raise KeyError(job_id)

    def delete_audit_events_before(self, cutoff):
        kept = [e for e in self.audit_events if e["created_at"] >= cutoff]
        deleted = len(self.audit_events) - len(kept)
        self.audit_events = kept
        return deleted

    def delete_expired_sessions(self, now):
        kept = [s for s in self.sessions if s["expires_at"] >= now]
        deleted = len(self.sessions) - len(kept)
        self.sessions = kept
        return deleted

    def delete_expired_password_resets(self, now):
        kept = [r for r in self.password_resets if r["expires_at"] >= now]
        deleted = len(self.password_resets) - len(kept)
        self.password_resets = kept
        return deleted


class _Clock:
    def __init__(self):
        self._now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self._now

    def advance(self, **kwargs):
        self._now += timedelta(**kwargs)


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def repo():
    return InMemoryJobRepository()


def _failing(job):
    raise RuntimeError("boom")


def test_enqueue_dedup_by_idempotency_key(repo, clock):
    assert repo.enqueue("t", "key", clock(), {}, 3) is True
    assert repo.enqueue("t", "key", clock(), {}, 3) is False
    assert len(repo.jobs) == 1


def test_run_due_executes_handler_and_marks_done(repo, clock):
    runner = JobRunner(repo, handlers={"t": lambda job: {"ok": True}}, now=clock)
    repo.enqueue("t", "key", clock(), {}, 3)

    summary = runner.run_due()

    assert summary.claimed == 1
    assert summary.done == 1
    job = repo.jobs["key"]
    assert job.status == JobStatus.DONE
    assert job.result == {"ok": True}
    assert job.attempts == 1


def test_second_run_due_is_a_noop(repo, clock):
    runner = build_default_runner(repo, now=clock)
    repo.audit_events = [
        {"created_at": clock() - timedelta(days=400)},
        {"created_at": clock() - timedelta(days=10)},
    ]

    first = runner.run_due()
    assert first.done == 2  # audit_retention + session_cleanup
    assert len(repo.audit_events) == 1  # только старше 12 месяцев удалено

    second = runner.run_due()
    assert second.claimed == 0
    assert len(repo.audit_events) == 1


def test_periodic_job_reschedules_next_period(repo, clock):
    runner = build_default_runner(repo, now=clock)
    runner.run_due()

    audit_next = repo.jobs[f"{AUDIT_RETENTION}:2026-12-06"]
    assert audit_next.status == JobStatus.PENDING
    assert audit_next.scheduled_at == datetime(2026, 12, 6, 0, 0, tzinfo=UTC)
    session_next_key = f"{SESSION_CLEANUP}:2026-12-05T13"
    assert repo.jobs[session_next_key].scheduled_at == datetime(2026, 12, 5, 13, 0, tzinfo=UTC)

    clock.advance(days=1)
    summary = runner.run_due()
    assert summary.done >= 1


def test_handler_failure_retries_with_backoff(repo, clock):
    runner = JobRunner(repo, handlers={"t": _failing}, now=clock)
    repo.enqueue("t", "key", clock(), {}, 3)

    summary = runner.run_due()

    assert summary.retried == 1
    job = repo.jobs["key"]
    assert job.status == JobStatus.PENDING
    assert job.scheduled_at == clock() + RETRY_BACKOFF_BASE
    assert "RuntimeError" in job.last_error


def test_handler_failure_eventually_marks_failed(repo, clock):
    runner = JobRunner(repo, handlers={"t": _failing}, now=clock)
    repo.enqueue("t", "key", clock(), {}, 1)

    summary = runner.run_due()

    assert summary.failed == 1
    assert repo.jobs["key"].status == JobStatus.FAILED


def test_unknown_job_type_marks_failed(repo, clock):
    runner = JobRunner(repo, handlers={}, now=clock)
    repo.enqueue("mystery", "key", clock(), {}, 3)

    summary = runner.run_due()

    assert summary.failed == 1
    assert "unknown job type" in repo.jobs["key"].last_error


def test_stuck_job_is_requeued(repo, clock):
    runner = JobRunner(repo, handlers={"t": lambda job: {}}, now=clock)
    repo.enqueue("t", "key", clock(), {}, 3)
    claimed = repo.claim_due(clock(), 1)
    stale = replace(claimed[0], started_at=clock() - STUCK_TIMEOUT - timedelta(minutes=1))
    repo.jobs["key"] = stale

    summary = runner.run_due()

    assert summary.done == 1
    assert repo.jobs["key"].status == JobStatus.DONE
    assert repo.jobs["key"].attempts == 2


def test_session_cleanup_deletes_only_expired(repo, clock):
    runner = build_default_runner(repo, now=clock)
    repo.sessions = [
        {"expires_at": clock() - timedelta(hours=1)},
        {"expires_at": clock() + timedelta(hours=1)},
    ]
    repo.password_resets = [
        {"expires_at": clock() - timedelta(minutes=5)},
        {"expires_at": clock() + timedelta(minutes=30)},
    ]

    runner.run_due()

    assert len(repo.sessions) == 1
    assert len(repo.password_resets) == 1
    cleanup_job = repo.jobs[f"{SESSION_CLEANUP}:2026-12-05T12"]
    assert cleanup_job.result == {"sessions_deleted": 1, "password_resets_deleted": 1}


def test_periodic_spec_default_max_attempts(repo, clock):
    spec = PeriodicJobSpec(job_type="t", period=timedelta(hours=1))
    runner = JobRunner(repo, handlers={"t": _failing}, periodic=(spec,), now=clock)

    runner.run_due()

    assert repo.jobs["t:2026-12-05T12"].max_attempts == 3


class _StubBalanceService:
    def __init__(self):
        self.calls = 0

    def evaluate_all_active(self, *, on_date=None):
        self.calls += 1
        return {"configs_evaluated": 1, "signals_created": 2}


class _StubSavingsNotificationService:
    def __init__(self):
        self.calls = 0

    def evaluate_all(self):
        self.calls += 1
        return {"notifications_created": 1}


def test_balance_eval_registered_with_balance_service(repo, clock):
    balance = _StubBalanceService()
    runner = build_default_runner(repo, now=clock, balance=balance)

    runner.run_due()
    assert balance.calls == 1
    job = repo.jobs[f"{BALANCE_EVAL}:2026-12-05"]
    assert job.status == JobStatus.DONE
    assert job.result == {"configs_evaluated": 1, "signals_created": 2}

    next_day = repo.jobs[f"{BALANCE_EVAL}:2026-12-06"]
    assert next_day.status == JobStatus.PENDING
    assert next_day.scheduled_at == datetime(2026, 12, 6, 0, 0, tzinfo=UTC)


def test_balance_eval_not_registered_without_balance_service(repo, clock):
    runner = build_default_runner(repo, now=clock)
    runner.run_due()
    assert not any(key.startswith(BALANCE_EVAL) for key in repo.jobs)


def test_savings_notification_eval_registered_with_service(repo, clock):
    savings = _StubSavingsNotificationService()
    runner = build_default_runner(repo, now=clock, savings_notifications=savings)

    runner.run_due()

    assert savings.calls == 1
    job = repo.jobs[f"{SAVINGS_NOTIFICATION_EVAL}:2026-12-05"]
    assert job.status == JobStatus.DONE
    assert job.result == {"notifications_created": 1}
