# Changelog

Все заметные изменения VectorX документируются здесь. Формат основан на Keep a Changelog.
Версия пакета не зависит от `experiment_version` и `analysis_version`.

## [Unreleased]

### Added

- Этап 1, инкремент 3: идемпотентные фоновые задания (шаг 7, D-111/D-114) — домен
  `src/vectorx/jobs/`, таблица `jobs` (миграция `c3e9d47a2b51`), захват
  `FOR UPDATE SKIP LOCKED`, retry/backoff/failed, requeue зависших; типы
  `audit_retention` (ретенция 12 мес) и `session_cleanup`; CLI `vectorx jobs run-due`
  для внешнего планировщика. Redis/Kafka не добавляются.
- Этап 1, инкремент 2: `scripts/restore-check.sh` — end-to-end проверка восстановления
  БД из резервной копии (scratch-БД, сверка миграций и счётов строк, smoke-сценарий API);
  CI job `restore-check`.
- Проект идемпотентных фоновых обновлений `docs/stage-1/03-background-jobs.md` (D-111):
  таблица `jobs` в PostgreSQL, внешний планировщик через CLI, без Redis/Kafka.
- Внутренний security review этапа 1 `docs/stage-1/04-security-review.md`.
- `docs/stage-2-plan.md` и пакет `docs/stage-2/` (ожидают утверждения пользователем).
- Этап 1, инкремент 1: пользователи, bearer-сессии и восстановление доступа (`/auth/*`),
  PBKDF2-хэширование паролей, SHA-256 digest токенов, audit log чувствительных действий.
- Изоляция данных: `owner_id` у экспериментов и батчей, owner-scope во всех read/write
  операциях API при включённом auth (`VECTORX_ENV=staging|production` или
  `VECTORX_AUTH_REQUIRED=true`); роль `admin` — unscoped. Локальный demo без auth не изменился.
- Fernet-шифрование секретов покоя (`VECTORX_SECRET_KEY`) и sliding-window rate limiting `/auth/*`.
- Alembic-миграция `b7e3a10f9c24`: `users`, `sessions`, `password_reset_tokens`,
  `audit_events`, `owner_id` у `experiments`/`experiment_batches`.
- `scripts/backup.sh` — резервное копирование PostgreSQL с ротацией.
- `docs/stage-1-plan.md` и пакет `docs/stage-1/`.

### Changed

- Отзыв всех сессий при смене пароля вынесен в явный метод контракта
  `IdentityRepository.revoke_all_user_sessions` и вызывается из
  `IdentityService.confirm_password_reset` (F-1 security review); поведение БД не изменилось.
- CAGR и геометрический месячный эквивалент для historical с фактическим scored-периодом.
- Необязательный `horizon_months` для календарных метрик Monte Carlo; без горизонта они остаются `null`.
- Отображение итоговой доходности вместе с периодом в RU/EN-интерфейсе и поддержка старых результатов.
- Календарь и выбор времени с ручным вводом для OOS/walk-forward, с преобразованием локального времени в UTC.

## [0.2.0] — 2026-11-20

### Added

- Robustness Workbench: parameter sensitivity, walk-forward и block bootstrap через FastAPI и Vue.
- Gross/net R-метрики после комиссий и slippage; `experiment_version=2`, `analysis_version=2`.
- Alembic-миграция `f4b8d2c61a90` с net-полями и поддержкой empty historical runs.
- In-memory OOS с indicator warm-up, source/slice content hashes и run-level provenance.
- Source hash, dependency metadata и полный `uv.lock`.
- Summary-only PostgreSQL projections, pagination, bounded trade inserts и атомарные batches.
- Frontend error/stale-state handling, discriminated unions, keyboard/accessibility и responsive layouts.
- Подробные remediation и improvement планы в `docs/`.

### Changed

- Historical signals исполняются по open следующей свечи вместо close текущей.
- Версия пакета обновлена до `0.2.0`; численные изменения явно отделены от версии пакета.

### Fixed

- Preflight resource guards для sweep, walk-forward, Monte Carlo и bootstrap.
- Строгая валидация NaN/Infinity, OHLCV, CSV, seed и timezone-aware datetime.
- Empty historical runs возвращают валидный результат вместо ошибки.
- Block bootstrap больше не создаёт блоки между независимыми runs.
- Batch creation атомарен и не оставляет частичных записей при ошибке.

### Security

- PostgreSQL публикуется только на `127.0.0.1`.
- API читает CSV только внутри `VECTORX_DATA_ROOT`, включая защиту от `..` и symlink escape.
- Локальные demo health-check и API-запросы обходят внешний proxy.
