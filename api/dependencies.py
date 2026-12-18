"""FastAPI dependency wiring: DB engine, repositories, and auth context.

`get_engine` is overridden wholesale in tests via
`app.dependency_overrides[get_engine]`, so the cache here only matters for
the real running process (one engine per process, not per request).
"""

import os
from dataclasses import dataclass
from functools import lru_cache

from fastapi import Depends, HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from vectorx.accounts.connections import ConnectionsService, default_provider_registry
from vectorx.accounts.service import AccountsService
from vectorx.automation.broker import SandboxBrokerAdapter
from vectorx.automation.service import AutomationService
from vectorx.balance.service import BalanceService
from vectorx.catalog.service import CatalogService
from vectorx.environments import auth_required
from vectorx.identity.errors import SessionInvalidError
from vectorx.identity.models import Role, User
from vectorx.identity.service import IdentityService
from vectorx.research.service import ResearchService
from vectorx.savings.comparison import SavingsComparisonService
from vectorx.savings.notifications import SavingsNotificationService
from vectorx.security.secrets import SecretKeyError, cipher_from_env
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.automation_repository import PostgresAutomationRepository
from vectorx.storage.postgres.balance_repository import PostgresBalanceRepository
from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository
from vectorx.storage.postgres.repository import PostgresExperimentRepository
from vectorx.storage.postgres.research_repository import PostgresResearchRepository
from vectorx.storage.postgres.savings_repository import (
    PostgresSavingsNotificationRepository,
)


@lru_cache
def get_engine() -> Engine:
    db_url = os.environ.get("VECTORX_DATABASE_URL")
    if not db_url:
        raise RuntimeError("VECTORX_DATABASE_URL is not set; the API requires PostgreSQL.")
    return create_engine(db_url)


def get_repository(engine: Engine = Depends(get_engine)) -> PostgresExperimentRepository:
    return PostgresExperimentRepository(engine)


def get_research_service(engine: Engine = Depends(get_engine)) -> ResearchService:
    return ResearchService(PostgresResearchRepository(engine))


def get_automation_service(engine: Engine = Depends(get_engine)) -> AutomationService:
    """Sandbox automation (stage 7): no external provider or real orders."""
    return AutomationService(
        PostgresAutomationRepository(engine),
        ResearchService(PostgresResearchRepository(engine)),
        SandboxBrokerAdapter(),
    )


def get_identity_service(engine: Engine = Depends(get_engine)) -> IdentityService:
    return IdentityService(PostgresIdentityRepository(engine))


def get_catalog_service(engine: Engine = Depends(get_engine)) -> CatalogService:
    return CatalogService(PostgresCatalogRepository(engine))


def get_savings_comparison_service(
    engine: Engine = Depends(get_engine),
) -> SavingsComparisonService:
    """Savings-pilot comparison over the same versioned catalog read model."""
    return SavingsComparisonService(CatalogService(PostgresCatalogRepository(engine)))


def get_accounts_service(engine: Engine = Depends(get_engine)) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(engine))


def get_savings_notification_service(
    engine: Engine = Depends(get_engine),
) -> SavingsNotificationService:
    """In-app maturity reminders over recorded pilot deposits."""
    return SavingsNotificationService(
        PostgresSavingsNotificationRepository(engine),
        PostgresAccountsRepository(engine),
    )


def get_balance_service(engine: Engine = Depends(get_engine)) -> BalanceService:
    """Target balance (stage 5): user-defined rules over the capital accounts
    contour of stage 4; what-if taxes reuse the versioned stage-3 rules."""
    accounts_repository = PostgresAccountsRepository(engine)
    return BalanceService(
        PostgresBalanceRepository(engine),
        accounts_repository,
        tax_rules=CatalogService(PostgresCatalogRepository(engine)),
    )


def get_connections_service(engine: Engine = Depends(get_engine)) -> ConnectionsService:
    """Read-only connections (stage 4, S2.4). Without VECTORX_SECRET_KEY the
    service is built without a cipher: reads work, `connect` answers 400
    SECRET_KEY_NOT_CONFIGURED instead of storing an unencrypted token."""
    try:
        cipher = cipher_from_env()
    except SecretKeyError:
        cipher = None
    return ConnectionsService(
        PostgresAccountsRepository(engine), default_provider_registry(), cipher
    )


@dataclass(frozen=True, slots=True)
class AuthContext:
    """Resolved auth state for one request (stage 1).

    `user` is None when the request is anonymous — allowed only while
    `required` is False (local development/test mode). `owner_scope` is the
    ownership filter for repository reads: None = unscoped (auth-disabled
    mode or admin), otherwise the caller's user id. Legacy rows with
    `owner_id NULL` are visible only in the unscoped mode.
    """

    user: User | None
    required: bool

    @property
    def owner_scope(self) -> int | None:
        if self.user is None or self.user.role == Role.ADMIN:
            return None
        return self.user.id

    @property
    def owner_id_on_create(self) -> int | None:
        return self.user.id if self.user is not None else None


def _bearer_token(request: Request) -> str | None:
    scheme, _, credentials = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return None


def get_auth_context(
    request: Request, service: IdentityService = Depends(get_identity_service)
) -> AuthContext:
    required = auth_required()
    token = _bearer_token(request)
    if token is None:
        if required:
            raise HTTPException(status_code=401, detail="authentication required")
        return AuthContext(user=None, required=required)
    try:
        user = service.authenticate(token)
    except SessionInvalidError as exc:
        raise HTTPException(status_code=401, detail="session is invalid or expired") from exc
    return AuthContext(user=user, required=required)


def get_current_user(auth: AuthContext = Depends(get_auth_context)) -> User:
    """Require an authenticated user regardless of the environment mode."""
    if auth.user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return auth.user


def get_catalog_operator(user: User = Depends(get_current_user)) -> User:
    """Require the server-side operator role for common catalog publication."""
    if user.role != Role.ADMIN:
        raise HTTPException(status_code=403, detail="catalog operator role required")
    return user


def get_savings_participant(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """Require the participant role on the savings-pilot HTTP surface.

    Admin support and catalog operations use the separate operator surface. This
    prevents an admin bearer session on the external pilot origin from acquiring
    unscoped participant reads.
    """

    if auth.user is not None and auth.user.role == Role.ADMIN:
        raise HTTPException(status_code=403, detail="savings participant role required")
    return auth
