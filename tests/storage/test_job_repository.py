"""PostgresJobRepository integration tests on the ephemeral cluster (stage 1, step 7)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session as OrmSession

from vectorx.identity.service import IdentityService
from vectorx.jobs.handlers import build_default_runner
from vectorx.jobs.models import JobStatus
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository
from vectorx.storage.postgres.job_repository import PostgresJobRepository
from vectorx.storage.postgres.models import AuditEventRow, JobRow

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _jobs(engine):
    with OrmSession(engine) as session:
        return session.query(JobRow).order_by(JobRow.id).all()


def test_enqueue_is_idempotent(clean_postgres_engine):
    repo = PostgresJobRepository(clean_postgres_engine)

    assert repo.enqueue("audit_retention", "k1", NOW, {}, 3) is True
    assert repo.enqueue("audit_retention", "k1", NOW, {}, 3) is False
    assert len(_jobs(clean_postgres_engine)) == 1


def test_claim_due_moves_to_running_and_increments_attempts(clean_postgres_engine):
    repo = PostgresJobRepository(clean_postgres_engine)
    repo.enqueue("t", "k1", NOW - timedelta(minutes=5), {}, 3)
    repo.enqueue("t", "k2", NOW + timedelta(hours=1), {}, 3)

    claimed = repo.claim_due(NOW, 10)

    assert [job.idempotency_key for job in claimed] == ["k1"]
    assert claimed[0].status == JobStatus.RUNNING
    assert claimed[0].attempts == 1
    assert claimed[0].started_at == NOW
    assert repo.claim_due(NOW, 10) == ()


def test_claim_due_skips_locked_rows(clean_postgres_engine):
    repo = PostgresJobRepository(clean_postgres_engine)
    repo.enqueue("t", "k1", NOW, {}, 3)

    with clean_postgres_engine.connect() as conn:
        conn.execute(text("SELECT id FROM jobs WHERE idempotency_key = 'k1' FOR UPDATE"))
        assert repo.claim_due(NOW, 10) == ()


def test_requeue_stuck_returns_running_to_pending(clean_postgres_engine):
    repo = PostgresJobRepository(clean_postgres_engine)
    repo.enqueue("t", "k1", NOW, {}, 3)
    repo.claim_due(NOW, 10)
    with OrmSession(clean_postgres_engine) as session:
        row = session.query(JobRow).filter_by(idempotency_key="k1").one()
        row.started_at = NOW - timedelta(hours=1)
        session.commit()

    assert repo.requeue_stuck(NOW - timedelta(minutes=10)) == 1
    job = _jobs(clean_postgres_engine)[0]
    assert job.status == "pending"
    assert job.started_at is None


def test_mark_done_retry_failed_round_trip(clean_postgres_engine):
    repo = PostgresJobRepository(clean_postgres_engine)
    repo.enqueue("t", "k1", NOW, {}, 3)
    job = repo.claim_due(NOW, 10)[0]

    repo.mark_retry(job.id, NOW + timedelta(minutes=1), "boom")
    row = _jobs(clean_postgres_engine)[0]
    assert row.status == "pending"
    assert row.last_error == "boom"

    job = repo.claim_due(NOW + timedelta(minutes=2), 10)[0]
    repo.mark_done(job.id, NOW, {"deleted": 5})
    row = _jobs(clean_postgres_engine)[0]
    assert row.status == "done"
    assert row.result == {"deleted": 5}

    repo.enqueue("t", "k2", NOW, {}, 3)
    job = repo.claim_due(NOW, 10)[0]
    repo.mark_failed(job.id, NOW, "unknown")
    assert _jobs(clean_postgres_engine)[1].status == "failed"


def test_retention_deletes_old_audit_and_expired_sessions(clean_postgres_engine):
    identity = PostgresIdentityRepository(clean_postgres_engine)
    service = IdentityService(identity)
    service.register("user@example.com", "password123")
    service.login("user@example.com", "password123")

    old = datetime.now(UTC) - timedelta(days=400)
    with OrmSession(clean_postgres_engine) as session:
        session.add(
            AuditEventRow(user_id=None, action="auth.login", success=True, detail="", created_at=old)
        )
        session.commit()
    with OrmSession(clean_postgres_engine) as session:
        session.execute(
            text("UPDATE sessions SET expires_at = :expired"), {"expired": datetime.now(UTC) - timedelta(hours=1)}
        )
        session.commit()

    repo = PostgresJobRepository(clean_postgres_engine)
    assert repo.delete_audit_events_before(datetime.now(UTC) - timedelta(days=365)) == 1
    assert repo.delete_audit_events_before(datetime.now(UTC) - timedelta(days=365)) == 0
    assert repo.delete_expired_sessions(datetime.now(UTC)) == 1
    assert repo.delete_expired_password_resets(datetime.now(UTC)) == 0


def test_default_runner_end_to_end_and_rerun_is_noop(clean_postgres_engine):
    identity = PostgresIdentityRepository(clean_postgres_engine)
    service = IdentityService(identity)
    service.register("user@example.com", "password123")
    service.login("user@example.com", "password123")
    with OrmSession(clean_postgres_engine) as session:
        session.execute(
            text("UPDATE sessions SET expires_at = :expired"), {"expired": NOW - timedelta(hours=1)}
        )
        session.commit()

    runner = build_default_runner(PostgresJobRepository(clean_postgres_engine), now=lambda: NOW)

    first = runner.run_due()
    assert first.done == 2
    assert first.failed == 0

    second = runner.run_due()
    assert second.claimed == 0

    statuses = {(row.job_type, row.idempotency_key): row.status for row in _jobs(clean_postgres_engine)}
    assert ("session_cleanup", "session_cleanup:2026-12-05T12") in statuses
    assert statuses[("audit_retention", "audit_retention:2026-12-05")] == "done"
