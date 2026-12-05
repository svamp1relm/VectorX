# Этап 1 — архитектура модульного монолита и внутренние контракты

## Границы доменов

```text
┌────────────────────────────── api/ (HTTP-адаптер) ──────────────────────────┐
│ routers/auth.py  routers/experiments.py  routers/batches.py  robustness.py  │
│ dependencies.py (engine, AuthContext, owner-scope)  schemas.py              │
└──────────────┬───────────────────────────────────────┬──────────────────────┘
               │ только доменные контракты             │
┌──────────────▼─────────────────┐   ┌─────────────────▼──────────────────────┐
│ src/vectorx/identity/          │   │ src/vectorx/<research core>            │
│ User/Session/PasswordReset,    │   │ experiments, simulation, statistics,   │
│ IdentityService,               │   │ robustness — без изменений семантики   │
│ IdentityRepository (Protocol)  │   └─────────────────┬──────────────────────┘
├────────────────────────────────┤                     │
│ src/vectorx/security/          │   ┌─────────────────▼──────────────────────┐
│ secrets (Fernet), rate_limit   │   │ src/vectorx/storage/postgres/          │
├────────────────────────────────┤   │ models.py, repository.py,              │
│ src/vectorx/environments.py    │   │ identity_repository.py                 │
└────────────────────────────────┘   └─────────────────────────────────────────┘
```

## Правила зависимостей

1. `src/vectorx/` не импортирует FastAPI/SQLAlchemy-зависимый код вне `storage/` и не
   зависит от HTTP. `identity/` и `security/` — чистый домен (stdlib + `cryptography`).
2. Хранилище реализует доменные протоколы: `PostgresIdentityRepository` ←
   `identity.repository.IdentityRepository`; `PostgresExperimentRepository` получает
   необязательный `owner_id`-scope на чтениях и записях.
3. `api/` только склеивает: `AuthContext` из Bearer-токена → `owner_scope` (None для
   admin и режима без auth) → scoped-вызовы репозитория. Никакой бизнес-логики в роутерах.
4. CLI (`vectorx run`) остаётся локальным и unscoped: `owner_id=None`.
5. Миграции — только Alembic. Собственных механизмов миграций в коде нет.

## Мультипользовательская модель данных

- `users`, `sessions`, `password_reset_tokens`, `audit_events` — новые таблицы
  (миграция `b7e3a10f9c24`).
- `experiments.owner_id`, `experiment_batches.owner_id` — nullable FK → `users.id`
  (`ON DELETE SET NULL`). NULL = legacy-строки локального режима; они не переписываются
  и в auth-режиме видны только admin-роли.
- Проверка владения выполняется в репозитории (`_owned`), а не в роутерах: чужой объект
  неотличим от несуществующего (404).

## Режимы auth по окружениям

| `VECTORX_ENV` | `VECTORX_AUTH_REQUIRED` | Поведение API |
|---|---|---|
| `development` (default) | — | Анонимный доступ, owner не ставится |
| `test` | — | Как development |
| `staging`/`production` | — | Bearer обязателен; 401 анониму |
| любое | `true`/`false` | Явный override (тесты, контролируемый rollout) |

## Фоновые задания

Идемпотентные фоновые обновления (шаг 7, реализовано в инкременте 3) —
`docs/stage-1/03-background-jobs.md`: домен `src/vectorx/jobs/`, таблица `jobs` в
PostgreSQL, запуск внешним планировщиком через CLI `vectorx jobs run-due`.
HTTP-эндпоинтов у заданий нет.
