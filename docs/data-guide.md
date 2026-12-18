# VectorX — руководство по историческим данным

## CSV-контракт

Обязательные колонки в фиксированных именах:

```text
timestamp,open,high,low,close,volume
```

Требования:

- UTF-8 и непустой набор data rows;
- ISO 8601 timestamp обязательно с timezone, предпочтительно UTC;
- timestamps строго возрастают, дубликаты запрещены;
- OHLC конечные и строго положительные;
- `low <= open,close <= high` и `low <= high`;
- volume конечный и неотрицательный;
- отсутствующие/некорректные поля вызывают `InvalidMarketDataError`.

Gap detection поддерживается библиотекой через expected interval. Пропуски не исправляются и не
интерполируются автоматически.

## Источники данных

Локальный/legacy source — `CsvDataSource`. Встроенные BTC/ETH/SOL 1h CSV являются локальными
снимками, не live-feed. Обновление данных означает новый файл/снимок и новый content hash.
Продуктовый режим этапа 6 использует `research_market_data_snapshots`: пользователь явно
импортирует проверенный CSV через `/research/market-data`, API валидирует OHLCV, сохраняет
нормализованные свечи и SHA-256 исходного content. Прямых биржевых адаптеров и live-feed нет.

## Каталог вкладов пилота

Пилот сбережений использует те же принципы версионированных снимков: `content_hash`,
`as_of`/`received_at`, source code, документ, статусы качества и history of superseded
versions. Общие условия банков публикуются отдельной записью
`deposit_publications`; импорт, проверка и доступ к сравнению не одно и то же действие.
Расширение схемы вкладов пилота подняло `normalization_version` каталога до `1.1.0`.

Личный ввод участника (`SRC-010`) и синтетический набор
`configs/savings-pilot/demo-deposit-catalog.json` (а для E2E повторного
сравнения — `demo-deposit-catalog-v2.json`) не становятся общими условиями банков.
Демо-набор помечен `"demo": true`, доступен команде
`vectorx savings-pilot seed-demo` только в development/test и загружается
`scripts/seed_demo.sh`. Реальные источники и операторы фиксируются в реестре пилота
до допуска данных.

Сравнение пилота выбирает версию, действующую на дату открытия, и проверяет её
freshness на текущую дату. Будущая версия не скрывает действующую до начала
своего срока. Основной расчёт — `MTH-SAV-CMP-001` v1.0.0 поверх методов
`MTH-DEP-001`/`MTH-DEP-002`; при договорном округлении метод возвращает версию
1.1.0. Результат приводится до налога, налог остаётся неизвестным.

### Записанные вклады участников

Фактический вклад участника — не общий каталог и не расчётный результат. Он
записывается в `capital_accounts` / `capital_positions`; срок, продукт, статус
и опциональная ссылка на опубликованную версию условий хранятся в
`capital_deposit_records`, а история метаданных — в
`capital_deposit_record_versions`. Размещённая сумма не дублируется: её
единственный источник — `capital_position_versions.quantity`. Расчётная сумма
к окончанию не подставляется вместо договора и не добавляется второй раз к
стоимости позиции.

Идемпотентный ключ записи ограничен владельцем и сопровождается hash тела
запроса. Миграция `e4b7d2a9c6f8` сохраняет legacy-позиции вида `deposit`
и оставляет их дату окончания `null`; участник может дополнить её явным
исправлением. Переход даты окончания не создаёт денежный поток, продление или
закрытие — эти действия выполняет только участник.

Напоминание пилота — тоже записанный факт поведения участника, а не банковское
условие. `savings_notification_prefs` хранит включённость внутренних
уведомлений, а `savings_notifications` — уникальное событие по владельцу,
записи вклада и текущему сроку. Статусы `read`/`inactive` и `read_at`
сохраняют историю; внешние каналы уведомлений не используются.

`CsvDataSource.load_with_version()` читает один byte snapshot, из которого получает одновременно candles
и SHA-256. Runner использует этот метод, поэтому `data_version` соответствует именно обработанным bytes.
При historical API лимит candles проверяется во время чтения.

## Stored market-data snapshots

POST `/research/market-data` требует:

- `symbol` и `timeframe`;
- `market`: `equities` или `crypto` (`crypto` помечен experimental);
- `source_code`: `SRC-010` (пользовательский проверенный снимок) или `SRC-011`
  (CSV research kernel);
- `calendar_id`: для v1 — `MOEX`/`user-managed` для акций или `24x7`/`user-managed`
  для криптовалют;
- timezone-aware `as_of`;
- исходный CSV `content`.

Снимок привязан к владельцу в auth-режиме; чужой или отсутствующий id возвращает 404.
Historical spec ссылается на него как `data.source="snapshot"` + `data.snapshot_id`.
Эксперимент хранит content hash в `data_version`; повторный запуск того же spec
загружает ту же версию снимка.

Sandbox-автоматизация этапа 7 использует только эти же stored snapshots. Отдельных
live-данных, market-data polling или биржевых API не появляется. Конфигурация хранит
`snapshot_id`, allowed symbols и `max_data_age_minutes`; команда блокируется, если
снимок старше разрешённого возраста. В journal и ордере сохраняются `signal_id`,
`source_data_version` (content hash), время сигнала и время исполнения по open `t+1`.

## CSV sandbox в HTTP API

По умолчанию API разрешает только `configs/experiments/data`. Каталог можно задать:

```bash
export VECTORX_DATA_ROOT=/absolute/path/to/market-data
```

Пути с `..`, абсолютные пути и symlinks, ведущие вне resolved root, получают 403. Это ограничение
применяется к create/rerun/batch/OOS/robustness API. CLI и библиотечный `CsvDataSource` остаются
универсальными и не зависят от HTTP sandbox.

## Time ranges

OOS и walk-forward используют timezone-aware ISO timestamps. Границы `slice_market_data` inclusive.
Train/test OOS не пересекаются: `test_start > train_end`. Перед test start разрешены только candles для
indicator warm-up; их сделки/PnL не входят в scored result.

В web-формах используются нативные `datetime-local` controls: дату и время можно выбрать в календаре или
ввести вручную. Значение интерпретируется в часовом поясе устройства и перед API-запросом преобразуется в
UTC ISO 8601; сам API по-прежнему требует явный timezone.

## Версионирование и замена данных

Не перезаписывайте файл или снимок молча, если нужно сравнивать эксперименты между собой: content hash изменится,
и это будет видно в provenance. Для повторяемых исследований храните исходные снимки и фиксируйте путь,
hash и spec в export.
