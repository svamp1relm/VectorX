# Этап 2, шаг 1 — нормализованная модель данных и контракт хранения

**Версия:** 1.0.0
**Статус:** `review`
**Основание:** `docs/stage-2-plan.md` шаг 1, `docs/stage-0/02-glossary.md`,
`docs/stage-0/04-methods.md` (реестр FLD-001–FLD-046), `docs/stage-0/05-sources.md`,
`docs/stage-0/07-implementation-map.md` (ADR-NEXT-04).

## 1. Доменный модуль

Контур данных размещается в `src/vectorx/catalog/` (решение D-202, закрывает Q-202).
Хранилище — `src/vectorx/storage/postgres/catalog_models.py` и
`catalog_repository.py`; HTTP — `api/routers/catalog.py`. Исследовательское ядро и
его CSV-адаптер (SRC-011) не изменяются; float-поля research kernel не мигрируются.

## 2. Numeric/Storage-контракт (ADR-NEXT-04, закрывает Q-201)

| Назначение | Домен (Python) | PostgreSQL | Примеры полей |
|---|---|---|---|
| Деньги | `Decimal`, строка в JSON | `numeric(38, 8)` | `principal`, `face_value`, `ask`, `bid`, `redemption_amount`, суммы купонов |
| Ставки и доли | `Decimal`, строка в JSON | `numeric(38, 18)` | `annual_rate`, `clean_price_fraction`, ключевая ставка, ИПЦ |
| Количество | `Decimal`, строка в JSON | `numeric(38, 8)` | `quantity` (дробность — только по условиям инструмента) |
| Курсы валют | `Decimal`, строка в JSON | `numeric(38, 12)` | `fx_rate` |

- Расчёты — десятичная арифметика с контекстом precision 40 (`04-methods.md` раздел 1);
  внутренние значения не округляются после каждой операции.
- Денежный tolerance по умолчанию `0.00000001`, доходности — `0.000000000001`;
  шкала 8/18 покрывает оба.
- Отображаемое округление (копейки, `ROUND_HALF_UP`) — только представление, в
  хранении и сортировке не используется.
- Валюта (ISO 4217) — обязательная часть денежного поля; сложение разных валют без
  подтверждённого курса и даты отклоняется с `INCOMPARABLE_FLOWS`.
- Даты — `date`, моменты — `timestamptz` (хранение UTC, исходный часовой пояс в
  provenance снимка).

## 3. Слои данных

```text
data_sources (реестр SRC-001…SRC-012 + admission)
    ↓ регистрирует
source_documents (документ владельца: url/дата/версия/hash)  ── owner-scoped
    ↓ порождает (idempotent по content_hash)
snapshots (неизменяемый снимок: as_of, received_at, payload, status)
    ↓ нормализуется (normalization_version)
field_values (значение поля FLD-xxx + provenance)  →  entity tables
    ↓ read model
статусы ok | partial | stale | quarantined + машинная причина
```

Исправление источника = новый документ и новый снимок (новый `content_hash`);
старый снимок сохраняется с provenance. Повторный импорт того же содержимого
возвращает существующий снимок — дубликаты не создаются.

## 4. Таблицы

### Реестр и provenance

- `data_sources(id, code UNIQUE, name, admission JSONB NULL, created_at)` —
  заполняется миграцией из реестра `05-sources.md`; `admission` фиксирует права,
  лимиты, retry/timeout, схему ответа, freshness threshold и правила карантина
  (см. `02-source-admission.md`).
- `source_documents(id, source_id FK, owner_id FK NULL, url NULL,
  document_date NULL, document_version NULL, content_hash, description,
  created_at; UNIQUE(source_id, owner_id, content_hash))`. Для SRC-003/SRC-005
  поля `url`, `document_date`, `document_version` обязательны — иначе значения
  получают статус `unknown` и в расчёт не идут.
- `snapshots(id, source_id FK, document_id FK NULL, owner_id FK NULL,
  content_hash, as_of, received_at, status ENUM('ok','quarantined'),
  status_reason, payload JSONB, normalization_version, created_at;
  UNIQUE(source_id, owner_id, content_hash))`.
- `field_values(id, snapshot_id FK CASCADE, entity_kind, entity_ref,
  field_code, value_numeric numeric(38,18) NULL, value_text NULL, value_date
  NULL, currency NULL, status, status_reason)`. `value_numeric NULL` +
  `status_reason='FIELD_REQUIRED'` — отсутствие значения; ноль не подставляется.

### Справочники и условия (версионированные)

Каждая условная сущность: `valid_from`/`valid_to` (effective-диапазон действия
условий), `snapshot_id` (источник), `version` (номер редакции), `supersedes_id`
(предыдущая редакция). Редактирование создаёт новую строку и закрывает диапазон
предыдущей — история не переписывается.

- `banks(id, name, created_at)` — общий справочник.
- `brokers(id, name, created_at)` — общий справочник.
- `instruments(id, isin UNIQUE, kind, name, currency, issuer, created_at)` —
  справочник ценных бумаг.
- `accounts(id, owner_id FK NULL, kind, name, currency, created_at)` — только
  ссылочный тип; контур капитала — этап 4.
- `deposit_terms(id, bank_id FK, product_name, owner_id FK NULL, currency,
  annual_rate numeric(38,18) NULL, year_basis INT NULL, capitalization JSONB NULL,
  early_redemption_terms JSONB NULL, insurance_status, valid_from, valid_to NULL,
  snapshot_id FK, version, supersedes_id NULL, created_at)`.
  `annual_rate NULL` = ставка `unknown` (нет подтверждённого документа).
- `ofz_terms(id, instrument_id FK, face_value numeric(38,8), currency,
  issue_date, maturity_date, redemption_amount numeric(38,8) NULL,
  coupon_schedule JSONB, amortization_schedule JSONB, valid_from, valid_to NULL,
  snapshot_id FK, version, supersedes_id NULL, created_at)`.
- `ofz_events(id, instrument_id FK, kind ENUM('amortization','offer','default'),
  event_date, payload JSONB, snapshot_id FK, created_at)` — корпоративные
  действия как версионированные события выпуска.
- `metal_terms(id, provider_name, owner_id FK NULL, metal, unit, asset_form,
  ask numeric(38,8) NULL, bid numeric(38,8) NULL, currency, valid_from,
  valid_to NULL, snapshot_id FK, version, supersedes_id NULL, created_at)`.
  Учётные цены CBR (SRC-004) сюда не записываются — только ask/bid провайдера.
- `quotes(id, instrument_id FK NULL, metal NULL, unit NULL, price_kind
  ENUM('actual','scenario','reference'), price numeric(38,18), currency, as_of,
  snapshot_id FK, owner_id FK NULL, created_at)`. `reference` — справочный
  контекст (учётные цены CBR); никогда не подменяет ask/bid провайдера.
- `tax_rules(id, kind, jurisdiction, rule_version, valid_from, valid_to NULL,
  payload JSONB, snapshot_id FK, created_at)` — выбор по дате расчёта; смена
  режима создаёт новую строку, старые расчёты не переписываются.
- `tariff_rules(id, subject_kind, subject_ref, rule_version, valid_from,
  valid_to NULL, payload JSONB, snapshot_id FK, created_at)` — тарифы банков и
  брокеров по той же модели версий.
- `calendar_days(id, calendar_id, day, kind ENUM('workday','weekend','holiday'),
  snapshot_id FK; UNIQUE(calendar_id, day, snapshot_id))` — календарь из
  подтверждённого снимка; перенос нерабочего дня только по правилу инструмента.

`owner_id` — `FK users.id ON DELETE SET NULL`, nullable: legacy/локальный режим
без auth сохраняет `NULL`; в auth-режиме чужие строки неотличимы от
несуществующих (404), как в этапе 1.

## 5. Покрытие карты полей FLD-001–FLD-046

| Поля | Представление |
|---|---|
| FLD-001 валюта | `currency` во всех денежных полях и entity-таблицах |
| FLD-002 горизонт | входы расчётов этапа 3; в этапе 2 — `valid_from/valid_to`, `as_of` |
| FLD-003/004 налог | `tax_rules` + подтверждённый `tax_amount` как `field_values` (`FLD-003`) |
| FLD-005 инфляция | `field_values`/`quotes`-независимое поле; `inflation_kind` actual/forecast |
| FLD-006–008 provenance | `data_sources`, `snapshots.as_of/received_at/content_hash` |
| FLD-010–018 вклады | `deposit_terms` + `field_values` (в т.ч. `early_redemption_amount`, страховой контекст) |
| FLD-020–029 ОФЗ | `instruments` + `ofz_terms` + `ofz_events` + `quotes` (price_kind) |
| FLD-030–036 металлы | `metal_terms` (provider, asset_form, metal, unit, ask/bid) + `field_values` (fx_rate) |
| FLD-040–046 исследования | существующее ядро и CSV-адаптер без изменений (SRC-011) |

Любое отсутствующее значение представимо как `NULL` + машинная причина
(`FIELD_REQUIRED`, `TAX_UNKNOWN`, `INFLATION_UNKNOWN`, …) — нулевые подстановки
запрещены во всех слоях.

## 6. Версии

- `snapshot_version` = `snapshots.content_hash` (SHA-256 канонического payload).
- `normalization_version` — константа нормализатора (`1.0.0`); изменение правил
  нормализации = новая версия, старые снимки не перенормализуются молча.
- `tax_rule_version`/`rule_version` — строки с юрисдикцией и датой действия.
- Package version (`pyproject.toml`) независима; численная семантика research
  kernel не меняется, regression fixtures сохраняются.
