# Этап 7 — threat model и security-границы sandbox-автоматизации

**Статус:** v1 sandbox. Production и pilot заблокированы.

## Доверенные границы

```text
Vue AutomationView
  → FastAPI /automation
    → AutomationService (pre-trade + signal + idempotency)
      → PostgreSQL automation_* (append-only journal)
      → SandboxBrokerAdapter (локальная имитация)
```

Внешних доверенных систем нет. `SandboxBrokerAdapter` не выполняет сетевых вызовов,
не хранит токены и не обращается к брокерскому или биржевому API. Продуктовый,
регуляторный и архитектурный go/no-go получены только для этой границы; security
production sign-off не получен.

## Активы и угрозы

| Актив | Угроза | Контроль v1 |
|---|---|---|
| Конфигурация автоматизации | Несанкционированное включение | Отдельный `confirm`, совпадение с последним выбором версии, owner_id, journal |
| Команда | Дублирование ордера | Unique `(config_id, idempotency_key)`, replay без adapter вызова |
| Рыночный снимок | Устаревшие или подменённые данные | User-owned snapshot, content hash, `max_data_age_minutes`, запрет same-close |
| Лимиты | Обход дневных/портфельных ограничений | Backend-only pre-trade: order/daily/gross/count |
| Стоп-кнопка | Не работает при повторе или гонке | Personal stop идемпотентен; global stop проверяется до команды |
| Журнал | Потеря доказательств | `automation_events` append-only, FK на config/order, события ошибок |
| Внешние права | Запрос вывода или торгового токена | Провайдер только `sandbox`; токены и external API отсутствуют |
| Мультиарендность | Чтение/изменение чужой конфигурации | Repository owner_scope, чужие записи — 404 |

## Abort conditions

Команда не отправляется адаптеру, если:

- конфигурация не `active`;
- active personal stop или global stop;
- snapshot не принадлежит caller или старше лимита;
- сигнал `HOLD` или не имеет следующей open;
- symbol не входит в allowed list;
- нарушен order/daily/gross/order-count limit;
- idempotency key уже существует (возвращается существующий ордер).

Состояние `unknown` не считается успешным исполнением и не скрывается. Отмена
выполняется только отдельным явным действием; её сбой журналируется
`order_cancel_failed`/`order_cancel_rejected` и не меняет статус на `canceled`.

## Incident response (обязательные production требования)

До любого pilot:

1. зафиксировать владельца и время реакции;
2. описать порядок global stop, personal stop, сверки ордеров и отзыва внешнего доступа;
3. определить retention журнала и процедуру forensic export;
4. подготовить contact tree и шаблон incident report;
5. провести tabletop exercise с частичным исполнением и потерей связи.

## Обязательные gate'ы до production

- выбор официального провайдера и API;
- независимый security review архитектуры и кода;
- penetration test, включая idempotency, стоп и авторизацию;
- отдельное регуляторное и продуктовое разрешение external execution;
- MFA/отдельное подтверждение опасных действий;
- хранение внешних токенов вне БД в открытом виде и логирование без секретов;
- операционный incident-response протокол;
- ограниченный pilot с минимальными лимитами и отдельной приёмкой.

Ни один из перечисленных пунктов не считается выполненным реализацией v1.

## Проверка кода

- в `src/vectorx/automation/` нет HTTP-клиентов, WebSocket, CCXT, MEXC и provider credentials;
- external adapter отсутствует;
- frontend не вычисляет сигнал, лимиты или статус;
- тесты покрывают owner-изоляцию, stale data, limits, idempotency, partial/unknown,
  cancel failure, personal stop и global stop.
