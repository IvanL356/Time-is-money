# Структура баз данных

Схема данных монолитного MVP: что хранится, как таблицы связаны, кто что пишет и какие индексы
обслуживают аналитику. Актуально на 21 октября 2026.

Готовые SQL-скрипты для Data:

- [sql/core_schema.sql](sql/core_schema.sql) — основная БД (гостевые сессии, компании, консультации);
- [sql/catalog_schema.sql](sql/catalog_schema.sql) — БД каталога (`credit_products`, уже существует).

Источник правды — миграции бэкенда (`migrations/core`, `migrations/catalog`). Скрипты описывают
ту же схему и годятся для ручного создания базы.

## 1. Две базы — две будущие службы

| БД | Таблицы | Кто пишет | Будущий микросервис |
|---|---|---|---|
| **core** (`CORE_DATABASE_URL`) | `guest_sessions`, `companies`, `company_finances`, `consultations`, `consultation_messages`, `recommendation_runs`, `recommendation_items` | бэкенд; `companies` и `company_finances` — Data (локально — демо) | sessions, companies, consultations |
| **catalog** (`CATALOG_DATABASE_URL`) | `credit_products` | Data | catalog |

Внешних ключей между базами нет. История подбора ссылается на продукт по `product_id` и хранит
снимок `product_slug` — так консультации не зависят от того, где живёт каталог. Внутри core
связи защищены внешними ключами.

В одном контейнере обе строки подключения могут указывать на один сервер PostgreSQL (две базы)
или на два SQLite-файла (раздел 8).

## 2. ER-диаграмма

```mermaid
erDiagram
    guest_sessions ||--o{ consultations : "ведёт (guest_session_id)"
    companies ||--o{ company_finances : "итоги по месяцам"
    companies |o--o{ consultations : "о компании (company_id)"
    consultations ||--o{ consultation_messages : "журнал сообщений"
    consultation_messages ||--o| recommendation_runs : "подбор в ответе"
    recommendation_runs ||--|{ recommendation_items : "продукты по местам"
    credit_products ||..o{ recommendation_items : "product_id, другая БД"

    guest_sessions {
        uuid id PK
        varchar token_hash UK "SHA-256 токена"
        timestamptz created_at
        timestamptz expires_at
    }
    companies {
        uuid id PK
        varchar slug UK "код во фронтенде: cafe"
        varchar legal_form "ip или ooo"
        varchar name
        varchar activity "вид деятельности"
        integer business_age_months "стаж, может быть пустым"
        timestamptz created_at
        timestamptz updated_at
    }
    company_finances {
        uuid company_id PK, FK "companies.id"
        date month PK "первое число месяца"
        bigint revenue "руб., не меньше 0"
        bigint profit "руб., убыток меньше 0"
        double pmkm "ПМкМ, %"
        timestamptz created_at
        timestamptz updated_at
    }
    consultations {
        uuid id PK
        uuid guest_session_id FK "guest_sessions.id"
        uuid company_id FK "companies.id, может быть пустым"
        varchar title
        varchar strategy "текущая стратегия"
        timestamptz created_at
        timestamptz updated_at "последнее сообщение"
    }
    consultation_messages {
        uuid id PK
        uuid consultation_id FK
        varchar role "user или assistant"
        text content
        varchar strategy "у выбора стратегии"
        varchar agent "stub_v0 или ml_model"
        integer latency_ms
        jsonb payload "данные для интерфейса"
        timestamptz created_at
    }
    recommendation_runs {
        uuid id PK
        uuid message_id FK, UK
        bigint amount
        integer term_months
        varchar purpose
        boolean has_collateral
        varchar scorer
        timestamptz created_at
    }
    recommendation_items {
        uuid run_id PK, FK
        smallint rank PK "1 — лучший"
        uuid product_id "credit_products.id"
        varchar product_slug "снимок"
        double score
        double approval_probability
        double estimated_rate
        bigint monthly_payment
    }
    credit_products {
        uuid id PK
        varchar slug UK
        varchar name
        varchar product_type
        bigint min_amount
        bigint max_amount
        integer min_term_months
        integer max_term_months
        double rate_from
        double rate_to
        boolean requires_collateral
        bigint min_annual_revenue
        jsonb legal_forms
        jsonb purposes
        integer decision_days
        boolean is_active
    }
```

Пунктирная связь `credit_products → recommendation_items` — логическая: базы разные, внешнего
ключа нет.

## 3. Ключевые решения

### Гостевые сессии вместо пользователей

Регистрации нет: фронтенд работает в гостевой сессии (`POST /assistant/guest-session`). Сессия —
строка `guest_sessions`; сам токен не хранится, только его SHA-256, поэтому выгрузка таблицы не
открывает чужие диалоги. Диалоги (`consultations.guest_session_id`, NOT NULL, внешний ключ) видит
только своя сессия — проверка `WHERE id = :id AND guest_session_id = :guest` в каждом запросе.
Персональных данных о посетителе нет вовсе: ни email, ни имени, ни телефона.

### Компании — общий справочник

У компании нет владельца: это справочные данные кабинета, их ведёт Data (локально — демо с кодами
фронтенда `cafe`, `build`, `shop`). API их только читает. `slug` — короткий код, по которому
фронтенд выбирает компанию; `business_age_months` — стаж бизнеса, нужен для требований продуктов и
чтобы ассистент не спрашивал его у клиента. Понадобится настоящий вход — появятся пользователи и
связь «пользователь ↔ компании» (например, `company_members (company_id, user_id, role)`).

### Удаление

| Что удаляют | Что удаляется вместе | Почему |
|---|---|---|
| гостевую сессию | её диалоги, сообщения, подборы | история гостя уходит целиком |
| компанию (Data по SQL) | её показатели и консультации о ней | консультация без своей компании теряет смысл |
| консультацию | её сообщения и подборы | — |
| продукт каталога | ничего: продукты не удаляют, а выключают (`is_active = false`) | история подборов хранит его `id` |

### Нормализация

Схема в третьей нормальной форме. Два сознательных отступления, оба — снимки или производные
значения ради чтения:

- `company_finances.pmkm` вычисляется из `profit` соседних месяцев. Хранится по требованию
  аналитика, пересчитывается запросом из раздела 6.
- `consultations.strategy` — последняя выбранная стратегия, её можно получить из
  `consultation_messages.strategy`. Хранится, чтобы не искать последнее сообщение при каждом ответе
  ассистента.

`recommendation_items.product_slug` — не дубль, а исторический снимок: как продукт назывался
в момент подбора.

### Перечисления

Хранятся как `VARCHAR(32)` с проверкой `CHECK (... IN (...))`, а не как тип `ENUM`. Новое значение —
это правка одного ограничения в миграции, и та же схема работает на SQLite в тестах.

| Колонка | Значения |
|---|---|
| `companies.legal_form` | `ip`, `ooo` |
| `consultations.strategy`, `consultation_messages.strategy` | `profitability` (Выйти в плюс), `growth` (Нарастить выручку), `balance` (Найти баланс) |
| `consultation_messages.role` | `user`, `assistant` |
| `recommendation_runs.purpose` | `cash_gap`, `working_capital`, `equipment`, `real_estate`, `expansion`, `tender`, `refinancing`, `other` |
| `credit_products.product_type` | `overdraft`, `express_loan`, `working_capital`, `investment`, `business_card`, `leasing`, `government_program` |

## 4. Таблицы

### `guest_sessions` — гостевые сессии

`token_hash` — SHA-256 случайного токена (уникальный), `expires_at` — до какого момента сессия
действует (`GUEST_SESSION_TTL_HOURS`, по умолчанию 24 ч). Истёкшие строки бэкенд не удаляет сам:
вместе с ними каскадом ушла бы история диалогов. Чистить по расписанию, если нужно, —
`DELETE FROM guest_sessions WHERE expires_at < now() - interval '90 days'`.

### `companies` — компании

`slug` — уникальный код (`cafe`), по нему компанию выбирает фронтенд; API принимает и код, и `id`.
`business_age_months` — стаж бизнеса, может быть пустым (тогда требование продукта по стажу не
проверяется, а ассистент спросит его у клиента). Компании заводит Data по SQL (раздел 6).

### `company_finances` — показатели по месяцам

Ключ — пара (`company_id`, `month`), месяц — первое число. Выручка не меньше нуля, прибыль бывает
отрицательной. Дашборд показывает последние 6 месяцев, годовая выручка для требований продуктов
считается по 12.

### `consultations` и `consultation_messages` — история консультаций

Консультация — диалог гостя с ИИ-ассистентом, о компании кабинета или общий. Каждое сообщение —
строка журнала, строки не меняются. Выбор стратегии кнопкой пишется сообщением пользователя
с заполненным `strategy`. У ответов ассистента есть `agent` и `latency_ms` — так видно, кто отвечал
(заглушка или модель) и как быстро.

### `recommendation_runs` и `recommendation_items` — подборы в консультациях

Когда ассистент понял сумму, срок и цель и показал подборку продуктов, бэкенд пишет параметры
запроса (`recommendation_runs`) и предложенные продукты по местам (`recommendation_items`).
Это нормализованная замена удалённой таблицы заявок для аналитики спроса. Подбор формой
(`POST /api/companies/{ref}/recommendations`) ничего не пишет: это расчёт без консультации.

### `credit_products` — каталог (БД catalog)

Уже существует и заполнена Data. Бэкенд её только читает. Структура и проверки — в
[sql/catalog_schema.sql](sql/catalog_schema.sql). Если ваша таблица отличается (другие имена
колонок), `python -m app.cli.db_setup` перечислит, каких колонок не хватает.

## 5. Индексы и аналитические запросы

| Индекс | Зачем |
|---|---|
| `guest_sessions_token_hash_key` (UNIQUE) | проверка токена сессии на каждом запросе чата |
| `guest_sessions_expires_at_idx` | чистка истёкших сессий |
| `companies_slug_key` (UNIQUE) | компания по коду фронтенда |
| `company_finances_pkey` (`company_id, month`) | дашборд компании: последние N месяцев |
| `company_finances_month_idx` | срез всех компаний за месяц |
| `consultations_guest_session_id_created_at_idx` | список диалогов гостевой сессии |
| `consultations_company_id_idx` | консультации компании, каскадное удаление |
| `consultations_created_at_idx` | консультации за период |
| `consultation_messages_consultation_id_created_at_idx` | история диалога по порядку |
| `consultation_messages_created_at_brin_idx` (BRIN) | журнал за период — дёшево на растущей таблице |
| `recommendation_runs_purpose_created_at_idx` | спрос по целям кредита за период |
| `recommendation_items_product_id_idx` | как часто советуем продукт |

Примеры запросов:

```sql
-- Сообщения в консультациях по дням за 30 дней (BRIN по created_at)
SELECT date_trunc('day', created_at) AS day, role, count(*)
FROM consultation_messages
WHERE created_at >= now() - interval '30 days'
GROUP BY 1, 2 ORDER BY 1;

-- Какие стратегии выбирают
SELECT strategy, count(*) FROM consultation_messages
WHERE strategy IS NOT NULL GROUP BY strategy;

-- Спрос по целям кредита: сколько и на какие суммы (медиана)
SELECT purpose, count(*) AS runs,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY amount) AS median_amount
FROM recommendation_runs
WHERE created_at >= date_trunc('month', now())
GROUP BY purpose ORDER BY runs DESC;

-- Какие продукты чаще всего оказываются на первом месте
SELECT product_slug, count(*) AS times_first
FROM recommendation_items WHERE rank = 1
GROUP BY product_slug ORDER BY times_first DESC;

-- Консультации по видам деятельности компаний
SELECT c.activity, count(*) AS consultations
FROM consultations k JOIN companies c ON c.id = k.company_id
GROUP BY c.activity ORDER BY consultations DESC;

-- Скорость ответа: заглушка против модели
SELECT agent, count(*), avg(latency_ms) AS avg_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
FROM consultation_messages WHERE role = 'assistant' GROUP BY agent;
```

## 6. Что заполняет Data и как

Data пишет `credit_products` (каталог, как раньше), `companies` и `company_finances`.

```sql
-- Компания (вставка или обновление по коду)
INSERT INTO companies (id, slug, legal_form, name, activity, business_age_months)
VALUES (gen_random_uuid(), 'cafe', 'ip', 'Кофейня «Зерно»', 'Общественное питание', 38)
ON CONFLICT (slug) DO UPDATE SET
    legal_form = EXCLUDED.legal_form,
    name = EXCLUDED.name,
    activity = EXCLUDED.activity,
    business_age_months = EXCLUDED.business_age_months,
    updated_at = now();

-- Показатели за месяц (вставка или обновление по паре компания + месяц)
INSERT INTO company_finances (company_id, month, revenue, profit)
SELECT c.id, DATE '2026-03-01', 1580000, 251000
FROM companies c WHERE c.slug = 'cafe'
ON CONFLICT (company_id, month) DO UPDATE SET
    revenue = EXCLUDED.revenue,
    profit = EXCLUDED.profit,
    updated_at = now();

-- ПМкМ для всех компаний после загрузки (повторный запуск безопасен)
UPDATE company_finances AS f
SET pmkm = CASE
        WHEN p.prev_profit IS NULL OR p.prev_profit = 0 THEN NULL
        ELSE round((f.profit - p.prev_profit) * 100.0 / abs(p.prev_profit), 1)
    END,
    updated_at = now()
FROM (
    SELECT company_id, month, lag(profit) OVER (PARTITION BY company_id ORDER BY month) AS prev_profit
    FROM company_finances
) AS p
WHERE f.company_id = p.company_id AND f.month = p.month;
```

Права роли Data (после того как бэкенд создал таблицы):

```sql
-- в БД core: компании и показатели — писать; журнал — только читать; хеши токенов не нужны
GRANT SELECT, INSERT, UPDATE, DELETE ON company_finances TO alfa_data;
GRANT SELECT, INSERT, UPDATE ON companies TO alfa_data;
GRANT SELECT ON consultations, consultation_messages, recommendation_runs, recommendation_items TO alfa_data;
GRANT SELECT (id, created_at, expires_at) ON guest_sessions TO alfa_data;

-- в БД catalog
GRANT SELECT, INSERT, UPDATE ON credit_products TO alfa_data;
```

**Персональные данные** (152-ФЗ): контактов посетителей в базе нет; `companies.name`, если это
имя ИП; свободный текст `consultation_messages.content` — клиент мог написать что угодно. В выгрузки для аналитики и обучения
моделей их не включайте или заменяйте — связывайте записи по `id`.

## 7. Переход со схем прошлых версий

**С версии с регистрацией (18 октября)** — миграция `2026-10-21_guest_sessions` делает всё сама
(`python -m app.cli.db_setup`):

| Было | Стало |
|---|---|
| `users` (email, пароль) | удалена; вместо неё `guest_sessions` |
| `companies.owner_id`, уникальность названия у владельца | удалены; компании общие, у каждой `slug` (у старых строк — `company-<id>`) и `business_age_months` |
| `consultations.user_id` + составной ключ на `companies (id, owner_id)` | `consultations.guest_session_id`; история консультаций пересоздаётся пустой — перенести её некому |
| `company_finances`, каталог | без изменений, данные сохраняются |

Откат этой миграции не поддерживается: пользователей и владельцев восстановить не из чего.
Демо-данные (`db_setup --demo`) находят старые демо-компании по названию и выдают им коды фронтенда.

**С версии smart-credit-office-for-business** (`alfa_users`, `credit_product`): core создаётся
в **новой пустой базе** (например, `alfa_core`), данные старой `alfa_users` — демо и тесты, их не
переносим. catalog подхватывает существующую базу: `credit_products` остаётся как есть, старая
`credit_product` переименовывается; старую таблицу `alembic_version` можно удалить.

## 8. Окружения

| Где | core | catalog |
|---|---|---|
| Контейнер MVP по умолчанию | SQLite `/app/data/alfa_core.db` | SQLite `/app/data/alfa_catalog.db` |
| Общий стенд | PostgreSQL от Data, база `alfa_core` | PostgreSQL от Data, существующая база с `credit_products` |
| Тесты и CI | временные SQLite-файлы | временные SQLite-файлы |

Проверка «месяц — первое число» в SQLite записана через `strftime`, в PostgreSQL — через
`EXTRACT`. Индекс BRIN в SQLite создаётся обычным.
