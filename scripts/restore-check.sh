#!/usr/bin/env bash
# Этап 1 (шаги 6/8): end-to-end проверка восстановления БД из резервной копии.
#
# Сценарий:
#   1. Свежий дамп источника (scripts/backup.sh), либо готовый дамп из аргумента.
#   2. Восстановление в scratch-БД vectorx_restore_check на том же сервере
#      (pg_restore --create против служебной БД postgres).
#   3. Сверка alembic current с heads и количества строк ключевых таблиц
#      источника и восстановленной копии.
#   4. API на scratch-БД (VECTORX_RESTORE_CHECK_PORT, default 8011) с обязательной
#      auth: smoke register → login → create experiment → list/get + 401 анониму.
#   5. Очистка: API останавливается, scratch-БД удаляется (trap на выходе).
#
# Использование:
#   ./scripts/restore-check.sh [путь/к/дампу.dump]
#   VECTORX_DATABASE_URL=postgresql+psycopg://u:p@host:port/db ./scripts/restore-check.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export NO_PROXY="${NO_PROXY:+$NO_PROXY,}localhost,127.0.0.1,::1"
export no_proxy="${no_proxy:+$no_proxy,}localhost,127.0.0.1,::1"

DB_URL="${VECTORX_DATABASE_URL:-postgresql+psycopg://vectorx:vectorx@localhost:55432/vectorx}"
RESTORE_PORT="${VECTORX_RESTORE_CHECK_PORT:-8011}"
SCRATCH_DB="vectorx_restore_check"

if command -v uv >/dev/null 2>&1; then
  ALEMBIC=(uv run alembic)
  UVICORN=(uv run uvicorn)
  PYTHON=(uv run python)
else
  ALEMBIC=(alembic)
  UVICORN=(uvicorn)
  PYTHON=(python3)
fi

# Достаём из URL серверную часть и имя БД; строим URL служебной БД postgres и scratch-БД.
eval "$("${PYTHON[@]}" - "$DB_URL" <<'PY'
import re
import shlex
import sys

url = sys.argv[1]
plain = url.replace("postgresql+psycopg://", "postgresql://", 1)
match = re.fullmatch(r"(postgresql://[^/]+)/([^/?]+)(\?.*)?", plain)
if match is None:
    raise SystemExit(f"unparseable VECTORX_DATABASE_URL: {url!r}")
server = match.group(1)
print(f"PG_URL={shlex.quote(plain)}")
print(f"MAINT_URL={shlex.quote(f'{server}/postgres')}")
print(f"SCRATCH_URL={shlex.quote(f'{server}/vectorx_restore_check')}")
PY
)"

scratch_db_url="${SCRATCH_URL/postgresql:\/\//postgresql+psycopg://}"

api_pid=""
cleanup() {
  if [[ -n "$api_pid" ]]; then
    kill "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  psql "$MAINT_URL" -q -c "DROP DATABASE IF EXISTS $SCRATCH_DB WITH (FORCE)" >/dev/null 2>&1 || true
}
trap cleanup EXIT

dump="${1:-}"
if [[ -z "$dump" ]]; then
  echo "==> Делаю свежий дамп через scripts/backup.sh"
  ./scripts/backup.sh >/dev/null
  dump="$(ls -1t backups/vectorx-*.dump | head -1)"
fi
echo "==> Дамп: $dump"

echo "==> Восстанавливаю в scratch-БД $SCRATCH_DB"
# --create не используем: он создаёт БД под исходным именем из дампа и при совпадении
# имени писал бы в живую источниковую БД. Scratch-БД создаётся явно.
psql "$MAINT_URL" -q -c "DROP DATABASE IF EXISTS $SCRATCH_DB WITH (FORCE)"
psql "$MAINT_URL" -q -c "CREATE DATABASE $SCRATCH_DB"
# pg_restore может вернуть ненулевой код на безвредных SET-строках при разнице версий
# pg_dump/pg_restore и сервера (например transaction_timeout у PG17+ tools против PG16).
# Финальным критерием служат явные проверки ниже (миграции, счёт строк, smoke).
restore_log="$(mktemp)"
pg_restore --dbname="$SCRATCH_URL" "$dump" >"$restore_log" 2>&1 || true
if grep -vE "unrecognized configuration parameter \"transaction_timeout\"|Выполнялась команда: SET transaction_timeout|^Command was: SET transaction_timeout|^$|^--" "$restore_log" | grep -qiE "error:|ошибка"; then
  echo "pg_restore завершился с ошибками:" >&2
  cat "$restore_log" >&2
  exit 1
fi
rm -f "$restore_log"

echo "==> Проверяю версию миграций восстановленной БД"
restored_rev="$(VECTORX_DATABASE_URL="$scratch_db_url" "${ALEMBIC[@]}" current 2>/dev/null | grep -oE '^[0-9a-f]{12}' | head -1)"
head_rev="$(VECTORX_DATABASE_URL="$scratch_db_url" "${ALEMBIC[@]}" heads 2>/dev/null | grep -oE '^[0-9a-f]{12}' | head -1)"
[[ -n "$restored_rev" && "$restored_rev" == "$head_rev" ]] || {
  echo "alembic current ($restored_rev) != heads ($head_rev) на восстановленной БД" >&2
  exit 1
}
echo "    миграции на head: $restored_rev"

echo "==> Сверяю количество строк ключевых таблиц"
for table in users sessions experiments; do
  src="$(psql "$PG_URL" -t -A -c "SELECT count(*) FROM $table")"
  dst="$(psql "$SCRATCH_URL" -t -A -c "SELECT count(*) FROM $table")"
  if [[ "$src" != "$dst" ]]; then
    echo "таблица $table: источник $src строк, копия $dst строк" >&2
    exit 1
  fi
  echo "    $table: $src строк — совпадает"
done

echo "==> Поднимаю API на восстановленной БД (порт $RESTORE_PORT)"
VECTORX_DATABASE_URL="$scratch_db_url" \
VECTORX_ENV=staging \
VECTORX_AUTH_REQUIRED=true \
  "${UVICORN[@]}" api.main:app --port "$RESTORE_PORT" >/dev/null 2>&1 &
api_pid=$!

base="http://127.0.0.1:$RESTORE_PORT"
for _ in $(seq 1 20); do
  curl -sf "$base/openapi.json" >/dev/null 2>&1 && break
  kill -0 "$api_pid" 2>/dev/null || {
    echo "API на восстановленной БД не поднялся" >&2
    exit 1
  }
  sleep 0.5
done
curl -sf "$base/openapi.json" >/dev/null || {
  echo "API не отвечает на $base" >&2
  exit 1
}

echo "==> Smoke: register → login → create experiment → list/get, 401 анониму"
"${PYTHON[@]}" - "$base" <<'PY'
import json
import sys
import urllib.error
import urllib.request
import uuid

base = sys.argv[1]


def call(method, path, payload=None, token=None, expect=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=body, method=method)
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as resp:
            status, data = resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        status, data = err.code, {}
    if expect is not None and status != expect:
        raise SystemExit(f"{method} {path}: ожидали {expect}, получили {status} {data}")
    return status, data


email = f"restore-check-{uuid.uuid4().hex[:8]}@example.com"
password = "restore-check-pass-123"

_, user = call("POST", "/auth/register", {"email": email, "password": password}, expect=201)
_, login = call("POST", "/auth/login", {"email": email, "password": password}, expect=200)
token = login["token"]
_, me = call("GET", "/auth/me", token=token, expect=200)
assert me["email"] == email, me

spec = {
    "name": "restore_check_smoke",
    "seed": 42,
    "runs": 1,
    "model": {"p_win": 0.55, "win_r": 2.0, "loss_r": -1.0, "n_trades": 10},
    "portfolio": {"initial_capital": 10_000.0, "risk_per_trade": 0.01},
}
_, created = call("POST", "/experiments", spec, token=token, expect=201)
_, listing = call("GET", "/experiments", token=token, expect=200)
ids = [item["id"] for item in listing]
assert created["id"] in ids, (created["id"], ids)
call("GET", f"/experiments/{created['id']}", token=token, expect=200)

status, _ = call("GET", "/experiments")
assert status == 401, f"anonymous /experiments: {status}"
PY

echo "==> OK: восстановление из резервной копии подтверждено"
