# Этап 1 — security review (внутренний, шаг 8)

**Дата:** 2026-12-05
**Ревьюер:** исполнитель (Kimi Code); формальный внешний review остаётся действием
пользователя — этот документ фиксирует внутреннюю проверку по чек-листу.

Предмет проверки — соответствие реализации `docs/stage-1/02-security-model.md`
и решениям реестра `docs/stage-1/00-register.md`.

## Чек-лист

| № | Пункт | Доказательство | Итог |
|---|---|---|---|
| 1 | Пароли: PBKDF2-HMAC-SHA256, 600 000 итераций, соль 16 байт, self-describing формат | `src/vectorx/identity/passwords.py` (`_ITERATIONS = 600_000`, `secrets.compare_digest`) | OK |
| 2 | Сессии: непрозрачный токен 256 бит, в БД только SHA-256 digest | `src/vectorx/identity/tokens.py` (`token_urlsafe(32)`, `hash_token`) | OK |
| 3 | Reset-токены: одноразовые, TTL 60 мин, digest в БД; ответ на неизвестный email неотличим | `service.py` (`request_password_reset` возвращает None молча), `test_password_reset_unknown_email_returns_none_and_stays_silent` | OK |
| 4 | Смена пароля отзывает все сессии (D-105) | `service.confirm_password_reset` вызывает `revoke_all_user_sessions`; тесты `test_password_reset_flow_invalidates_sessions`, `test_password_reset_revokes_existing_sessions` | OK после F-1 |
| 5 | Rate limiting `/auth/*` по IP, 429 | `api/routers/auth.py` (`_login_limiter` 10/мин, `_register_limiter` 5/мин, `_reset_limiter` 5/мин), `test_login_rate_limited` | OK |
| 6 | Audit: успехи и отказы register/login/logout/reset; в `detail` только технические причины, без токенов и паролей | `service.py` `_audit(...)` — detail ∈ {"bad credentials", "user inactive", "email already registered", "unknown email", "invalid token", ""} | OK |
| 7 | Изоляция пользователей: owner-scope в репозитории, 404 на чужие объекты, пустые чужие списки | `tests/api/test_auth.py` (`test_user_isolation` и смежные) | OK |
| 8 | Auth по окружениям: обязателен в staging/production или `VECTORX_AUTH_REQUIRED=true`, 401 анониму | `src/vectorx/environments.py`, `test_anonymous_access_rejected_when_auth_required` | OK |
| 9 | Секреты покоя: Fernet, ключ из `VECTORX_SECRET_KEY`; только для внешних API этапа 2 | `src/vectorx/security/secrets.py` | OK |
| 10 | Логи без секретов: токены/пароли не логируются | HTTP-слой не логирует payloads; audit (п. 6) содержит только технические причины | OK |
| 11 | Восстановление БД из резервной копии подтверждено end-to-end | `scripts/restore-check.sh`: дамп → scratch-БД → сверка миграций и счётов строк (users 1, sessions 1, experiments 47) → smoke register/login/experiment/list/get + 401 анониму. Локальный прогон 2026-12-05 — OK; CI job `restore-check` | OK |
| 12 | Миграции только через Alembic | `alembic/`, ревизия `b7e3a10f9c24`; тесты upgrade/downgrade на эфемерном кластере | OK |

## Находки

### F-1. Отзыв сессий при смене пароля был скрыт в адаптере (исправлено)

До ревью `update_password` в `PostgresIdentityRepository` неявно удалял сессии
пользователя — контракт `IdentityRepository` этого не декларировал, а доменный
сервис инвариант не контролировал. Исправлено: добавлен явный метод контракта
`revoke_all_user_sessions(user_id)`, вызывается из
`IdentityService.confirm_password_reset`; поведение БД не изменилось (sessions
удаляются на смену пароля, как и раньше). Добавлен API-тест
`test_password_reset_revokes_existing_sessions`.

## Открытые пункты (вне объёма внутреннего ревью)

- Формальный security review внешним ревьюером — действие пользователя.
- Метрики/alerting и mailer — открытая работа шага 6 (Q-102).
- Rate limiting публичных эндпоинтов за пределами `/auth/*` — при появлении
  внешнего контура.
- Ротация `VECTORX_SECRET_KEY` — отдельная работа (D-106).
