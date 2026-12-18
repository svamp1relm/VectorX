# VectorX

[![CI](https://github.com/svamp1relm/VectorX/actions/workflows/ci.yml/badge.svg)](https://github.com/svamp1relm/VectorX/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
[![Release](https://img.shields.io/github/v/release/svamp1relm/VectorX)](https://github.com/svamp1relm/VectorX/releases)

Исследовательская платформа для анализа торговых стратегий. Monte Carlo модели и
исторический бэктест (CSV + стратегии) сходятся в один контракт `Trade[]` →
`PortfolioSimulator` → статистика. Не торговый бот — нет live-ордеров, MEXC, CCXT.

Проект прошёл MVP и два этапа Post-MVP; текущий уровень — **"VectorX Research
Platform v1"**. Что уже реализовано:

- Monte Carlo эксперименты (вероятностная модель, N runs) и исторический бэктест
  (MA Crossover / Breakout / Buy&Hold / Random-entry на CSV OHLCV). Сигналы свечи `t`
  исполняются по open `t+1`, без same-close look-ahead. Возможен валидный результат без сделок.
- Статистика: bootstrap confidence intervals, significance tests, Sharpe/Sortino/Calmar.
  Gross R и net R после комиссий/slippage разделены; текущие версии — `experiment_version=2`,
  `analysis_version=2`.
- Out-of-sample валидация (train/test split) с indicator warm-up, in-memory срезами и
  parameter sweep батчами под общей гипотезой.
- Robustness testing (parameter sensitivity, walk-forward, block bootstrap) — из Python,
  через API и действие **«Проверить надёжность»** в открытом исследовании. Для block bootstrap
  эксперимент должен быть сохранён с `storage.store_trades=true`.
- Продуктовый контур исследований (этап 6): версионированные user-owned OHLCV-снимки,
  каталог версий стратегий и явный выбор версии без торговых полномочий.
- Sandbox-автоматизация (этап 7): локальный adapter без внешних API и реальных ордеров,
  идемпотентные команды, pre-trade лимиты, personal/global stop и append-only журнал.
- Воспроизводимый экспорт эксперимента (JSON/Markdown) с полным provenance
  (code_version, data_version, experiment_version, analysis_version, seed).
- Dashboard (Vue 3): понятный стартовый экран, обзор результатов и ключевых метрик, встроенный
  RU/EN-справочник, equity/histogram графики, batches, контекстные out-of-sample и robustness
  проверки из открытого исследования, сравнение Monte Carlo vs historical, тёмная/светлая тема.

Актуальное устройство и использование:

- [Архитектура](architecture.md) — модули, routers, БД и тестовые уровни.
- [Исследовательская модель](research-model.md) — execution, R, gross/net, OOS и bootstrap.
- [HTTP API](api.md) — HTTP-контракты и ошибки.
- [Руководство по данным](data-guide.md) — CSV, time ranges и data sandbox.
- [Runbook закрытого пилота сбережений](savings-pilot/02-closed-pilot-runbook.md) —
  HTTPS-origin, доступы, резервные копии и откат.
- [Отчёт сквозной приёмки пилота сбережений](savings-pilot/03-acceptance-report.md) —
  проверенный сценарий, результаты и открытые вопросы до допуска участников.
- [Accessibility checklist](accessibility-checklist.md) — keyboard/charts/responsive checks.

Актуальная последовательность развития продукта:

- [Продуктовая дорожная карта](product-roadmap.md) — состав и критерии этапов 0–9.
- [Этап 0](stage-0-plan.md) — последовательная подготовка сценариев, методик, данных и UX;
  [текущий статус](stage-0/README.md).
- [Материалы этапа 0](stage-0/README.md) — статусы шагов, объём, роли и реестр решений.
- [Этапы 1–9](plans/sequential-development-plan.md) — последовательная поставка production-функций.

Планы и зафиксированные архитектурные решения находятся в каталоге [plans/](plans/):

- [MVP](plans/mvp-plan.md) — Monte Carlo, Postgres, API, dashboard.
- [Post-MVP](plans/post-mvp-roadmap.md) — исторические данные, стратегии, backtest engine.
- [Research Platform](plans/research-platform-roadmap.md) — raw trades, батчи, statistical toolkit,
  out-of-sample, robustness, экспорт.
- [Code Review Remediation](plans/code-review-remediation-plan.md) — исправления resource safety,
  execution, метрик, хранения, OOS, UI и security.
- [Project Improvement](plans/project-improvement-plan.md) — улучшения архитектуры, тестирования и поставки.
- [GitHub Repository Improvement](plans/github-repository-improvement-plan.md) — CI, релизы и оформление репозитория.
- [Residual Plan](plans/residual-plan.md) — оставшиеся задачи после выполненных этапов.
- [Periodic Returns](plans/periodic-returns-plan.md) — план отображения доходности за понятный период.
- [UX Simplification](plans/ux-simplification-plan.md) — упрощение продукта и встроенные пояснения.

## Что не входит

MEXC, CCXT, live trading, реальные ордера, WebSocket, Redis, Kafka, Kubernetes, ML,
аутентификация, job queue, TimescaleDB, Nuxt, pandas как ядро, short-позиции,
multiprocessing, автоматический выбор "лучших" параметров по robustness/OOS. Полный
список — в разделах Anti-scope документов выше.

## Разработка

Все команды ниже выполняются из корня репозитория.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[postgres,api,dev]"
```

Для полностью зафиксированного исследовательского окружения используйте `uv.lock`:

```bash
uv sync --all-extras
```

Требуются Python 3.12+, Node.js с npm и Docker с Docker Compose.

### Быстрый запуск (демо)

```bash
source .venv/bin/activate
# Нужно только если вы ранее вручную задавали переменные VectorX в этом терминале:
unset VECTORX_POSTGRES_PORT VECTORX_DATABASE_URL VECTORX_API_PORT VECTORX_WEB_PORT
unset VECTORX_CORS_ORIGINS VITE_API_BASE VECTORX_API_BASE

./scripts/demo-up.sh
./scripts/seed_demo.sh
```

Первая команда поднимает Postgres (docker compose), накатывает миграции, запускает API
и web в фоне; вторая наполняет интерфейс демонстрационными данными для всех вкладок
и загружает изолированный синтетический каталог вкладов пилота сбережений.
По умолчанию используются порты, которые не конфликтуют с типичными локальными сервисами:

- PostgreSQL — `localhost:55432` (внутри контейнера — `5432`);
- API — `http://127.0.0.1:8001`;
- Web — `http://127.0.0.1:5173`.

Если в активированном окружении заданы `http_proxy`/`https_proxy`, скрипты автоматически
добавляют `localhost`, `127.0.0.1` и `::1` в `NO_PROXY`/`no_proxy`, чтобы локальные
health-check и API-запросы не проходили через внешний proxy. Остальные proxy-настройки
сохраняются.

PostgreSQL публикуется только на `127.0.0.1`. API читает CSV только внутри
`VECTORX_DATA_ROOT` (по умолчанию `configs/experiments/data`); пути с `..`, абсолютные пути
и symlinks за его пределами отклоняются. Платформа рассчитана на локальный запуск без auth;
для внешнего доступа требуется отдельная security-конфигурация.

Логи фоновых процессов — `.demo/api.log`, `.demo/web.log`. Остановить:

```bash
./scripts/demo-down.sh
```

Данные Postgres (docker volume) между показами сохраняются — `demo-down.sh` не удаляет volume.

Если порт 55432 (или 8001) уже занят другим процессом на вашей машине, скрипт честно
упадёт с ошибкой вместо того, чтобы тихо подключиться не туда. Переопределите порт и
перезапустите:

```bash
export VECTORX_POSTGRES_PORT=56432
export VECTORX_DATABASE_URL="postgresql+psycopg://vectorx:vectorx@localhost:${VECTORX_POSTGRES_PORT}/vectorx"
# при конфликте на 8001 — например, export VECTORX_API_PORT=8002
# при конфликте на 5173 — export VECTORX_WEB_PORT=5183 (порт также попадёт в CORS)
./scripts/demo-up.sh
./scripts/seed_demo.sh
```

См. также `.env.example` (`cp .env.example .env` + `export $(cat .env | xargs)`, либо
вручную).

### Запуск вручную, по шагам

Для демо быстрее использовать скрипты выше. Шаги ниже — то же самое руками, по отдельности
(полезно для отладки конкретной части стека).

1. Запустите PostgreSQL:

   ```bash
   docker compose up -d postgres
   ```

2. Укажите адрес базы данных. Для выбранной выше конфигурации Docker:

   ```bash
   export VECTORX_POSTGRES_PORT=55432
   export VECTORX_DATABASE_URL="postgresql+psycopg://vectorx:vectorx@localhost:55432/vectorx"
   ```

3. Примените миграции:

   ```bash
   alembic upgrade head
   ```

4. При необходимости создайте эксперимент через CLI. Например:

   ```bash
   vectorx run configs/experiments/btc_1h.yaml
   vectorx run configs/experiments/expectancy_test.yaml
   ```

   Исторический эксперимент создаётся одним детерминированным прогоном,
   а Monte Carlo-эксперимент — из указанных в YAML `runs`.

5. Запустите API с тем же `VECTORX_DATABASE_URL`:

   ```bash
   source .venv/bin/activate
   export VECTORX_DATABASE_URL="postgresql+psycopg://vectorx:vectorx@localhost:55432/vectorx"
   uvicorn api.main:app --reload --port 8001
   ```

   API будет доступен по адресу `http://127.0.0.1:8001`. Сервер работает в foreground
   и занимает текущий терминал; для его остановки нажмите `Ctrl+C`.

6. Не останавливая API, в другом терминале запустите интерфейс:

   ```bash
   cd web
   npm ci
   npm run dev
   ```

   Интерфейс будет доступен по адресу `http://127.0.0.1:5173` и по умолчанию обратится
   к API на порту `8001`.

7. В интерфейсе откройте эксперимент. В разделе **Сравнение математического
   ожидания** выберите эксперимент противоположного типа, при необходимости
   измените опорную долю риска и нажмите **Сравнить**. Для сравнения нужны
   хотя бы один Monte Carlo- и один исторический эксперимент.

### Проверка

```bash
pytest
ruff check .
cd web
npm test
npm run build
```

Browser E2E на отдельном Docker project и отдельных портах:

```bash
cd web
npx playwright install chromium
cd ..
./scripts/e2e.sh
```

Скрипт сам поднимает изолированный PostgreSQL/API/Web, выполняет 14 сценариев
и удаляет ephemeral volume E2E-стека.

## Сообщество

- Лицензия: [MIT](../LICENSE).
- Изменения по релизам: [CHANGELOG.md](../CHANGELOG.md).
- Как внести вклад: [CONTRIBUTING.md](../CONTRIBUTING.md).
- Сообщения об уязвимостях: [SECURITY.md](../SECURITY.md).
- Правила участия: [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md).
