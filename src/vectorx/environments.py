"""Runtime environments (stage 1, шаг 5): development/test/staging/production.

The environment is selected by `VECTORX_ENV` (default `development`). It
currently drives one product decision — whether the HTTP API requires
authentication — and can be overridden explicitly with
`VECTORX_AUTH_REQUIRED=true|false` for tests and controlled rollouts.

Local demo behavior is unchanged: in `development`/`test` the API keeps
working without auth, and research data stays visible as before.
"""

import os
from enum import Enum

ENV_VAR = "VECTORX_ENV"
AUTH_REQUIRED_VAR = "VECTORX_AUTH_REQUIRED"
PILOT_PROFILE_VAR = "VECTORX_PILOT_PROFILE"


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


def current_environment() -> Environment:
    raw = os.environ.get(ENV_VAR, Environment.DEVELOPMENT.value).strip().lower()
    try:
        return Environment(raw)
    except ValueError:
        allowed = ", ".join(env.value for env in Environment)
        raise ValueError(f"{ENV_VAR} must be one of: {allowed} (got {raw!r})") from None


def auth_required() -> bool:
    override = os.environ.get(AUTH_REQUIRED_VAR)
    if override is not None:
        return override.strip().lower() in ("1", "true", "yes", "on")
    return current_environment() in (Environment.STAGING, Environment.PRODUCTION)


def pilot_profile() -> bool:
    """Whether this process exposes only the closed savings-pilot routes.

    The flag is explicit for controlled rollouts. Without an override,
    production is the closed pilot boundary: the full research surface stays
    available in local development and controlled staging deployments.
    """

    override = os.environ.get(PILOT_PROFILE_VAR)
    if override is not None:
        return override.strip().lower() in ("1", "true", "yes", "on")
    return current_environment() is Environment.PRODUCTION
