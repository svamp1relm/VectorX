"""PBKDF2 password hashing and policy tests."""

import pytest

from vectorx.identity.errors import WeakPasswordError
from vectorx.identity.passwords import hash_password, verify_password


def test_hash_is_self_describing_and_verifies():
    stored = hash_password("correct horse battery staple")

    algorithm, iterations, _salt_hex, _hash_hex = stored.split("$")
    assert algorithm == "pbkdf2-sha256"
    assert int(iterations) >= 100_000
    assert verify_password("correct horse battery staple", stored)


def test_same_password_produces_different_salts():
    assert hash_password("password123") != hash_password("password123")


def test_wrong_password_does_not_verify():
    stored = hash_password("password123")

    assert not verify_password("password124", stored)


def test_short_password_rejected():
    with pytest.raises(WeakPasswordError):
        hash_password("short")


def test_malformed_stored_hash_does_not_verify():
    assert not verify_password("password123", "not-a-hash")
    assert not verify_password("password123", "argon2$1$aa$bb")
