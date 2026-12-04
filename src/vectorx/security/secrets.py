"""Symmetric encryption for stored secrets (stage 1).

Wraps Fernet (AES-128-CBC + HMAC) from `cryptography` — the project has no
crypto in the standard library, and hand-rolled encryption is not an option.
The key comes from the `VECTORX_SECRET_KEY` environment variable and must be
a Fernet key (see `generate_secret_key`); key rotation and envelope
encryption are future work tracked in `docs/stage-1-plan.md`.

Intended use: encrypting external-API credentials and tokens at rest (stage 2
data sources). Passwords and session tokens are NOT encrypted with this —
passwords are PBKDF2-hashed and tokens are stored as SHA-256 digests.
"""

import os

from cryptography.fernet import Fernet, InvalidToken

SECRET_KEY_ENV = "VECTORX_SECRET_KEY"


class SecretKeyError(Exception):
    """Raised when the configured secret key is missing or malformed."""


def generate_secret_key() -> str:
    """Generate a new Fernet key for `VECTORX_SECRET_KEY`."""
    return Fernet.generate_key().decode("ascii")


class SecretCipher:
    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode("ascii"))
        except (ValueError, TypeError) as exc:
            raise SecretKeyError(
                f"{SECRET_KEY_ENV} is not a valid Fernet key; "
                "generate one with vectorx.security.secrets.generate_secret_key()"
            ) from exc

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise SecretKeyError("ciphertext cannot be decrypted with the configured key") from exc


def cipher_from_env() -> SecretCipher:
    key = os.environ.get(SECRET_KEY_ENV)
    if not key:
        raise SecretKeyError(f"{SECRET_KEY_ENV} is not set")
    return SecretCipher(key)
