# Changelog

Все заметные изменения VectorX документируются здесь. Формат основан на Keep a Changelog.
Версия пакета не зависит от `experiment_version` и `analysis_version`.

## [Unreleased]

### Added

- Пилот сбережений, шаг 4: внутренние напоминания и повторное сравнение.
  Миграция `a5c8d3e1f7a9` добавляет `savings_notification_prefs` и
  `savings_notifications` с уникальностью по владельцу, записи и текущему
  сроку. Новое задание `savings_notification_eval` запускается внешним
  планировщиком через `vectorx jobs run-due`, считает окно 0–7 дней на backend
  в `Europe/Moscow`, создаёт событие один раз и деактивирует его при
  выключении, закрытии/продлении или изменении срока; история прочитанного
  сохраняется. Контракт `/savings-pilot/notifications*` включает переключатель,
  список и отметку прочтения. UI показывает напоминание, открывает сравнение с
  редактируемой суммой и датой не раньше сегодняшней/окончания; hash-маршрут
  сохраняет раздел без передачи денег в адресе. Добавлен синтетический
  демо-снимок v2 для E2E повторного сравнения по обновлённому каталогу.
- Пилот сбережений, шаг 3: мои вклады и календарь окончания. Миграция
  `e4b7d2a9c6f8` добавляет `capital_deposit_records` и
  `capital_deposit_record_versions`; срок связан с существующей позицией
  один-к-одному, размещённая сумма остаётся единственной в
  `capital_position_versions.quantity`, legacy-депозиты сохраняются с
  неизвестной датой окончания. Новый контракт
  `/savings-pilot/deposits*` поддерживает создание после подтверждения,
  owner-scoped идемпотентность, исправление с историей, явное закрытие,
  транзакционное продление, чтение и изоляцию владельцев. UI показывает
  ближайшее окончание, активные/просроченные вклады, историю закрытых и
  формы записи/исправления/закрытия/продления; переход даты не меняет остаток.
- Пилот сбережений, шаг 2: сравнение рублёвых вкладов на одну сумму, дату
  открытия и дату доступности. Новый домен `src/vectorx/savings/` и
  `POST /savings-pilot/compare` не меняют прежний `/compare`; backend
  выполняет все расчёты на Decimal, группирует строки по датам окончания
  (без общего места между датами), поддерживает простые проценты и месячную
  капитализацию с явным календарным правилом и округлением, проверяет границы
  суммы/срока/доступности, возвращает причины и полное объяснение. Основная
  цифра — сумма до налога после подтверждённых комиссий; налог не
  рассчитывается и не подставляется нулём. Ручное предложение банка передаётся
  в запросе и не сохраняется. UI `SavingsView.vue` принимает привычный
  денежный формат, показывает группы, недоступные предложения, методику и
  предупреждение о будущей дате открытия.
- Пилот сбережений, шаг 1: каталог вкладов с явной операторской публикацией.
  Миграция `c7f1d9e2a4b6` добавляет договорные поля (`variant_code`, границы
  суммы, срок, способ начисления, правило выплаты, комиссии и доступность)
  без заполнения legacy-строк, а также таблицу `deposit_publications`.
  `normalization_version` каталога поднят до `1.1.0`, golden-фикстура
  пользовательского снимка обновлена вместе с контрактом.
  Импорт снимка и публикация разделены: личные `SRC-010` и демо-снимки не
  становятся общими условиями банков; публикация требует `admin`, проверяет
  admission, freshness и полноту, идемпотентна и имеет явный unpublish.
  Участник видит опубликованные общие условия и только своё ручное
  предложение (`GET /catalog/pilot/deposit-terms`). Добавлены изолированный
  повторно загружаемый демо-набор
  `configs/savings-pilot/demo-deposit-catalog.json`, команда
  `vectorx savings-pilot seed-demo` (только development/test) и инструкция
  оператора `docs/savings-pilot/01-catalog-operator-guide.md`.
- Этап 7: sandbox-автоматизация выбранных версий стратегий (S5.1–S5.3) —
  домен `src/vectorx/automation/`, миграция `b8a4f3d910c2`, HTTP `/automation/*`,
  UI `AutomationView.vue`. Только локальный `SandboxBrokerAdapter`: без внешних
  торговых API, токенов, WebSocket, real orders и права вывода. Явная конфигурация
  версии стратегии, snapshot, allowed symbols и лимитов; активация/пауза/resume/
  personal stop — отдельные действия. Backend-generated сигнал использует свечу `t`
  и open `t+1`; same-close и сигнал последней свечи не исполняются. Pre-trade
  проверки active/stop/freshness/symbol/order/daily/gross/count; команды идемпотентны
  по unique `(config_id, idempotency_key)`. Журнал `automation_events` append-only
  фиксирует сигнал, команду, adapter state, reconcile, отмену, ошибки и стопы;
  поддержаны `filled`, `partially_filled`, `canceled`, `failed`, `unknown`.
  Global stop в auth-режиме требует admin. Production/pilot заблокированы до
  независимого security review, penetration test, выбора провайдера и отдельной
  приёмки — threat model в `docs/stage-7/02-security.md`.
- Этап 6: продуктовый контур стратегий и исследований (S4.1–S4.4) — домен
  `src/vectorx/research/`, миграция `f3d8a7b2c610`, HTTP `/research/*`,
  UI `ResearchWorkspace.vue`. Версионированные user-owned OHLCV-снимки с
  source code, рынком (`equities`/`crypto`), календарём, `as_of` и SHA-256
  content hash; historical spec поддерживает `data.source="snapshot"` +
  `snapshot_id`, HTTP загружает снимок и передаёт его существующему runner
  без второго pipeline. Каталог стратегий v1 с явной `strategy.version`,
  логикой, параметрами, ограничениями, рынками, издержками и рисками;
  выбор версии — append-only запись с подтверждением и
  `automation_authorized=false`. OOS, sensitivity, batch/sweep и
  walk-forward принимают stored snapshot как in-memory `MarketData`;
  experiment detail и OOS отдают `data_version`/source hash. UI создания
  historical/Monte Carlo исследований, импорта снимков и выбора версии
  показывает предупреждение «не прогноз»; E2E — `web/e2e/research.spec.ts`.
- Этап 5: целевой баланс и ребалансировка (S3.1–S3.3) — домен
- Этап 5: целевой баланс и ребалансировка (S3.1–S3.3) — домен
  `src/vectorx/balance/`, HTTP `/balance/configs*` + `/balance/signals*` +
  `/balance/notifications*`, UI `BalanceView.vue`. Конфигурация целевых
  правил с именованными классами, явной классификацией позиций и
  версионированием (активация — отдельное действие с чек-листом и
  подтверждением; миграции `a9e3b7c41f08`, `b4c21e9a73f5`, `c5d92f0b84e6`,
  `d6e03f1c95a7`). Текущие доли и отклонения в п.п. поверх оценки этапа 4
  (только подтверждённые цены/курсы; `degraded`/`unavailable` вместо ложного
  отклонения). What-if варианты с явными расходами: налог — версионное
  правило `personal_income/RU` или `TAX_UNKNOWN`, итог расходов `null` без
  подтверждённых вводов, вариант никогда не выбирается за пользователя;
  сохранённые планы append-only, без ордера. Объяснимые сигналы отклонений
  без сделки (`no_trade`), дедупликация по `(config, версия, класс, as_of)` +
  `revision`, job `balance_eval` (daily). Решения по сигналам
  (confirmed/dismissed/later, отклонение требует комментарий), история
  append-only, локальные in-app уведомления с отпиской (внешние каналы —
  C-003, не реализованы). Эталонный сценарий `tests/balance/golden/`,
  browser E2E `web/e2e/balance.spec.ts`, UX-приёмка S3.1–S3.3 и регуляторная
  проверка — `docs/stage-5/00-register.md` (D-501…D-508).
- Этап 4, инкремент 8 (шаг 8): эталонный портфель и UX-приёмка. Фикстура
  `tests/accounts/golden/reference_portfolio.py` собирает эталон из трёх счетов
  (брокерский/кошелёк/вклад, перевод между своими, корректировка версии)
  через публичные сервисы; `test_golden_portfolio.py` сверяет оценки,
  дашборд с мерой полноты, сверку по выписке и историю стоимости по датам.
  Browser E2E `web/e2e/accounts.spec.ts`: создание счёта и позиции с дашбордом,
  импорт CSV с preview/отчётом и идемпотентностью, подключение `demo-broker`
  с идемпотентным sync и отзывом. UX-приёмка сценариев S2.1–S2.4 зафиксирована
  в `docs/stage-4/00-register.md` (D-409); реестр jobs дополнен типом
  `connection_sync` (`docs/stage-1/03-background-jobs.md`).
- Этап 4, инкремент 7 (шаг 7): сверка остатков (S2.3) — `capital_reconciliations`
  (миграция `f8d36e2a15c9`), `/accounts/{id}/reconciliations`,
  `/accounts/reconciliations/{id}/resolve`, секция сверки в `AccountsView.vue`.
  Сравнение позиции со значением выписки: совпадение — `match`, расхождение —
  `mismatch`, остаётся видимым до явного разрешения выбором версии
  (`statement` — новая версия-корректировка со значением выписки, история
  сохраняется; `current` — записанное остаётся). Автоматического разрешения
  нет; дубликаты счетов/позиций/операций по-прежнему отклоняются или
  пропускаются (D-402/D-404), капитал не удваивается.
- Этап 4, инкремент 6 (шаг 6): каркас read-only подключений (S2.4) —
  `accounts/connections.py`, таблица `capital_connections` (миграция
  `e7c25f1b94d8`, источник `SRC-013`), `/accounts/connections*`. Токены — только
  Fernet-шифротекст (D-106), сырые не хранятся и не возвращаются; права вне
  read-only набора блокируют подключение (`TRADING_SCOPE_FORBIDDEN`).
  Идемпотентная синхронизация позиций (upsert по идентичности, изменения —
  новыми версиями), состояния `active | sync_error | token_expired |
  insufficient_scopes | discrepancy | revoked`; сбой не затирает
  подтверждённые значения. Отзыв с подтверждением останавливает обновления и
  затирает токен, запись сохраняется. Фон — job `connection_sync` в
  `vectorx jobs run-due` (D-111, регистрируется при настроенном
  `VECTORX_SECRET_KEY`; demo-up.sh генерирует локальный ключ в `.demo/`).
  Реальные адаптеры — после Q-203; в v1 double `demo-broker`. Дашборд: блок
  полноты «счета без подключения».
- Этап 4, инкремент 5 (шаг 5): read model дашборда капитала (S2.3) —
  `accounts/dashboard.py`, `GET /accounts/dashboard`, секция дашборда в
  `AccountsView.vue`. Общая оценка с мерой полноты (неизвестный итог — `null`,
  ноль не подставляется), доли по счетам/типам активов/организациям, движение
  капитала только по внешним потокам (активный перевод — внутренний, отменённый
  снова внешний), блок полноты: без цены/курса, черновики, неподдерживаемые,
  устаревшие цены (> 30 дней, D-406), архивные счета. UI только отображает read
  model: `—` с текстовой причиной вместо null.
- Этап 4, инкремент 4 (шаг 4): денежные потоки, история стоимости и двойной
  учёт. Внешние потоки счетов (deposit/withdrawal, `capital_flows`), явная
  связка переводов между своими счетами (`capital_transfers`, миграция
  `d5a03c8e91b7`): v1 связывает только вывод+ввод одной валюты и равной суммы,
  неоднозначные пары отклоняются (`CONTRADICTORY_VALUES`), связанный активным
  переводом поток внутренний — не доход/расход капитала. Отмена перевода с
  подтверждением сохраняет запись. История записанной стоимости
  (`valuation-history`): будущие версии не попадают в прошлое. HTTP
  `/accounts/{id}/flows`, `/accounts/transfers`,
  `/accounts/{id}/valuation-history`.
- Этап 4, инкремент 3 (шаг 3): нормализация активов и оценка
  (`accounts/valuation.py`). Единая модель позиции с исходной валютой, валютой
  оценки и использованным курсом; оценка в целевой валюте только по
  подтверждённым ценам и курсам (`capital_fx_rates`, миграция `c4e91b2d07f3`)
  с `as_of <= дата оценки`; без цены/курса значение — `null` с машинной
  причиной (`PRICE_UNKNOWN`/`FX_UNKNOWN`), черновики и неподдерживаемые активы
  исключены, неполный итог помечается `complete: false`. HTTP
  `/accounts/fx-rates`, `/accounts/{id}/valuation`.
- Этап 4, инкремент 2 (шаг 2): импорт выписок/файлов позиций (S2.2). CSV с
  авто-определением разделителя и маппингом колонок; preview-first: разбор и
  валидация строк без применения, дубликаты и ошибки показаны построчно;
  применение только по явному подтверждению (`all` / `valid_only`), дубликаты
  не объединяются автоматически. Идемпотентность по content hash: повторная
  загрузка и повторный confirm не создают дубликатов. Итоговый отчёт
  (добавлено/дубликаты/ошибки), скачивание отчёта об ошибках в UI.
  Хранилище `capital_imports` / `capital_import_rows` (миграция
  `b2d5f8a13c96`), HTTP `/accounts/imports*`, блок импорта в «Мой капитал».
- Этап 4, инкремент 1 (шаг 1): контур учёта капитала — ручной ввод счетов и
  позиций (S2.1). Домен `src/vectorx/accounts/`: счета с владельцем и
  жизненным циклом (active/archived), позиции с append-only версиями значений
  (исправление не переписывает историю), черновики вне итогов, неизвестная
  цена — `null`, а не ноль. Хранилище `capital_accounts` /
  `capital_positions` / `capital_position_versions` (миграция `a1c4e7b92d05`),
  HTTP `/accounts` + `/positions` с изоляцией владельца, архивирование по
  явному подтверждению. UI «Мой капитал» (`AccountsView.vue`).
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
