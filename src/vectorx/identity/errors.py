"""Identity domain errors (stage 1: users, sessions, access recovery)."""

from vectorx.core.errors import VectorXError


class IdentityError(VectorXError):
    """Base class for identity domain errors."""


class WeakPasswordError(IdentityError):
    """Raised when a password does not satisfy the minimum policy."""


class EmailAlreadyRegisteredError(IdentityError):
    """Raised when registering an email that already has an account."""


class InvalidCredentialsError(IdentityError):
    """Raised when email/password authentication fails."""


class InactiveUserError(IdentityError):
    """Raised when a deactivated account attempts to authenticate."""


class SessionInvalidError(IdentityError):
    """Raised when a session token is unknown, expired, or revoked."""


class ResetTokenInvalidError(IdentityError):
    """Raised when a password-reset token is unknown, expired, or used."""


class AdminAlreadyExistsError(IdentityError):
    """Raised when a non-empty system attempts bootstrap of another admin."""


class OperatorRoleError(IdentityError):
    """Raised when a non-admin account tries an operator-only operation."""


class UserNotFoundError(IdentityError):
    """Raised when an operator targets an unknown user."""
