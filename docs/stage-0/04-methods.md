# Шаг 4 — расчётные методики и реестр полей

**Версия:** 1.0.0
**Ответственный:** пользователь
**Исполнитель:** Kimi Code
**Статус:** `approved`
**Основание:** полное утверждение плана пользователем 2026-11-29
**Вход:** `02-glossary.md`, `03-regulatory-matrix.md`

## 1. Общий контракт методики

Каждый расчёт получает:

- стабильный `method_id` и независимую `method_version`;
- назначение, область применимости и запрещённые интерпретации;
- обязательные и необязательные входы с типами, единицами, валютой и датами;
- формулы и порядок денежных потоков;
- налоговый режим либо явное поведение `null`;
- точность, округление, provenance и машиночитаемую причину ошибки;
- нормальные, граничные и отрицательные примеры из `04-golden-cases.json`.

Все числа в JSON — строки с десятичным представлением. Расчёты используют Decimal-эквивалент с precision 40. Денежный tolerance по умолчанию — `0.00000001`, для доходности — `0.000000000001`, если случай не задаёт свой tolerance.

Общие причины:

| Код | Условие |
|---|---|
| `INVALID_AMOUNT` | Отрицательная или нулевая база там, где требуется положительная. |
| `INVALID_PERIOD` | Даты/длительность не образуют допустимый положительный период. |
| `TAX_UNKNOWN` | Налоговый контекст или `tax_amount` не подтверждён; чистый результат `null`. |
| `FIELD_REQUIRED` | Отсутствует обязательное для выбранного режима поле. |
| `INFLATION_UNKNOWN` | Реальная доходность невозможна без инфляции за тот же горизонт. |
| `INCOMPARABLE_FLOWS` | Денежные потоки имеют несовместимые валюты/версии/горизонты. |
| `NO_UNIQUE_YTM` | Потоки не дают допустимого единственного решения. |
| `COST_BASIS_REQUIRED` | Gross/net нельзя смешивать при неизвестных расходах. |

## 2. MTH-CORE-001 — номинальная и реальная доходность

**Назначение:** сопоставить денежный результат и инфляцию за один горизонт.

**Входы:** `net_money_result`, `invested_capital > 0`, `inflation_rate` за тот же период.

```text
nominal_return = net_money_result / invested_capital
real_return = (1 + nominal_return) / (1 + inflation_rate) - 1
```

Если инфляция неизвестна, номинальный результат сохраняется, `real_return=null` с `INFLATION_UNKNOWN`. Прогноз инфляции требует `inflation_kind=forecast` и отдельной подписи. CAGR рассчитывается только по `02-glossary.md`, не подменяет доходность при промежуточных потоках.

## 3. MTH-DEP-001 — вклад с простыми процентами

**Область:** один вклад в RUB без пополнений, снятий и капитализации; договор подтверждает ACT/365F или иной явно переданный day count.

**Входы:** `principal > 0`, `annual_rate`, `actual_days >= 0`, `year_basis > 0`, `fee_amount >= 0`, `tax_amount >= 0 или null`.

```text
gross_interest = principal × annual_rate × actual_days / year_basis
gross_ending = principal + gross_interest
net_result = gross_interest - fee_amount - tax_amount
net_ending = principal + net_result
net_return = net_result / principal
```

При `tax_amount=null` поля `net_result`, `net_ending`, `net_return` равны `null`, валовой результат остаётся доступным с подписью «до налога». При нулевой ставке или нулевом числе дней процент равен нулю. Договорной ACT/366, ACT/ACT, минимальный остаток и изменение ставки применяются только через отдельные подтверждённые входы.

## 4. MTH-DEP-002 — капитализация и дополнительные потоки

**Область:** вклад с упорядоченными периодами начисления; даты, ставка и события подтверждены.

Для периода `i`:

```text
interest_i = opening_balance_i × annual_rate_i × actual_days_i / year_basis_i
balance_before_events = opening_balance_i + interest_i
closing_balance_i = balance_before_events + deposits_i - withdrawals_i - fees_i
```

Событие до начисления или после него определяется `event_order`; нельзя выбирать порядок по наиболее выгодному результату. Отрицательный остаток запрещён. Налог не вычитается из промежуточной базы, если фактически не удержан банком; он учитывается отдельно по налоговому году. Машиночитаемый нормальный пример использует 12 равных месячных периода как синтетическое допущение, а не календарное правило банка.

## 5. MTH-DEP-003 — досрочное закрытие и страховой контекст

**Досрочное закрытие:**

1. Получить из договора/банка фактический `early_redemption_amount` и все дополнительные потоки.
2. Не применять исходную ставку, если договор предусматривает пересчёт.
3. При отсутствии условий вернуть `FIELD_REQUIRED: early_redemption_amount`, без числового результата.
4. Рассчитать `net_result` по фактическим притокам/оттокам и подтверждённым расходам/налогу.

**Страховой контекст:**

```text
remaining_general_limit = max(0, verified_general_limit - eligible_existing_balance)
```

Это информационный остаток только для подтверждённых категорий средств, а не гарантия выплаты. Исключения, специальные счета, правопреемство и особые периоды требуют отдельного правила. При неизвестном банке, участии в системе страхования, лимите или составе остатков показатель `null`.

## 6. MTH-OFZ-001 — удержание ОФЗ до погашения

**Область:** выпуск с подтверждёнными фиксированными денежными потоками; переменные будущие купоны не предполагаются.

**Входы:** `quantity > 0`, `face_value`, `clean_price_fraction`, `accrued_per_unit`, `purchase_fee`, подтверждённые `coupon_schedule`, `amortization_schedule`, `redemption_amount`, `tax_amount`.

```text
clean_purchase = quantity × face_value × clean_price_fraction
accrued_purchase = quantity × accrued_per_unit
initial_outflow = clean_purchase + accrued_purchase + purchase_fee
future_inflows = Σ coupon_i + Σ amortization_i + final_redemption
gross_result = future_inflows - initial_outflow + purchase_fee
net_result = future_inflows - initial_outflow - tax_amount
net_return = net_result / initial_outflow
```

`gross_result` не содержит purchase fee; `net_result` содержит все переданные расходы. НКД не добавляется повторно к будущему купону. Амортизация уменьшает остаток номинала и последующие потоки по условиям выпуска. Отсутствующий НКД даёт `FIELD_REQUIRED: accrued_per_unit`, а не ноль.

### Доходность к погашению

Для потоков с датами решается:

```text
0 = -initial_outflow + Σ cash_flow_i / (1 + ytm)^(actual_days_i / 365.25)
```

Используется численный поиск на интервале `ytm > -1`. Если нет смены знака, есть несколько экономически допустимых решений или потоки не подтверждены, возвращается `NO_UNIQUE_YTM`. YTM относится только к заданному сценарию удержания и не гарантирует результат досрочной продажи.

## 7. MTH-OFZ-002 — досрочная продажа

```text
sale_amount = quantity × (remaining_face × scenario_clean_price_fraction + scenario_accrued_per_unit)
net_result = sale_amount - sale_fee - initial_outflow - tax_amount
```

Сценарная цена получает `price_kind=scenario` и не выдаётся за рыночный факт. Остаток номинала учитывает амортизацию. Без цены, НКД, условий выпуска или налога соответствующий результат `null`. Продажа не исполняется.

## 8. MTH-MET-001 — цифровой металл в RUB

**Область:** подтверждённая форма актива и провайдер, покупка/продажа одного количества по явным ask/bid.

**Входы:** `quantity > 0`, `buy_ask`, `sell_bid`, `buy_fee`, `sell_fee`, `tax_amount`, `asset_form`, даты владения.

```text
buy_notional = quantity × buy_ask
sell_notional = quantity × sell_bid
gross_price_result = sell_notional - buy_notional
invested_capital = buy_notional + buy_fee
net_result = sell_notional - sell_fee - buy_notional - buy_fee - tax_amount
net_return = net_result / invested_capital
```

Ask и bid не меняются местами. Нулевой результат допустим. Отсутствие налога не делает его нулевым. Если котировки в иностранной валюте, каждая сумма переводится по своему подтверждённому курсу и дате; без курса результат `INCOMPARABLE_FLOWS`.

Методика не добавляет купон и не применяет страхование вкладов. Налоговый режим ОМС, слитка, монеты или ЦФА определяется отдельно по `03-regulatory-matrix.md`.

## 9. MTH-RES-001 — существующая исследовательская семантика

Методика документирует существующий kernel и не создаёт новый pipeline:

```text
historical_gross_r = (exit_price - entry_price) / (entry_price × stop_loss_pct)
net_r = gross_r - commission_r - slippage_r
risk_amount = equity_before_trade × risk_per_trade
pnl_money = risk_amount × net_r
```

- Historical signal `t` исполняется по open `t+1`; same-close запрещён.
- `stop_loss_pct` не является исполняемым stop-loss.
- Для серии сделок gross/net mean вычисляются раздельно по одинаковой длине и cost basis.
- При пустой серии `trades=0`, `total_return=0`, trade-derived метрики `null`.
- CAGR и месячный эквивалент следуют `docs/research-model.md`; Monte Carlo без `horizon_months` не получает временную доходность.
- OOS, walk-forward и block bootstrap не меняют execution/statistics правила.

Любое численное изменение этой методики требует regression fixtures и version bump вне этапа 0.

## 10. Реестр полей

| ID | Поле | Тип / единица | Обязательность и поведение |
|---|---|---|---|
| `FLD-001` | `currency` | ISO 4217, исходно RUB | Обязательно для денег; разные валюты без курса запрещены. |
| `FLD-002` | `start_at`, `end_at` | ISO 8601 | Обязательны для горизонта; неверный порядок — `INVALID_PERIOD`. |
| `FLD-003` | `tax_amount` | Decimal, валюта результата | Подтверждённая сумма либо null; null запрещает чистый результат. |
| `FLD-004` | `tax_rule_version` | Строка + юрисдикция + дата | Обязательна для автоматического налога. |
| `FLD-005` | `inflation_rate`, `inflation_kind` | Decimal за горизонт, actual/forecast | Без значения реальная доходность null. |
| `FLD-006` | `source_id` | Стабильный ID | Обязателен для внешнего значения. |
| `FLD-007` | `as_of`, `received_at` | ISO 8601 | Обязательны для актуальности и provenance. |
| `FLD-008` | `snapshot_version` | Строка/content hash | Обязательна для воспроизводимого расчёта. |
| `FLD-010` | `principal` | Decimal RUB | >0 для вклада. |
| `FLD-011` | `annual_rate` | Decimal доля | Подтверждённые период/условия обязательны. |
| `FLD-012` | `actual_days`, `year_basis` | Целое, знаменатель дней | По договору; не выбирать по выгоде. |
| `FLD-013` | `capitalization_schedule` | Даты, ставки, порядок событий | Обязательна для капитализации. |
| `FLD-014` | `deposits`, `withdrawals` | Датированные Decimal RUB | Отсутствие событий = пустой список, неизвестное событие ≠ 0. |
| `FLD-015` | `early_redemption_amount` | Decimal RUB | Обязательна для числового досрочного закрытия. |
| `FLD-016` | `bank_id`, `insurance_status` | ID + подтверждённый статус | Без них страховой вывод null. |
| `FLD-017` | `verified_general_limit` | Decimal RUB + дата | Только актуальный подтверждённый режим. |
| `FLD-018` | `eligible_existing_balance` | Decimal RUB + состав | Агрегируется только по подтверждённым правилам. |
| `FLD-020` | `instrument_id` / ISIN | Строка | Идентифицирует конкретный выпуск. |
| `FLD-021` | `quantity` | Decimal/целое по выпуску | >0 и соответствует лоту. |
| `FLD-022` | `face_value` | Decimal RUB | С учётом амортизации где применимо. |
| `FLD-023` | `clean_price_fraction` | Decimal доля номинала | 1 = 100%; тип цены обязателен. |
| `FLD-024` | `accrued_per_unit` | Decimal RUB | Отсутствие не заменяется нулём. |
| `FLD-025` | `coupon_schedule` | Дата + Decimal RUB | Будущие переменные купоны без правила недоступны. |
| `FLD-026` | `amortization_schedule` | Дата + Decimal RUB | Влияет на остаток и последующие потоки. |
| `FLD-027` | `redemption_amount` | Decimal RUB | Подтверждается условиями выпуска. |
| `FLD-028` | `purchase_fee`, `sale_fee` | Decimal RUB | 0 только при подтверждённом отсутствии. |
| `FLD-029` | `scenario_clean_price_fraction` | Decimal + scenario/actual | Обязательна для досрочной продажи. |
| `FLD-030` | `provider_id`, `asset_form` | ID + ОМС/слиток/монета/ЦФА | Форма обязательна для налогового и правового режима. |
| `FLD-031` | `metal`, `unit` | Код металла + единица массы | Котировки должны иметь ту же единицу. |
| `FLD-032` | `buy_ask` | Decimal RUB/единица | Цена покупки пользователя. |
| `FLD-033` | `sell_bid` | Decimal RUB/единица | Цена продажи пользователя. |
| `FLD-034` | `buy_fee`, `sell_fee` | Decimal RUB | Входят в чистый результат. |
| `FLD-035` | `acquisition_date`, `disposal_date` | ISO date | Нужны для налогового срока владения. |
| `FLD-036` | `fx_rate` | Пара валют + Decimal + дата | Обязателен для конвертации каждого потока. |
| `FLD-040` | `experiment_spec` | Версионированный spec | Существующий runner. |
| `FLD-041` | `data_version` | Content hash | Обязателен для воспроизводимости. |
| `FLD-042` | `seed` | Целое | Обязателен для MC/random benchmark. |
| `FLD-043` | `gross_r` | Decimal R | Исходная сделочная статистика. |
| `FLD-044` | `commission_r` | Decimal R | Обязателен для net basis. |
| `FLD-045` | `slippage_r` | Decimal R | Обязателен для net basis. |
| `FLD-046` | `horizon_months` | Положительное целое/null | Без него MC не получает временные метрики. |

## 11. Покрытие примерами

| Методика | Нормальный | Граничный | Отрицательный / недоступный |
|---|---|---|---|
| CORE-001 | `CORE-REAL-OK` | `CORE-REAL-ZERO` | `CORE-REAL-UNKNOWN` |
| DEP-001/002 | `DEP-SIMPLE-OK`, `DEP-CAP-OK` | `DEP-ZERO` | `DEP-TAX-UNKNOWN` |
| DEP-003 | Покрытие в UX/what-if | Страховой нулевой остаток описан формулой | `DEP-EARLY-MISSING` |
| OFZ-001 | `OFZ-HOLD-OK` | `OFZ-ZERO` | `OFZ-ACCRUED-MISSING` |
| OFZ-002 | What-if формула | Нулевой результат допускается | `OFZ-EARLY-MISSING` |
| MET-001 | `METAL-OK` | `METAL-ZERO` | `METAL-TAX-UNKNOWN` |
| RES-001 | `RESEARCH-NET-OK` | `RESEARCH-EMPTY` | `RESEARCH-COST-MISSING` |

**Итог:** методики v1 воспроизводимы по формулам, обязательные поля и поведение при отсутствии данных определены; машиночитаемые случаи подготовлены для повторной проверки на шаге 8.
