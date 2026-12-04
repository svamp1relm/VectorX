#!/usr/bin/env bash
# Usage: stack.sh up | down | smoke   (run from anywhere; operates on the repo root)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
# A system-wide http_proxy otherwise turns every localhost request into a 502.
export no_proxy=127.0.0.1,localhost,::1 NO_PROXY=127.0.0.1,localhost,::1
# 5432 is often taken by a host Postgres; use a private port.
export VECTORX_POSTGRES_PORT="${VECTORX_POSTGRES_PORT:-55432}"
export VECTORX_DATABASE_URL="postgresql+psycopg://vectorx:vectorx@localhost:${VECTORX_POSTGRES_PORT}/vectorx"

case "${1:-}" in
  up)
    ./scripts/demo-up.sh
    ./scripts/seed_demo.sh | tail -8
    ;;
  down)
    ./scripts/demo-down.sh
    ;;
  smoke)
    curl -sf http://127.0.0.1:8001/experiments | python3 -c \
      'import sys,json; d=json.load(sys.stdin); print(len(d),"experiments;",d[0]["name"],d[0]["status"])'
    curl -sf -o /dev/null -w "web %{http_code}\n" http://127.0.0.1:5173/
    ;;
  *) echo "usage: $0 up|down|smoke" >&2; exit 2 ;;
esac
