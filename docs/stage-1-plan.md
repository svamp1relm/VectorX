# Этап 1 — детальный план production-архитектуры и мультипользовательского фундамента

**Версия:** 0.1.0
**Статус:** `review`
**Владелец и утверждающий:** пользователь
**Исполнитель:** Kimi Code

## Назначение

Документ детализирует этап 1 из `docs/product-roadmap.md` по порядку работ из
`docs/plans/sequential-development-plan.md`. Результат этапа — безопасная основа
публичного продукта: пользователи, аутентификация, изоляция данных, защита секретов,
разделённые окружения, резервное копирование и идемпотентные фоновые обновления.

Текущее состояние выполнения зафиксировано в `docs/stage-1/00-register.md`.

## Правила выполнения

1. Шаги выполняются в порядке `docs/plans/sequential-development-plan.md`, раздел «Этап 1».
2. Сохраняется library-first: домен — `src/vectorx/`, хранилище — `src/vectorx/storage/postgres/`,
   HTTP — `api/`. Исследовательская численная семантика не меняется; regression fixtures сохранены.
3. Redis/Kafka/job queue не добавляются; фоновая инфраструктура проектируется отдельным решением (шаг 7).
4. Каждое репозиторное изменение проходит проверки из `AGENTS.md`.
5. Локальный demo-режим (`VECTORX_ENV=development`) остаётся рабочим без auth до конца этапа;
   обязательная аутентификация включается окружением (`staging`/`production`) или
   `VECTORX_AUTH_REQUIRED=true`.

## Шаг 1. Архитектура модульного монолита и внутренние контракты

**Результат:** `docs/stage-1/01-architecture.md` — границы доменов (identity, security,
research, storage, api) и правила зависимостей между ними.

**Статус:** выполнено в инкременте 1.

## Шаг 2. Пользователи, аутентификация, сессии, восстановление доступа

**Результат:**

- Домен `src/vectorx/identity/`: пользователи, роли (`user`, `admin`), PBKDF2-хэширование
  паролей (stdlib), непрозрачные bearer-сессии с SHA-256 digest, токены восстановления,
  audit-события; контракт хранилища — `IdentityRepository`.
- Адаптер `src/vectorx/storage/postgres/identity_repository.py` и миграция
  `b7e3a10f9c24` (таблицы `users`, `sessions`, `password_reset_tokens`, `audit_events`).
- HTTP `api/routers/auth.py`: `POST /auth/register`, `POST /auth/login`,
  `POST /auth/logout`, `GET /auth/me`, `POST /auth/password-reset/request`,
  `POST /auth/password-reset/confirm`.
- Смена пароля отзывает все сессии пользователя. Доставка reset-токена по email —
  отдельный результат шага 6 (mailer); вне `production` токен возвращается в ответе.

**Статус:** выполнено в инкременте 1. Открыто: создание первого admin-пользователя
(сейчас — прямым SQL, зафиксировано в `02-security-model.md`), mailer.

## Шаг 3. Ownership, роли и проверки доступа

**Результат:**

- `owner_id` у `experiments` и `experiment_batches` (nullable; legacy-строки без владельца
  не переписываются и видны только в режиме без auth и admin-роли).
- Все чтения/записи экспериментов и батчей в API принимают owner-scope из `AuthContext`;
  admin — unscoped. Тесты изоляции: `tests/api/test_auth.py`.

**Статус:** выполнено в инкременте 1. Открыто: owner-scope для будущих пользовательских
сущностей этапов 2+ (счета, источники, уведомления) по мере их появления; административные
эндпоинты поддержки (просмотр audit log через HTTP).

## Шаг 4. Защита секретов, rate limiting, audit log, политика персональных данных

**Результат:**

- `src/vectorx/security/secrets.py` — Fernet-шифрование секретов покоя
  (`VECTORX_SECRET_KEY`), назначение — учётные данные внешних API этапа 2.
  Ротация ключей — отдельная работа.
- `src/vectorx/security/rate_limit.py` — sliding-window лимитер; применён к
  `/auth/*` (register/login/logout/reset) по IP клиента, ответ 429.
- Audit log чувствительных действий — таблица `audit_events`, запись успехов и отказов
  register/login/logout/reset (см. шаг 2).
- Политика хранения/удаления персональных данных — `docs/stage-1/02-security-model.md`.

**Статус:** выполнено в инкременте 1. Открыто: rate limiting остальных публичных
эндпоинтов при появлении внешнего контура; ротация `VECTORX_SECRET_KEY`.

## Шаг 5. Окружения development/test/staging/production и миграции

**Результат:**

- `src/vectorx/environments.py`: `VECTORX_ENV` (default `development`),
  `VECTORX_AUTH_REQUIRED` как явный override; auth обязателен в `staging`/`production`.
- Миграции остаются в Alembic; новая ревизия `b7e3a10f9c24` проверена upgrade/downgrade
  на эфемерном кластере в тестах.

**Статус:** выполнено в инкременте 1. Открыто: полный набор конфигураций
staging/production (параметры БД, лимиты пула, CORS) — при появлении этих окружений.

## Шаг 6. Резервное копирование, восстановление, логи, метрики, alerting

**Результат:** `scripts/backup.sh` — pg_dump с ротацией. Проверка восстановления
автоматизирована (инкремент 2): `scripts/restore-check.sh` — восстановление в
scratch-БД, сверка миграций и счётов строк, smoke-сценарий API на копии; CI job
`restore-check` (`.github/workflows/ci.yml`). Порядок зафиксирован в
`docs/stage-1/02-security-model.md`.

**Открыто:** централизованные логи без секретов, метрики/alerting, mailer для
восстановления доступа (Q-102).

## Шаг 7. Идемпотентные фоновые обновления

**Результат (инкремент 3):** проект `docs/stage-1/03-background-jobs.md` утверждён
пользователем и реализован (D-114): домен `src/vectorx/jobs/`, таблица `jobs`
(миграция `c3e9d47a2b51`), захват `FOR UPDATE SKIP LOCKED`, идемпотентность по
натуральным ключам, retry/backoff/failed, requeue зависших; типы `audit_retention`
(ежесуточно) и `session_cleanup` (ежечасно); CLI `vectorx jobs run-due` для
внешнего планировщика. Redis/Kafka не добавляются.

## Шаг 8. Тесты изоляции, security review, проверка восстановления

**Результат:** тесты изоляции пользователей (`tests/api/test_auth.py`:
владелец/чужой/admin/legacy; 404 на чужие объекты; пустые чужие списки).
Внутренний security review (инкремент 2) — `docs/stage-1/04-security-review.md`;
найденная и исправленная находка F-1 (явный отзыв сессий при смене пароля).
Проверка восстановления выполнена — `scripts/restore-check.sh`, локальный прогон
2026-12-05 и CI job. Идемпотентность повторного запуска фонового обновления
подтверждена тестами (`tests/jobs/`, `tests/storage/test_job_repository.py`,
`tests/test_cli.py`) и живым прогоном на локальном стеке 2026-12-05.

**Открыто:** формальный security review внешним ревьюером (действие пользователя).

## Критерий приёмки этапа (из дорожной карты)

Пользователь не может получить или изменить чужие данные; security review пройден;
восстановление из резервной копии подтверждено; повторный запуск фонового обновления не
создаёт некорректных последствий. По инкременту 3: изоляция закрыта тестами, внутренний
security review пройден (`04-security-review.md`), восстановление подтверждено
(`scripts/restore-check.sh` + CI), повторный запуск фонового обновления не создаёт
некорректных последствий (тесты + живой прогон). Открыт формальный внешний security
review — действие пользователя. Открытые пункты отслеживаются в
`docs/stage-1/00-register.md`.
