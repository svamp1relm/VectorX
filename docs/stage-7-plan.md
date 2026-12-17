# Этап 7 — детальный план sandbox-автоматизации выбранных стратегий

**Версия:** 0.1.0
**Статус:** `approved` (go/no-go и старт по явному решению пользователя 2026-12-15, D-701)
**Владелец и утверждающий:** пользователь
**Исполнитель:** Kimi Code

## Назначение

Документ детализирует этап 7 из `docs/product-roadmap.md` по порядку работ из
`docs/plans/sequential-development-plan.md`. Первая реализация сознательно
ограничена локальным sandbox-контуром: пользователь явным образом включает
выбранную версию стратегии, получает backend-generated сигнал из проверенного
снимка, проходит pre-trade проверки и идемпотентную команду через
`SandboxBrokerAdapter`, а персональная/глобальная стоп-кнопка и append-only
журнал фиксируют каждое состояние.

Production-подключение к официальному торговому API, pilot и real orders в этом
этапе не включаются: независимый security review, penetration test, выбор
провайдера, отдельный incident-response протокол и повторная приёмка остаются
обязательными gate'ами.

Основание: сценарии будущей автоматизации (`docs/stage-0/01-scenarios.md`,
S5.1–S5.3), глоссарий (`docs/stage-0/02-glossary.md`, §9, §12), регуляторная
матрица, архитектура `docs/architecture.md`, явный выбор версии стратегии
этапа 6 (D-605), фоновые задания и ownership-изоляция этапа 1.

Состояние выполнения фиксируется в `docs/stage-7/00-register.md`.

## Правила выполнения

1. Шаги выполняются в порядке `docs/plans/sequential-development-plan.md`,
   раздел «Этап 7». После старта этапа шаги выполняются подряд без промежуточных
   согласований; каждый шаг проходит проверки из `AGENTS.md`.
2. v1 работает только с провайдером `sandbox`. Сетевые вызовы, официальные
   биржевые API, live-данные, real orders, WebSocket, CCXT, MEXC и передача
   денег VectorX запрещены. Торговые API-токены не запрашиваются и не хранятся.
3. Library-first: домен этапа — `src/vectorx/automation/`, PostgreSQL —
   `src/vectorx/storage/postgres/automation_*`, HTTP — `api/routers/automation.py`,
   frontend — только отображение и typed fetch. Frontend не вычисляет сигнал,
   pre-trade проверки, лимиты или статусы исполнения.
4. Сигнал создаётся только backend'ом из user-owned снимка и выбранной версии
   стратегии. Historical semantics сохраняется: сигнал свечи `t` оценивается по
   open `t+1`; same-close execution запрещена. Устаревший или неполный снимок
   блокирует команду.
5. Явное включение автоматизации — отдельное подтверждение конкретной версии
   стратегии, символа, счёта sandbox, лимитов и свежести данных. `pause`,
`resume`, `stop`, отмена и global stop — отдельные действия; повтор стопа
   идемпотентен.
6. Pre-trade проверки и идемпотентность выполняются до адаптера: active config,
   отсутствие стопов, allowed symbol, лимиты order/daily/gross, свежесть данных
   и уникальность `(config_id, idempotency_key)`. Повтор ключа не создаёт
   второй ордер.
7. Журнал append-only: конфигурация, сигнал, решение, команда, адаптер,
   ордер, исполнение, отмена, сверка, стоп и ошибки. Существующие эксперименты
   не пересчитываются.
8. Read-only и торговые права не смешиваются. В sandbox отдельные торговые
   права не запрашиваются; вывод средств недоступен. Production API-права
   остаются вне v1.
9. Статусы external-исполнения моделируются явно: `filled`,
   `partially_filled`, `canceled`, `failed`, `unknown`; unknown не считается
   успехом. Сверка и отмена — отдельные действия, сбой отмены не выдаётся за
   отмену.
10. Независимый security review и penetration test не имитируются и не
    объявляются выполненными. Production rollout остаётся заблокированным до
    отдельных sign-off'ов.

## Шаг 1. Домен автоматизации, gate-статусы и adapter contract

**Результат:** `src/vectorx/automation/` с immutable контейнерами,
машинно-читаемыми ошибками, contract repository и `BrokerAdapter` protocol.
`SandboxBrokerAdapter` — единственный v1-адаптер; external adapter не создаётся.

**Критерий:** library-модуль не зависит от FastAPI, Vue, SQLAlchemy; контракт
поддерживает submit/status/cancel и явные unknown/partial/fill состояния.

## Шаг 2. Хранилище и миграция

**Результат:** таблицы `automation_configs`, `automation_orders`,
`automation_events`, `automation_global_stops`; unique idempotency key,
owner_id, append-only events, targeted reads и PostgreSQL-реализация
`AutomationRepository`.

**Критерий:** повторный command с тем же ключом возвращает существующий ордер;
журнал не удаляется при стопе; изоляция owner'ов проверена.

## Шаг 3. Явная конфигурация и включение

**Результат:** создание конфигурации sandbox: версия стратегии, snapshot,
allowed symbols, account ref, order quantity и лимиты. Активация требует
подтверждения и совпадения с последним явным выбором версии стратегии.
`pause`, `resume`, personal stop и global stop реализованы отдельно.

**Критерий:** неподтверждённая активация, несовпадающая версия, пустые
инструменты, неположительные лимиты и external provider отклоняются.

## Шаг 4. Backend-generated сигнал и pre-trade

**Результат:** сигнал формируется из сохранённого снимка и strategy spec;
используется последний сигнал, для которого существует следующая open. Проверяются
freshness, allowed symbol, daily/gross/order лимиты, active/stop-статусы и
idempotency.

**Критерий:** HOLD не создаёт команду; same-close signal не исполняется;
устаревшие данные и превышение лимитов блокируют команду с machine reason.

## Шаг 5. Идемпотентные команды и sandbox execution

**Результат:** команда проходит pre-trade, получает stable key, сохраняется
до submit, отправляется в `SandboxBrokerAdapter`, получает external id, fill
state и journal events. Результат возвращается без создания второго ордера
при retry.

**Критерий:** одинаковый idempotency key не дублирует ордер даже при повторе;
адаптерные ошибки журналируются и не помечаются как success.

## Шаг 6. Сверка, частичные исполнения, отмена и unknown

**Результат:** явные `reconcile` и `cancel` для ордера: сверка локального
статуса с adapter, обработка partial fill, failed, canceled и unknown.
Неизвестный статус остаётся unknown и создаёт событие рассинхронизации.

**Критерий:** сбой отмены не меняет статус на canceled; повторная сверка
журналируется; partial fill сохраняет filled quantity.

## Шаг 7. HTTP API и ownership

**Результат:** `/automation/*`: readiness, configs, activation/pause/resume/
stop, global stop, command, orders, reconcile, cancel, journal. Доменные ошибки
— 400, отсутствующие сущности — 404, sandbox/production violations — 403,
schema errors — 422.

**Критерий:** API/JSON и TypeScript types синхронны; владение проверяется;
global stop защищён от не-admin в auth-режиме.

## Шаг 8. Frontend и UX-приёмка

**Результат:** `AutomationView.vue`: gate-статусы, sandbox-only предупреждение,
создание/активация конфигурации, команды, reconcile/cancel, стоп, журналы,
статусы и лимиты.
Нет вычислений сигнала или риска на frontend.

**Критерий:** S5.1–S5.3 покрыты component/E2E; UI показывает, что production
и real orders недоступны.

## Шаг 9. Threat model и security-контроль

**Результат:** `docs/stage-7/02-security.md`: доверенные границы, угрозы,
контроли, abort conditions, incident-response требования и явные оставшиеся
production gates. Код проверяется на отсутствие токенов, внешних сетевых
вызовов и скрытых прав.

**Критерий:** независимый review и penetration test зафиксированы как
обязательные открытые пункты, а не как выполненные.

## Шаг 10. Проверки и приёмка

**Результат:** backend, repository, API, component и browser E2E тесты;
обновление `docs/architecture.md`, `docs/api.md`, `docs/data-guide.md`,
`docs/research-model.md` и `CHANGELOG.md`; полные проверки из `AGENTS.md`.

**Критерий:** повторные запросы не создают лишних ордеров; стоп-кнопка
проверена end-to-end; статусы сверяются; production rollout остаётся
заблокирован до отдельных разрешений.

## Открытые production gate'ы

| Gate | Статус v1 |
|---|---|
| Продуктовый go/no-go | получен для sandbox; production отдельно |
| Регуляторный go/no-go | получен для sandbox; external execution отдельно |
| Архитектурный go/no-go | получен для sandbox/adapter contract |
| Security go/no-go | sandbox approved; независимый review и pentest обязательны для production |
| Provider selection | не выбран; official API adapter не реализован |
| Pilot | заблокирован до security sign-off |
