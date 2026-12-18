"""FastAPI application assembly, middleware, and domain error handling."""

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routers import (
    accounts,
    auth,
    automation,
    balance,
    batches,
    catalog,
    compare,
    experiments,
    research,
    robustness,
    savings,
)
from vectorx.accounts.errors import AccountsError, AccountsNotFoundError
from vectorx.automation.errors import (
    AutomationError,
    AutomationForbiddenError,
    AutomationNotFoundError,
)
from vectorx.balance.errors import (
    ActivationValidationError,
    BalanceError,
    BalanceNotFoundError,
)
from vectorx.catalog.errors import CatalogError, CatalogNotFoundError
from vectorx.core.errors import VectorXError
from vectorx.environments import pilot_profile
from vectorx.research.errors import ResearchError, ResearchNotFoundError
from vectorx.savings.errors import SavingsError, SavingsNotFoundError

app = FastAPI(title="VectorX API")

_default_cors_origins = "http://localhost:5173,http://127.0.0.1:5173"
_cors_origins = [
    origin.strip()
    for origin in os.environ.get("VECTORX_CORS_ORIGINS", _default_cors_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "Authorization"],
)


def _closed_pilot_route_allowed(method: str, path: str) -> bool:
    """Participant-facing route allowlist for the closed pilot boundary."""

    if method == "OPTIONS":
        # CORS preflight carries no domain action; the CORS middleware still
        # checks the configured origin before a real request is allowed.
        return True
    normalized = path.rstrip("/") or "/"
    if (method, normalized) in {
        ("POST", "/auth/login"),
        ("GET", "/auth/me"),
        ("POST", "/auth/logout"),
        ("GET", "/catalog/pilot/deposit-terms"),
    }:
        return True
    return normalized.startswith("/savings-pilot")


@app.middleware("http")
async def closed_pilot_route_guard(request: Request, call_next):
    """Hide the full research API behind the external closed-pilot origin.

    Operator work uses the separate host CLI and authenticates an admin there.
    The response is deliberately 404 so the external boundary does not disclose
    which internal research/catalog routes exist.
    """

    if pilot_profile() and not _closed_pilot_route_allowed(request.method, request.url.path):
        return JSONResponse(status_code=404, content={"detail": "route not found"})
    return await call_next(request)


@app.exception_handler(VectorXError)
async def domain_error_handler(_request: Request, exc: VectorXError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ResearchNotFoundError)
async def research_not_found_handler(
    _request: Request, exc: ResearchNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ResearchError)
async def research_error_handler(_request: Request, exc: ResearchError) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(CatalogNotFoundError)
async def catalog_not_found_handler(_request: Request, exc: CatalogNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(CatalogError)
async def catalog_error_handler(_request: Request, exc: CatalogError) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(AccountsNotFoundError)
async def accounts_not_found_handler(
    _request: Request, exc: AccountsNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(AccountsError)
async def accounts_error_handler(_request: Request, exc: AccountsError) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(BalanceNotFoundError)
async def balance_not_found_handler(
    _request: Request, exc: BalanceNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ActivationValidationError)
async def activation_error_handler(
    _request: Request, exc: ActivationValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc), "reason": exc.reason, "issues": list(exc.issues)},
    )


@app.exception_handler(BalanceError)
async def balance_error_handler(_request: Request, exc: BalanceError) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(AutomationNotFoundError)
async def automation_not_found_handler(
    _request: Request, exc: AutomationNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(AutomationForbiddenError)
async def automation_forbidden_handler(
    _request: Request, exc: AutomationForbiddenError
) -> JSONResponse:
    return JSONResponse(
        status_code=403, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(AutomationError)
async def automation_error_handler(
    _request: Request, exc: AutomationError
) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


@app.exception_handler(SavingsNotFoundError)
async def savings_not_found_handler(
    _request: Request, exc: SavingsNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(SavingsError)
async def savings_error_handler(_request: Request, exc: SavingsError) -> JSONResponse:
    return JSONResponse(
        status_code=400, content={"detail": str(exc), "reason": exc.reason}
    )


app.include_router(auth.router)
app.include_router(experiments.router)
app.include_router(batches.router)
app.include_router(robustness.router)
app.include_router(catalog.router)
app.include_router(research.router)
app.include_router(compare.router)
app.include_router(savings.router)
app.include_router(accounts.router)
app.include_router(accounts.positions_router)
app.include_router(balance.router)
app.include_router(balance.signals_router)
app.include_router(balance.notifications_router)
app.include_router(automation.router)
