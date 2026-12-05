"""FastAPI application assembly, middleware, and domain error handling."""

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routers import accounts, auth, batches, catalog, compare, experiments, robustness
from vectorx.accounts.errors import AccountsError, AccountsNotFoundError
from vectorx.catalog.errors import CatalogError, CatalogNotFoundError
from vectorx.core.errors import VectorXError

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
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(VectorXError)
async def domain_error_handler(_request: Request, exc: VectorXError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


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


app.include_router(auth.router)
app.include_router(experiments.router)
app.include_router(batches.router)
app.include_router(robustness.router)
app.include_router(catalog.router)
app.include_router(compare.router)
app.include_router(accounts.router)
app.include_router(accounts.positions_router)
