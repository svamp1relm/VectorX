# Шаг 7 — карта технической реализации

**Версия:** 1.0.0
**Ответственный:** пользователь
**Исполнитель:** Kimi Code
**Статус:** `approved`
**Основание:** полное утверждение плана пользователем 2026-11-29
**Вход:** результаты шагов 1–6, `docs/architecture.md`, `docs/api.md`, `docs/research-model.md`

## 1. Архитектурная граница

Существующий контракт сохраняется:

```text
Monte Carlo / Historical → Trade[] → PortfolioSimulator → Metrics → Summary
```

OOS и robustness продолжают использовать существующий runner и statistics pipeline. Каталог вкладов/ОФЗ/металлов, учёт капитала, подписка и автоматизация являются новыми прикладными доменами; они не создают второй research engine и не меняют `Trade.r_multiple`, `net_r_multiple` или существующие эксперименты.

Ядро `src/vectorx/` не должно зависеть от FastAPI, Vue, SQLAlchemy, HTTP, платёжных и брокерских API. Денежные продуктовые расчёты размещаются в отдельном домене только на следующих этапах; на этапе 0 создаются лишь документы и примеры.

## 2. Что переиспользуется

| Существующий модуль | Переиспользование | Ограничение |
|---|---|---|
| `core/types.py` | Immutable domain containers как структурный образец | Не расширять `Trade` полями вкладов, счетов или подписки. |
| `core/rng.py` | Derived RNG для исследований | Не использовать для ключей, токенов или security randomness. |
| `marketdata/csv_source.py`, `slicing.py`, `validation.py` | CSV snapshots, content hash, OHLCV и timezone-aware срезы | Не применять OHLCV schema к банковским выпискам без отдельного адаптера. |
| `strategy/`, `backtest/engine.py` | Существующие стратегии и next-open execution | Не добавлять product ranking в Strategy Protocol. |
| `simulation/`, `statistics/` | Portfolio, metrics, CI, comparisons, time returns | Frontend не пересчитывает их; gross/net не смешиваются. |
| `experiments/` | Spec, runner, batches, OOS, export и versioning | Старые specs и experiment versions сохраняются. |
| `robustness/` | Sensitivity, walk-forward, by-run block bootstrap | Не выбирать «лучшие» параметры автоматически. |
| `storage/postgres/repository.py` | Targeted read projections и транзакционные batches как образец | Текущий репозиторий без ownership не публикуется в multi-user контур. |
| `api/routers/*` | Тонкие HTTP-адаптеры и существующие error conventions | Новые endpoints появляются после production-фундамента и auth. |
| `api/data_paths.py` | CSV sandbox для текущего локального API | Не заменяет auth, secrets protection и external API security. |
| `web/src/components/*` | MetricCard, InfoNote, GlossaryView, charts, async analysis patterns | Новые продуктовые экраны не получают собственную research-статистику. |
| `docs/accessibility-checklist.md` | Существующие keyboard/chart/responsive правила | Новые S1–S6 требуют отдельных ручных и E2E проверок. |

## 3. Карта сценариев к контурам

| Сценарий | Существующее | Новый контур на последующих этапах |
|---|---|---|
| S1.1 | Decimal-правила и golden cases этапа 0; UI patterns | Instrument catalog, versioned product calculators, deterministic ranking service, read model рейтинга. |
| S1.2 | Provenance/export conventions | Product calculation explanation projection; ссылки на методику/снимок/правовые тексты. |
| S1.3 | What-if правила DEP/OFZ/MET | Scenario calculator без внешнего действия; исходный и сценарный результаты хранятся раздельно. |
| S2.1 | Immutable containers и repository conventions | User-owned accounts, positions, cash flows, valuation snapshots. |
| S2.2 | CSV content hash как общий принцип | Statement parser, schema validation, deduplication, idempotent import и предпросмотр. |
| S2.3 | Нет | Official read-only connector, encrypted token reference, consent, revocation и sync status. |
| S2.4 | Summary-only projections | Capital dashboard, completeness/freshness projection и reconciliation report. |
| S3.1 | Versioning conventions | User-defined target rules с validation суммы долей и версиями. |
| S3.2 | Product calculators | Deviation/rebalance what-if service; никакого Trade[] до исследовательского сценария. |
| S3.3 | Async/UI status patterns | Signal engine, decision history, in-app notifications; внешние каналы после согласия. |
| S4.1 | Runner, CSV/MC specs, CLI, `POST /experiments` | Только интеграция в общий продукт после auth; сам runner не меняется. |
| S4.2 | Metrics, charts, comparisons, export | Существующий UI сохраняется и получает ownership-aware API на следующих этапах. |
| S4.3 | OOS/sensitivity/walk-forward/bootstrap | Существующие backend вычисления и UI workflows; новых алгоритмов не требуется. |
| S4.4 | Spec/version/export | Strategy catalog и явный выбор version ID без торговых полномочий. |
| S5.1 | Нет | Отдельный go/no-go и automation configuration; реализация запрещена до решения. |
| S5.2 | Нет | Consent service, encrypted broker credentials, scoped permissions, limits и sandbox. |
| S5.3 | Нет | Command journal, idempotency, reconciliation, personal/global stop и incident response. |
| S6.1 | Нет | Versioned plans и server entitlements. |
| S6.2 | Нет | Payment provider adapter, серверная сверка, webhook idempotency и документы. |
| S6.3 | Нет | Cancellation/refund workflow и отдельные статусы. |
| S6.4 | Нет | Past-due state machine, plan changes, retention policy и восстановление доступа. |

## 4. Предлагаемые домены этапа 1

До появления внешних адаптеров production-фундамент строится в таком порядке:

1. **Identity & Access:** пользователи, сессии, роли, ownership и authorization policy.
2. **Application core:** модульный монолит, доменные ошибки, миграции и unit-of-work.
3. **Security:** secret references/encryption, rate limits, audit log, retention/deletion.
4. **Operations:** environment config, backup/restore, structured logs без секретов, metrics и alerting.
5. **Data foundation:** версии снимков, provenance и контроль качества; конкретные внешние источники подключаются только на этапе 2.

Redis, Kafka, Kubernetes, ML, multiprocessing, Nuxt и pandas как ядро не добавляются. Job queue выбирается отдельным решением по фактической нагрузке; синхронные исследовательские операции не превращаются в распределённую систему по умолчанию.

## 5. Данные и хранение

Существующие `experiment_batches`, `experiments`, `runs`, `trades` сохраняют схему и чтение старых записей. Новые пользовательские сущности содержат `owner_id` или эквивалент с самого начала.

Минимальные будущие группы:

- `users`, `sessions`, `roles/permissions`, `audit_events`;
- `data_sources`, `source_documents`, `snapshots`, `field_values` с provenance;
- `instruments`, `deposit_terms`, `ofz_terms`, `metal_terms` с effective ranges;
- `calculation_methods`, `calculation_requests`, `calculation_results` с версиями;
- `accounts`, `positions`, `cash_flows`, `valuations`, `imports`;
- `target_rules`, `signals`, `signal_decisions`, `notification_preferences`;
- `strategies` как каталог ссылок на существующие versioned specs;
- automation/payment таблицы только после соответствующих условий входа.

Деньги и ставки не хранятся как binary float в новом продуктовом контуре. PostgreSQL numeric precision/scale выбирается по методике; расчётный Decimal и отображаемое округление разделены. Старые float-поля research kernel не мигрируются в рамках этого плана.

## 6. HTTP и frontend требования

- Существующие статусы 400/403/404/422 сохраняются; 401/403 для auth/ownership проектируются на этапе 1 без смешивания с CSV sandbox 403.
- API/JSON и TypeScript types обновляются вместе.
- Список рейтинга получает готовый порядок и объяснения с backend; frontend не вычисляет налоги, YTM, bootstrap, OOS или sweep.
- `null` и машинная причина имеют typed representation; `—` не используется как значение API.
- Async actions защищены от stale response и повторного запуска; внешние команды имеют idempotency key и серверный статус.
- Пользовательские финансовые данные не включаются в аналитические события по умолчанию.
- RU/EN, light/dark, keyboard, responsive и chart alternatives покрываются для новых экранов.

## 7. Security и эксплуатация

До публичного доступа обязательны:

- изоляция каждого пользовательского endpoint и object-level authorization;
- шифрование внешних токенов, минимальные scopes, отзыв и ротация;
- отсутствие секретов в логах, экспорте, аналитике, fixtures и git;
- rate limits, CSRF/CORS/security policy по выбранной auth-модели;
- миграции, backup/restore test, audit опасных действий и incident response;
- resource limits для существующих исследований и новых внешних вызовов;
- timeout/retry с идемпотентностью, карантин невалидных источников и ручной restart;
- threat modeling перед внешними счетами, платежами и особенно торговлей.

Локальный demo API и PostgreSQL не публикуются во внешнюю сеть. Этап 0 не изменяет docker compose, миграции или security-конфигурацию.

## 8. Решения, обязательные перед этапом 1

| ID | Решение | Критерий принятия |
|---|---|---|
| `ADR-NEXT-01` | Деплой и границы модульного монолита | Явные домены, локальный/тестовый/production запуск, отсутствие premature microservices. |
| `ADR-NEXT-02` | Auth/session/password/reset модель | Threat model, ownership tests, безопасные cookies/tokens и recovery. |
| `ADR-NEXT-03` | Secret management | Шифрование, ключи, ротация, логи и доступ оператора. |
| `ADR-NEXT-04` | Numeric/storage contract | Decimal, precision/scale, timezone и JSON mapping по методикам. |
| `ADR-NEXT-05` | Миграции и ownership | Все новые user-owned объекты изолированы; старые research записи сохранены. |
| `ADR-NEXT-06` | Background work | Retry, idempotency, stuck detection, resource budget; конкретная инфраструктура по нагрузке. |
| `ADR-NEXT-07` | Production observability | Без секретов/финансовых значений; actionable alerts и restore drill. |
| `ADR-NEXT-08` | Source admission | Права, rate limits, схема, freshness и fallback для каждого конкретного адаптера. |

Это вопросы следующего этапа, а не скрытые блокеры документального пакета. Они не разрешают начать production-реализацию до пользовательской проверки этапа 0.

## 9. Самопроверка шага 7

- Все S1–S6 имеют технический контур: раздел 3.
- Существующие research модули переиспользуются без нового pipeline: разделы 1–3.
- Library-first и API/frontend границы сохранены: разделы 1, 6.
- Versioning, provenance, migrations, ownership, security и observability определены: разделы 4–8.
- Production-код и миграции не изменялись.

**Итог:** критерий шага 7 выполнен; архитектурных блокеров для документального пакета нет.
