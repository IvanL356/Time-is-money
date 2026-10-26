# Структура баз данных

Схема данных кредитного конвейера: что хранится, как таблицы связаны, кто что пишет и какие
индексы обслуживают работу и аналитику.

Готовые SQL-скрипты:

- [sql/core_schema.sql](sql/core_schema.sql) — основная БД (пользователи, компании, заявки, конвейер);
- [sql/catalog_schema.sql](sql/catalog_schema.sql) — БД каталога (`credit_products`).

Источник правды — миграции бэкенда (`migrations/core`, `migrations/catalog`). Тест
`tests/test_migrations.py` проверяет, что модели и миграции описывают одну схему, а
`core_schema.sql` снят с базы PostgreSQL после миграций (раздел 9).

## 1. Две базы — две будущие службы

| БД | Таблицы | Кто пишет |
|---|---|---|
| **core** (`CORE_DATABASE_URL`) | пользователи и компании: `users`, `companies`, `company_members`, `company_finances`; заявки и конвейер: `applications`, `application_events`, `processing_jobs`, `enrichment_results`, `scoring_results`, `credit_decisions`, `documents`, `notifications`; сквозное: `audit_log`, `idempotency_keys`; консультации: `consultations`, `consultation_messages`, `recommendation_runs`, `recommendation_items` | бэкенд; `company_finances` — ещё и Data |
| **catalog** (`CATALOG_DATABASE_URL`) | `credit_products` | Data |

Внешних ключей между базами нет: заявка, решение и подбор ссылаются на продукт по `product_id`
и хранят снимок `product_slug`. Внутри core связи защищены внешними ключами.

## 2. ER-диаграмма

```mermaid
erDiagram
    users ||--o{ company_members : "участник"
    companies ||--|{ company_members : "участники и роли"
    companies ||--o{ company_finances : "итоги по месяцам"
    companies ||--o{ applications : "заявки (RESTRICT)"
    users |o--o{ applications : "создал, отправил, менеджер"
    applications ||--|{ application_events : "история переходов"
    applications ||--o{ processing_jobs : "задачи конвейера"
    applications ||--o{ enrichment_results : "ответы источников"
    applications ||--o{ scoring_results : "оценки риска"
    applications ||--o{ credit_decisions : "решения"
    scoring_results |o--o{ credit_decisions : "основание решения"
    applications ||--o{ documents : "документы"
    users ||--o{ notifications : "получатель"
    applications |o--o{ notifications : "о заявке"
    company_members ||--o{ consultations : "автор о своей компании"
    consultations ||--o{ consultation_messages : "журнал сообщений"
    consultation_messages ||--o| recommendation_runs : "подбор в ответе"
    recommendation_runs ||--|{ recommendation_items : "продукты по местам"
    credit_products ||..o{ applications : "product_id, другая БД"
    credit_products ||..o{ recommendation_items : "product_id, другая БД"

    users {
        uuid id PK
        varchar email UK "в нижнем регистре"
        varchar password_hash "bcrypt"
        varchar full_name
        varchar phone
        varchar role "client, manager, analyst"
        boolean is_active
        timestamptz last_login_at
    }
    companies {
        uuid id PK
        varchar legal_form "ip или ooo"
        varchar name
        varchar activity "вид деятельности"
        varchar inn UK "10 или 12 цифр"
        varchar ogrn "ОГРН или ОГРНИП"
        date registration_date "стаж бизнеса"
        varchar okved
        integer employees_count
        bigint existing_debt "остаток долга, руб."
        bigint monthly_debt_payment "руб. в месяц"
        bigint declared_annual_revenue "выручка со слов клиента или ФНС"
    }
    company_members {
        uuid company_id PK, FK
        uuid user_id PK, FK
        varchar role "owner, accountant, employee"
        boolean can_submit "полномочие на подачу"
        varchar position "должность"
    }
    company_finances {
        uuid company_id PK, FK
        date month PK "первое число месяца"
        bigint revenue
        bigint profit
        double pmkm "ПМкМ, %"
    }
    applications {
        uuid id PK
        varchar number UK "номер для людей"
        uuid company_id FK
        uuid created_by_id FK
        uuid submitted_by_id FK
        uuid assignee_id FK "менеджер"
        varchar status "машина состояний"
        timestamptz status_changed_at
        timestamptz expires_at "срок действия клиента"
        uuid product_id "catalog"
        varchar product_slug "снимок"
        bigint amount
        integer term_months
        varchar purpose
        text purpose_details
        boolean has_collateral
        jsonb details "остальные поля формы"
        jsonb company_snapshot "профиль на момент отправки"
        integer version "оптимистическая блокировка"
    }
    application_events {
        bigint id PK "порядок"
        uuid application_id FK
        varchar action
        varchar from_status
        varchar to_status
        varchar actor "client, bank, system"
        uuid actor_user_id FK
        varchar actor_role "роль на тот момент"
        varchar reason_code
        text comment
        jsonb payload
        timestamptz created_at
    }
    processing_jobs {
        bigint id PK
        uuid application_id FK "одна активная на заявку"
        varchar kind
        varchar status "pending, running, done, failed"
        smallint attempts
        timestamptz run_after
        timestamptz locked_until
        text last_error
    }
    enrichment_results {
        uuid id PK
        uuid application_id FK
        varchar source "registry, transparent_business, credit_bureau"
        varchar status "ok, not_found, unavailable, invalid_response"
        smallint attempts
        integer latency_ms
        jsonb data
        timestamptz fetched_at
    }
    scoring_results {
        uuid id PK
        uuid application_id FK
        varchar ruleset_version
        varchar ruleset_hash "sha256 правил"
        smallint score "0..1000"
        varchar risk_grade "A..E"
        jsonb factors "вклад факторов"
        boolean is_partial
    }
    credit_decisions {
        uuid id PK
        uuid application_id FK
        uuid scoring_result_id FK
        varchar origin "auto или manual"
        varchar outcome
        varchar policy_version
        varchar policy_hash
        uuid decided_by_id FK
        bigint requested_amount "снимок запроса"
        bigint offer_amount
        integer offer_term_months
        double offer_rate
        bigint offer_monthly_payment
        timestamptz offer_valid_until
        jsonb reasons "почему"
        jsonb hints "что улучшить"
        text comment "менеджера"
    }
    documents {
        uuid id PK
        uuid application_id FK
        varchar kind
        varchar origin "client или bank"
        varchar title
        integer size_bytes
        varchar sha256
        bytea content
        timestamptz signed_at
        varchar signature "имитация ЭП"
    }
    notifications {
        uuid id PK
        uuid user_id FK
        uuid application_id FK
        varchar kind
        varchar title
        text body
        timestamptz read_at
    }
    audit_log {
        bigint id PK "порядок цепочки"
        timestamptz occurred_at
        varchar actor
        uuid actor_user_id "без FK"
        varchar action
        varchar entity_type
        varchar entity_id
        text reason
        jsonb data "версии правил и т. п."
        varchar prev_hash
        varchar hash UK
    }
    idempotency_keys {
        uuid user_id PK
        varchar key PK
        varchar request_hash
        smallint status_code
        jsonb response_body
        timestamptz expires_at
    }
    consultations {
        uuid id PK
        uuid user_id FK
        uuid company_id FK "вместе с user_id"
        varchar title
        varchar strategy
    }
    consultation_messages {
        uuid id PK
        uuid consultation_id FK
        varchar role
        text content
        jsonb payload
    }
    recommendation_runs {
        uuid id PK
        uuid message_id FK, UK
        bigint amount
        integer term_months
        varchar purpose
    }
    recommendation_items {
        uuid run_id PK, FK
        smallint rank PK
        uuid product_id
        varchar product_slug
    }
    credit_products {
        uuid id PK
        varchar slug UK
        varchar product_type
        bigint min_amount
        bigint max_amount
        double rate_from
        double rate_to
    }
```

Пунктирные связи с `credit_products` — логические: базы разные, внешнего ключа нет. У большинства
таблиц есть `created_at`, у изменяемых — ещё `updated_at`; на диаграмме они опущены. Полный
список колонок и ограничений — в [sql/core_schema.sql](sql/core_schema.sql).

## 3. Ключевые решения

### Участники компании вместо одного владельца

Раньше у компании был ровно один владелец (`companies.owner_id`). Кейс требует другого: заявку
может готовить бухгалтер или сотрудник, а подавать — уполномоченный. Поэтому связь
пользователь ↔ компания — многие-ко-многим через `company_members` с ролью (`owner`,
`accountant`, `employee`) и полномочием на подачу `can_submit`. Миграция перенесла каждого
владельца участником с ролью `owner`.

Изоляция данных — в трёх местах, как и раньше:

1. **API**: зависимость `company_with(право)` пускает к компании только участника с нужным правом
   (`companies/api/dependencies.py`); не участник получает `404`, как для несуществующей компании.
2. **Запросы**: каждый запрос к компании соединяется с `company_members` по `user_id`.
3. **База**: составной внешний ключ `consultations (company_id, user_id) →
   company_members (company_id, user_id)` не даст записать консультацию о чужой компании даже
   при ошибке в коде. Собственник всегда может подать заявку: `CHECK (role <> 'owner' OR can_submit)`.

Компания одна на ИНН (`companies_inn_key`): её не заведут дважды разные пользователи. Длину ИНН
и ОГРН по форме бизнеса и «только цифры» проверяет база, контрольные цифры — код
(`companies/domain/registry.py`).

### Заявка: статус только через машину состояний

- `status` меняет только сервис заявок через машину состояний ([STATE_MACHINE.md](STATE_MACHINE.md));
  база дополнительно ограничивает значения `CHECK`.
- **Оптимистическая блокировка**: `version` растёт при каждом изменении, `UPDATE … WHERE
  version = :прочитанная`. Два менеджера не примут решение одновременно — второй получит конфликт.
- **История** `application_events` — только добавление: кто (тип участника, пользователь, роль
  на тот момент), из какого статуса в какой, код причины, комментарий.
- **Снимок профиля** `company_snapshot` фиксируется при отправке: конвейер и менеджер работают
  с теми же данными, даже если профиль потом поменяют.
- Компанию с заявками удалить нельзя (`ON DELETE RESTRICT`): заявки — банковские записи.

### Результаты шагов — новые строки, а не перезапись

Ответы источников, оценки риска и решения после уточнений или ручной проверки пишутся новыми
строками. По каждой заявке видно, что банк знал о клиенте и по какой версии правил решал
в каждый момент. В `scoring_results` и `credit_decisions` хранятся версия и sha256 файла правил.

### Очередь конвейера в той же БД

`processing_jobs` — очередь задач: воркер берёт задачу (`FOR UPDATE SKIP LOCKED` в PostgreSQL),
выполняет шаг по статусу заявки и ставит следующую. Частичный уникальный индекс
`processing_jobs_one_active_idx` не даёт заявке иметь две незавершённые задачи — шаг не выполнится
дважды. Задача переживает перезапуск, заявка не теряется.

### Журнал аудита — только добавление

`audit_log` пишется для всех значимых действий: кто, когда, что, почему, с версиями правил.
UPDATE, DELETE и TRUNCATE отклоняет триггер в БД, а цепочка хешей (`prev_hash` → `hash`) делает
видимой любую подмену в обход триггера. Внешних ключей нет намеренно: запись должна пережить
удаление пользователя и заявки.

### Удаление

| Что удаляют | Что удаляется вместе | Почему |
|---|---|---|
| пользователя | его участие в компаниях, консультации, уведомления; в заявках и решениях ссылки на него обнуляются | персональные данные уходят (152-ФЗ), банковские записи остаются |
| компанию без заявок (собственник через API) | показатели, участники, консультации о ней | — |
| компанию с заявками | нельзя — `409 company_has_applications` | заявки и решения — банковские записи |
| заявку | не удаляется: отменяется или закрывается по сроку | история и аудит |
| запись аудита | нельзя — триггер | неизменяемость |
| продукт каталога | не удаляют, а выключают (`is_active = false`) | заявки и подборы хранят его `id` |

### Нормализация

Схема в третьей нормальной форме. Сознательные отступления — снимки и производные значения:

- `applications.company_snapshot`, `product_slug`, `credit_decisions.requested_*` — исторические
  снимки: на каких данных и для какого запроса принято решение;
- `company_finances.pmkm` вычисляется из `profit` соседних месяцев (запрос в разделе 6);
- `consultations.strategy` — последняя выбранная стратегия (её можно найти в сообщениях).

### Перечисления

Хранятся как `VARCHAR(32)` с `CHECK (… IN (…))`, а не как тип `ENUM`: новое значение — правка
одного ограничения в миграции, и та же схема работает на SQLite в тестах.

| Колонка | Значения |
|---|---|
| `users.role` | `client`, `manager`, `analyst` |
| `companies.legal_form` | `ip`, `ooo` |
| `company_members.role` | `owner`, `accountant`, `employee` |
| `applications.status`, `application_events.from_status/to_status` | 18 статусов — [STATE_MACHINE.md](STATE_MACHINE.md) |
| `application_events.action` | `create`, `submit`, `start_validation`, `request_info`, `resubmit`, `pass_validation`, `wait_for_sources`, `retry_enrichment`, `complete_enrichment`, `complete_scoring`, `escalate`, `approve`, `approve_with_changes`, `reject`, `accept_offer`, `prepare_documents`, `sign`, `disburse`, `cancel`, `expire` |
| `application_events.actor`, `audit_log.actor` | `client`, `bank`, `system` |
| `processing_jobs.kind` / `status` | `process` / `pending`, `running`, `done`, `failed` |
| `enrichment_results.source` | `registry` (ЕГРЮЛ/ЕГРИП), `transparent_business`, `credit_bureau` |
| `enrichment_results.status` | `ok`, `not_found`, `unavailable`, `invalid_response` |
| `scoring_results.risk_grade` | `A`…`E` |
| `credit_decisions.origin` / `outcome` | `auto`, `manual` / `approved`, `approved_with_changes`, `manual_review`, `needs_info`, `rejected` |
| `documents.kind` | `financial_statement`, `bank_statement`, `collateral`, `other`, `loan_agreement`, `payment_schedule` |
| `notifications.kind` | `status_changed`, `action_required`, `review_queue` |
| `applications.purpose`, `recommendation_runs.purpose` | `cash_gap`, `working_capital`, `equipment`, `real_estate`, `expansion`, `tender`, `refinancing`, `other` |
| `consultations.strategy` | `profitability`, `growth`, `balance` |
| `credit_products.product_type` | `overdraft`, `express_loan`, `working_capital`, `investment`, `business_card`, `leasing`, `government_program` |

## 4. Таблицы

**Пользователи и компании.** `users` — учётные записи; `role` отделяет клиентов от сотрудников
банка (их заводят тестовые данные, регистрация создаёт только клиентов). `companies` —
реквизиты (из реестра при заведении по ИНН), долговая нагрузка со слов клиента (фактическую
покажет бюро) и `declared_annual_revenue` — выручка за год, пока нет помесячных показателей. `company_members` —
кто и в какой роли работает с компанией. `company_finances` — выручка и прибыль по месяцам.

**Заявка.** `applications` — что просит клиент и где заявка сейчас. В черновике параметры
могут быть пустыми: полноту проверяет конвейер, а не база. `application_events` — история
переходов. `processing_jobs` — очередь шагов конвейера.

**Результаты шагов.** `enrichment_results` — нормализованные ответы источников (моки);
`scoring_results` — балл, класс риска и вклад факторов (`factors`: код, название, значение,
баллы, объяснение, совет); `credit_decisions` — исход, условия предложения, причины и подсказки
простым языком, комментарий менеджера. У автоматического решения «ручная проверка» в полях
`offer_*` — расчёт политики, подсказка менеджеру (`offer_valid_until` пуст: это не предложение
клиенту); `applications.assignee_id` — менеджер, взявший заявку в работу. `credit_decisions.explanation`
и `explained_at` — пересказ решения ИИ-моделью, сохранённый по первому запросу клиента
(шаблонный пересказ не хранится — он строится из полей решения).

**Оформление и коммуникации.** Договор и график платежей — строки `documents` с `origin = 'bank'`
(текст и CSV по условиям принятого предложения); при подписании — `signed_at`, `signed_by_id` и
`signature` (имитация ЭП: хеш документа, подписанта и времени). `documents` — загруженные клиентом и сформированные банком
документы с хешем содержимого; `notifications` — уведомления в кабинете (только внутри продукта).

**Сквозное.** `audit_log` — неизменяемый журнал: каждое действие с заявкой и компанией
(`action`: `application.<переход>`, `application.create`, `application.assign`, `document.upload`,
`enrichment.fetch`, `scoring.result`, `decision.auto`, `decision.manual`, `company.create|update|delete`),
`data` — подробности (из какого статуса в какой, версии и хеши правил, условия предложения),
`request_id` — номер запроса из логов. Записи дописываются по одной (advisory-блокировка в
PostgreSQL), `prev_hash` — хеш предыдущей. `idempotency_keys` — сохранённые ответы на запросы
с заголовком `Idempotency-Key` (статус, тело и заголовки `ETag`, `Location`, `Content-Type`
в `response_headers`), ключ действует в пределах пользователя 24 часа; просроченные удаляет воркер.
`notifications` — лента пользователя: по строке на каждого получателя, прочитанное — `read_at`.

**Консультации.** `consultations`, `consultation_messages`, `recommendation_runs`,
`recommendation_items` — диалоги с ассистентом и показанные в них подборы.

## 5. Индексы и аналитические запросы

| Индекс | Зачем |
|---|---|
| `users_email_key` (UNIQUE) | вход по email |
| `companies_inn_key` (UNIQUE) | компания одна на ИНН, поиск по ИНН |
| `company_members_pkey` (`company_id, user_id`) | участники компании, проверка доступа |
| `company_members_user_id_idx` | «мои компании» |
| `company_finances_pkey` (`company_id, month`) | показатели компании за N месяцев |
| `applications_company_id_created_at_idx` | заявки компании, новые сверху |
| `applications_status_status_changed_at_idx` | очереди по статусу, «сколько ждёт» |
| `applications_assignee_id_idx` | заявки менеджера |
| `applications_expires_at_idx` | закрытие по истечении срока |
| `application_events_application_id_id_idx` | история заявки по порядку |
| `processing_jobs_status_run_after_idx` | какие задачи пора выполнять |
| `processing_jobs_one_active_idx` (UNIQUE, частичный) | одна незавершённая задача на заявку |
| `*_application_id_created_at_idx` у результатов, решений, документов | последние результаты по заявке |
| `notifications_user_id_created_at_idx`, `notifications_user_id_read_at_idx` | лента и счётчик непрочитанных |
| `audit_log_entity_type_entity_id_id_idx` | аудит одной заявки или компании по порядку |
| `audit_log_occurred_at_brin_idx` (BRIN) | аудит за период — дёшево на растущей таблице |
| `consultation_messages_created_at_brin_idx` (BRIN) | журнал консультаций за период |

Примеры запросов:

```sql
-- Воронка: сколько заявок в каждом статусе
SELECT status, count(*) FROM applications GROUP BY status ORDER BY count(*) DESC;

-- Сколько заявок решает человек: доля ручных решений за месяц
SELECT origin, outcome, count(*)
FROM credit_decisions
WHERE created_at >= date_trunc('month', now())
GROUP BY origin, outcome ORDER BY origin, count(*) DESC;

-- Исходы по версиям кредитной политики: как изменение правил повлияло на одобрения
SELECT policy_version, outcome, count(*)
FROM credit_decisions WHERE origin = 'auto'
GROUP BY policy_version, outcome ORDER BY policy_version, outcome;

-- Время от отправки до предварительного решения (медиана, часы)
SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM d.created_at - s.created_at) / 3600)
FROM application_events s
JOIN application_events d ON d.application_id = s.application_id
WHERE s.action = 'submit' AND d.to_status IN ('pre_approved', 'pre_approved_with_changes', 'rejected');

-- Какие источники чаще всего недоступны
SELECT source, count(*) FILTER (WHERE status = 'unavailable') AS unavailable, count(*) AS total
FROM enrichment_results GROUP BY source;

-- Спрос по целям кредита и медианная сумма
SELECT purpose, count(*), percentile_cont(0.5) WITHIN GROUP (ORDER BY amount) AS median_amount
FROM applications WHERE status <> 'draft' GROUP BY purpose ORDER BY count(*) DESC;
```

## 6. Что заполняет Data и как

Data пишет `credit_products` (каталог) и `company_finances`. Компании обычно заводят сами
пользователи через API; если компанию заводит Data, её привязывают к собственнику —
зарегистрированному пользователю.

```sql
-- Компания (вставка или обновление по ИНН) и её собственник
INSERT INTO companies (id, legal_form, name, activity, inn)
VALUES (gen_random_uuid(), 'ip', 'Кофейня «Зерно»', 'Общественное питание', '000120304018')
ON CONFLICT (inn) DO UPDATE SET name = EXCLUDED.name, activity = EXCLUDED.activity, updated_at = now();

INSERT INTO company_members (company_id, user_id, role, can_submit)
SELECT c.id, u.id, 'owner', true
FROM companies c, users u
WHERE c.inn = '000120304018' AND u.email = 'owner@example.com'
ON CONFLICT (company_id, user_id) DO NOTHING;

-- Показатели за месяц (вставка или обновление по паре компания + месяц)
INSERT INTO company_finances (company_id, month, revenue, profit)
SELECT id, DATE '2026-09-01', 1240000, 152000 FROM companies WHERE inn = '000120304018'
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
-- в БД core: показатели — писать; компании и участники — читать и добавлять; остальное — читать
GRANT SELECT, INSERT, UPDATE, DELETE ON company_finances TO alfa_data;
GRANT SELECT, INSERT, UPDATE ON companies, company_members TO alfa_data;
GRANT SELECT ON applications, application_events, enrichment_results, scoring_results,
    credit_decisions, consultations, consultation_messages, recommendation_runs, recommendation_items
    TO alfa_data;
GRANT SELECT (id, email, full_name, phone, role, is_active, last_login_at, created_at, updated_at)
    ON users TO alfa_data;

-- в БД catalog
GRANT SELECT, INSERT, UPDATE ON credit_products TO alfa_data;
```

**Персональные данные** (152-ФЗ): `users.email`, `full_name`, `phone`; `companies.name` и `inn`,
если это ИП; свободный текст в `consultation_messages.content`, `applications.purpose_details`,
`details`, `application_events.comment`, `credit_decisions.comment`; содержимое `documents`.
В выгрузки для аналитики и обучения моделей их не включайте или заменяйте — связывайте записи
по `id`. В логи бэкенд их не пишет.

## 7. Переход со схем прошлых версий

| Версия | Что изменилось |
|---|---|
| `smart-credit-office-for-business` → базовая (`c0a1f2e3d4b5`) | БД `alfa_users` → core с новыми именами таблиц; заявки `credit_application` удалены; у компаний появился владелец |
| кредитный конвейер → выручка со слов клиента (`e5f6a7b8c9d0`) | `companies.declared_annual_revenue`: выручка за год, пока у банка нет помесячных показателей |
| базовая → кредитный конвейер (`d4e5f6a7b8c9`) | `companies.owner_id` → `company_members` (владельцы перенесены с ролью `owner`); реквизиты и долговая нагрузка компаний; `users.role`; заявки и все таблицы конвейера; журнал аудита с триггером |

- **core** базовой версии создаётся с нуля в новой пустой базе; переход на кредитный конвейер
  применяется к существующей базе (`python -m app.cli.db_setup`) и сохраняет пользователей,
  компании, показатели и консультации. Откат возвращает `owner_id`; таблицы конвейера при откате
  удаляются (подробно — в docstring миграции).
- **catalog** подхватывает существующую базу: таблица `credit_products` остаётся как есть,
  старая `credit_product` переименовывается.

## 8. Окружения

| Где | core | catalog |
|---|---|---|
| docker compose (по умолчанию) | PostgreSQL, контейнер `db`, база `alfa_core` | PostgreSQL, контейнер `db`, база `alfa_catalog` |
| Разработка без Docker | SQLite `data/alfa_core.db` или свой PostgreSQL | SQLite `data/alfa_catalog.db` или свой PostgreSQL |
| Тесты и CI | временные SQLite-файлы | временные SQLite-файлы |

Различия СУБД учтены в миграциях: проверки «месяц — первое число» и «только цифры» записаны
своим синтаксисом для SQLite и PostgreSQL; BRIN-индексы в SQLite создаются обычными;
триггер неизменяемости аудита — функция PL/pgSQL в PostgreSQL и `RAISE(ABORT)` в SQLite.

## 9. Как обновить `sql/core_schema.sql`

Скрипт снимается с PostgreSQL после миграций, поэтому совпадает с ними по определению:

```bash
docker compose up -d db
```

```bash
docker compose run --rm --no-deps -e SEED_DEMO=false api python -m app.cli.db_setup
```

```bash
docker compose exec db pg_dump -U alfa -d alfa_core --schema-only --no-owner --no-privileges
```

Вывод `pg_dump` кладётся в `core_schema.sql` под заголовок файла (без служебных `SET` и
`SELECT pg_catalog.set_config`).
