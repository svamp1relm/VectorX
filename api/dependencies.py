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
from vectorx.catalog.service import CatalogService
from vectorx.environments import auth_required
from vectorx.identity.errors import SessionInvalidError
from vectorx.identity.models import Role, User
from vectorx.identity.service import IdentityService
from vectorx.security.secrets import SecretKeyError, cipher_from_env
from vectorx.storage.postgres.account_repository import PostgresAccountsRepository
from vectorx.storage.postgres.catalog_repository import PostgresCatalogRepository
from vectorx.storage.postgres.identity_repository import PostgresIdentityRepository
from vectorx.storage.postgres.repository import PostgresExperimentRepository


@lru_cache
def get_engine() -> Engine:
    db_url = os.environ.get("VECTORX_DATABASE_URL")
    if not db_url:
        raise RuntimeError("VECTORX_DATABASE_URL is not set; the API requires PostgreSQL.")
    return create_engine(db_url)


def get_repository(engine: Engine = Depends(get_engine)) -> PostgresExperimentRepository:
    return PostgresExperimentRepository(engine)


def get_identity_service(engine: Engine = Depends(get_engine)) -> IdentityService:
    return IdentityService(PostgresIdentityRepository(engine))


def get_catalog_service(engine: Engine = Depends(get_engine)) -> CatalogService:
    return CatalogService(PostgresCatalogRepository(engine))


def get_accounts_service(engine: Engine = Depends(get_engine)) -> AccountsService:
    return AccountsService(PostgresAccountsRepository(engine))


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
