"""Password hashing and policy (stage 1).

PBKDF2-HMAC-SHA256 from the standard library — no new dependencies. The
stored string is self-describing: `pbkdf2-sha256$<iterations>$<salt_hex>$<hash_hex>`,
so iteration counts can be raised without invalidating existing hashes.
"""

import hashlib
import secrets

from vectorx.identity.errors import WeakPasswordError

_ALGORITHM = "pbkdf2-sha256"
_ITERATIONS = 600_000
_SALT_BYTES = 16
_DKLEN = 32

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256


def validate_password_policy(password: str) -> None:
    if not (MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH):
        raise WeakPasswordError(
            f"password length must be between {MIN_PASSWORD_LENGTH} and "
            f"{MAX_PASSWORD_LENGTH} characters"
        )


def hash_password(password: str) -> str:
    validate_password_policy(password)
    salt = secrets.token_bytes(_SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _ITERATIONS, dklen=_DKLEN
    )
    return f"{_ALGORITHM}${_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, hash_hex = stored.split("$")
        if algorithm != _ALGORITHM:
            return False
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
            dklen=_DKLEN,
        )
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(derived.hex(), hash_hex)
