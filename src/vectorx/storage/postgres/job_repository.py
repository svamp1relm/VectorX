"""PostgreSQL adapter for the jobs domain (stage 1, step 7)."""

from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session as OrmSession

from vectorx.jobs.models import Job, JobStatus
from vectorx.storage.postgres.models import AuditEventRow, JobRow, PasswordResetRow, SessionRow


def _job_from_row(row: JobRow) -> Job:
    return Job(
        id=row.id,
        job_type=row.job_type,
        payload=row.payload,
        idempotency_key=row.idempotency_key,
        status=JobStatus(row.status),
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        scheduled_at=row.scheduled_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        last_error=row.last_error,
        result=row.result,
        created_at=row.created_at,
    )


class PostgresJobRepository:
    """`JobRepository` backed by a SQLAlchemy `Engine`."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def enqueue(
        self,
        job_type: str,
        idempotency_key: str,
        scheduled_at: datetime,
        payload: dict,
        max_attempts: int,
    ) -> bool:
        stmt = (
            pg_insert(JobRow.__table__)
            .values(
                job_type=job_type,
                payload=payload,
                idempotency_key=idempotency_key,
                max_attempts=max_attempts,
                scheduled_at=scheduled_at,
                created_at=datetime.now(UTC),
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(JobRow.__table__.c.id)
        )
        with OrmSession(self._engine) as session:
            created = session.execute(stmt).scalar_one_or_none() is not None
            session.commit()
            return created

    def claim_due(self, now: datetime, limit: int) -> tuple[Job, ...]:
        with OrmSession(self._engine) as session:
            due_ids = (
                select(JobRow.id)
                .where(JobRow.status == JobStatus.PENDING.value, JobRow.scheduled_at <= now)
                .order_by(JobRow.scheduled_at, JobRow.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            rows = session.execute(
                select(JobRow).where(JobRow.id.in_(due_ids)).order_by(JobRow.scheduled_at, JobRow.id)
            ).scalars()
            claimed = []
            for row in rows:
                row.status = JobStatus.RUNNING.value
                row.started_at = now
                row.attempts += 1
                claimed.append(_job_from_row(row))
            session.commit()
            return tuple(claimed)

    def requeue_stuck(self, threshold: datetime) -> int:
        with OrmSession(self._engine) as session:
            requeued = session.execute(
                update(JobRow)
                .where(JobRow.status == JobStatus.RUNNING.value, JobRow.started_at < threshold)
                .values(status=JobStatus.PENDING.value, started_at=None)
            ).rowcount
            session.commit()
            return requeued

    def mark_done(self, job_id: int, finished_at: datetime, result: dict) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(JobRow, job_id)
            if row is None:
                return
            row.status = JobStatus.DONE.value
            row.finished_at = finished_at
            row.result = result
            session.commit()

    def mark_retry(self, job_id: int, scheduled_at: datetime, error: str) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(JobRow, job_id)
            if row is None:
                return
            row.status = JobStatus.PENDING.value
            row.scheduled_at = scheduled_at
            row.last_error = error
            session.commit()

    def mark_failed(self, job_id: int, finished_at: datetime, error: str) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(JobRow, job_id)
            if row is None:
                return
            row.status = JobStatus.FAILED.value
            row.finished_at = finished_at
            row.last_error = error
            session.commit()

    def delete_audit_events_before(self, cutoff: datetime) -> int:
        with OrmSession(self._engine) as session:
            deleted = session.execute(
                delete(AuditEventRow).where(AuditEventRow.created_at < cutoff)
            ).rowcount
            session.commit()
            return deleted

    def delete_expired_sessions(self, now: datetime) -> int:
        with OrmSession(self._engine) as session:
            deleted = session.execute(
                delete(SessionRow).where(SessionRow.expires_at < now)
            ).rowcount
            session.commit()
            return deleted

    def delete_expired_password_resets(self, now: datetime) -> int:
        with OrmSession(self._engine) as session:
            deleted = session.execute(
                delete(PasswordResetRow).where(PasswordResetRow.expires_at < now)
            ).rowcount
            session.commit()
            return deleted
