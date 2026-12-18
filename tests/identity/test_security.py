"""Stage 1 security primitives: Fernet cipher, rate limiter, environments."""

import pytest

from vectorx.environments import (
    Environment,
    auth_required,
    current_environment,
    pilot_profile,
)
from vectorx.security.rate_limit import RateLimiter
from vectorx.security.secrets import (
    SecretCipher,
    SecretKeyError,
    cipher_from_env,
    generate_secret_key,
)


def test_secret_cipher_round_trip():
    cipher = SecretCipher(generate_secret_key())

    ciphertext = cipher.encrypt("mexc-api-token-123")

    assert ciphertext != "mexc-api-token-123"
    assert cipher.decrypt(ciphertext) == "mexc-api-token-123"


def test_secret_cipher_rejects_wrong_key():
    cipher = SecretCipher(generate_secret_key())
    other = SecretCipher(generate_secret_key())

    with pytest.raises(SecretKeyError):
        other.decrypt(cipher.encrypt("secret"))


def test_secret_cipher_rejects_malformed_key():
    with pytest.raises(SecretKeyError):
        SecretCipher("not-a-fernet-key")


def test_cipher_from_env_requires_variable(monkeypatch):
    monkeypatch.delenv("VECTORX_SECRET_KEY", raising=False)
    with pytest.raises(SecretKeyError):
        cipher_from_env()

    monkeypatch.setenv("VECTORX_SECRET_KEY", generate_secret_key())
    assert cipher_from_env().decrypt(cipher_from_env().encrypt("x")) == "x"


def test_rate_limiter_window():
    current = {"t": 0.0}
    limiter = RateLimiter(limit=3, window_seconds=10, now=lambda: current["t"])

    assert limiter.allow("ip:login")
    assert limiter.allow("ip:login")
    assert limiter.allow("ip:login")
    assert not limiter.allow("ip:login")

    current["t"] = 11.0
    assert limiter.allow("ip:login")


def test_rate_limiter_keys_are_independent():
    limiter = RateLimiter(limit=1, window_seconds=60)

    assert limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")


def test_environment_parsing(monkeypatch):
    monkeypatch.delenv("VECTORX_ENV", raising=False)
    assert current_environment() is Environment.DEVELOPMENT

    monkeypatch.setenv("VECTORX_ENV", "Production")
    assert current_environment() is Environment.PRODUCTION

    monkeypatch.setenv("VECTORX_ENV", "mars")
    with pytest.raises(ValueError):
        current_environment()


def test_auth_required_rules(monkeypatch):
    monkeypatch.delenv("VECTORX_AUTH_REQUIRED", raising=False)
    monkeypatch.setenv("VECTORX_ENV", "development")
    assert not auth_required()

    monkeypatch.setenv("VECTORX_ENV", "production")
    assert auth_required()

    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "false")
    assert not auth_required()

    monkeypatch.setenv("VECTORX_ENV", "development")
    monkeypatch.setenv("VECTORX_AUTH_REQUIRED", "true")
    assert auth_required()


def test_pilot_profile_rules(monkeypatch):
    monkeypatch.setenv("VECTORX_ENV", "development")
    monkeypatch.delenv("VECTORX_PILOT_PROFILE", raising=False)
    assert not pilot_profile()

    monkeypatch.setenv("VECTORX_ENV", "production")
    assert pilot_profile()

    monkeypatch.setenv("VECTORX_PILOT_PROFILE", "false")
    assert not pilot_profile()

    monkeypatch.setenv("VECTORX_ENV", "staging")
    monkeypatch.setenv("VECTORX_PILOT_PROFILE", "true")
    assert pilot_profile()
