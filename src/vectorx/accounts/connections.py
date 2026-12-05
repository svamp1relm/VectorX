"""Read-only provider connections (stage 4, step 6, S2.4).

A connection binds an account to a data provider with read-only scopes only:
requesting a trading/write scope blocks the connect. The raw token is never
stored, logged or returned — only its Fernet ciphertext reaches the
repository (D-106). Sync is idempotent (position identity upsert; a repeated
fetch changes nothing), a failure never clears the last confirmed values,
and revoking stops all updates and wipes the stored token while keeping the
record. Real provider adapters are admitted only after Q-203; until then the
contract is verified with the `StaticProvider` double.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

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
from vectorx.accounts.models import (
    AccountStatus,
    AssetKind,
    Connection,
    ConnectionStatus,
    utc_now,
)
from vectorx.accounts.parsing import parse_enum, parse_position_values
from vectorx.accounts.repository import AccountsRepository
from vectorx.security.secrets import SecretCipher

CONNECTION_SOURCE_CODE = "SRC-013"

READ_ONLY_SCOPES = frozenset({"balances:read", "positions:read", "transactions:read"})

DEMO_PROVIDER = "demo-broker"


class ProviderError(Exception):
    """A provider call failure; the message never contains the token."""


class ProviderTransientError(ProviderError):
    """A temporary failure — the next sync may succeed."""


class ProviderTokenExpiredError(ProviderError):
    """The stored token is expired or revoked on the provider side."""


class ProviderInsufficientScopesError(ProviderError):
    """The granted scopes are not enough for the read."""


@dataclass(frozen=True, slots=True)
class ProviderPosition:
    asset_kind: str
    asset_ref: str
    unit: str
    quantity: str
    price: str | None = None
    price_currency: str | None = None
    price_as_of: date | None = None


@dataclass(frozen=True, slots=True)
class ProviderFetch:
    positions: tuple[ProviderPosition, ...]


class ConnectionProvider(Protocol):
    """Read-only provider contract. No trading methods exist by design —
    there is nothing to call even if a token leaks."""

    def fetch_positions(self, token: str) -> ProviderFetch: ...


class StaticProvider:
    """Double adapter: the token selects a scripted outcome, so the sync
    contract is testable end-to-end without a real provider (Q-203)."""

    def __init__(
        self,
        outcomes: dict[str, ProviderFetch | ProviderError],
        default: ProviderError | None = None,
    ) -> None:
        self._outcomes = outcomes
        self._default = default or ProviderTransientError("provider unavailable")

    def fetch_positions(self, token: str) -> ProviderFetch:
        outcome = self._outcomes.get(token, self._default)
        if isinstance(outcome, ProviderError):
            raise outcome
        return outcome


def default_provider_registry() -> dict[str, ConnectionProvider]:
    """Built-in registry: only the demo double until Q-203 admits a real
    provider adapter."""
    return {
        DEMO_PROVIDER: StaticProvider(
            {
                "demo-ok": ProviderFetch(
                    positions=(
                        ProviderPosition(
                            asset_kind="currency", asset_ref="RUB", unit="currency",
                            quantity="100000",
                        ),
                        ProviderPosition(
                            asset_kind="security", asset_ref="DEMO", unit="piece",
                            quantity="10", price="250", price_currency="RUB",
                            price_as_of=date(2026, 1, 15),
                        ),
                    )
                ),
                "demo-empty": ProviderFetch(positions=()),
                "demo-expired": ProviderTokenExpiredError("token expired"),
                "demo-limited": ProviderInsufficientScopesError("scopes insufficient"),
            }
        )
    }


@dataclass(frozen=True, slots=True)
class SyncSummary:
    connection_id: int
    status: ConnectionStatus
    positions_added: int = 0
    versions_added: int = 0
    positions_unchanged: int = 0


class ConnectionsService:
    def __init__(
        self,
        repository: AccountsRepository,
        providers: dict[str, ConnectionProvider],
        cipher: SecretCipher | None,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._repository = repository
        self._providers = providers
        self._cipher = cipher
        self._now = now

    def connect(
        self,
        *,
        owner_id: int | None,
        owner_scope: int | None,
        account_id: int,
        provider: str,
        token: str,
        scopes: list[str],
    ) -> Connection:
        """Bind a read-only connection to an own account. A trading/write
        scope blocks the connect; the token is stored only as ciphertext."""
        account = self._repository.get_account(account_id, owner_scope=owner_scope)
        if account is None:
            raise AccountsNotFoundError(f"account {account_id} not found")
        if account.status == AccountStatus.ARCHIVED:
            raise AccountsError(
                ACCOUNT_ARCHIVED, f"account {account_id} is archived; connections are read-only"
            )
        if provider not in self._providers:
            raise AccountsError(
                UNKNOWN_PROVIDER,
                f"unknown provider {provider!r}; real adapters need admission (Q-203)",
            )
        forbidden = sorted(set(scopes) - READ_ONLY_SCOPES)
        if forbidden:
            raise AccountsError(
                TRADING_SCOPE_FORBIDDEN,
                f"only read-only scopes are allowed; rejected: {', '.join(forbidden)}",
            )
        if not token.strip():
            raise AccountsError(CONFIRMATION_REQUIRED, "token is required")
        if self._cipher is None:
            raise AccountsError(
                SECRET_KEY_NOT_CONFIGURED,
                "VECTORX_SECRET_KEY is not set; token encryption is unavailable",
            )
        return self._repository.insert_connection(
            owner_id=owner_id,
            account_id=account_id,
            provider=provider,
            encrypted_token=self._cipher.encrypt(token),
            scopes=tuple(sorted(set(scopes))),
            now=self._now(),
        )

    def list_connections(self, *, owner_scope: int | None) -> tuple[Connection, ...]:
        return self._repository.list_connections(owner_scope=owner_scope)

    def revoke(
        self, connection_id: int, *, owner_scope: int | None, confirmed: bool
    ) -> Connection:
        """Revoking stops all updates and wipes the stored token; the record
        and its history stay (retention policy, S2.4)."""
        connection = self._require_connection(connection_id, owner_scope=owner_scope)
        if connection.status == ConnectionStatus.REVOKED:
            return connection
        if not confirmed:
            raise AccountsError(
                CONFIRMATION_REQUIRED,
                f"revoking connection {connection_id} requires an explicit confirmation",
            )
        revoked = self._repository.revoke_connection(connection_id, now=self._now())
        if revoked is None:  # pragma: no cover - guarded above
            raise AccountsNotFoundError(f"connection {connection_id} not found")
        return revoked

    def sync_now(
        self, connection_id: int, *, owner_scope: int | None
    ) -> SyncSummary:
        """Manual re-run of one connection (S2.4)."""
        connection = self._require_connection(connection_id, owner_scope=owner_scope)
        return self.sync(connection)

    def sync(self, connection: Connection) -> SyncSummary:
        """One idempotent sync: the outcome is recorded as the connection
        state; a failure never touches the last confirmed values."""
        if connection.status == ConnectionStatus.REVOKED:
            raise AccountsError(
                CONNECTION_REVOKED, f"connection {connection.id} is revoked; sync is stopped"
            )
        account = self._repository.get_account(connection.account_id, owner_scope=None)
        if account is None or account.status == AccountStatus.ARCHIVED:
            return self._fail(
                connection, ConnectionStatus.SYNC_ERROR, "account is archived or missing"
            )
        ciphertext = self._repository.get_connection_secret(connection.id)
        if ciphertext is None or self._cipher is None:
            return self._fail(connection, ConnectionStatus.TOKEN_EXPIRED, "no usable token")
        provider = self._providers.get(connection.provider)
        if provider is None:
            return self._fail(connection, ConnectionStatus.SYNC_ERROR, "provider not registered")
        try:
            token = self._cipher.decrypt(ciphertext)
            fetched = provider.fetch_positions(token)
        except ProviderTokenExpiredError:
            return self._fail(connection, ConnectionStatus.TOKEN_EXPIRED, "token expired")
        except ProviderInsufficientScopesError:
            return self._fail(
                connection, ConnectionStatus.INSUFFICIENT_SCOPES, "scopes insufficient"
            )
        except ProviderError as exc:
            return self._fail(connection, ConnectionStatus.SYNC_ERROR, str(exc))
        added, updated, unchanged = self._apply_fetch(connection, fetched)
        self._repository.set_connection_state(
            connection.id,
            status=ConnectionStatus.ACTIVE.value,
            last_error="",
            now=self._now(),
            synced=True,
        )
        return SyncSummary(
            connection_id=connection.id,
            status=ConnectionStatus.ACTIVE,
            positions_added=added,
            versions_added=updated,
            positions_unchanged=unchanged,
        )

    def sync_all_active(self) -> tuple[SyncSummary, ...]:
        """Periodic background pass (jobs, D-111): revoked connections are
        never synced."""
        summaries: list[SyncSummary] = []
        for connection in self._repository.list_syncable_connections():
            try:
                summaries.append(self.sync(connection))
            except Exception:  # noqa: BLE001 — one bad connection must not stop the pass
                summaries.append(
                    SyncSummary(
                        connection_id=connection.id, status=ConnectionStatus.SYNC_ERROR
                    )
                )
        return tuple(summaries)

    # ---- internals ----------------------------------------------------------

    def _require_connection(
        self, connection_id: int, *, owner_scope: int | None
    ) -> Connection:
        connection = self._repository.get_connection(connection_id)
        if connection is None:
            raise AccountsNotFoundError(f"connection {connection_id} not found")
        if owner_scope is not None and connection.owner_id != owner_scope:
            raise AccountsNotFoundError(f"connection {connection_id} not found")
        return connection

    def _fail(
        self, connection: Connection, status: ConnectionStatus, error: str
    ) -> SyncSummary:
        """Record the failure state without touching confirmed values; they
        stay visible and age via the staleness rules (S2.3/S2.4)."""
        self._repository.set_connection_state(
            connection.id, status=status.value, last_error=error, now=self._now()
        )
        return SyncSummary(connection_id=connection.id, status=status)

    def _apply_fetch(
        self, connection: Connection, fetched: ProviderFetch
    ) -> tuple[int, int, int]:
        """Idempotent upsert by position identity: identical values are a
        no-op, changed values append a new version (history preserved)."""
        added = updated = unchanged = 0
        for item in fetched.positions:
            quantity, price, price_currency = parse_position_values(
                item.quantity, item.price, item.price_currency, item.price_as_of
            )
            asset_kind = parse_enum(AssetKind, item.asset_kind, "asset_kind").value
            position = self._repository.get_position_by_identity(
                account_id=connection.account_id,
                asset_kind=asset_kind,
                asset_ref=item.asset_ref,
                unit=item.unit,
            )
            if position is None:
                position = self._repository.insert_position(
                    account_id=connection.account_id,
                    asset_kind=asset_kind,
                    asset_ref=item.asset_ref,
                    unit=item.unit,
                    now=self._now(),
                )
                self._insert_synced_version(
                    position.id, 1, None, quantity, price, price_currency, item.price_as_of
                )
                added += 1
                continue
            current = self._repository.get_current_version(position.id)
            if current is not None and _same_values(
                current, quantity, price, price_currency, item.price_as_of
            ):
                unchanged += 1
                continue
            self._insert_synced_version(
                position.id,
                (current.version + 1) if current else 1,
                current.id if current else None,
                quantity,
                price,
                price_currency,
                item.price_as_of,
            )
            updated += 1
        return added, updated, unchanged

    def _insert_synced_version(
        self,
        position_id: int,
        version: int,
        supersedes_id: int | None,
        quantity,
        price,
        price_currency: str | None,
        price_as_of: date | None,
    ) -> None:
        self._repository.insert_position_version(
            position_id=position_id,
            version=version,
            supersedes_id=supersedes_id,
            quantity=quantity,
            price=price,
            price_currency=price_currency,
            price_as_of=price_as_of,
            source_code=CONNECTION_SOURCE_CODE,
            status="confirmed",
            note="",
            import_id=None,
            now=self._now(),
        )


def _same_values(version, quantity, price, price_currency, price_as_of) -> bool:
    return (
        version.quantity == quantity
        and version.price == price
        and version.price_currency == price_currency
        and version.price_as_of == price_as_of
    )
