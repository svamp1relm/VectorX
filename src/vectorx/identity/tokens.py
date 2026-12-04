"""Opaque bearer tokens for sessions and password resets (stage 1).

Raw tokens are random 256-bit URL-safe strings handed to the client once;
only their SHA-256 digest is persisted, so a database leak does not expose
usable tokens.
"""

import hashlib
import secrets


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
