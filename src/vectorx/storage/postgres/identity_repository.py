"""PostgreSQL adapter for the identity domain (stage 1)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session as OrmSession

from vectorx.identity.models import AuditEvent, PasswordReset, Role, Session, User
from vectorx.storage.postgres.models import (
    AuditEventRow,
    PasswordResetRow,
    SessionRow,
    UserRow,
)


def _user_from_row(row: UserRow) -> User:
    return User(
        id=row.id,
        email=row.email,
        role=Role(row.role),
        password_hash=row.password_hash,
        is_active=row.is_active,
        created_at=row.created_at,
    )


def _session_from_row(row: SessionRow) -> Session:
    return Session(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        created_at=row.created_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
    )


def _reset_from_row(row: PasswordResetRow) -> PasswordReset:
    return PasswordReset(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        created_at=row.created_at,
        expires_at=row.expires_at,
        used_at=row.used_at,
    )


def _audit_from_row(row: AuditEventRow) -> AuditEvent:
    return AuditEvent(
        id=row.id,
        user_id=row.user_id,
        action=row.action,
        success=row.success,
        detail=row.detail,
        ip_address=row.ip_address,
        created_at=row.created_at,
    )


class PostgresIdentityRepository:
    """`IdentityRepository` backed by a SQLAlchemy `Engine`."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create_user(
        self, email: str, password_hash: str, role: Role = Role.USER
    ) -> User:
        row = UserRow(
            email=email,
            password_hash=password_hash,
            role=role.value,
            is_active=True,
            created_at=datetime.now(UTC),
        )
        with OrmSession(self._engine) as session:
            session.add(row)
            session.commit()
            return _user_from_row(row)

    def get_user_by_email(self, email: str) -> User | None:
        with OrmSession(self._engine) as session:
            row = session.execute(
                select(UserRow).where(UserRow.email == email)
            ).scalar_one_or_none()
            return _user_from_row(row) if row is not None else None

    def get_user_by_id(self, user_id: int) -> User | None:
        with OrmSession(self._engine) as session:
            row = session.get(UserRow, user_id)
            return _user_from_row(row) if row is not None else None

    def update_password(self, user_id: int, password_hash: str) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(UserRow, user_id)
            if row is None:
                return
            row.password_hash = password_hash
            session.commit()

    def create_session(self, user_id: int, token_hash: str, ttl_hours: int) -> Session:
        now = datetime.now(UTC)
        row = SessionRow(
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(hours=ttl_hours),
        )
        with OrmSession(self._engine) as session:
            session.add(row)
            session.commit()
            return _session_from_row(row)

    def get_session_by_token_hash(self, token_hash: str) -> Session | None:
        with OrmSession(self._engine) as session:
            row = session.execute(
                select(SessionRow).where(SessionRow.token_hash == token_hash)
            ).scalar_one_or_none()
            return _session_from_row(row) if row is not None else None

    def revoke_session(self, session_id: int) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(SessionRow, session_id)
            if row is None or row.revoked_at is not None:
                return
            row.revoked_at = datetime.now(UTC)
            session.commit()

    def revoke_all_user_sessions(self, user_id: int) -> None:
        with OrmSession(self._engine) as session:
            session.execute(delete(SessionRow).where(SessionRow.user_id == user_id))
            session.commit()

    def list_sessions(self, user_id: int) -> tuple[Session, ...]:
        with OrmSession(self._engine) as session:
            rows = session.execute(
                select(SessionRow)
                .where(SessionRow.user_id == user_id)
                .order_by(SessionRow.id.desc())
            ).scalars()
            return tuple(_session_from_row(row) for row in rows)

    def set_user_active(self, user_id: int, is_active: bool) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(UserRow, user_id)
            if row is None:
                return
            row.is_active = is_active
            session.commit()

    def count_admins(self) -> int:
        with OrmSession(self._engine) as session:
            return int(
                session.execute(
                    select(func.count()).select_from(UserRow).where(
                        UserRow.role == Role.ADMIN.value
                    )
                ).scalar_one()
            )

    def create_password_reset(
        self, user_id: int, token_hash: str, ttl_minutes: int
    ) -> PasswordReset:
        now = datetime.now(UTC)
        row = PasswordResetRow(
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(minutes=ttl_minutes),
        )
        with OrmSession(self._engine) as session:
            session.add(row)
            session.commit()
            return _reset_from_row(row)

    def get_password_reset_by_token_hash(self, token_hash: str) -> PasswordReset | None:
        with OrmSession(self._engine) as session:
            row = session.execute(
                select(PasswordResetRow).where(PasswordResetRow.token_hash == token_hash)
            ).scalar_one_or_none()
            return _reset_from_row(row) if row is not None else None

    def mark_password_reset_used(self, reset_id: int) -> None:
        with OrmSession(self._engine) as session:
            row = session.get(PasswordResetRow, reset_id)
            if row is None or row.used_at is not None:
                return
            row.used_at = datetime.now(UTC)
            session.commit()

    def save_audit_event(
        self,
        user_id: int | None,
        action: str,
        success: bool,
        detail: str,
        ip_address: str | None,
    ) -> None:
        row = AuditEventRow(
            user_id=user_id,
            action=action,
            success=success,
            detail=detail,
            ip_address=ip_address,
            created_at=datetime.now(UTC),
        )
        with OrmSession(self._engine) as session:
            session.add(row)
            session.commit()

    def list_audit_events(
        self, user_id: int | None = None, action: str | None = None, limit: int = 100
    ) -> tuple[AuditEvent, ...]:
        statement = select(AuditEventRow).order_by(AuditEventRow.id.desc()).limit(limit)
        if user_id is not None:
            statement = statement.where(AuditEventRow.user_id == user_id)
        if action is not None:
            statement = statement.where(AuditEventRow.action == action)
        with OrmSession(self._engine) as session:
            rows = session.execute(statement).scalars()
            return tuple(_audit_from_row(row) for row in rows)
