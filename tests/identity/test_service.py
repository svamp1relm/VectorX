"""IdentityService use-case tests against an in-memory repository."""

from datetime import UTC, datetime, timedelta

import pytest

from vectorx.identity.errors import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    OperatorRoleError,
    ResetTokenInvalidError,
    SessionInvalidError,
    UserNotFoundError,
)
from vectorx.identity.models import AuditEvent, PasswordReset, Role, Session, User
from vectorx.identity.service import IdentityService


class InMemoryIdentityRepository:
    def __init__(self, now):
        self._now = now
        self._users: dict[int, User] = {}
        self._sessions: dict[str, Session] = {}
        self._resets: dict[str, PasswordReset] = {}
        self.audit: list[AuditEvent] = []
        self._next_user_id = 1
        self._next_session_id = 1
        self._next_reset_id = 1
        self._next_audit_id = 1

    def create_user(
        self, email: str, password_hash: str, role: Role = Role.USER
    ) -> User:
        user = User(
            id=self._next_user_id,
            email=email,
            role=role,
            password_hash=password_hash,
            is_active=True,
            created_at=self._now(),
        )
        self._next_user_id += 1
        self._users[user.id] = user
        return user

    def get_user_by_email(self, email: str) -> User | None:
        return next((u for u in self._users.values() if u.email == email), None)

    def get_user_by_id(self, user_id: int) -> User | None:
        return self._users.get(user_id)

    def update_password(self, user_id: int, password_hash: str) -> None:
        user = self._users[user_id]
        self._users[user_id] = User(
            id=user.id,
            email=user.email,
            role=user.role,
            password_hash=password_hash,
            is_active=user.is_active,
            created_at=user.created_at,
        )
        self._sessions = {k: s for k, s in self._sessions.items() if s.user_id != user_id}

    def create_session(self, user_id: int, token_hash: str, ttl_hours: int) -> Session:
        session = Session(
            id=self._next_session_id,
            user_id=user_id,
            token_hash=token_hash,
            created_at=self._now(),
            expires_at=self._now() + timedelta(hours=ttl_hours),
            revoked_at=None,
        )
        self._next_session_id += 1
        self._sessions[token_hash] = session
        return session

    def get_session_by_token_hash(self, token_hash: str) -> Session | None:
        return self._sessions.get(token_hash)

    def revoke_session(self, session_id: int) -> None:
        for key, session in self._sessions.items():
            if session.id == session_id:
                self._sessions[key] = Session(
                    id=session.id,
                    user_id=session.user_id,
                    token_hash=session.token_hash,
                    created_at=session.created_at,
                    expires_at=session.expires_at,
                    revoked_at=self._now(),
                )

    def revoke_all_user_sessions(self, user_id: int) -> None:
        for key, session in self._sessions.items():
            if session.user_id == user_id:
                self._sessions[key] = Session(
                    id=session.id,
                    user_id=session.user_id,
                    token_hash=session.token_hash,
                    created_at=session.created_at,
                    expires_at=session.expires_at,
                    revoked_at=self._now(),
                )

    def list_sessions(self, user_id: int) -> tuple[Session, ...]:
        return tuple(
            session for session in self._sessions.values() if session.user_id == user_id
        )

    def set_user_active(self, user_id: int, is_active: bool) -> None:
        user = self._users[user_id]
        self._users[user_id] = User(
            id=user.id,
            email=user.email,
            role=user.role,
            password_hash=user.password_hash,
            is_active=is_active,
            created_at=user.created_at,
        )

    def count_admins(self) -> int:
        return sum(1 for user in self._users.values() if user.role == Role.ADMIN)

    def create_password_reset(
        self, user_id: int, token_hash: str, ttl_minutes: int
    ) -> PasswordReset:
        reset = PasswordReset(
            id=self._next_reset_id,
            user_id=user_id,
            token_hash=token_hash,
            created_at=self._now(),
            expires_at=self._now() + timedelta(minutes=ttl_minutes),
            used_at=None,
        )
        self._next_reset_id += 1
        self._resets[token_hash] = reset
        return reset

    def get_password_reset_by_token_hash(self, token_hash: str) -> PasswordReset | None:
        return self._resets.get(token_hash)

    def mark_password_reset_used(self, reset_id: int) -> None:
        for key, reset in self._resets.items():
            if reset.id == reset_id:
                self._resets[key] = PasswordReset(
                    id=reset.id,
                    user_id=reset.user_id,
                    token_hash=reset.token_hash,
                    created_at=reset.created_at,
                    expires_at=reset.expires_at,
                    used_at=self._now(),
                )

    def save_audit_event(
        self,
        user_id: int | None,
        action: str,
        success: bool,
        detail: str,
        ip_address: str | None,
    ) -> None:
        self.audit.append(
            AuditEvent(
                id=self._next_audit_id,
                user_id=user_id,
                action=action,
                success=success,
                detail=detail,
                ip_address=ip_address,
                created_at=self._now(),
            )
        )
        self._next_audit_id += 1

    def list_audit_events(
        self, user_id: int | None = None, action: str | None = None, limit: int = 100
    ) -> tuple[AuditEvent, ...]:
        events = self.audit
        if user_id is not None:
            events = [e for e in events if e.user_id == user_id]
        if action is not None:
            events = [e for e in events if e.action == action]
        return tuple(events[-limit:])


@pytest.fixture
def clock():
    current = datetime(2026, 12, 5, tzinfo=UTC)
    state = {"now": current}

    def now():
        return state["now"]

    now.advance = lambda **kwargs: state.update(now=state["now"] + timedelta(**kwargs))
    return now


@pytest.fixture
def repo(clock):
    return InMemoryIdentityRepository(clock)


@pytest.fixture
def service(repo, clock):
    return IdentityService(repo, session_ttl_hours=24, reset_ttl_minutes=60, now=clock)


def test_register_login_authenticate_logout(service, repo):
    user = service.register("User@Example.com", "password123")
    assert user.email == "user@example.com"
    assert user.role == Role.USER

    logged_in, token = service.login("user@example.com", "password123")
    assert logged_in.id == user.id
    assert service.authenticate(token).id == user.id

    service.logout(token)
    with pytest.raises(SessionInvalidError):
        service.authenticate(token)


def test_register_duplicate_email_rejected_and_audited(service, repo):
    service.register("user@example.com", "password123")

    with pytest.raises(EmailAlreadyRegisteredError):
        service.register("user@example.com", "password123")
    assert any(e.action == "auth.register" and not e.success for e in repo.audit)


def test_login_wrong_password_rejected(service):
    service.register("user@example.com", "password123")

    with pytest.raises(InvalidCredentialsError):
        service.login("user@example.com", "password999")


def test_expired_session_rejected(service, clock):
    service.register("user@example.com", "password123")
    _, token = service.login("user@example.com", "password123")

    clock.advance(hours=25)
    with pytest.raises(SessionInvalidError):
        service.authenticate(token)


def test_password_reset_flow_invalidates_sessions(service):
    service.register("user@example.com", "password123")
    _, old_token = service.login("user@example.com", "password123")

    reset_token = service.request_password_reset("user@example.com")
    assert reset_token is not None
    service.confirm_password_reset(reset_token, "newpassword456")

    with pytest.raises(InvalidCredentialsError):
        service.login("user@example.com", "password123")
    with pytest.raises(SessionInvalidError):
        service.authenticate(old_token)
    user, _ = service.login("user@example.com", "newpassword456")
    assert user.email == "user@example.com"


def test_password_reset_unknown_email_returns_none_and_stays_silent(service):
    assert service.request_password_reset("ghost@example.com") is None


def test_password_reset_token_single_use(service):
    service.register("user@example.com", "password123")
    reset_token = service.request_password_reset("user@example.com")

    service.confirm_password_reset(reset_token, "newpassword456")
    with pytest.raises(ResetTokenInvalidError):
        service.confirm_password_reset(reset_token, "anotherpass789")


def test_password_reset_token_expires(service, clock):
    service.register("user@example.com", "password123")
    reset_token = service.request_password_reset("user@example.com")

    clock.advance(minutes=61)
    with pytest.raises(ResetTokenInvalidError):
        service.confirm_password_reset(reset_token, "newpassword456")


def test_audit_log_covers_success_and_failure(service, repo):
    service.register("user@example.com", "password123")
    with pytest.raises(InvalidCredentialsError):
        service.login("user@example.com", "wrong-password")
    service.login("user@example.com", "password123")

    actions = [(e.action, e.success) for e in repo.audit]
    assert ("auth.register", True) in actions
    assert ("auth.login", False) in actions
    assert ("auth.login", True) in actions


def test_operator_bootstrap_and_grant_access(service, repo):
    admin = service.bootstrap_admin("operator@example.com", "password123")
    participant = service.grant_access(
        "operator@example.com",
        "password123",
        "participant@example.com",
        "password456",
    )

    assert admin.role is Role.ADMIN
    assert participant.role is Role.USER
    assert repo.get_user_by_email("participant@example.com") is not None
    assert any(e.action == "auth.operator.create_user" and e.success for e in repo.audit)


def test_operator_actions_require_admin_role(service):
    service.register("user@example.com", "password123")

    with pytest.raises(OperatorRoleError):
        service.grant_access(
            "user@example.com",
            "password123",
            "participant@example.com",
            "password456",
        )


def test_operator_reset_password_revokes_sessions(service):
    service.register("participant@example.com", "password123")
    _, old_token = service.login("participant@example.com", "password123")
    service.bootstrap_admin("operator@example.com", "operator-password-123")

    service.operator_reset_password(
        "operator@example.com",
        "operator-password-123",
        "participant@example.com",
        "newpassword456",
    )

    with pytest.raises(SessionInvalidError):
        service.authenticate(old_token)
    service.login("participant@example.com", "newpassword456")


def test_operator_can_revoke_sessions_and_deactivate_user(service):
    service.bootstrap_admin("operator@example.com", "operator-password-123")
    service.grant_access(
        "operator@example.com",
        "operator-password-123",
        "participant@example.com",
        "password456",
    )
    _, token = service.login("participant@example.com", "password456")
    sessions = service.operator_list_sessions(
        "operator@example.com", "operator-password-123", "participant@example.com"
    )
    assert len(sessions) == 1
    assert all(not hasattr(info, "token_hash") for info in sessions)

    revoked = service.operator_revoke_sessions(
        "operator@example.com", "operator-password-123", "participant@example.com"
    )
    deactivated = service.operator_set_active(
        "operator@example.com",
        "operator-password-123",
        "participant@example.com",
        False,
    )

    assert revoked == 1
    assert not deactivated.is_active
    with pytest.raises(SessionInvalidError):
        service.authenticate(token)
    with pytest.raises(UserNotFoundError):
        service.operator_set_active(
            "operator@example.com", "operator-password-123", "ghost@example.com", True
        )
