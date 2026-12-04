"""Authentication routes (stage 1): register/login/logout/me + access recovery.

Bearer sessions only; the API stays stateless. Sensitive endpoints are
rate-limited per client IP with an in-process sliding window — enough for
the single-process modular monolith.

Password-reset tokens are returned in the response only outside production:
until a mailer exists (stage-1 plan, шаг 6), in `production` the response
contains no token and recovery requires the mail delivery path.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from api.dependencies import get_current_user, get_identity_service
from api.schemas import (
    LoginRequest,
    PasswordResetConfirmBody,
    PasswordResetRequestBody,
    RegisterRequest,
)
from vectorx.environments import Environment, current_environment
from vectorx.identity.errors import (
    EmailAlreadyRegisteredError,
    InactiveUserError,
    InvalidCredentialsError,
    ResetTokenInvalidError,
)
from vectorx.identity.models import User
from vectorx.identity.service import IdentityService
from vectorx.security.rate_limit import RateLimiter

router = APIRouter(prefix="/auth", tags=["auth"])

_login_limiter = RateLimiter(limit=10, window_seconds=60)
_register_limiter = RateLimiter(limit=5, window_seconds=60)
_reset_limiter = RateLimiter(limit=5, window_seconds=60)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _enforce_limit(limiter: RateLimiter, key: str) -> None:
    if not limiter.allow(key):
        raise HTTPException(status_code=429, detail="too many requests; try again later")


def _user_to_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


@router.post("/register", status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    service: IdentityService = Depends(get_identity_service),
) -> dict:
    _enforce_limit(_register_limiter, f"register:{_client_ip(request)}")
    try:
        user = service.register(payload.email, payload.password, ip_address=_client_ip(request))
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _user_to_dict(user)


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    service: IdentityService = Depends(get_identity_service),
) -> dict:
    _enforce_limit(_login_limiter, f"login:{_client_ip(request)}")
    try:
        user, token = service.login(
            payload.email, payload.password, ip_address=_client_ip(request)
        )
    except (InvalidCredentialsError, InactiveUserError) as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"token": token, "token_type": "bearer", "user": _user_to_dict(user)}


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    user: User = Depends(get_current_user),
    service: IdentityService = Depends(get_identity_service),
) -> Response:
    _enforce_limit(_login_limiter, f"logout:{_client_ip(request)}")
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="bearer token required")
    service.logout(token.strip(), ip_address=_client_ip(request))
    return Response(status_code=204)


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return _user_to_dict(user)


@router.post("/password-reset/request")
def request_password_reset(
    payload: PasswordResetRequestBody,
    request: Request,
    service: IdentityService = Depends(get_identity_service),
) -> dict:
    _enforce_limit(_reset_limiter, f"reset:{_client_ip(request)}")
    token = service.request_password_reset(payload.email, ip_address=_client_ip(request))
    body: dict = {"detail": "if the email is registered, a reset token has been issued"}
    if token is not None and current_environment() is not Environment.PRODUCTION:
        body["reset_token"] = token
    return body


@router.post("/password-reset/confirm")
def confirm_password_reset(
    payload: PasswordResetConfirmBody,
    request: Request,
    service: IdentityService = Depends(get_identity_service),
) -> dict:
    _enforce_limit(_reset_limiter, f"reset:{_client_ip(request)}")
    try:
        service.confirm_password_reset(
            payload.token, payload.new_password, ip_address=_client_ip(request)
        )
    except ResetTokenInvalidError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"detail": "password updated"}
