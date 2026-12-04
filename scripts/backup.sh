#!/usr/bin/env bash
# Stage 1: резервное копирование PostgreSQL (pg_dump, custom format) с ротацией.
#
# Использование:
#   ./scripts/backup.sh                 # дамп в ./backups/
#   BACKUP_DIR=/var/backups/vectorx ./scripts/backup.sh
#
# Строка подключения — из VECTORX_DATABASE_URL (postgresql+psycopg://user:pass@host:port/db).
# Восстановление: pg_restore --clean --create -d postgres backups/<file>.dump
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-backups}"
KEEP="${BACKUP_KEEP:-14}"
DB_URL="${VECTORX_DATABASE_URL:-postgresql+psycopg://vectorx:vectorx@localhost:55432/vectorx}"

# postgresql+psycopg:// → postgresql:// для pg_dump
PG_URL="${DB_URL/postgresql+psycopg:\/\//postgresql://}"

mkdir -p "$BACKUP_DIR"
stamp="$(date +%Y%m%d-%H%M%S)"
target="$BACKUP_DIR/vectorx-$stamp.dump"

pg_dump --format=custom --file="$target" "$PG_URL"
echo "backup written: $target"

ls -1t "$BACKUP_DIR"/vectorx-*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm --
