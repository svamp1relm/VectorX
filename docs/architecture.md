# VectorX — текущая архитектура

Этот документ описывает состояние кода после remediation и improvement этапов. Исторические решения
и поэтапные отчёты остаются в исходных roadmap-документах.

## Назначение и границы

VectorX — локальная исследовательская платформа для Monte Carlo и historical backtesting. Она не
отправляет реальные ордера и не подключается к брокерам или биржам. Этап 7 добавляет только
локальный sandbox-контур автоматизации с явными go/no-go границами; production external execution
заблокирован. FastAPI и Vue являются адаптерами над библиотекой, а не источниками предметной логики.

## Основной data flow

```text
YAML / HTTP spec
       │
       ├── MonteCarloExperimentSpec ── derived RNG ── Trade[]
       │
       └── HistoricalBacktestExperimentSpec ── CSV / stored snapshot ── Strategy ── Trade[]
                                                                  │
                                      PortfolioSimulator ─────────┘
                                             │
                                      Metrics / Summary
                                             │
                        ExperimentResult ────┴──── PostgreSQL
                                             │
                                   FastAPI read projections
                                             │
                                           Vue 3
```

Для OOS используется тот же runner на in-memory `MarketData`; отдельного backtest/statistics
конвейера не существует.

## Карта модулей

- `src/vectorx/core/` — immutable Trade/Metrics/Summary, ошибки, derived RNG.
- `src/vectorx/math/` — expectancy и общие R-функции.
- `src/vectorx/simulation/` — Monte Carlo и портфельное sizing/equity.
- `src/vectorx/marketdata/` — CSV snapshots, OHLCV validation, slicing, content hashes.
- `src/vectorx/research/` — продуктовый контур этапа 6: версионированный каталог стратегий,
  явный выбор версии, профили рынков и импорт user-owned OHLCV-снимков; контракт —
  `ResearchRepository`, реализация в `storage/postgres/research_repository.py`.
- `src/vectorx/automation/` — sandbox-контур этапа 7: явная конфигурация выбранной версии,
  backend-generated сигнал по next-open, pre-trade лимиты, идемпотентные команды,
  `BrokerAdapter` protocol и локальный `SandboxBrokerAdapter`; контракт —
  `AutomationRepository`, реализация в `storage/postgres/automation_repository.py`.
- `src/vectorx/identity/` — пользователи, сессии, восстановление доступа, audit (этап 1);
  контракт хранилища — `IdentityRepository`, реализация в `storage/postgres/`.
- `src/vectorx/catalog/` — контур данных (этап 2): версионированные условия инструментов,
  снимки источников с provenance, детерминированная нормализация, статусы качества,
  версионированные налоговые/тарифные правила; контракт — `CatalogRepository`,
  реализация в `storage/postgres/catalog_repository.py`. Decimal-контракт ADR-NEXT-04.
  Пилот сбережений переиспользует этот контур: договорные поля вклада остаются
  versioned, а публикация общих условий — отдельная операция оператора.
- `src/vectorx/accounts/` — ручной учёт капитала: счёт, позиция и append-only
  версии значения. Пилот сбережений записывает фактические вклады здесь:
  `capital_deposit_records` содержит срок и lifecycle один-к-одному к позиции,
  а размещённая сумма остаётся только в `capital_position_versions.quantity`.
- `src/vectorx/savings/` — предметная логика пилота сбережений: сравнение
  рублёвых вкладов на одну сумму, дату открытия и дату доступности. Расчёт
  переиспользует `simple_deposit`/`capitalizing_deposit`, группирует строки по
  дате окончания и не создаёт общего места между разными датами. Учёт открытых
  вкладов и их сроков переиспользует `AccountsService`/`AccountsRepository`.
  Внутренние напоминания об окончании считаются в `Europe/Moscow` через
  `SavingsNotificationService`; задание `savings_notification_eval` выполняет
  внешний планировщик командой `vectorx jobs run-due`. Включение напоминаний,
  создание вклада, исправление срока и продление оценивают владельца сразу,
  чтобы уже попавший в окно вклад не ждал следующего суточного прохода.
- `src/vectorx/calculation/` — расчётный контур (этап 3): контракт результата
  (`ok | unavailable | error` + машинная причина), версионированные методики
  MTH-CORE/DEP/OFZ/MET, сравнение инструментов и детерминированный рейтинг
  (`rating.py`) по `docs/stage-0/01-rating-policy.md`; объяснение каждой строки
  (условия, расходы, допущения, риски, provenance). Только Decimal, без
  FastAPI/SQLAlchemy.
- `src/vectorx/security/` — Fernet-шифрование секретов покоя, sliding-window rate limiter (этап 1).
- `src/vectorx/environments.py` — development/test/staging/production, режим auth
  и закрытый маршрутный профиль пилота сбережений.
- `src/vectorx/strategy/` — Strategy Protocol, MA, Breakout, Buy&Hold, Random Entry.
- `src/vectorx/backtest/` — next-open historical execution.
- `src/vectorx/statistics/` — gross/net metrics, hist, CI, comparisons, risk-adjusted ratios.
- `src/vectorx/experiments/` — Pydantic specs, runner, sweep, OOS, export, versioning.
- `src/vectorx/robustness/` — sensitivity, walk-forward, by-run block bootstrap.
- `src/vectorx/storage/` — Protocol и PostgreSQL реализация с targeted reads.
- `api/` — сборка приложения, Pydantic HTTP-схемы, routers, serialization, data sandbox
  и внешний route-allowlist закрытого пилота.
- `web/src/` — Vue-компоненты, typed fetch client с in-memory bearer-сессией,
  preferences (в закрытом пилоте русский язык по умолчанию, выбор языка/темы
  сохраняется только как локальные настройки) и async analysis composable.

## HTTP-структура

`api/main.py` создаёт приложение, CORS и exception handler. Маршруты разделены:

- `api/routers/experiments.py` — CRUD, runs/equity, analysis, comparison, export;
- `api/routers/batches.py` — batches и sweep;
- `api/routers/robustness.py` — OOS, sensitivity, walk-forward, block bootstrap;
- `api/routers/research.py` — каталог стратегий, market-data snapshots и явный выбор версии;
- `api/routers/automation.py` — sandbox-автоматизация: readiness, конфигурации,
  команды, reconcile/cancel, стоп-кнопки и append-only journal;
- `api/routers/catalog.py` — контур данных этапа 2: owner-scoped снимки, условия,
  котировки, правила, календарь и операторская публикация пилотных вкладов;
- `api/routers/savings.py` — HTTP-контракт пилота сбережений
  `POST /savings-pilot/compare`, `/savings-pilot/deposits*` и
  `/savings-pilot/notifications*`; старый `/compare` не изменяется молча;
- `api/routers/compare.py` — сравнение инструментов этапа 3: `POST /compare`
  (порядок вычисляет backend) и `POST /compare/early-exit` (what-if сценарий).

В закрытом профиле `VECTORX_PILOT_PROFILE=true` тот же процесс отдаёт только
auth, опубликованные пилотные условия и `/savings-pilot/*`; остальные маршруты
возвращают 404. Маршруты пилота требуют роль участника, поэтому admin-сессия не
получает unscoped-чтение чужих вкладов. Оператор identity работает через отдельный host CLI
`vectorx identity`, оператор каталога — через внутренний API-процесс с
`VECTORX_PILOT_PROFILE=false`. Локальный development/test сохраняет полный
исследовательский интерфейс.

`api/data_paths.py` проверяет принадлежность CSV к `VECTORX_DATA_ROOT`; библиотечный CSV API остаётся
generic и не зависит от HTTP.

## PostgreSQL

Сущности: `experiment_batches`, `experiments`, `runs`, `trades`,
`research_market_data_snapshots`, `research_strategy_selections`,
`automation_configs`, `automation_orders`, `automation_events`,
`automation_global_stops`.

Пилот сбережений дополняет контур `capital_accounts` таблицами
`capital_deposit_records` (уникальная связь с позицией, срок, статус и
owner-scoped идемпотентный ключ) и `capital_deposit_record_versions`
(append-only история метаданных). Создание счёта, позиции, первой версии
суммы и метаданных, а также закрытие/продление выполняются одной транзакцией.
Напоминания пилота хранятся в `savings_notifications` с уникальным ключом
`(COALESCE(owner_id, 0), deposit_id, maturity_date)` и сохраняют историю
прочитанного/отключённого события; переключатель участника —
`savings_notification_prefs`.
Закрытие/продление архивирует счёт старого вклада, поэтому закрытая запись
исключается из активной оценки; дата окончания сама по себе не меняет остаток.

- Частые метрики хранятся колонками, остальные данные — JSONB.
- Raw trades создаются только при `storage.store_trades=true`.
- Список и batch detail используют summary-only SELECT и не загружают trades.
- Analysis читает один targeted SELECT: run index, gross R, net R.
- Raw trades вставляются bounded chunks.
- Batch и все его experiments записываются одной транзакцией.
- Automation journal append-only; idempotency enforced by unique
  `(config_id, idempotency_key)`.

## Версии и воспроизводимость

- package version — версия поставляемого продукта (`pyproject.toml`);
- `experiment_version=2` — схема и execution/metrics семантика;
- `analysis_version=2` — statistical/robustness алгоритмы;
- `code_version` — Git HEAD + hash фактических source inputs;
- `data_version` — SHA-256 обработанных CSV bytes (локальный файл или stored snapshot);
- export содержит spec, summary, run results, source/data versions и dependency environment.

Полное окружение прямых и транзитивных зависимостей фиксируется в `uv.lock`.

## Тестовые уровни

- unit: math, simulation, strategies, statistics, robustness;
- integration: эфемерный PostgreSQL, round-trip, query count, bounded inserts;
- migration: upgrade/downgrade и чтение реальных v1 rows после upgrade;
- API: TestClient поверх реального PostgreSQL;
- frontend component: Vitest + Vue Test Utils;
- browser E2E: Playwright против изолированных PostgreSQL/API/Web на отдельных
  портах; `scripts/e2e.sh` прогоняет анонимный local-demo профиль и отдельный
  закрытый auth-профиль с двумя участниками; финальный savings-acceptance
  сценарий повторяет полный путь первого участника и проверяет изоляцию второго.
