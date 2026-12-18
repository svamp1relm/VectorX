#!/usr/bin/env bash
# Запускает изолированный demo-стек на отдельных портах и выполняет browser E2E.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export COMPOSE_PROJECT_NAME=vectorx-e2e
export VECTORX_DEMO_RUN_DIR="$ROOT_DIR/.demo-e2e"
export VECTORX_POSTGRES_PORT=56432
export VECTORX_DATABASE_URL="postgresql+psycopg://vectorx:vectorx@localhost:${VECTORX_POSTGRES_PORT}/vectorx"
export VECTORX_API_PORT=8002
export VECTORX_WEB_PORT=5183
export VITE_API_BASE="http://127.0.0.1:${VECTORX_API_PORT}"
export E2E_API_BASE="$VITE_API_BASE"
export E2E_WEB_URL="http://127.0.0.1:${VECTORX_WEB_PORT}"
export E2E_AUTH_REQUIRED=false
export VITE_AUTH_REQUIRED=false
export VECTORX_AUTH_REQUIRED=false
export VECTORX_PILOT_PROFILE=false

cleanup() {
  "$ROOT_DIR/scripts/demo-down.sh" >/dev/null 2>&1 || true
  # E2E uses a dedicated compose project; unlike the demo stack, its database
  # volume is ephemeral so global stop state cannot leak into the next run.
  docker compose down -v >/dev/null 2>&1 || true
}
cleanup
trap cleanup EXIT

./scripts/demo-up.sh
./scripts/seed_demo.sh
cd web
npm run test:e2e

# The closed-pilot profile then starts from a fresh isolated database.
# Existing research E2E remains covered by the anonymous local-demo phase above.
cd ..
./scripts/demo-down.sh
# The closed-profile phase needs a fresh jobs table: the anonymous phase has
# already run the daily reminder evaluator. The second database is seeded only
# with the synthetic savings catalog, not research demo data.
docker compose down -v >/dev/null 2>&1

export VECTORX_AUTH_REQUIRED=true
export VECTORX_PILOT_PROFILE=true
export VITE_AUTH_REQUIRED=true
export VITE_DEFAULT_LOCALE=ru
export E2E_AUTH_REQUIRED=true
export VECTORX_OPERATOR_EMAIL="operator@example.com"
export VECTORX_OPERATOR_PASSWORD="operator-password-123"
./scripts/demo-up.sh
uv run vectorx savings-pilot seed-demo

printf 'operator-password-123\n' | uv run vectorx identity bootstrap-admin \
  --email operator@example.com --password-stdin
printf 'participant-one-password-123\n' | uv run vectorx identity grant-access \
  --email participant-one@example.com --password-stdin
printf 'participant-two-password-123\n' | uv run vectorx identity grant-access \
  --email participant-two@example.com --password-stdin

cd web
npm run test:e2e -- e2e/auth.spec.ts
cd ..

# Each suite intentionally reloads pages and logs in again. Restarting only the
# isolated stack resets the in-process auth rate limiter while preserving its
# PostgreSQL volume, users, catalog and participant data.
./scripts/demo-down.sh
./scripts/demo-up.sh
cd web
npm run test:e2e -- e2e/savings-acceptance.spec.ts

# The acceptance suite consumes the daily reminder job. Use a fresh database for
# the original savings E2E so its scheduler assertions remain independent.
cd ..
./scripts/demo-down.sh
docker compose down -v >/dev/null 2>&1
./scripts/demo-up.sh
uv run vectorx savings-pilot seed-demo

printf 'operator-password-123\n' | uv run vectorx identity bootstrap-admin \
  --email operator@example.com --password-stdin
printf 'participant-one-password-123\n' | uv run vectorx identity grant-access \
  --email participant-one@example.com --password-stdin
printf 'participant-two-password-123\n' | uv run vectorx identity grant-access \
  --email participant-two@example.com --password-stdin

cd web
npm run test:e2e -- e2e/savings.spec.ts
cd "$ROOT_DIR"
