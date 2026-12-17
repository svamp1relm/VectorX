# Этап 7 — реестр решений и статусов

Основание: `docs/stage-7-plan.md` версии 0.1.0. Этап начат по явному
пользовательскому go/no-go; шаги выполняются подряд, каждый инкремент проходит
проверки из `AGENTS.md`.

## Решения

| ID | Решение | Дата |
|---|---|---|
| D-701 | Пользователь дал явное согласие на старт этапа 7 и принял предложенные ограничения. Старт ограничен sandbox: external API, pilot и real orders не разрешены. | 2026-12-15 |
| D-702 | Продуктовый, регуляторный и архитектурный go/no-go получены только для локального sandbox. Security production sign-off не имитируется. | 2026-12-15 |
| D-703 | Доменный модуль — `src/vectorx/automation/`; PostgreSQL — `automation_*`; HTTP — `api/routers/automation.py`; frontend — `AutomationView.vue`. | 2026-12-15 |
| D-704 | v1-провайдер только `sandbox` через `SandboxBrokerAdapter`; официальные торговые API, токены и внешние вызовы не реализуются. | 2026-12-15 |
| D-705 | Команда идемпотентна по unique `(config_id, idempotency_key)`; повтор возвращает существующий ордер и не вызывает adapter повторно. | 2026-12-15 |
| D-706 | Сигнал генерируется backend'ом из user-owned snapshot и выбранной strategy spec; последний same-close сигнал не исполняется, используется сигнал `t` с open `t+1`. | 2026-12-15 |
| D-707 | Личный и глобальный стоп разделены. Global stop требует admin в auth-режиме; повтор стопа идемпотентен и сохраняет журнал. | 2026-12-15 |
| D-708 | Независимый security review, penetration test, provider selection, pilot и production rollout остаются открытыми gate'ами. | 2026-12-15 |
| D-709 | PostgreSQL-модель: `automation_configs`, `automation_orders`, `automation_events`, `automation_global_stops`; миграция `b8a4f3d910c2`. Идемпотентность enforced unique `(config_id, idempotency_key)`, журнал append-only. | 2026-12-16 |
| D-710 | Pre-trade v1 выполняется в `AutomationService` до адаптера: active/personal/global stop, allowed symbol, freshness, order/daily/gross/count limits. Отклонённые команды не доходят до adapter; ошибки и HOLD журналируются. | 2026-12-16 |
| D-711 | `SandboxBrokerAdapter` детерминированно исполняет команду локально и не хранит состояние внешней системы. Кастомные тестовые адаптеры проверяют partial/unknown и неудачную отмену без изменения численных результатов исследовательского ядра. | 2026-12-16 |
| D-712 | HTTP API `/automation/*` и TypeScript types обновлены вместе. Доменные ошибки — 400, отсутствие — 404, global/provider violations — 403, schema — 422. | 2026-12-16 |
| D-713 | UI — `AutomationView.vue`: gate'ы, sandbox-only предупреждение, создание/активация, команда, personal/global stop, ордера и journal. Frontend не вычисляет сигнал, лимиты или статус исполнения. | 2026-12-16 |
| D-714 | Threat model зафиксирован в `docs/stage-7/02-security.md`; независимый review/pentest и incident-response production протокол остаются Q-701–Q-703, не имитируются. | 2026-12-16 |
| D-715 | Этап 7 переведён в `review`: все шаги реализованы в sandbox-границе; полные проверки и browser E2E зелёные. Пользовательская приёмка ожидается. | 2026-12-16 |
| D-716 | E2E-стек этапа 7 использует ephemeral PostgreSQL volume (`docker compose down -v` в cleanup), чтобы global stop и тестовые конфигурации не переносились между запусками. | 2026-12-16 |

## Открытые вопросы

| ID | Вопрос | Статус |
|---|---|---|
| Q-701 | Выбор официального торгового провайдера и API. | `open` — external adapter не реализуется |
| Q-702 | Независимый security review и penetration test. | `open` — обязательны до pilot/production |
| Q-703 | Incident-response операционный протокол production. | `open` — sandbox-контур ограничен локальным journal |

## Статусы шагов

| Шаг | Результат | Статус |
|---|---|---|
| 1 | Домен, ошибки, repository contract и `BrokerAdapter` protocol — `src/vectorx/automation/` | `review` |
| 2 | PostgreSQL-модели, миграция `b8a4f3d910c2` и `PostgresAutomationRepository` | `review` |
| 3 | Явная конфигурация, activation/pause/resume/personal stop/global stop | `review` |
| 4 | Backend signal по next-open и pre-trade checks | `review` |
| 5 | Идемпотентная sandbox command и adapter state | `review` |
| 6 | Reconcile/cancel/partial/unknown | `review` |
| 7 | HTTP API `/automation/*`, ownership и TypeScript types | `review` |
| 8 | `AutomationView.vue` и UX-приёмка | `review` |
| 9 | Threat model и security gate'ы — `docs/stage-7/02-security.md` | `review` |
| 10 | Тесты, документация и полные проверки | `review` |

`pending` — шаг не начат.
`review` — самопроверка исполнителя с зелёными проверками.
`approved` появляется только после проверки пользователя.

## UX-приёмка (шаг 8)

Основание: сценарии S5.1–S5.3 и `docs/accessibility-checklist.md`. Покрытие:
`tests/api/test_automation.py`, `web/src/components/AutomationView.test.ts`
и `web/e2e/automation.spec.ts`.

- **UX-S5-01 (доступность)**: UI показывает все go/no-go gate'ы, явное
  sandbox-only предупреждение, `production_available=false` и риски. Включение
  требует отдельного подтверждения; отсутствие security production sign-off не
  скрывается.
- **UX-S5-02 (включение и команда)**: пользователь создаёт draft с точной версией
  стратегии, snapshot, allowed symbols и лимитами; активация требует confirm.
  Команда генерируется backend'ом, повтор idempotency key не создаёт второй ордер.
- **UX-S5-03 (стоп и сбой)**: personal stop идемпотентен, global stop требует
  подтверждения (admin в auth-режиме), обе блокируют новые команды. Unknown и
  partial остаются видимыми; сбой отмены не выдаётся за canceled.

## Проверки

| Проверка | Результат |
|---|---|
| `uv run pytest` | 738 passed, 3 skipped |
| `uv run ruff check .` | passed |
| `cd web && npm test` | 113 tests passed |
| `cd web && npm run build` | passed |
| `cd web && npm audit --omit=dev` | 0 vulnerabilities |
| `alembic upgrade head` | passed (E2E-стек, migration `b8a4f3d910c2`) |
| `docker compose config` | passed |
| `cd web && npx playwright install chromium` | passed (`PLAYWRIGHT_BROWSERS_PATH=/tmp/ms-playwright`) |
| `./scripts/e2e.sh` | 14/14 Playwright tests passed |
