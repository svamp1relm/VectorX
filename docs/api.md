# VectorX — HTTP API

Базовый адрес локального demo: `http://127.0.0.1:8001`. OpenAPI доступен по `/docs` и `/openapi.json`.

## Общие правила

- JSON request/response; доменные ошибки — 400 с `{"detail":"..."}`.
- Pydantic validation и type mismatch — 422.
- Отсутствующий experiment/batch/run — 404.
- CSV path вне `VECTORX_DATA_ROOT` — 403.
- CORS разрешает только настроенные origin, методы `GET`/`POST`/`PUT` и заголовки
  `Content-Type`/`Authorization` (для изолированного auth-E2E с отдельными портами).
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

### Закрытый профиль пилота сбережений

Внешний закрытый стенд включается `VECTORX_ENV=production` (или явным
`VECTORX_PILOT_PROFILE=true`). В этом профиле API отдаёт только participant-facing
маршруты: `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`,
`GET /catalog/pilot/deposit-terms` и всё под `/savings-pilot`. Остальные маршруты
возвращают 404, включая `/auth/register`, `/auth/password-reset/*`,
исследовательские маршруты и старые записи `/catalog/tax-rules` /
`/catalog/tariff-rules`.

Управление доступом выполняется отдельной операторской CLI-поверхностью
`vectorx identity` (bootstrap первого admin, выдача/сброс пароля, список и отзыв
сессий, активация/деактивация). Операторские операции требуют роли `admin`.
Маршруты `/savings-pilot/*` требуют роль участника (`user`): сессия `admin` на
внешнем входе получает 403 и не получает unscoped-чтение чужих вкладов.
Восстановление доступа участника проходит через оператора с проверкой личности
вне приложения; HTTP reset-токены не выдаются на внешнем входе.

Веб-клиент пилота собирается с `VITE_AUTH_REQUIRED=true`,
`VITE_DEFAULT_LOCALE=ru` и `VITE_API_BASE=/api` за обратным прокси, чтобы web и
API работали на одном HTTPS-origin. Bearer-токен
хранится только в памяти страницы; после перезагрузки требуется повторный вход,
а hash-раздел сохраняется и восстанавливается. Local development/test без
`VITE_AUTH_REQUIRED` продолжает работать без входа.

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
Исторические данные поддерживают два источника: legacy/local `data.source="csv"` с путём внутри
`VECTORX_DATA_ROOT` и продуктовый `data.source="snapshot"` с `snapshot_id`. Стратегия содержит
явное `version` (текущая — 1); неизвестная версия отклоняется 422 до запуска. Detail включает
`code_version`, `experiment_version` и `data_version` (для snapshot — content hash).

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
Поля `data.*` не допускаются в grid: один sweep использует один явный источник данных.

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

## Research (этап 6)

Продуктовый контур стратегий и исследований. Он не создаёт второй расчётный pipeline:
снимок загружается как `MarketData` и передаётся существующему historical runner, а
Monte Carlo, OOS, sensitivity, walk-forward и block bootstrap остаются прежними backend-функциями.

- `GET /research/markets` — профили `equities` и `crypto`: поддерживаемые source codes,
  calendar ids, флаг `experimental` и риски. Криптоконтур помечен экспериментальным.
- `GET /research/strategies` — версионированный каталог стратегий (`catalog_version`,
  логика, параметры, ограничения, рынки, издержки, бенчмарк-статус и риски).
- `POST /research/market-data` — импорт проверенного CSV-снимка:
  `{symbol, timeframe, market, source_code, calendar_id, as_of, content, note?}`.
  Поддерживаются `SRC-010` (пользовательский снимок) и `SRC-011` (CSV research kernel);
  сеть не используется. OHLCV валидируется, сохраняется content hash и нормализованные
  свечи; повтор той же комбинации метаданных и контента идемпотентно.
- `GET /research/market-data` — снимки владельца (в auth-режиме); чужие/несуществующие — 404.
- `GET /research/market-data/{id}` — provenance-карточка снимка без свечей.
- `POST /research/strategy-selections` — `{strategy_type, strategy_version, confirm}`;
  без `confirm: true` — 400 `CONFIRMATION_REQUIRED`, неизвестная версия — 400
  `STRATEGY_VERSION_UNKNOWN`. Ответ всегда содержит `automation_authorized: false`.
- `GET /research/strategy-selections/latest` — последний явный выбор владельца или `null`.

`POST /experiments`, `POST /experiments/{id}/run`, `POST /batches`,
`POST /out-of-sample`, `POST /robustness/sensitivity` и
`POST /robustness/walk-forward` принимают `data.source="snapshot"`: HTTP-адаптер проверяет
владение снимком, загружает его и передаёт в домен. Прямой вызов runner со snapshot-спекой
без загруженных данных — доменная ошибка, а не молчаливое чтение произвольного файла.

## Catalog (этап 2)

Контур данных: снимки источников с provenance, версионированные условия и правила.
Десятичные значения — строки (ADR-NEXT-04); отсутствующее значение — `null` с
машинной причиной в `reason`, ноль не подставляется. Read model не отдаёт
устаревшие/карантинные данные как актуальные: `status` (`ok | partial | stale |
quarantined`) + `reason` вместо `value`. В auth-режиме снимки и пользовательские
условия изолированы владельцем (чужое = 404).

Пилотные поля вклада (`variant_code`, `min_amount`, `max_amount`, `term_days`,
`accrual_method`, `payout_date_rule`, `fees`, `availability_terms`) остаются
`null` для legacy-строк; миграция не придумывает отсутствующие договорные
условия. Десятичные суммы и ставки передаются строками.

- `GET /catalog/sources` — реестр источников и admission.
- `POST /catalog/snapshots` — импорт снимка `{source_code, content, description?}`,
  201; идемпотентен по content hash. Обычный участок создаёт приватный снимок
  (owner-scoped), admin — общий снимок каталога (`owner_id: null`).
  Доменные ошибки — 400 с `reason`
  (`SOURCE_NOT_ADMITTED`, `ASK_BID_REVERSED`, `DOCUMENT_INCOMPLETE`, …).
- `GET /catalog/snapshots`, `GET /catalog/snapshots/{id}` — список и детали
  (включая `field_values`); 404 для чужого/отсутствующего.
- `POST /catalog/snapshots/{id}/quarantine` — `{reason}`, ручной карантин.
- `GET /catalog/deposit-terms?on_date=`, `GET /catalog/metal-terms?on_date=`,
  `GET /catalog/ofz-terms?on_date=` — текущие версии условий как `DataPoint`.
- `GET /catalog/pilot/deposit-terms?on_date=` — пилотные условия: явно
  опубликованные общие версии плюс собственное ручное предложение участника.
  В auth-режимах требуется сессия; в локальном development без входа видны только
  опубликованные демо-условия.
- `POST /catalog/deposit-publications` — операторская публикация
  `{deposit_terms_id}`, только `admin`. Разрешены полные проверенные версии
  допущенного источника; личные `SRC-010` и демо-снимки отклоняются
  (`PERSONAL_SOURCE_NOT_PUBLISHABLE`, `DEMO_NOT_PUBLISHABLE`), повтор
  идемпотентен.
- `GET /catalog/deposit-publications` — история явных публикаций (admin).
- `POST /catalog/deposit-publications/{publication_id}/unpublish` —
  `{reason}`; снимает текущую публикацию, не удаляя версию.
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

## Savings pilot (шаги 2–4)

Специализированный контракт пилота не меняет поведение прежнего `/compare`.
Все расчёты выполняет backend на `Decimal`; ответ группируется по дате
окончания, `rank` внутри групп отсутствует, между датами нет общего места.

- `POST /savings-pilot/compare` — тело
  `{amount, opening_date, available_by, manual_offer?}`. Десятичные значения —
  строки. `manual_offer` содержит предложение продления банка
  `{bank_name, product_name, annual_rate, year_basis, term_days,
  accrual_method, payout_date_rule, fee_amount?, capitalization?, rounding?,
  early_redemption_terms?}` и не сохраняется.
- Ответ: `{request, method_id, method_version, checked_at, groups,
  unavailable, notes}`. Каждая строка содержит `ending_amount_before_tax`,
  `income_before_tax`, `fees`, `tax_amount`, дату окончания/доступности,
  досрочное закрытие, provenance, `deposit_terms_id` для каталогного варианта
  и полное объяснение.
- Основная цифра — сумма к окончанию до налога после подтверждённых комиссий.
  `tax_amount` всегда `null` с причиной `TAX_NOT_CALCULATED`; налог не
  подставляется нулём и не считается по общей ставке `personal_income`.
- Поддержаны простые проценты и месячная капитализация с явным календарным
  правилом, правилом конца месяца, последним неполным периодом и округлением.
  Пополнения, снятия и иные правила остаются видимыми с
  `UNSUPPORTED_TERMS`.
- Предложения с выплатой не в дату окончания остаются в своей группе с
  `PAYOUT_DATE_UNKNOWN` или `PAYOUT_RULE_UNSUPPORTED`. Окончание позже
  крайней даты — `MATURITY_AFTER_AVAILABLE_BY`; сумма вне границ —
  `AMOUNT_OUT_OF_RANGE`.
- Для будущей даты открытия ответ содержит предупреждение, что условия
  проверены на `checked_at` и банк может изменить их к открытию.

### Записанные вклады

- `POST /savings-pilot/deposits` — тело
  `{request_key, bank_name, product_name?, amount, opening_date?,
  maturity_date, deposit_terms_id?, note?}`, 201. Запись создаётся только как
  подтверждённый факт: счёт, позиция, текущая сумма и метаданные срока пишутся
  одной транзакцией. `request_key` — клиентский идемпотентный ключ; тот же
  ключ с другим телом возвращает 400 `IDEMPOTENCY_CONFLICT`.
- `GET /savings-pilot/deposits?include_closed=` — активные (и опционально
  закрытые/продлённые) записи, отсортированные по ближайшей дате окончания;
  неизвестная дата остаётся `null` и идёт после известных.
- `GET /savings-pilot/deposits/{id}` — карточка записи; чужая/отсутствующая — 404.
  Ответ содержит размещённую сумму, даты, `status`, `maturity_state`
  (`upcoming | today | overdue | unknown | closed | extended`) и ссылку на
  опубликованную версию условий, если она передана.
- `POST /savings-pilot/deposits/{id}/corrections` — исправление фактических
  полей. Сумма становится новой версией позиции, метаданные — новой версией
  записи; прежние версии доступны в истории. Дата окончания может быть
  дополнена для legacy-записи.
- `POST /savings-pilot/deposits/{id}/close` — `{confirm, closed_on?, reason?}`;
  без `confirm: true` — 400 `CONFIRMATION_REQUIRED`. Закрытие архивирует счёт,
  исключает запись из активного списка и текущей оценки, но сохраняет историю.
- `POST /savings-pilot/deposits/{id}/extension` — подтверждённое продление
  `{confirm, request_key, …}`. Старая запись получает `extended` и архивируется,
  новая создаётся в той же транзакции; ответ — `{old, new, created}`.
- `GET /savings-pilot/deposits/{id}/history` — версии метаданных вклада.
  История сумм остаётся в `positions/{position_id}/history`.

Достижение даты окончания не меняет статус, остаток, продление или доступность
денег. Размещённая сумма хранится один раз в текущей версии позиции;
расчётный результат к окончанию не добавляется к стоимости портфеля.

### Напоминания об окончании

- `GET /savings-pilot/notifications/preferences` — текущий переключатель
  участника. По умолчанию напоминания выключены; отсутствующая запись
  возвращается как `{enabled: false, updated_at: null}`.
- `PUT /savings-pilot/notifications/preferences` — тело `{enabled}`. Выключение
  деактивирует активные события, но сохраняет историю прочитанного. Включение
  сразу оценивает уже записанные вклады, не дожидаясь следующего прохода
  планировщика, и возвращает активными только события, ранее деактивированные
  самим выключением; прочитанные и устаревшие по иной причине события не
  возвращаются.
- `GET /savings-pilot/notifications?include_history=` — активные события
  (опционально вся история). Каждое событие содержит `id`, `deposit_id`,
  текущую дату окончания, `status` (`active | read | inactive`), причину
  деактивации и вложенную карточку вклада.
- `POST /savings-pilot/notifications/{id}/read` — отметка прочтения; статус
  становится `read`, событие больше не показывается как активное.

Один внутренний сигнал создаётся, если участник включил напоминания и до
окончания вклада 0–7 календарных дней включительно. Дата окна считается
backend в `Europe/Moscow`. Повторный запуск задания или перезапуск процесса не
создаёт второе активное событие: уникальность определена по владельцу, записи
и текущему сроку. Исправление срока, закрытие/продление и выключение
напоминаний деактивируют старое событие; новый срок может создать новое.
Периодическая проверка выполняется заданием `savings_notification_eval`
через `vectorx jobs run-due` под внешним планировщиком. Создание вклада,
исправление срока и продление дополнительно оценивают владельца сразу, чтобы
напоминание не откладывалось до следующего суточного прохода, если вклад уже
в окне 0–7 дней. После прохождения срока на главной остаётся состояние
«проверьте, что произошло со вкладом».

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

## Balance (этап 5)

Контур целевого баланса и ребалансировки (S3.1–S3.3): правила задаёт
пользователь, конфигурация никогда не инициирует сделку. Десятичные значения
— строки (ADR-NEXT-04); доли хранятся как fraction, допуски — в процентных
пунктах. В auth-режиме конфигурации изолированы владельцем (чужое = 404).

- `POST /balance/configs` — `{name, note?}`, 201.
- `GET /balance/configs?include_archived=` — конфигурации владельца.
- `GET /balance/configs/{id}` — деталь: версии, охваченные счета, классификация.
- `POST /balance/configs/{id}/archive` — `{confirm}`; без `confirm: true` — 400
  `CONFIRMATION_REQUIRED`. Архивная конфигурация не порождает сигналов,
  история сохраняется.
- `POST /balance/configs/{id}/versions` — `{targets: [{class_name,
  target_share, tolerance_pp}], review_horizon_days?, constraint_codes?,
  expense_limit?}`, 201: новый draft поверх истории (несогласованная сумма
  долей блокирует активацию, не сохранение). Ограничения — машинные коды
  `no_new_trades | expense_limit | deposit_dates`; неизвестный код — 400
  `UNKNOWN_CONSTRAINT`.
- `POST /balance/configs/{id}/scope` — `{account_ids}`: замена охвата; счета
  должны существовать и быть активными (400 `CONFIG_ARCHIVED`), дубликаты —
  400 `DUPLICATE_VALUE`.
- `POST /balance/configs/{id}/classifications` — `{mappings: [{position_id,
  class_name}]}`: явный маппинг позиция→класс (`class_name: null` снимает);
  автоматически ничего не угадывается.
- `GET /balance/configs/{id}/versions/{version_id}/validate` — чек-лист
  активации: структурированные issues (сумма долей 100%, непустой охват,
  каждая охваченная позиция классифицирована); пустой список — активация
  разрешена.
- `POST /balance/configs/{id}/versions/{version_id}/activate` — `{confirm}`;
  без `confirm: true` — 400 `CONFIRMATION_REQUIRED`; при issues — 400.
  Прежняя активная версия становится `superseded` атомарно, повторная
  активация superseded запрещена.
- `GET /balance/configs/{id}/current?target_currency=&on_date=` — read model
  текущих долей и отклонений (S3.2) поверх оценки этапа 4: только
  подтверждённые цены и курсы, ноль не подставляется. `status: ok | degraded
  | unavailable` с машинными кодами ограничений (`PRICE_UNKNOWN`,
  `FX_UNKNOWN`, `STALE_PRICE`, `UNCLASSIFIED_POSITION`, …); без активной
  версии — 400 `NO_ACTIVE_VERSION`.
- `POST /balance/configs/{id}/what-if` — `{operations: [{kind: buy|sell|
  early_close, class_name, amount}], available_cash, fee?, spread?,
  taxable_income?, early_close_penalty?}`: чистое моделирование варианта на
  текущем снимке (S3.3), без ордера и изменения учёта. Расходы — только
  подтверждённые вводы; налог — версионное правило `personal_income/RU` или
  `TAX_UNKNOWN` (ноль не подставляется); итог расходов `null`, пока хотя бы
  один компонент не подтверждён. Блокирующие коды: `INSUFFICIENT_CASH`,
  `SELL_EXCEEDS_CLASS`, `CLASS_UNKNOWN`, `CONSTRAINT_NO_NEW_TRADES`,
  `CONSTRAINT_DEPOSIT_DATES`, `EXPENSE_LIMIT_EXCEEDED`, `EXPENSES_UNKNOWN`,
  `SNAPSHOT_UNAVAILABLE`.
- `POST /balance/configs/{id}/plans` — тело как у what-if + `{name}`, 201:
  сохранение сценария append-only; это не исполнение.
- `GET /balance/configs/{id}/plans` — сохранённые планы.
- `GET /balance/configs/{id}/signals` — история сигналов (append-only,
  пересчитанные ревизии остаются видимыми).
- `POST /balance/configs/{id}/signals/evaluate` — `{target_currency?,
  on_date?}`: пересчёт отклонений. Сигнал создаётся только на снимке `ok`;
  дедупликация по `(config, версия, класс, as_of)` + `revision` — повтор без
  изменений не порождает записей, изменение чисел помечает прежнюю ревизию
  `recalculated`. Сигнал никогда не создаёт сделку (`detail.no_trade: true`).
  Периодическая проверка — job `balance_eval` (daily) в `vectorx jobs run-due`.
- `POST /balance/signals/{id}/decisions` — `{decision: confirmed|dismissed|
  later, comment?}`, 201. `confirmed`/`dismissed` финальны (повтор — no-op),
  `later` допускает последующее финальное решение; отклонение без
  комментария — 400 `COMMENT_REQUIRED`.
- `GET /balance/configs/{id}/decisions` — история решений конфигурации.
- `GET /balance/notifications` — локальные in-app сообщения владельца
  (REG-10 v1; внешние каналы не реализованы — C-003).
- `POST /balance/notifications/{id}/read` — отметка прочтения.
- `GET /balance/notifications/prefs` / `PUT /balance/notifications/prefs` —
  `{enabled_kinds}`; без строки настроек все типы включены, отписка
  останавливает новые сообщения без удаления истории. Неизвестный тип — 400
  `UNKNOWN_NOTIFICATION_KIND`.

## Automation (этап 7, sandbox)

Автоматизация работает только с локальным `SandboxBrokerAdapter`: реальных ордеров,
внешних API, токенов, WebSocket и права вывода не существует. Продуктовый,
регуляторный и архитектурный go/no-go получены для sandbox; production заблокирован
до независимого security review, penetration test, выбора провайдера, incident-response
протокола и отдельной приёмки (`docs/stage-7/02-security.md`).

Сигнал формируется только backend'ом из user-owned снимка и выбранной версии стратегии.
Используется сигнал свечи `t`, для которого существует open `t+1`; same-close execution
запрещена. Frontend только отображает gate'ы, статусы, журнал и формы.

- `GET /automation/readiness` — статусы go/no-go, риски, текущий
  `global_stop_active` и явное `production_available: false`.
- `POST /automation/configs` — `{name, provider: "sandbox", account_ref, strategy,
  snapshot_id, allowed_symbols, order_quantity, max_order_notional,
  daily_notional_limit, gross_exposure_limit, daily_order_limit,
  max_data_age_minutes}`, 201. Создаёт `draft`; strategy — одна из версий каталога
  этапа 6, десятичные значения — строки.
- `GET /automation/configs` — конфигурации caller'а.
- `GET /automation/configs/{id}` — карточка; чужая/отсутствующая — 404.
- `POST /automation/configs/{id}/activate` — `{confirm: true}`; без подтверждения —
  400 `CONFIRMATION_REQUIRED`. Требуется совпадение с последним явным выбором версии
  стратегии и свежий snapshot; global stop блокирует включение (403).
- `POST /automation/configs/{id}/pause` / `resume` / `stop` — отдельные действия.
  `resume` требует `{confirm: true}`; personal stop идемпотентен и не отменяет
  существующие статусы.
- `POST /automation/global-stop` — `{confirm: true}`; в auth-режиме только admin.
  Повтор идемпотентен, блокирует новые команды всех конфигураций и не означает
  автоматическую отмену уже отправленных sandbox-ордеров.
- `POST /automation/configs/{id}/commands` — `{idempotency_key}`, 201. Сигнал,
  pre-trade проверки и adapter state вычисляет backend. Одинаковый ключ возвращает
  существующий ордер (`command_created: false`) и не вызывает адаптер повторно.
  HOLD не создаёт ордер; stale data/limits/status — 400, global stop — 403.
- `GET /automation/configs/{id}/orders` — ордера и sandbox-состояния.
- `GET /automation/orders/{id}` — карточка ордера.
- `POST /automation/orders/{id}/reconcile` — сверка локального состояния с адаптером;
  `unknown` сохраняется и не трактуется как успех.
- `POST /automation/orders/{id}/cancel` — `{confirm: true}`; отдельное явное действие.
  Сбой отмены журналируется и не меняет статус на `canceled`.
- `GET /automation/configs/{id}/journal` — append-only события: создание, включение,
  сигнал, команда, submit, сверка, отмена, стоп и ошибки.

## Ограничения доступа

Auth и WebSocket отсутствуют по local research design. Не публикуйте API напрямую в сеть. PostgreSQL
demo bind — `127.0.0.1`; API CSV sandbox не заменяет полноценную внешнюю security-конфигурацию.
