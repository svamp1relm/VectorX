# Changelog

Все заметные изменения VectorX документируются здесь. Формат основан на Keep a Changelog.
Версия пакета не зависит от `experiment_version` и `analysis_version`.

## [Unreleased]

### Added

- Этап 3, инкремент 2 (шаги 5–8): сравнение инструментов и прозрачный рейтинг.
  `ComparisonService` читает контур данных этапа 2 и считает сопоставимые
  доходности для одного запроса (сумма, горизонт, RUB, налоговый режим);
  номинальная и реальная доходности — раздельные поля, `inflation_kind`
  actual/forecast, гарантированные параметры отделены от расчётных.
  Детерминированный рейтинг `calculation/rating.py` по `01-rating-policy.md`:
  сортировка по неокруглённым значениям, опубликованные правила равенства,
  блок `insufficient` вместо молчаливого исключения; поля оплаты в контракте
  отсутствуют структурно. Каждая строка несёт полное объяснение: условия,
  методика/версия, состав расходов, допущения, риски, provenance и время
  обновления. HTTP `POST /compare` и what-if `POST /compare/early-exit` (S1.3);
  UI «Сравнение инструментов» с блоком досрочного выхода, `—` вместо null с
  машинной причиной. Протокол проверки: `docs/stage-3/01-verification.md`.
- Этап 3, инкремент 1: расчётный контур (`src/vectorx/calculation/`, шаги 1–4) —
  контракт результата `CalculationResult` со статусами `ok | unavailable | error`
  и машинными причинами, MTH-CORE-001 (базовые функции процентов/НКД/реальной
  доходности), методики MTH-DEP-001/002/003 (вклады: простые, капитализация с
  порядком событий, досрочное расторжение с остатком страхового лимита),
  MTH-OFZ-001/002 (удержание до погашения с YTM бисекцией, досрочная продажа),
  MTH-MET-001 (round-trip цифровых металлов). Golden-runner
  `tests/calculation/test_golden_cases.py` исполняет `docs/stage-0/04-golden-cases.json`:
  15 кейсов зелёные, 3 кейса research kernel (MTH-RES-001) сознательно пропущены.
- Этап 2: контур данных и справочник инструментов (`src/vectorx/catalog/`) —
  нормализованные версионированные модели (банки, брокеры, вклады, ОФЗ + события
  выпуска, цифровые металлы, инструменты, счета-заготовки, котировки, налоговые и
  тарифные правила), снимки источников с provenance (`data_sources`,
  `source_documents`, `snapshots`, `field_values`), идемпотентность по content
  hash и детерминированное чтение. Decimal-контракт ADR-NEXT-04: деньги
  `numeric(38,8)`, ставки `numeric(38,18)`, binary float в контуре не используется.
- Адаптеры источников (import-only, без сетевого доступа): пользовательский снимок
  SRC-010 (также проверенный ручной ввод SRC-001/003/005 с обязательными
  URL/датой/версией документа), ключевая ставка CBR SRC-007, учётные цены CBR
  SRC-004 (только `price_kind=reference`, никогда не ask/bid). SRC-002 (MOEX) —
  зарегистрированный gap, импорт отклоняется `SOURCE_NOT_ADMITTED`.
- Нормализация снимков: обязательная валюта у денег (`INCOMPARABLE_FLOWS`),
  календарь из подтверждённого снимка без неявных переносов, машинные статусы
  пропусков/дубликатов (`FIELD_REQUIRED`, `DUPLICATE_VALUE`,
  `CONTRADICTORY_VALUES`), исправления новым снимком без перезаписи истории.
- Контроль качества: статусы `ok | partial | stale | quarantined` с машинной
  причиной, freshness thresholds из admission, карантин (диапазоны, переставленный
  ask/bid, противоречия) — read model не отдаёт ошибочные/устаревшие данные как
  актуальные (статус + причина вместо значения).
- Версионированные `tax_rules`/`tariff_rules` с юрисдикцией и датой действия;
  выбор правила по дате расчёта, старые версии не переписываются.
- HTTP `/catalog/*`: owner-scoped импорт и чтение снимков, условия, котировки,
  счета, ключевая ставка, правила, календарь; доменные ошибки — 400 с машинным
  `reason`, отсутствующие сущности — 404. TypeScript-типы и клиент в `web/src`.
- Alembic-миграция `e8b2f14c7a09`: таблицы контура данных + сид реестра
  источников из `docs/stage-0/05-sources.md`.
- `docs/stage-2/01-data-model.md`, `docs/stage-2/02-source-admission.md`;
  план этапа 2 утверждён (D-201).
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
