# Этап 1 — проект идемпотентных фоновых обновлений (шаг 7)

**Статус:** `implemented` (утверждён пользователем 2026-12-05; реализация в инкременте 3)

## Назначение и рамки

Закрывает шаг 7 `docs/stage-1-plan.md`: спроектировать идемпотентные фоновые
обновления без добавления Redis/Kafka/job queue по умолчанию (правило 3 плана).
Первые потребители — ретенция audit-событий (12 месяцев, см.
`docs/stage-1/02-security-model.md`) и очистка истёкших сессий/reset-токенов;
в этапе 2 на том же механизме проектируются обновления данных источников.

## Модель запуска

1. **Планировщик внешний**: cron или systemd timer вызывает CLI
   `vectorx jobs run-due`. Внутри API-процесса планировщика нет: uvicorn может
   работать с несколькими воркерами, и in-process scheduler дал бы двойные запуски.
2. **Хранилище заданий — PostgreSQL** (Q-104 → D-111). Таблица `jobs` создаётся
   отдельной Alembic-ревизией; собственный механизм миграций не вводится (D-107).
3. **Один экземпляр выполнения**: конкурентные `run-due` безопасны — захват задания
   атомарен (`FOR UPDATE SKIP LOCKED`), двойное выполнение исключено на уровне БД.

## Таблица `jobs`

| Поле | Назначение |
|---|---|
| `id` | суррогатный ключ |
| `job_type` | тип из реестра в коде (напр. `audit_retention`) |
| `payload` | параметры задания (jsonb) |
| `idempotency_key` | натуральный ключ идемпотентности, UNIQUE |
| `status` | `pending` → `running` → `done`/`failed` |
| `attempts`, `max_attempts` | счётчик и предел попыток |
| `scheduled_at` | момент, с которого задание доступно к выполнению |
| `started_at`, `finished_at` | фактические времена выполнения |
| `last_error` | техническая причина последнего отказа (без секретов) |
| `result` | сводка результата (напр. количество затронутых строк, jsonb) |
| `created_at` | время постановки |

Индекс для выборки due: `(status, scheduled_at)` частичный по `status = 'pending'`.

## Идемпотентность

1. **Постановка**: `idempotency_key = <job_type>:<натуральный ключ>` — например
   `audit_retention:2026-12-05` (суточная ретенция), `data_refresh:<source>:<date>`
   (этап 2). Повторная постановка — `INSERT ... ON CONFLICT (idempotency_key) DO
   NOTHING`; дубликат не создаёт второго выполнения.
2. **Выполнение**: обработчики пишутся идемпотентными (`DELETE WHERE created_at <
   cutoff` повторный запуск удаляет 0 строк; refresh пишет через upsert по
   натуральному ключу снимка).
3. **Захват**: одна транзакция —

   ```sql
   UPDATE jobs SET status = 'running', started_at = now()
   WHERE id IN (
     SELECT id FROM jobs
     WHERE status = 'pending' AND scheduled_at <= now()
     ORDER BY scheduled_at
     FOR UPDATE SKIP LOCKED
     LIMIT :limit
   ) RETURNING *;
   ```

## Отказоустойчивость

- Ошибка обработчика → `status = 'pending'`, `scheduled_at = now() + backoff`
  (экспоненциальный, база 1 мин), `attempts += 1`, `last_error` — техническая причина.
- `attempts >= max_attempts` → `failed`: задание не теряется и не выполняется
  автоматически дальше; разбор вручную (перепостановка с новым ключом).
- Зависший `running` (процесс убит): задание возвращается в `pending`, если
  `started_at` старше таймаута типа задания из реестра.

## Реестр типов (этап 1)

| `job_type` | Действие | Расписание | `max_attempts` |
|---|---|---|---|
| `audit_retention` | Удаляет `audit_events` старше 12 месяцев | ежесуточно | 3 |
| `session_cleanup` | Удаляет истёкшие `sessions` и `password_reset_tokens` | ежечасно | 3 |

Этап 4 (S2.4) добавляет `connection_sync`: ежечасная синхронизация
read-only подключений счетов (`max_attempts` = 3). Тип регистрируется только
когда настроен `VECTORX_SECRET_KEY` (без него токены не расшифровать);
отозванные подключения никогда не синхронизируются, повторная синхронизация
идемпотентна.

Этап 5 (S3.2) добавляет `balance_eval`: ежесуточный пересчёт отклонений по
всем активным конфигурациям целевого баланса (`max_attempts` = 3). Сигналы
создаются только на снимке `ok`; дедупликация по `(config, версия, класс,
as_of)` + `revision` делает повторный запуск no-op.

Постановка новых периодических заданий — тем же механизмом: после успешного
выполнения обработчик ставит следующий экземпляр с ключом следующего периода
(`INSERT ON CONFLICT DO NOTHING` — повторный запуск не создаёт дубликат).

## Размещение (library-first)

- Домен: `src/vectorx/jobs/` — реестр типов, обработчики, `JobRunner`,
  `JobRepository` (Protocol). Без FastAPI/SQLAlchemy-импортов (правило 1
  `01-architecture.md`).
- Адаптер: `src/vectorx/storage/postgres/job_repository.py` + Alembic-ревизия.
- HTTP: не добавляется — задания не вызываются из API на этапе 1.
- CLI: сабкоманда `vectorx jobs run-due [--limit N]` рядом с существующим
  `vectorx run` (`src/vectorx/cli.py`); требует `VECTORX_DATABASE_URL`, как `run`.

## Наблюдаемость

- Каждое выполнение фиксируется в самой строке задания: `started_at`,
  `finished_at`, `result` (затронутые строки), `last_error`.
- Логи CLI — stdout (journald/cron mail); alerting по `failed`-заданиям — открытая
  работа шага 6 вместе с метриками.

## Критерии проверки после реализации

- Двойная постановка одного ключа → одна строка в `jobs`.
- Повторный `run-due` без новых due-заданий → ноль изменений состояния.
- Конкурентные два `run-due` → каждое задание выполнено ровно один раз.
- Отказ обработчика → отложенный retry; исчерпание попыток → `failed`.
- Критерий приёмки этапа «повторный запуск фонового обновления не создаёт
  некорректных последствий» подтверждается перечисленными тестами на эфемерном
  PostgreSQL (`tests/conftest.py`).

## Реализация (инкремент 3)

- Домен: `src/vectorx/jobs/` — `models.py` (Job/PeriodicJobSpec/RunDueSummary),
  `repository.py` (протокол), `runner.py` (claim/retry/backoff/stuck-requeue),
  `handlers.py` (`audit_retention` — ретенция 12 мес, `session_cleanup`).
- Адаптер: `src/vectorx/storage/postgres/job_repository.py` + `JobRow`; миграция
  `c3e9d47a2b51` (таблица `jobs`, уникальный `idempotency_key`, частичный индекс
  `ix_jobs_pending_due`).
- CLI: `vectorx jobs run-due [--limit N]` (`src/vectorx/cli.py`).
- Тесты: `tests/jobs/test_runner.py` (unit), `tests/storage/test_job_repository.py`
  (SKIP LOCKED, ретенция, end-to-end), `tests/test_cli.py` (CLI + идемпотентность
  повторного запуска). Живой прогон 2026-12-05 на локальном стеке: первый запуск —
  2 задания done, повторный — `claimed: 0`, изменений нет.
