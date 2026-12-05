# VectorX — HTTP API

Базовый адрес локального demo: `http://127.0.0.1:8001`. OpenAPI доступен по `/docs` и `/openapi.json`.

## Общие правила

- JSON request/response; доменные ошибки — 400 с `{"detail":"..."}`.
- Pydantic validation и type mismatch — 422.
- Отсутствующий experiment/batch/run — 404.
- CSV path вне `VECTORX_DATA_ROOT` — 403.
- Тяжёлые операции синхронные; derived OOS/comparison/robustness результаты не сохраняются в БД.

## Аутентификация (этап 1)

Режим задаётся окружением: в `development`/`test` API работает анонимно (локальный
demo), в `staging`/`production` требуется `Authorization: Bearer <token>` — анониму 401.
Явный override — `VECTORX_AUTH_REQUIRED=true|false`.

- `POST /auth/register` — `{email, password}` → 201, пользователь с ролью `user`.
  Дубликат email — 400. Лимит 5/мин по IP (429).
- `POST /auth/login` — `{email, password}` → `{token, token_type: "bearer", user}`.
  Неверные учётные данные — 401. Лимит 10/мин.
- `POST /auth/logout` — отзывает текущую сессию, 204. Требует Bearer.
- `GET /auth/me` — текущий пользователь. Требует Bearer в любом окружении.
- `POST /auth/password-reset/request` — `{email}` → 200 всегда; поле `reset_token`
  присутствует только вне `production` (до появления mailer). Лимит 5/мин.
- `POST /auth/password-reset/confirm` — `{token, new_password}` → 200; недействительный
  или использованный токен — 400. Смена пароля отзывает все сессии.

В auth-режиме чтения и записи экспериментов/батчей ограничены владельцем: чужой объект
неотличим от несуществующего (404), списки содержат только свои объекты. Роль `admin`
видит все объекты, включая legacy-строки без владельца (`owner_id NULL`).

Все чувствительные действия (register/login/logout/password-reset) пишутся в audit log
(таблица `audit_events`) — и успехи, и отказы.

## Experiments

- `POST /experiments` — запустить spec и сохранить эксперимент, 201.
- `POST /experiments/{id}/run` — повторить сохранённый spec как новый experiment, 201.
- `GET /experiments?offset=0&limit=100` — summary list, максимум 100 за страницу.
- `GET /experiments/{id}` — spec, metadata и summary.
- `GET /experiments/{id}/results?offset=0&limit=100` — метрики runs без equity.
- `GET /experiments/{id}/runs/{run_id}` — один run с downsampled equity.
- `GET /experiments/{id}/equity?run_id=0` — одна equity curve.
- `GET /experiments/{id}/analysis?seed=0&confidence=0.95` — gross/net CI, significance и
  risk-adjusted metrics. Требуется `store_trades=true`.
- `GET /experiments/{id}/export?format=json|markdown` — deterministic experiment report.

Monte Carlo YAML/JSON без `type` обратно совместимы и получают `type=monte_carlo`. Historical spec
использует `type=historical_backtest`, секции `data`, `strategy`, `portfolio`, `storage`.

Monte Carlo принимает необязательный верхнеуровневый `horizon_months` (целое число больше 0). Без него
календарные метрики равны `null`. Metrics runs дополнительно содержат `period_start`, `period_end`,
`period_years`, `cagr`, `monthly_return_equivalent`. Summary содержит mean/median/stdev для CAGR и месячного
эквивалента, а summary list — `mean_cagr` и `mean_monthly_return_equivalent`. Старые сохранённые записи без
этих данных также возвращают их как `null`; существующие `total_return`-поля не меняются.

## Batches

- `POST /batches` — сгенерировать sweep, выполнить и атомарно сохранить группу.
- `GET /batches` — список batches и число experiments.
- `GET /batches/{id}` — batch hypothesis/notes и summary входящих experiments.

Batch/sweep принимает `hypothesis`, optional `notes`, `base` и `grid` с dotted keys:

```json
{
  "hypothesis": "MA sensitivity",
  "base": {"type":"historical_backtest"},
  "grid": {"strategy.fast_period":[8,10,12]}
}
```

Пустые grid values и превышение preflight/aggregate limits отклоняются до запуска.

## OOS и comparisons

- `POST /out-of-sample` — historical `base`, train/test диапазоны с timezone. Возвращает два
  scored experiments, comparison, source/slice hashes и `executable_spec=false`.
- `POST /comparisons/expectancy` — `monte_carlo_experiment_id`, `historical_experiment_id`,
  `reference_risk_fraction`. Deltas вычисляются на общей шкале риска.

## Robustness

- `POST /robustness/sensitivity` — тот же `SweepSpec`, но без сохранения batch/experiments.
  Возвращает gross/net expectancy и Sharpe для каждой комбинации.
- `POST /robustness/walk-forward` — `base`, `start`, `end`, `train_window_days`,
  `test_window_days`, `step_days`, `reference_risk_fraction`.
- `GET /experiments/{id}/robustness/block-bootstrap` — параметры:
  - `block_size` — обязательный, помещается в каждый run;
  - `seed>=0`;
  - `0<confidence<1`;
  - `1<=n_resamples<=20000`;
  - `cost_basis=gross_r|net_r`.

Analysis/bootstrap имеют work budget; превышение возвращает 400 до ресэмплинга.

## Catalog (этап 2)

Контур данных: снимки источников с provenance, версионированные условия и правила.
Десятичные значения — строки (ADR-NEXT-04); отсутствующее значение — `null` с
машинной причиной в `reason`, ноль не подставляется. Read model не отдаёт
устаревшие/карантинные данные как актуальные: `status` (`ok | partial | stale |
quarantined`) + `reason` вместо `value`. В auth-режиме снимки и пользовательские
условия изолированы владельцем (чужое = 404).

- `GET /catalog/sources` — реестр источников и admission.
- `POST /catalog/snapshots` — импорт снимка `{source_code, content, description?}`,
  201; идемпотентен по content hash. Доменные ошибки — 400 с `reason`
  (`SOURCE_NOT_ADMITTED`, `ASK_BID_REVERSED`, `DOCUMENT_INCOMPLETE`, …).
- `GET /catalog/snapshots`, `GET /catalog/snapshots/{id}` — список и детали
  (включая `field_values`); 404 для чужого/отсутствующего.
- `POST /catalog/snapshots/{id}/quarantine` — `{reason}`, ручной карантин.
- `GET /catalog/deposit-terms?on_date=`, `GET /catalog/metal-terms?on_date=`,
  `GET /catalog/ofz-terms?on_date=` — текущие версии условий как `DataPoint`.
- `GET /catalog/quotes?price_kind=actual|scenario|reference` — котировки;
  `reference` (учётные цены CBR) никогда не подменяет ask/bid провайдера.
- `GET /catalog/accounts` — счета-заготовки (контур капитала — этап 4).
- `GET /catalog/key-rate` — версионированный ряд ключевой ставки (SRC-007).
- `GET /catalog/tax-rules?kind=&jurisdiction=&on_date=` — правило по дате расчёта;
  `rule: null` + `reason: TAX_UNKNOWN`, если действующей версии нет.
- `POST /catalog/tax-rules`, `POST /catalog/tariff-rules` — новая версия правила
  (старые версии не переписываются).
- `GET /catalog/tariff-rules?subject_kind=&subject_ref=&on_date=`.
- `GET /catalog/calendar/{calendar_id}` — действующий календарь из последних
  ok-снимков; неизвестный день не переносится неявно.

## Compare (этап 3)

Сравнение инструментов и детерминированный рейтинг
(`docs/stage-0/01-rating-policy.md`). Порядок и все числа вычисляет backend по
неокруглённым значениям; frontend только отображает. Каждая строка содержит
полное объяснение: условия, `method_id`/`method_version`, состав расходов,
допущения, риски, provenance (`as_of`/`received_at`/`snapshot_version`) и время
обновления. Строки без обязательных входов не ранжируются и не исчезают молча —
они попадают в блок `insufficient` с машинной причиной.

- `POST /compare` — тело `{amount, start_date, end_date, kinds?,
  inflation_rate?, inflation_kind?, metric?}`. Десятичные значения — строки;
  `inflation_rate` без `inflation_kind` (`actual | forecast`) — 422. Ответ:
  `{request, metric, ranked, insufficient}`; `rank` — 1-based место.
  Номинальная (`net_return`) и реальная (`real_return`) доходности — раздельные
  поля; неизвестная инфляция обнуляет только реальную (`INFLATION_UNKNOWN`),
  неизвестный налог — чистый результат (`TAX_UNKNOWN`). Доменные ошибки — 400
  с `reason` (`INVALID_AMOUNT`, `INVALID_PERIOD`).
- `POST /compare/early-exit` — what-if досрочного выхода (S1.3) по явно
  введённым сценарным входам: `{kind, tax_amount?, fee_amount?, …}`.
  Сценарная цена не является фактической, сделка не исполняется; отсутствующие
  обязательные входы возвращаются как `status: "error"` с
  `FIELD_REQUIRED`/`TAX_UNKNOWN` — нули не подставляются.

## Ограничения доступа

Auth и WebSocket отсутствуют по local research design. Не публикуйте API напрямую в сеть. PostgreSQL
demo bind — `127.0.0.1`; API CSV sandbox не заменяет полноценную внешнюю security-конфигурацию.
