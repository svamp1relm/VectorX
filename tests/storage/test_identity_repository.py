"""PostgresIdentityRepository round-trip tests against the ephemeral cluster."""

import pytest

from vectorx.identity.errors import SessionInvalidError
from vectorx.identity.models import Role
from vectorx.identity.service import IdentityService
from vectorx.identity.tokens import hash_token
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository


def test_user_session_reset_audit_round_trip(clean_postgres_engine):
    repo = PostgresIdentityRepository(clean_postgres_engine)
    service = IdentityService(repo)

    user = service.register("user@example.com", "password123")
    assert user.role is Role.USER
    assert repo.get_user_by_email("user@example.com").id == user.id

    _, token = service.login("user@example.com", "password123")
    assert service.authenticate(token).id == user.id

    service.logout(token)
    session = repo.get_session_by_token_hash(hash_token(token))
    assert session is not None and session.revoked_at is not None

    reset_token = service.request_password_reset("user@example.com")
    assert reset_token is not None
    service.confirm_password_reset(reset_token, "newpassword456")
    _, new_token = service.login("user@example.com", "newpassword456")
    assert service.authenticate(new_token).id == user.id

    events = service.list_audit_events(user_id=user.id)
    actions = {event.action for event in events}
    assert "auth.register" in actions
    assert "auth.login" in actions
    assert "auth.logout" in actions
    assert "auth.password_reset.confirm" in actions
    assert all(event.success for event in events)


def test_update_password_revokes_all_sessions(clean_postgres_engine):
    repo = PostgresIdentityRepository(clean_postgres_engine)
    service = IdentityService(repo)

    service.register("user@example.com", "password123")
    _, token_one = service.login("user@example.com", "password123")
    _, token_two = service.login("user@example.com", "password123")

    reset_token = service.request_password_reset("user@example.com")
    service.confirm_password_reset(reset_token, "newpassword456")

    with pytest.raises(SessionInvalidError):
        service.authenticate(token_one)
    with pytest.raises(SessionInvalidError):
        service.authenticate(token_two)


def test_operator_session_metadata_and_deactivation_round_trip(
    clean_postgres_engine,
):
    repo = PostgresIdentityRepository(clean_postgres_engine)
    service = IdentityService(repo)
    admin = service.bootstrap_admin("operator@example.com", "operator-password-123")
    user = service.grant_access(
        "operator@example.com",
        "operator-password-123",
        "participant@example.com",
        "password456",
    )
    _, token = service.login("participant@example.com", "password456")

    sessions = service.operator_list_sessions(
        "operator@example.com", "operator-password-123", "participant@example.com"
    )
    assert len(sessions) == 1
    assert sessions[0].user_id == user.id
    assert not hasattr(sessions[0], "token_hash")

    service.operator_set_active(
        "operator@example.com", "operator-password-123", user.email, False
    )
    assert repo.get_user_by_id(user.id).is_active is False
    assert repo.count_admins() == 1
    assert admin.role.value == "admin"
    with pytest.raises(SessionInvalidError):
        service.authenticate(token)
