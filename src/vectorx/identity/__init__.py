"""Identity domain (stage 1): users, sessions, access recovery, audit.

Library-first: no FastAPI/SQLAlchemy imports here; storage adapters live in
`vectorx.storage.postgres`, HTTP wiring in `api/`.
"""

from vectorx.identity.errors import (
    EmailAlreadyRegisteredError,
    IdentityError,
    InactiveUserError,
    InvalidCredentialsError,
    ResetTokenInvalidError,
    SessionInvalidError,
    WeakPasswordError,
)
from vectorx.identity.models import AuditEvent, PasswordReset, Role, Session, User
from vectorx.identity.repository import IdentityRepository
from vectorx.identity.service import IdentityService

__all__ = [
    "AuditEvent",
    "EmailAlreadyRegisteredError",
    "IdentityError",
    "IdentityRepository",
    "IdentityService",
    "InactiveUserError",
    "InvalidCredentialsError",
    "PasswordReset",
    "ResetTokenInvalidError",
    "Role",
    "Session",
    "SessionInvalidError",
    "User",
    "WeakPasswordError",
]
