"""Identity domain containers: users, sessions, password resets (stage 1).

Frozen dataclasses only — no storage or HTTP dependencies (library-first).
`User.password_hash` is a self-describing PBKDF2 string (see `passwords.py`);
sessions and reset tokens are persisted as SHA-256 digests, so raw tokens
exist only at the moment they are handed to the client.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum


class Role(str, Enum):
    """User role. `ADMIN` is for minimal support operations only."""

    USER = "user"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class User:
    id: int
    email: str
    role: Role
    password_hash: str
    is_active: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Session:
    id: int
    user_id: int
    token_hash: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None

    def is_valid(self, now: datetime) -> bool:
        return self.revoked_at is None and now < self.expires_at


@dataclass(frozen=True, slots=True)
class SessionInfo:
    """Operator-visible session metadata; deliberately has no token digest."""

    id: int
    user_id: int
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class PasswordReset:
    id: int
    user_id: int
    token_hash: str
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None

    def is_valid(self, now: datetime) -> bool:
        return self.used_at is None and now < self.expires_at


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """One security-relevant action. `user_id`/`ip_address` may be absent for
    anonymous attempts (e.g. failed login for an unknown email)."""

    id: int
    user_id: int | None
    action: str
    success: bool
    detail: str
    ip_address: str | None
    created_at: datetime


def utc_now() -> datetime:
    return datetime.now(UTC)
