# Этап 6 — реестр решений и статусов

Основание: `docs/stage-6-plan.md` версии 0.1.0. Этап начат по явному решению
пользователя; шаги выполняются подряд, каждый инкремент проходит проверки из
`AGENTS.md`.

## Решения

| ID | Решение | Дата |
|---|---|---|
| D-601 | Этап 6 начат по явному решению пользователя 2026-12-15 («приступай к стейдж шесть»). Этап 5 находится в `review`: все шаги 1–7 реализованы; приёмка пользователем ожидается и не блокирует старт по решению владельца. | 2026-12-15 |
| D-602 | Доменный модуль этапа — `src/vectorx/research/`; PostgreSQL-модель — `storage/postgres/research_models.py` + `research_repository.py`, HTTP — `api/routers/research.py`. Имя выбрано, чтобы не смешивать продуктовый каталог стратегий с существующим execution-контуром `strategy/`. | 2026-12-15 |
| D-603 | Рыночные данные v1 — только явный импорт проверенного CSV-снимка (`source_code` `SRC-010` или `SRC-011`). Production-адаптеры, сетевой доступ и live-данные не добавляются; provenance включает source code, рынок, календарь, `as_of`, content hash. | 2026-12-15 |
| D-604 | Каталог стратегий — версионированный код-уровень v1 для четырёх существующих реализаций (`moving_average_crossover`, `buy_and_hold`, `random_entry`, `breakout`), а не параллельный execution-модуль. Спецификации получают явное `strategy.version`, исполнение остаётся в `strategy/` и `backtest/engine.py`. | 2026-12-15 |
| D-605 | Выбор версии стратегии — отдельная append-only запись `research_strategy_selections` с обязательным подтверждением. Запись всегда возвращает `automation_authorized=false` и не является согласием C-005. | 2026-12-15 |
| D-606 | Historical runner не получает прямой доступ к БД. API проверяет владение snapshot и передаёт уже нормализованный `MarketData` + content hash в `run_experiment`; CSV-режим и CLI остаются обратно совместимыми. | 2026-12-15 |
| D-607 | Спецификации стратегий получили явное `version=1`; каталог v1 описывает четыре существующие реализации и валидируется до запуска. Нового execution-модуля нет. | 2026-12-15 |
| D-608 | `equities` и `crypto` v1 — только явный импорт снимков: `SRC-010`/`SRC-011`, calendar id (`MOEX`/`user-managed`/`24x7`), `as_of`; crypto помечен `experimental`. Production admission и реальные календари остаются Q-601/Q-602. | 2026-12-15 |
| D-609 | Продуктовый UI — `ResearchWorkspace.vue`: импорт снимка, выбор стратегии/версии, historical/Monte Carlo формы, предупреждение «не прогноз», явный выбор версии без авторизации автоматизации. Frontend не вычисляет статистику. | 2026-12-15 |
| D-610 | OOS, sensitivity, batch/sweep и walk-forward принимают preloaded `MarketData`; повторный запуск эксперимента использует сохранённый `snapshot_id` и тот же content hash. | 2026-12-15 |
| D-611 | Experiment detail и OOS-ответ дополнены provenance (`data_version`, `source_data_version`, `data_start`); export уже содержит spec, версии и зависимости. Изменение additive, regression fixtures сохранены. | 2026-12-15 |
| D-612 | Этап 6 переведён в `review`: все шаги реализованы; полные проверки и browser E2E зелёные. Пользовательская приёмка ожидается. | 2026-12-15 |
| D-613 | Пользователь принял этап 6 целиком («Я все принимаю») 2026-12-15; шаги 1–7 переведены в `approved`. | 2026-12-15 |

## Открытые вопросы

| ID | Вопрос | Статус |
|---|---|---|
| Q-601 | Admission production-источников рыночных данных для акций и криптовалют. | `open` — v1 ограничен явным импортом проверенного снимка |
| Q-602 | Реальные торговые календари и корпоративные действия. | `open` — v1 хранит явно указанный calendar id, нормализация календаря не выполняется |

## Статусы шагов

| Шаг | Результат | Статус |
|---|---|---|
| 1 | Версионированные рыночные снимки и адаптер — `src/vectorx/research/`, миграция `f3d8a7b2c610`, `/research/market-data*` | `approved` |
| 2 | Каталог версий стратегий — `research/catalog.py`, `/research/strategies`, `strategy.version` | `approved` |
| 3 | Рынки и явный выбор версии — `/research/markets`, `research_strategy_selections`, `/research/strategy-selections*` | `approved` |
| 4 | Продуктовый запуск исследований — `ResearchWorkspace.vue`, `data.source=snapshot`, historical/Monte Carlo API | `approved` |
| 5 | Единый контур robustness на снимках — preloaded `MarketData` в OOS/sensitivity/sweep/walk-forward | `approved` |
| 6 | Provenance, экспорт и выбор версии — `data_version`/source hash в detail и OOS, append-only selection | `approved` |
| 7 | Проверки и приёмка — backend/API/component/E2E тесты и документация | `approved` |

`pending` — шаг не начат.
`review` — самопроверка исполнителя с зелёными проверками (`pytest`, `ruff`, `npm test/build`, E2E при изменении workflow).
`approved` появляется только после проверки пользователя.

## UX-приёмка (шаг 7)

Основание: сценарии S4.1–S4.4 и прототипы UX-S4-01…04. Покрытие:
`tests/research/`, `tests/api/test_research.py`,
`web/src/components/ResearchWorkspace.test.ts`, существующие experiment/robustness
тесты и `web/e2e/research.spec.ts`.

- **UX-S4-01 (создание исследования)**: явный тип Historical/Monte Carlo, стратегия и
  версия, снимок данных, параметры, издержки и seed; предупреждение «backtest/MC —
  модель на заданных данных, не прогноз или обещание» показывается до запуска.
  Проверено component/E2E.
- **UX-S4-02 (результат и сравнение)**: существующий ExperimentDetail показывает
  total return/CAGR/drawdown/trades, gross/net, equity/histogram/runs и export;
  empty run — 0 сделок, return 0, trade-derived метрики `null` с пояснением.
  Автоматического выбора «лучшей» стратегии нет.
- **UX-S4-03 (OOS и robustness)**: OOS/sensitivity/walk-forward/block bootstrap
  остаются backend-вычислениями; OOS дополнительно показывает source data hash и
  начало загруженных данных; ограничения автоматического выбора параметров сохранены.
- **UX-S4-04 (выбор версии)**: каталог версий с логикой/параметрами/ограничениями/
  рынками/издержками/рисками; выбор требует подтверждения именно версии, сохраняется
  append-only и возвращает `automation_authorized=false`. Это не согласие C-005.

## Проверки

| Проверка | Результат |
|---|---|
| `uv run pytest` | 728 passed, 3 skipped |
| `uv run ruff check .` | passed |
| `cd web && npm test` | 107 tests passed |
| `cd web && npm run build` | passed |
| `cd web && npm audit --omit=dev` | 0 vulnerabilities |
| `alembic upgrade head` | passed (локальный PostgreSQL, migration `f3d8a7b2c610`) |
| `docker compose config` | passed |
| `cd web && npx playwright install chromium` | passed |
| `./scripts/e2e.sh` | 12/12 Playwright tests passed |
