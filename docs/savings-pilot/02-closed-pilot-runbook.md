# Runbook закрытого окружения пилота сбережений

Этот порядок описывает изолированный закрытый стенд. Он не является инструкцией
по публичному запуску: допуск участников и реальных источников решает владелец.

## 1. Роли и границы

- **Участник** входит через внешний HTTPS-origin и видит только раздел пилота.
  Его операции всегда имеют owner-scope; он не получает режима чтения данных
  всех пользователей.
- **Оператор каталога/доступа** имеет роль `admin` и работает только с отдельной
  внутренней поверхности: host CLI для identity и локальный API-процесс для
  каталога. Операторский API не публикуется на внешнем домене.
- **Владелец** утверждает список участников, источников, ответственных и допуск
  реальных данных.

Внешний API-процесс запускается с `VECTORX_ENV=production` (или явным
`VECTORX_PILOT_PROFILE=true`) и скрывает всё, кроме:

- `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`;
- `GET /catalog/pilot/deposit-terms`;
- маршрутов `/savings-pilot/...`.

Остальные маршруты, включая публичную саморегистрацию, выдачу reset-токена,
исследовательские маршруты и запись `/catalog/tax-rules`/`/catalog/tariff-rules`,
отвечают 404. Local demo в development/test работает без входа и сохраняет
полный исследовательский интерфейс.

## 2. Секреты и сборка

Секреты задаются только в окружении или секрет-хранилище, не в репозитории:

```bash
export VECTORX_DATABASE_URL='postgresql+psycopg://user:password@127.0.0.1:5432/vectorx'
export VECTORX_SECRET_KEY='<fernet-key>'
export VECTORX_ENV=production
export VECTORX_PILOT_PROFILE=true
```

Фронтенд собирается на тот же HTTPS-origin; API вызывается через префикс `/api`:

```bash
cd web
VITE_API_BASE=/api VITE_AUTH_REQUIRED=true VITE_DEFAULT_LOCALE=ru npm run build
```

Пример обратного прокси:

```nginx
location /api/ {
    proxy_pass http://127.0.0.1:8001/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}

location / {
    root /opt/vectorx/web/dist;
    try_files $uri /index.html;
}
```

TLS-сертификат и firewall настраиваются на уровне прокси/хоста. PostgreSQL и
внутренние API-процессы слушают только `127.0.0.1` или приватную сеть.

## 3. Первый оператор и доступы участников

Первый admin создаётся один раз, пока admin-пользователей нет:

```bash
vectorx identity bootstrap-admin --email operator@example.com
```

Дальнейшие операции требуют email и пароль существующего admin. В интерактивном
режиме оператор вводит пароль скрыто; `--password-stdin` предназначен только для
изолированной автоматизации:

```bash
vectorx identity grant-access --email participant@example.com
vectorx identity reset-password --email participant@example.com
vectorx identity list-sessions --email participant@example.com
vectorx identity revoke-sessions --email participant@example.com
vectorx identity set-active --email participant@example.com --active false
```

Временный пароль передаётся участнику по подтверждённому владельцем каналу.
Восстановление доступа — только через оператора: участник подтверждает личность
вне приложения, оператор сбрасывает пароль, старые сессии отзываются автоматически.
HTTP reset-токены и публичная регистрация на внешнем входе недоступны.

## 4. Оператор каталога

Запустите отдельный API-процесс только на внутреннем адресе:

```bash
VECTORX_ENV=production VECTORX_PILOT_PROFILE=false \
VECTORX_DATABASE_URL="$VECTORX_DATABASE_URL" \
VECTORX_SECRET_KEY="$VECTORX_SECRET_KEY" \
uvicorn api.main:app --host 127.0.0.1 --port 8002
```

Войдите admin на `http://127.0.0.1:8002/auth/login` и выполняйте операции из
[инструкции оператора каталога](01-catalog-operator-guide.md). Этот процесс не
должен быть доступен с внешнего домена. Импорт, публикация и карантин реальных
снимков выполняются только после решения владельца.

## 5. Миграции, задачи и откат

Перед выпуском версии:

```bash
VECTORX_DATABASE_URL="$VECTORX_DATABASE_URL" alembic upgrade head
```

Планировщик (systemd timer или cron) запускает задачи не чаще одного раза в час:

```bash
vectorx jobs run-due
```

Откат версии:

1. Остановите внешний прокси/API и планировщик.
2. Запустите предыдущую проверенную версию приложения.
3. Если менялась схема, восстановите БД из резервной копии, сделанной перед
   релизом; не выполняйте downgrade на живых данных без отдельного решения.
4. Повторно проверьте `/auth/login` и основной сценарий пилота.

## 6. Резервное копирование и восстановление

Ежедневное резервное копирование:

```bash
VECTORX_DATABASE_URL="$VECTORX_DATABASE_URL" scripts/backup.sh
```

Полная проверка восстановления выполняется в изолированной test-среде:

```bash
VECTORX_ENV=test VECTORX_AUTH_REQUIRED=true VECTORX_PILOT_PROFILE=false \
VECTORX_DATABASE_URL="$VECTORX_DATABASE_URL" scripts/restore-check.sh
```

Скрипт восстанавливает дамп в scratch-БД, сверяет Alembic head и количество строк,
поднимает API и проверяет smoke-сценарий. Результат фиксируется в журнале
ответственного за эксплуатацию.

## 7. Наблюдение и ответственность

Минимальный набор проверок:

- внешний `/api/auth/login` отвечает, все закрытые маршруты дают 404;
- в логах нет сырых bearer-токенов, паролей, сумм и номеров счетов;
- планировщик выполняется, число `failed` задач не растёт;
- каталог не содержит просроченных/карантинных предложений в публичной выдаче
  без объяснения;
- резервная копия за последние сутки существует и прошла restore-check.

Ответственные назначаются владельцем до допуска реальных участников:

| Область | Ответственный | Контакт/заместитель |
| --- | --- | --- |
| Эксплуатация и откат | TBD | TBD |
| Оператор каталога | TBD | TBD |
| Управление доступом | TBD | TBD |
| Резервные копии | TBD | TBD |

Хостинг, канал поддержки и почтовый провайдер остаются решением владельца.
