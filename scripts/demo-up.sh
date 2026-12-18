#!/usr/bin/env bash
# Поднимает весь стек VectorX одной командой: Postgres (docker compose) + миграции +
# API (uvicorn) + web (vite dev), оба процесса в фоне с логами в .demo/.
set -euo pipefail

# Локальные health-check'и не должны идти через proxy из активированного окружения.
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}localhost,127.0.0.1,::1"
export no_proxy="${no_proxy:+$no_proxy,}localhost,127.0.0.1,::1"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

RUN_DIR="${VECTORX_DEMO_RUN_DIR:-$ROOT_DIR/.demo}"
mkdir -p "$RUN_DIR"

: "${VECTORX_POSTGRES_PORT:=55432}"
: "${VECTORX_DATABASE_URL:=postgresql+psycopg://vectorx:vectorx@localhost:${VECTORX_POSTGRES_PORT}/vectorx}"
: "${VECTORX_API_PORT:=8001}"
: "${VECTORX_WEB_PORT:=5173}"
: "${VECTORX_CORS_ORIGINS:=http://localhost:${VECTORX_WEB_PORT},http://127.0.0.1:${VECTORX_WEB_PORT}}"
# Если VECTORX_API_PORT переопределён, фронтенд должен узнать об этом тем же способом —
# иначе он молча продолжит стучаться в дефолтный 8001 (Vite подхватывает VITE_* из env).
: "${VITE_API_BASE:=http://127.0.0.1:${VECTORX_API_PORT}}"
export VECTORX_POSTGRES_PORT VECTORX_DATABASE_URL VECTORX_CORS_ORIGINS
export VECTORX_API_PORT VECTORX_WEB_PORT VITE_API_BASE
if [[ -n "${VITE_AUTH_REQUIRED:-}" ]]; then
  export VITE_AUTH_REQUIRED
fi
if [[ -n "${VITE_DEFAULT_LOCALE:-}" ]]; then
  export VITE_DEFAULT_LOCALE
fi

demo_process_running() {
  local pid="$1" expected="$2" command_line state
  kill -0 "$pid" 2>/dev/null || return 1
  state="$(ps -p "$pid" -o stat= 2>/dev/null | tr -d ' ')"
  [[ -n "$state" && "$state" != Z* ]] || return 1
  command_line="$(ps -p "$pid" -o command= 2>/dev/null)"
  [[ "$command_line" == *"$expected"* ]]
}

if [[ -f "$RUN_DIR/api.pid" ]] && demo_process_running "$(cat "$RUN_DIR/api.pid")" "uvicorn api.main:app"; then
  echo "Похоже, демо уже запущено (api.pid живой). Сначала выполните scripts/demo-down.sh." >&2
  exit 1
fi
rm -f "$RUN_DIR/api.pid" "$RUN_DIR/web.pid"

# demo-up.sh и seed_demo.sh запускаются разными shell-процессами, поэтому сохраняем
# итоговые значения для последующего заполнения без ручного повторного export.
{
  printf 'export VECTORX_DATABASE_URL=%q\n' "$VECTORX_DATABASE_URL"
  printf 'export VECTORX_CORS_ORIGINS=%q\n' "$VECTORX_CORS_ORIGINS"
  printf 'export VECTORX_API_PORT=%q\n' "$VECTORX_API_PORT"
  printf 'export VECTORX_WEB_PORT=%q\n' "$VECTORX_WEB_PORT"
  printf 'export VITE_API_BASE=%q\n' "$VITE_API_BASE"
  printf 'export VITE_AUTH_REQUIRED=%q\n' "${VITE_AUTH_REQUIRED:-false}"
  printf 'export VITE_DEFAULT_LOCALE=%q\n' "${VITE_DEFAULT_LOCALE:-en}"
} >"$RUN_DIR/demo.env"

echo "==> Postgres (docker compose)"
docker compose up -d postgres

echo "==> Жду готовности Postgres..."
for _ in $(seq 1 30); do
  if docker compose exec -T postgres pg_isready -U vectorx -d vectorx >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
if ! docker compose exec -T postgres pg_isready -U vectorx -d vectorx >/dev/null 2>&1; then
  echo "Postgres не ответил за 30 секунд." >&2
  exit 1
fi

if [[ -f "$ROOT_DIR/.venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.venv/bin/activate"
fi

# Токены read-only подключений (этап 4) шифруются Fernet-ключом (D-106). В демо
# ключ генерируется один раз и хранится локально в .demo/ (каталог не
# коммитится) — перезапуск демо сохраняет доступ к уже сохранённым токенам.
if [[ -z "${VECTORX_SECRET_KEY:-}" ]]; then
  if [[ -f "$RUN_DIR/secret_key" ]]; then
    VECTORX_SECRET_KEY="$(cat "$RUN_DIR/secret_key")"
  else
    VECTORX_SECRET_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
    printf '%s' "$VECTORX_SECRET_KEY" >"$RUN_DIR/secret_key"
    chmod 600 "$RUN_DIR/secret_key"
  fi
fi
export VECTORX_SECRET_KEY

echo "==> Alembic upgrade head"
alembic upgrade head

echo "==> Запускаю API (uvicorn) в фоне, лог: .demo/api.log"
# setsid (без --fork, без set -m) exec'ает команду напрямую — $! = PID самой команды,
# она же становится лидером своей process group (надёжный kill -PID в demo-down.sh).
setsid nohup uvicorn api.main:app --port "$VECTORX_API_PORT" >"$RUN_DIR/api.log" 2>&1 &
echo $! >"$RUN_DIR/api.pid"
disown

echo "==> Жду, пока API реально ответит (не только запустится)..."
api_up=
api_pid="$(cat "$RUN_DIR/api.pid")"
for _ in $(seq 1 20); do
  # Проверяем, что порт держит ИМЕННО наш pid, а не чужой/ранее запущенный процесс на том же
  # порту (curl бы достучался и до него — ложный "успех"; kill -0 тоже ненадёжен: сразу после
  # падения на bind-конфликте процесс недолго висит зомби и всё ещё отвечает на kill -0).
  api_status="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${VECTORX_API_PORT}/experiments" 2>/dev/null || true)"
  if ss -ltnp 2>/dev/null | grep -q ":${VECTORX_API_PORT} .*pid=${api_pid}," \
     && [[ "$api_status" =~ ^(200|401|404)$ ]]; then
    api_up=1
    break
  fi
  kill -0 "$api_pid" 2>/dev/null || break
  sleep 0.5
done
if [[ -z "$api_up" ]]; then
  echo "API не поднялся на http://127.0.0.1:${VECTORX_API_PORT} — последние строки лога:" >&2
  tail -n 20 "$RUN_DIR/api.log" >&2
  echo "Частая причина: порт уже занят другим процессом (своим же вручную запущенным uvicorn" >&2
  echo "или сторонним) — остановите его или переопределите VECTORX_API_PORT." >&2
  rm -f "$RUN_DIR/api.pid"
  exit 1
fi

echo "==> Запускаю web (vite dev) в фоне, лог: .demo/web.log"
# cd + exec в одной подоболочке: сама подоболочка подменяется на setsid/npm,
# лишнего висящего bash-процесса не остаётся; $! берётся снаружи, одним фоновым заданием.
(cd "$ROOT_DIR/web" && exec setsid nohup env NO_COLOR=1 FORCE_COLOR=0 npm run dev -- --host 127.0.0.1 --port "$VECTORX_WEB_PORT" --strictPort >"$RUN_DIR/web.log" 2>&1) &
echo $! >"$RUN_DIR/web.pid"
disown

echo "==> Жду, пока web dev server выведет свой реальный URL..."
web_url=
for _ in $(seq 1 30); do
  web_url="$(grep -oE 'Local:\s+http://[^[:space:]]+' "$RUN_DIR/web.log" 2>/dev/null | head -1 | grep -oE 'http://[^[:space:]]+' || true)"
  [[ -n "$web_url" ]] && break
  sleep 0.5
done
if [[ -z "$web_url" ]]; then
  echo "Vite dev server не вывел URL за 15 секунд — последние строки лога:" >&2
  tail -n 20 "$RUN_DIR/web.log" >&2
  exit 1
fi

cat <<EOF

Стек поднят:
  API  http://127.0.0.1:${VECTORX_API_PORT}
  Web  $web_url

Логи: $RUN_DIR/api.log, $RUN_DIR/web.log
Заполнить демо-данными: scripts/seed_demo.sh
Остановить: scripts/demo-down.sh
EOF
