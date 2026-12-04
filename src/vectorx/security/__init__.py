"""Security primitives (stage 1): secret encryption and rate limiting.

Library-first: no FastAPI/SQLAlchemy imports; HTTP wiring lives in `api/`.
"""

from vectorx.security.rate_limit import RateLimiter
from vectorx.security.secrets import (
    SecretCipher,
    SecretKeyError,
    cipher_from_env,
    generate_secret_key,
)

__all__ = [
    "RateLimiter",
    "SecretCipher",
    "SecretKeyError",
    "cipher_from_env",
    "generate_secret_key",
]
