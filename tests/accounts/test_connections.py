"""Read-only connection tests (stage 4, step 6, S2.4): read-only scopes only
(a trading scope blocks the connect), tokens stored only as Fernet
ciphertext, idempotent sync (no duplicates on re-run), failures never clear
confirmed values, revoke stops updates and wipes the token. The provider is
the StaticProvider double — real adapters need Q-203 admission."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vectorx.accounts.connections import (
    CONNECTION_SOURCE_CODE,
    ConnectionsService,
    ProviderFetch,
    ProviderPosition,
    ProviderTokenExpiredError,
    ProviderTransientError,
    StaticProvider,
    default_provider_registry,
)
from vectorx.accounts.errors import (
    ACCOUNT_ARCHIVED,
    CONFIRMATION_REQUIRED,
    CONNECTION_REVOKED,
    SECRET_KEY_NOT_CONFIGURED,
    TRADING_SCOPE_FORBIDDEN,
    UNKNOWN_PROVIDER,
    AccountsError,
    AccountsNotFoundError,
)
from vectorx.accounts.models import ConnectionStatus, EntryStatus
from vectorx.accounts.service import AccountsService
from vectorx.security.secrets import SecretCipher, generate_secret_key
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=UTC)
RAW_TOKEN = "demo-ok"


@pytest.fixture
def cipher() -> SecretCipher:
    return SecretCipher(generate_secret_key())


@pytest.fixture
def repository(clean_postgres_engine) -> PostgresAccountsRepository:
    return PostgresAccountsRepository(clean_postgres_engine)


@pytest.fixture
def accounts(repository) -> AccountsService:
    return AccountsService(repository, now=lambda: NOW)


@pytest.fixture
def service(repository, cipher) -> ConnectionsService:
    return ConnectionsService(repository, default_provider_registry(), cipher, now=lambda: NOW)


@pytest.fixture
def account(accounts):
    return accounts.create_account(
        owner_id=None, organization="Брокер", kind="brokerage", name="ИИС", currency="RUB"
    )


def test_connect_stores_only_ciphertext(service, repository, account):
    connection = service.connect(
        owner_id=None, owner_scope=None, account_id=account.id,
        provider="demo-broker", token=RAW_TOKEN,
        scopes=["balances:read", "positions:read"],
    )
    assert connection.status == ConnectionStatus.ACTIVE
    assert connection.scopes == ("balances:read", "positions:read")
    secret = repository.get_connection_secret(connection.id)
    assert secret is not None
    assert RAW_TOKEN not in secret


def test_connect_rejects_trading_scope(service, account):
    with pytest.raises(AccountsError) as excinfo:
        service.connect(
            owner_id=None, owner_scope=None, account_id=account.id,
            provider="demo-broker", token=RAW_TOKEN,
            scopes=["positions:read", "trade:write"],
        )
    assert excinfo.value.reason == TRADING_SCOPE_FORBIDDEN


def test_connect_rejects_unknown_provider_and_archived_account(service, accounts, account):
    with pytest.raises(AccountsError) as excinfo:
        service.connect(
            owner_id=None, owner_scope=None, account_id=account.id,
            provider="mexc", token=RAW_TOKEN, scopes=["positions:read"],
        )
    assert excinfo.value.reason == UNKNOWN_PROVIDER
    accounts.archive_account(account.id, owner_scope=None, confirmed=True)
    with pytest.raises(AccountsError) as excinfo:
        service.connect(
            owner_id=None, owner_scope=None, account_id=account.id,
            provider="demo-broker", token=RAW_TOKEN, scopes=["positions:read"],
        )
    assert excinfo.value.reason == ACCOUNT_ARCHIVED


def test_connect_without_cipher_fails_closed(repository, account):
    service = ConnectionsService(
        repository, default_provider_registry(), None, now=lambda: NOW
    )
    with pytest.raises(AccountsError) as excinfo:
        service.connect(
            owner_id=None, owner_scope=None, account_id=account.id,
            provider="demo-broker", token=RAW_TOKEN, scopes=["positions:read"],
        )
    assert excinfo.value.reason == SECRET_KEY_NOT_CONFIGURED


def _connect(service, account_id, token=RAW_TOKEN):
    return service.connect(
        owner_id=None, owner_scope=None, account_id=account_id,
        provider="demo-broker", token=token, scopes=["positions:read"],
    )


def test_sync_is_idempotent_and_marks_provenance(service, accounts, account):
    connection = _connect(service, account.id)
    first = service.sync_now(connection.id, owner_scope=None)
    assert first.status == ConnectionStatus.ACTIVE
    assert first.positions_added == 2

    positions = accounts.list_positions(account.id, owner_scope=None)
    assert len(positions) == 2
    assert all(p.current.source_code == CONNECTION_SOURCE_CODE for p in positions)
    assert all(p.current.status == EntryStatus.CONFIRMED for p in positions)

    second = service.sync_now(connection.id, owner_scope=None)
    assert second.positions_added == 0
    assert second.versions_added == 0
    assert second.positions_unchanged == 2
    assert len(accounts.list_positions(account.id, owner_scope=None)) == 2
    for view in positions:
        assert len(accounts.position_history(view.position.id, owner_scope=None)) == 1


def test_sync_appends_version_on_change_and_never_rewrites(service, accounts, repository, cipher, account):
    outcomes = {
        "tok": ProviderFetch(
            positions=(
                ProviderPosition(
                    asset_kind="currency", asset_ref="RUB", unit="currency", quantity="100",
                ),
            )
        )
    }
    provider = StaticProvider(outcomes)
    service = ConnectionsService(repository, {"demo-broker": provider}, cipher, now=lambda: NOW)
    connection = _connect(service, account.id, token="tok")
    service.sync_now(connection.id, owner_scope=None)

    outcomes["tok"] = ProviderFetch(
        positions=(
            ProviderPosition(
                asset_kind="currency", asset_ref="RUB", unit="currency", quantity="150",
            ),
        )
    )
    summary = service.sync_now(connection.id, owner_scope=None)
    assert summary.versions_added == 1
    positions = accounts.list_positions(account.id, owner_scope=None)
    assert positions[0].current.quantity == Decimal(150)
    assert len(accounts.position_history(positions[0].position.id, owner_scope=None)) == 2


def test_sync_failure_keeps_confirmed_values(service, accounts, repository, cipher, account):
    outcomes = {
        "tok": ProviderFetch(
            positions=(
                ProviderPosition(
                    asset_kind="currency", asset_ref="RUB", unit="currency", quantity="100",
                ),
            )
        )
    }
    provider = StaticProvider(outcomes)
    service = ConnectionsService(repository, {"demo-broker": provider}, cipher, now=lambda: NOW)
    connection = _connect(service, account.id, token="tok")
    service.sync_now(connection.id, owner_scope=None)

    outcomes["tok"] = ProviderTransientError("timeout")
    summary = service.sync_now(connection.id, owner_scope=None)
    assert summary.status == ConnectionStatus.SYNC_ERROR
    positions = accounts.list_positions(account.id, owner_scope=None)
    assert positions[0].current.quantity == Decimal(100)  # не обнулилось
    stored = repository.get_connection(connection.id)
    assert stored.status == ConnectionStatus.SYNC_ERROR
    assert stored.last_error == "timeout"

    outcomes["tok"] = ProviderTokenExpiredError("expired")
    summary = service.sync_now(connection.id, owner_scope=None)
    assert summary.status == ConnectionStatus.TOKEN_EXPIRED


def test_revoke_requires_confirmation_stops_sync_and_wipes_token(service, repository, account):
    connection = _connect(service, account.id)
    with pytest.raises(AccountsError) as excinfo:
        service.revoke(connection.id, owner_scope=None, confirmed=False)
    assert excinfo.value.reason == CONFIRMATION_REQUIRED

    revoked = service.revoke(connection.id, owner_scope=None, confirmed=True)
    assert revoked.status == ConnectionStatus.REVOKED
    assert revoked.revoked_at == NOW
    assert repository.get_connection_secret(connection.id) is None

    with pytest.raises(AccountsError) as excinfo:
        service.sync_now(connection.id, owner_scope=None)
    assert excinfo.value.reason == CONNECTION_REVOKED
    # периодический проход не трогает отозванные подключения
    assert service.sync_all_active() == ()
    again = service.revoke(connection.id, owner_scope=None, confirmed=False)
    assert again.status == ConnectionStatus.REVOKED


def test_connection_owner_isolation(service, repository, clean_postgres_engine):
    from vectorx.identity.service import IdentityService
    from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository

    identity = IdentityService(PostgresIdentityRepository(clean_postgres_engine))
    user_a = identity.register("conn-a@example.com", "password123")
    user_b = identity.register("conn-b@example.com", "password123")
    accounts = AccountsService(repository, now=lambda: NOW)
    own = accounts.create_account(
        owner_id=user_a.id, organization="Б", kind="cash", name="Мой", currency="RUB"
    )
    connection = service.connect(
        owner_id=user_a.id, owner_scope=user_a.id, account_id=own.id,
        provider="demo-broker", token=RAW_TOKEN, scopes=["positions:read"],
    )
    assert [c.id for c in service.list_connections(owner_scope=user_a.id)] == [connection.id]
    assert service.list_connections(owner_scope=user_b.id) == ()
    with pytest.raises(AccountsNotFoundError):
        service.sync_now(connection.id, owner_scope=user_b.id)
    with pytest.raises(AccountsNotFoundError):
        service.revoke(connection.id, owner_scope=user_b.id, confirmed=True)
