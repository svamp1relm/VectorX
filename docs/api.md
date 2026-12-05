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

## Accounts (этап 4)

Контур учёта капитала: ручной ввод счетов и позиций (S2.1) с версионированной
историей значений. Десятичные значения — строки (ADR-NEXT-04); неизвестная цена
— `null`, ноль не подставляется. Исправление значения создаёт новую версию
(`version`/`supersedes_id`), история не переписывается. В auth-режиме счета
изолированы владельцем (чужое = 404).

- `POST /accounts` — `{organization?, kind, name, currency, note?,
  allow_duplicate?}`, 201. Дубликат по идентичности — 400 `DUPLICATE_VALUE`,
  если не передан `allow_duplicate: true`.
- `GET /accounts?include_archived=` — список счетов владельца.
- `GET /accounts/{id}` — карточка счёта; 404 для чужого/отсутствующего.
- `POST /accounts/{id}/archive` — `{confirm}`; без `confirm: true` — 400
  `CONFIRMATION_REQUIRED`. Архивный счёт не принимает новые позиции и
  корректировки (400 `ACCOUNT_ARCHIVED`), запись и история сохраняются.
- `POST /accounts/{id}/positions` — `{asset_kind, asset_ref, unit, quantity,
  price?, price_currency?, price_as_of?, status?, note?}`, 201. `price` без
  валюты/даты (и наоборот) — 400 `FIELD_REQUIRED`; дубликат позиции — 400
  `DUPLICATE_VALUE` (изменение — только корректировкой).
- `GET /accounts/{id}/positions` — позиции с текущей версией значения.
- `POST /positions/{id}/corrections` — `{quantity, price?, price_currency?,
  price_as_of?, note?}`, 201: новая версия поверх текущей.
- `GET /positions/{id}/history` — все версии значения, новые первыми.
- `POST /accounts/imports` — `{account_id, filename, content, mapping?}`, 201:
  разбор CSV (разделитель определяется автоматически, маппинг колонок
  `канон=колонка файла`) в предпросмотр без применения; идемпотентен по
  `(владелец, счёт, content hash)` — повторная загрузка возвращает ту же сессию.
- `GET /accounts/imports/{id}` — сессия и строки (статусы `valid | error |
  duplicate | imported`, машинная причина, значения); 404 для чужого.
- `POST /accounts/imports/{id}/confirm` — `{mode}`; `all` требует ноль строк с
  ошибками (иначе 400 `IMPORT_HAS_ERRORS`), `valid_only` применяет валидное
  подмножество. Дубликаты пропускаются и попадают в отчёт, автоматически не
  объединяются. Повторный confirm возвращает сохранённый отчёт без побочных
  эффектов. Импортированные версии позиций несут `import_id` (provenance).
- `POST /accounts/fx-rates` — `{base_currency, quote_currency, rate, as_of}`,
  201: подтверждённый курс конвертации (S2.1). Одинаковые валюты — 400
  `INVALID_CURRENCY`, неположительный курс — 400 `INVALID_AMOUNT`.
- `GET /accounts/fx-rates` — курсы владельца.
- `GET /accounts/{id}/valuation?target_currency=&on_date=` — оценка позиций в
  валюте оценки: только подтверждённые цены и курсы с `as_of <= on_date`
  (будущий курс для прошлой даты не используется). Позиция без цены/курса,
  черновик или неподдерживаемый актив исключаются из суммы со статусом
  `price_unknown | fx_unknown | draft_excluded | unsupported`; `total` при
  этом не null только по оценённым позициям и `complete: false`.
- `GET /accounts/{id}/valuation-history?dates=YYYY-MM-DD,...&target_currency=` —
  история записанной стоимости: для каждой даты оценивается последняя версия,
  записанная до конца этого дня; будущие записи в прошлое не попадают. Даты
  сортируются и дедуплицируются; битая дата — 400 `INVALID_PERIOD`.
- `POST /accounts/{id}/flows` — `{kind: deposit|withdrawal, amount, currency,
  occurred_on, note?}`, 201: внешний денежный поток счёта. Неположительная
  сумма — 400 `INVALID_AMOUNT`; архивный счёт — 400 `ACCOUNT_ARCHIVED`.
- `GET /accounts/{id}/flows` — потоки счёта по дате операции.
- `POST /accounts/transfers` — `{outflow_id, inflow_id, note?}`, 201: явная
  связь вывода на одном своём счёте с вводом на другом (исключение двойного
  учёта). v1 связывает только потоки одной валюты и равной суммы; неоднозначные
  пары (один счёт, неверное направление, разные сумма/валюта) — 400
  `CONTRADICTORY_VALUES`, уже связанный поток — 400 `FLOW_ALREADY_LINKED`.
  Связанные активным переводом потоки внутренние: не доход/расход капитала.
- `GET /accounts/transfers` — переводы владельца.
- `POST /accounts/transfers/{id}/cancel` — `{confirm}`; без `confirm: true` —
  400 `CONFIRMATION_REQUIRED`. Отмена сохраняет запись (append-only аудит),
  потоки снова считаются внешними.
- `GET /accounts/dashboard?target_currency=&on_date=` — read model дашборда
  капитала (S2.3): общая оценка `total` (null при неизвестности — ноль не
  подставляется) с мерой полноты `completeness` (оценено/всего позиций, без
  цены, без курса, черновики, неподдерживаемые, устаревшие цены старше 30
  дней, счета в архиве, счета без подключения), доли по счетам/типам
  активов/организациям (`share` — доля от оценённого итога, null при
  неизвестном итоге) и движение капитала по внешним потокам (без активных
  переводов). Архивные счета из итога исключены. `complete: false` при любых
  пробелах или устаревших ценах.
- `POST /accounts/connections` — `{account_id, provider, token, scopes?}`, 201:
  read-only подключение к провайдеру (S2.4). Токен принимается один раз,
  хранится только как Fernet-шифротекст (D-106) и никогда не возвращается;
  без `VECTORX_SECRET_KEY` — 400 `SECRET_KEY_NOT_CONFIGURED`. Права вне
  read-only набора (`balances:read`, `positions:read`, `transactions:read`)
  блокируют подключение — 400 `TRADING_SCOPE_FORBIDDEN`; неизвестный
  провайдер — 400 `UNKNOWN_PROVIDER` (реальные адаптеры — после Q-203, в v1
  только double `demo-broker`).
- `GET /accounts/connections` — подключения владельца (без токенов).
- `POST /accounts/connections/{id}/sync` — ручной перезапуск синхронизации:
  идемпотентный upsert позиций по идентичности (повтор не создаёт дубликатов,
  изменённые значения — новыми версиями с `source_code: SRC-013`); сбой не
  затирает подтверждённые значения, а фиксирует состояние (`sync_error`,
  `token_expired`, `insufficient_scopes`). Отозванное подключение — 400
  `CONNECTION_REVOKED`. Периодический фон — job `connection_sync` (D-111).
- `POST /accounts/connections/{id}/revoke` — `{confirm}`; без `confirm: true`
  — 400 `CONFIRMATION_REQUIRED`. Отзыв останавливает обновления (периодические
  задания пропускают отозванные) и затирает шифротекст токена; запись и
  история сохраняются.
- `POST /accounts/{id}/reconciliations` — `{position_id, expected_quantity,
  note?}`, 201: сверка позиции со значением выписки (S2.3). Совпадение —
  `match`; расхождение — `mismatch`, остаётся видимым и не разрешается
  автоматически. Неположительное ожидание — 400 `INVALID_AMOUNT`.
- `GET /accounts/{id}/reconciliations` — история сверок счёта.
- `POST /accounts/reconciliations/{id}/resolve` — `{resolution:
  statement|current, confirm}`; без `confirm: true` — 400
  `CONFIRMATION_REQUIRED`. `statement` применяет значение выписки новой
  версией-корректировкой (история сохраняется), `current` оставляет
  записанное. Повторный resolve разрешённой записи — без побочных эффектов.

## Ограничения доступа

Auth и WebSocket отсутствуют по local research design. Не публикуйте API напрямую в сеть. PostgreSQL
demo bind — `127.0.0.1`; API CSV sandbox не заменяет полноценную внешнюю security-конфигурацию.
