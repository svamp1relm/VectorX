"""Identity use-cases: registration, login, sessions, access recovery.

Storage-agnostic: works against any `IdentityRepository`. Every sensitive
outcome (success and failure alike) is written to the audit log. Raw bearer
tokens are returned to the caller exactly once and never stored.
"""

import re
from collections.abc import Callable
from datetime import datetime

from vectorx.identity.errors import (
    EmailAlreadyRegisteredError,
    InactiveUserError,
    InvalidCredentialsError,
    ResetTokenInvalidError,
    SessionInvalidError,
)
from vectorx.identity.models import AuditEvent, User, utc_now
from vectorx.identity.passwords import hash_password, verify_password
from vectorx.identity.repository import IdentityRepository
from vectorx.identity.tokens import generate_token, hash_token

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DEFAULT_SESSION_TTL_HOURS = 24
DEFAULT_RESET_TTL_MINUTES = 60

AUDIT_REGISTER = "auth.register"
AUDIT_LOGIN = "auth.login"
AUDIT_LOGOUT = "auth.logout"
AUDIT_RESET_REQUEST = "auth.password_reset.request"
AUDIT_RESET_CONFIRM = "auth.password_reset.confirm"


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if not _EMAIL_RE.match(normalized):
        raise InvalidCredentialsError("invalid email address")
    return normalized


class IdentityService:
    def __init__(
        self,
        repository: IdentityRepository,
        *,
        session_ttl_hours: int = DEFAULT_SESSION_TTL_HOURS,
        reset_ttl_minutes: int = DEFAULT_RESET_TTL_MINUTES,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repository = repository
        self._session_ttl_hours = session_ttl_hours
        self._reset_ttl_minutes = reset_ttl_minutes
        self._now = now

    def _audit(
        self,
        user_id: int | None,
        action: str,
        success: bool,
        detail: str = "",
        ip_address: str | None = None,
    ) -> None:
        self._repository.save_audit_event(user_id, action, success, detail, ip_address)

    def register(self, email: str, password: str, *, ip_address: str | None = None) -> User:
        normalized = normalize_email(email)
        if self._repository.get_user_by_email(normalized) is not None:
            self._audit(None, AUDIT_REGISTER, False, "email already registered", ip_address)
            raise EmailAlreadyRegisteredError("email is already registered")
        user = self._repository.create_user(normalized, hash_password(password))
        self._audit(user.id, AUDIT_REGISTER, True, "", ip_address)
        return user

    def login(
        self, email: str, password: str, *, ip_address: str | None = None
    ) -> tuple[User, str]:
        """Authenticate and open a session; returns the user and the raw token."""
        normalized = normalize_email(email)
        user = self._repository.get_user_by_email(normalized)
        if user is None or not verify_password(password, user.password_hash):
            self._audit(user.id if user else None, AUDIT_LOGIN, False, "bad credentials", ip_address)
            raise InvalidCredentialsError("invalid email or password")
        if not user.is_active:
            self._audit(user.id, AUDIT_LOGIN, False, "user inactive", ip_address)
            raise InactiveUserError("user account is deactivated")
        token = generate_token()
        self._repository.create_session(user.id, hash_token(token), self._session_ttl_hours)
        self._audit(user.id, AUDIT_LOGIN, True, "", ip_address)
        return user, token

    def authenticate(self, token: str) -> User:
        """Resolve a raw bearer token to an active user or raise."""
        session = self._repository.get_session_by_token_hash(hash_token(token))
        if session is None or not session.is_valid(self._now()):
            raise SessionInvalidError("session is invalid or expired")
        user = self._repository.get_user_by_id(session.user_id)
        if user is None or not user.is_active:
            raise SessionInvalidError("session user is inactive")
        return user

    def logout(self, token: str, *, ip_address: str | None = None) -> None:
        session = self._repository.get_session_by_token_hash(hash_token(token))
        if session is None:
            raise SessionInvalidError("session is invalid or expired")
        self._repository.revoke_session(session.id)
        self._audit(session.user_id, AUDIT_LOGOUT, True, "", ip_address)

    def request_password_reset(self, email: str, *, ip_address: str | None = None) -> str | None:
        """Start access recovery. Returns the raw reset token, or `None` for an
        unknown email — callers must not reveal which case occurred."""
        normalized = normalize_email(email)
        user = self._repository.get_user_by_email(normalized)
        if user is None or not user.is_active:
            self._audit(None, AUDIT_RESET_REQUEST, False, "unknown email", ip_address)
            return None
        token = generate_token()
        self._repository.create_password_reset(user.id, hash_token(token), self._reset_ttl_minutes)
        self._audit(user.id, AUDIT_RESET_REQUEST, True, "", ip_address)
        return token

    def confirm_password_reset(
        self, token: str, new_password: str, *, ip_address: str | None = None
    ) -> None:
        reset = self._repository.get_password_reset_by_token_hash(hash_token(token))
        if reset is None or not reset.is_valid(self._now()):
            self._audit(None, AUDIT_RESET_CONFIRM, False, "invalid token", ip_address)
            raise ResetTokenInvalidError("reset token is invalid or expired")
        self._repository.update_password(reset.user_id, hash_password(new_password))
        self._repository.revoke_all_user_sessions(reset.user_id)
        self._repository.mark_password_reset_used(reset.id)
        self._audit(reset.user_id, AUDIT_RESET_CONFIRM, True, "", ip_address)

    def list_audit_events(
        self, user_id: int | None = None, action: str | None = None, limit: int = 100
    ) -> tuple[AuditEvent, ...]:
        return self._repository.list_audit_events(user_id=user_id, action=action, limit=limit)
