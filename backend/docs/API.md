# API для фронтенда

Договор между фронтендом и бэкендом: адреса, авторизация, форматы, ошибки. Источник правды —
Swagger работающего бэкенда (`/docs`) и схема [openapi.json](openapi.json) (совпадает с кодом —
проверяет тест); здесь — выжимка с правилами, которых в Swagger нет, и раздел 9 «Экран → ручки».
Запросы по сценариям — коллекция Bruno в [bruno/](../bruno).

## 1. Что поменялось в версии кредитного конвейера

| Было | Стало |
|---|---|
| ручки под `/api` | все ручки под **`/api/v1`** |
| у компании один владелец | у компании **участники с ролями** (собственник, бухгалтер, сотрудник); в ответе компании — `membership` с ролью и правами |
| компанию заводят вручную: форма, название, вид деятельности | достаточно **ИНН** — остальное подставится из ЕГРЮЛ/ЕГРИП и ФНС (`GET /companies/lookup`, `POST /companies {inn}`) |
| заявок нет | **заявки**: черновик, отправка, уточнения, документы, история (раздел 5.7) |
| — | **калькулятор** без входа: `POST /calculator` |
| в подборе — причины из показателей | плюс причины «почему подходит» по требованиям продукта и проверка стажа бизнеса |
| — | `GET /auth/me` возвращает `role`: `client`, `manager`, `analyst` |
| — | **решение банка** в заявке (`decision`): предложение, причины, подсказки, вклад факторов; просьба о пересмотре `POST /applications/{id}/escalate` |
| — | **рабочее место банка** `/api/v1/bank/*`: очередь ручной проверки, карточка заявки, «взять в работу», решение менеджера, действующие правила (раздел 5.8) |
| — | **уведомления в кабинете** `GET /notifications` (раздел 5.9), **«что дальше»** в заявке (`next_steps`), **журнал аудита** для аналитика (`/bank/audit`) |
| — | `Idempotency-Key` для изменяющих запросов, `X-Request-ID` в каждом ответе, лимит частоты (`429 rate_limited`) |
| — | сотрудник банка не заводит компании и консультации: `403 client_only` |
| — | **оформление и выдача** (имитация): `accept` → договор и график → `sign` → выдача; истечение сроков — `expired` |
| — | **пересказ решения** простым языком: `GET /applications/{id}/decision/explanation` (шаблон или ИИ) |
| ИИ-модель не ответила — `502 ml_unavailable` | ответ без модели: встроенный ассистент, правила подбора, шаблонный пересказ (`fallback: true`) |

## 2. Общие правила

| Что | Как |
|---|---|
| Базовый адрес | `/api/v1` (фронтенд отдаёт бэкенд) или `http://127.0.0.1:8000/api/v1` (фронтенд отдельно) |
| Авторизация | заголовок `Authorization: Bearer <JWT>` на всех ручках, кроме входа, регистрации, каталога и калькулятора |
| Формат | JSON в UTF-8; вход — `application/x-www-form-urlencoded`; загрузка документа — `multipart/form-data` |
| Идентификаторы | UUID-строки; у заявки ещё номер для людей `К-20261020-7F3A` |
| Деньги | целые рубли; прибыль бывает отрицательной |
| ПМкМ | % с одним знаком (`7.8`), может быть `null` |
| Месяц | `"ГГГГ-ММ-01"` — первое число месяца |
| Дата-время | ISO 8601 в UTC с `Z` |
| Версия заявки | ответ с заявкой несёт заголовок `ETag: "3"`; передайте его в `If-Match` при изменении — так правка не затрёт чужую |
| CORS | не нужен, если фронтенд на том же адресе; локально разрешён любой порт `localhost`/`127.0.0.1`. С другого адреса фронтенд читает заголовки `ETag`, `X-Request-ID`, `Retry-After`, `Idempotency-Replayed` |
| Повтор запроса | в `POST`, `PATCH`, `DELETE` можно передать `Idempotency-Key: <UUID>`: повтор с тем же ключом (сеть оборвалась, двойной клик) получит сохранённый ответ с `Idempotency-Replayed: true`, а не создаст вторую заявку. Ключ — на пользователя, 24 часа; тот же ключ с другим телом — `422 idempotency_key_reused`; пока первый запрос выполняется — `409 idempotency_in_progress` |
| Номер запроса | каждый ответ несёт `X-Request-ID` (свой можно передать в запросе); у ошибки 500 он же в теле — по нему находится запись в логах |
| Старые адреса | фронтенд, собранный под прежний бэкенд, может звать `/api/...` без версии и `/assistant/...` (гостевая сессия, диалоги — те же консультации): бэкенд ведёт их на ручки `/api/v1`. В схеме API старых адресов нет |
| Демо-доступ | `DEMO_OPEN_ACCESS=true` (только локальный стенд): запрос без токена выполняется от имени тестовых учёток — кабинет клиента от собственника сценариев, `/bank/rules` и `/bank/audit` от аналитика, остальной `/bank` от менеджера; `POST /assistant/guest-session` выдаёт токен собственника. Выключен — `401` и `403 guest_session_disabled` |
| Лимит частоты | вход и регистрация — 10 в минуту с одного адреса, изменения — 60, чтение — 600 в минуту на пользователя; превышение — `429 rate_limited` и `Retry-After` (с) |

## 3. Вход

| Действие | Запрос | Ответ |
|---|---|---|
| Регистрация | `POST /api/v1/auth/register` `{email, password, full_name, phone?}` | 201, профиль |
| Вход | `POST /api/v1/auth/login` **form**: `username=<email>`, `password` | 200, `{access_token, token_type: "bearer"}` |
| Кто я | `GET /api/v1/auth/me` | `{id, email, full_name, role, phone, last_login_at, created_at}`; `role` — `client`, `manager` или `analyst` (какой кабинет показать) |

Пароль — от 8 символов и не длиннее 72 байт (около 36 символов кириллицей). Токен живёт 24 часа;
на `401 not_authenticated` или `invalid_token` — показать вход. Тестовые учётные записи всех
ролей — [TEST_DATA.md](TEST_DATA.md).

## 4. Свои данные и чужие

С компанией работают её участники: тот, кто её создал, — собственник; бухгалтера и сотрудника
пока заводят тестовые данные. **Чужие компании, заявки и консультации для фронтенда не
существуют**: их нет в списках, а прямое обращение по id даёт `404` (`company_not_found`,
`application_not_found`, `consultation_not_found`), как для несуществующих.

Права участника — в `membership.permissions` компании, кнопки заявки — в её поле `actions`:
показывайте только то, что пришло. Действие без права — `403` с объяснением
(`company_permission_denied`, `application_permission_denied`):

| Право | Собственник | Бухгалтер | Сотрудник |
|---|---|---|---|
| `view`, `prepare_application` — смотреть, готовить заявки, отвечать на уточнения | ✓ | ✓ | ✓ |
| `edit_profile` — менять профиль компании | ✓ | ✓ | — |
| `submit_application` — отправить или отозвать заявку | ✓ | с полномочием | с полномочием |
| `accept_offer`, `sign_documents`, `delete`, `manage_members` | ✓ | — | — |

## 5. Ручки

### 5.1. Компании

| Запрос | Что делает |
|---|---|
| `GET /api/v1/companies` | мои компании по алфавиту, с моей ролью в каждой |
| `GET /api/v1/companies/lookup?inn=…` | что знают о компании реестры: для формы «Добавить компанию» (см. ниже) |
| `POST /api/v1/companies` | добавить компанию: `{inn}` — остальное подставится; без ИНН — `{legal_form, name, activity}` (201) |
| `GET /api/v1/companies/{id}` | одна компания |
| `PATCH /api/v1/companies/{id}` | изменить переданные поля: `name`, `activity`, `employees_count`, `existing_debt`, `monthly_debt_payment`, `declared_annual_revenue`; `inn` — один раз, если его не было |
| `DELETE /api/v1/companies/{id}` | удалить вместе с показателями и консультациями (204); с заявками — нельзя |

```json
{
  "id": "5f0c…", "legal_form": "ooo", "name": "ООО «Северный Хлеб»", "activity": "Пекарня",
  "inn": "0003010712", "ogrn": "1190003010715", "registration_date": "2019-04-11", "business_age_months": 90,
  "okved": "10.71", "employees_count": 34, "existing_debt": 2400000, "monthly_debt_payment": 150000,
  "declared_annual_revenue": null, "created_at": "2026-10-20T10:00:00Z",
  "membership": {"role": "owner", "role_title": "Собственник или руководитель", "can_submit": true,
                 "permissions": ["accept_offer", "delete", "edit_profile", "…"]}
}
```

**Добавление по ИНН.** Сначала `GET /companies/lookup?inn=…` — в ответе название, форма бизнеса,
ОГРН, статус в реестре, стаж (`business_age_months`), ОКВЭД и вид деятельности словами, адрес,
руководитель, выручка за прошлый год и численность по данным ФНС, `already_in_bank` и
`warnings` — предупреждения простым языком (компания ликвидируется, есть налоговый долг, ФНС не
ответила). Затем `POST /companies {inn}`: реквизиты — из реестра, выручка и численность — из ФНС;
то, что клиент указал сам, важнее подставленного.

| Ответ | Что показать |
|---|---|
| `422 invalid_inn` | ошибка в номере (длина или контрольная цифра) — в `detail` |
| `422 company_not_in_registry` | такой компании нет в ЕГРЮЛ/ЕГРИП |
| `409 company_inn_taken` | компания уже обслуживается — пусть собственник добавит пользователя |
| `503 registry_unavailable` | реестр не ответил: можно повторить или ввести название и вид деятельности вручную (`POST {inn, name, activity}`) |

`name` уникально среди компаний пользователя: повтор — `409 company_name_taken`. У компании с ИНН
нельзя сменить форму бизнеса — `409 company_legal_form_locked`.

### 5.2. Дашборд

`GET /api/v1/companies/{id}/finances` — последние 6 месяцев с данными, от старого к новому:
выручка, прибыль, ПМкМ и рекомендуемая стратегия (`recommended_strategy`).

### 5.3. Консультации (ИИ-ассистент)

| Запрос | Что делает |
|---|---|
| `POST /api/v1/consultations` | новая консультация `{company_id?, title?}` (201) |
| `GET /api/v1/consultations` | мои консультации, новые сверху |
| `GET /api/v1/consultations/{id}`, `/messages` | консультация и история |
| `POST /api/v1/consultations/{id}/messages` | сообщение `{content}`; когда ассистент понял сумму, срок и цель, в `payload.recommendations` — подбор |
| `POST /api/v1/consultations/{id}/strategy` | кнопка стратегии `{strategy}` |
| `POST /api/v1/consultations/{id}/application` | **оформить заявку** `{product_slug}`: сумма, срок и цель — из диалога (201, заявка как в 5.7). Ассистент ещё не понял параметры — `409 loan_params_incomplete` |

Заглушка отвечает мгновенно; ИИ-модель — до 2 минут: таймаут запроса от 130 с. Модель не
ответила — отвечает встроенный ассистент с пометкой «ИИ-ассистент сейчас недоступен»,
`payload.fallback: true` у сообщения ассистента.

### 5.4. Подбор кредита

`POST /api/v1/companies/{id}/recommendations` `{amount, term_months, purpose, has_collateral?}`.
Ответ: `items` по убыванию `score` (`approval_probability`, `estimated_rate`, `monthly_payment`,
`total_overpayment`, карточка `product`) и `rejected` — продукты с причинами. В `reasons` — почему
продукт подходит (цель, сумма и срок, выручка, стаж), в `warnings` — что важно знать (выручка со
слов клиента, стаж неизвестен, долгое рассмотрение). Шанс одобрения (`rule_based_v1`) считается по
тем же правилам, что и решение по заявке: предварительный класс риска по профилю и лимиты кредитной
политики; сумма выше лимита — шанс ниже и предупреждение первым в `warnings`. Из выбранного варианта — черновик заявки:
`POST /companies/{id}/applications {product_slug, amount, term_months, purpose, has_collateral}`.

**Лимиты по стратегиям** (MVP) — `GET /api/v1/companies/{id}/recommendations/strategy-limits`:
три продукта стратегий по формулам бизнес-аналитика — экспресс-кредит (`express-loan`, «Найти
баланс»), оборотный (`working-capital`, «Выйти в плюс») и инвестиционный (`investment`, «Нарастить
выручку»). Считается по выручке и прибыли за последние 6 месяцев:

| Поле | Что это |
|---|---|
| `months`, `company_strategy` | сколько месяцев с данными (формулам нужно 6) и стратегия компании по ПМкМ |
| `grade`, `grade_source`, `score` | класс риска клиента A–E, откуда он (`application` — оценка последней заявки, `profile` — предварительная по профилю, до первой заявки) и скоринг S: A — 99, B — 66, C–E — 33 |
| `products[].available`, `checks` | доступен ли продукт и условия: `passed`, `failed`, `not_evaluated` (не мешает) |
| `term_months`, `rate`, `multiplier` | срок, ставка и множитель суммы из таблицы аналитика |
| `avg_profit`, `avg_revenue`, `total_revenue`, `profit_base` | P̄, R̄, выручка за 6 месяцев, расчётная база прибыли |
| `debt_burden`, `monthly_payment` | целевой ПДН, % и посильный платёж PMT |
| `limit_by_payment`, `limit_by_revenue`, `limit` | PMT × M, предел по выручке и «сумма до» — меньший, вниз до 10 000 ₽ |
| `displayed_load` | нагрузка для интерфейса: PMT / P̄ × 100 |
| `matches_company_strategy` | продукт совпадает со стратегией компании — его стоит показать первым |

Недоступный продукт — без сумм (`null`), причина — в `checks`. Условие по скорингу: экспресс-кредит —
S ≥ 66 (классы A и B), оборотный и инвестиционный — S = 99 (только класс A); платёж экспресс-кредита
у класса B — 26 % прибыли вместо 30 %. В карточке менеджера класс — из оценки этой заявки.
Формулы — `app/modules/recommendations/domain/strategy_limits.py`.

### 5.5. Каталог и калькулятор — без входа

- `GET /api/v1/credits/products?purpose=&product_type=&amount=`, `GET /api/v1/credits/products/{id}`.
- `POST /api/v1/calculator` `{amount, term_months, product_slug?, rate?, with_schedule?}` — платёж,
  полная сумма и переплата для нижней (`best`) и верхней (`worst`) границы ставки продукта; со своей
  ставкой `rate` они совпадают. `warnings` — если сумма или срок вне условий продукта, `schedule` —
  помесячный график (погашение, проценты, остаток).

### 5.6. Служебное

`GET /health` и `GET /ready` — **без** префикса `/api/v1`. Swagger — `/docs`.

### 5.7. Заявки

| Запрос | Что делает | Кто |
|---|---|---|
| `POST /api/v1/companies/{id}/applications` | черновик; можно сразу передать поля из подбора (201) | любой участник |
| `GET /api/v1/companies/{id}/applications` | заявки компании, новые сверху | любой участник |
| `GET /api/v1/applications/{id}` | заявка целиком + заголовок `ETag` | любой участник |
| `PATCH /api/v1/applications/{id}` | изменить поля (черновик или «Нужны уточнения»); `If-Match` — по желанию | `prepare_application` |
| `POST /api/v1/applications/{id}/submit` | отправить в банк | `submit_application` |
| `POST /api/v1/applications/{id}/resubmit` | вернуть дополненную заявку на проверку | `prepare_application` |
| `POST /api/v1/applications/{id}/escalate` | не устроило встречное предложение — попросить менеджера пересмотреть `{comment?}`; один раз на заявку | `submit_application` |
| `GET /api/v1/applications/{id}/decision/explanation` | решение банка простым языком: `{decision_id, text, source, fallback, generated_at}` (см. ниже) | любой участник |
| `POST /api/v1/applications/{id}/accept` | принять предложение банка; в ответе заявка уже «Документы готовы» | `accept_offer` |
| `POST /api/v1/applications/{id}/sign` | подписать договор и график (имитация) `{document_hashes: [sha256, …]}`; без хешей (`{}`) — текущие версии документов; в ответе — «Кредит выдан» | `sign_documents` |
| `POST /api/v1/applications/{id}/cancel` | отозвать `{reason?}` | `submit_application` |
| `POST /api/v1/applications/{id}/documents` | загрузить документ: form-поля `kind`, `file`, `title?` (201) | `prepare_application` |
| `GET /api/v1/applications/{id}/documents`, `/documents/{doc_id}` | список и скачивание | любой участник |
| `DELETE /api/v1/applications/{id}/documents/{doc_id}` | удалить загруженный клиентом файл (черновик или «Нужны уточнения», 204); документ банка — `409 document_not_deletable` | `prepare_application` |

Поля формы: `product_slug`, `amount`, `term_months`, `purpose`, `purpose_details`,
`has_collateral`, `details: {collateral: {type, description, value}, contact: {full_name, phone,
position}, comment}`. Данные компании в форму не вводятся — они берутся из профиля. В `PATCH`
переданные части `details` обновляются по отдельности, `null` очищает поле.

Что приходит в заявке — всё для экрана, без знания правил банка:

| Поле | Что это |
|---|---|
| `status` | `code`, `title`, `description` (что происходит), `next_step` (что делать клиенту), `stage`, `waiting_for` (от кого зависит), `is_final` |
| `progress` | шаги «Заявка → Проверка → Решение → Оформление → Итог» с состоянием `done`, `current`, `todo`, `skipped` |
| `actions` | что текущий пользователь может сделать сейчас: `submit`, `resubmit`, `cancel`, `edit`, `upload_document`… |
| `checklist` | в черновике и при уточнениях: `ready` и `issues` — что исправить, с полем (`field`) и текстом |
| `info_request` | в «Нужны уточнения»: что просит банк (`items`), комментарий и срок ответа (`deadline`) |
| `estimate` | ориентировочный платёж для нижней и верхней границы ставки продукта |
| `decision` | решение банка — после предодобрения или отказа (иначе `null`), см. ниже |
| `next_steps` | что дальше: текущий шаг (`current`, `deadline` — до какого времени нужно действие) и оставшийся путь до выдачи; у каждого — `title`, `description`, `waiting_for` (кто действует), `expected` (сколько обычно занимает) |
| `documents`, `history` | документы (`origin`: `client` или `bank`, `sha256`, `signed_at`) и история переходов: кто (`actor_title`), когда, что сделал |
| `version`, `expires_at`, `submitted_at` | версия для `If-Match`, срок действия клиента, время отправки |

**Отправка** проверяет форму: не выбран продукт, нет суммы, срок вне условий продукта, нет ИНН,
не хватает выручки или стажа — `422 application_incomplete` со списком `issues` (тот же, что
в `checklist`). После отправки банк сразу проверяет заявку, собирает сведения, оценивает риск
и принимает решение — в ответе уже итог:

| `status.code` | Что показать |
|---|---|
| `pre_approved` | `decision.offer` — условия как просили, срок действия `valid_until`; кнопка «Принять» (этап 6) |
| `pre_approved_with_changes` | `decision.offer.changes` — что изменилось и `reasons` — почему; «Принять» или «Попросить пересмотра» (`escalate`) |
| `rejected` | `decision.reasons` — причины простым языком, `decision.hints` — что улучшить |
| `needs_info` | `info_request.items` — что дополнить; затем `resubmit` |
| `manual_review` | заявку решает менеджер; итог появится в `decision` |
| `waiting_external` | внешний источник не ответил — банк повторит запрос сам, заявка не потеряется |

Клиент дополняет заявку (`PATCH`, документы) и вызывает `resubmit`; если что-то из запроса ещё
не добавлено (в том числе документ, который попросил банк) — `422 info_still_missing`.

`decision`: `outcome` (`approved`, `approved_with_changes`, `rejected`) и `outcome_title`,
`origin` (`auto` — кредитная политика, `manual` — менеджер) и `comment` менеджера, `offer`
(`product`, `amount`, `term_months`, `rate`, `monthly_payment`, `valid_until`, `changes`),
`reasons: [{code, text}]`, `hints: [str]`, `risk` (`score`, `grade` A–E, `is_partial`, `factors`
сначала самые весомые: `title`, `value_text`, `points`, `impact`, `explanation`, `hint`).

Статусы и переходы — [STATE_MACHINE.md](STATE_MACHINE.md). Действие, невозможное в текущем
статусе, — `409 invalid_transition`; заявку изменили, пока клиент смотрел старую версию, —
`412 version_mismatch` (с `If-Match`) или `409 application_changed`.

### 5.8. Рабочее место банка

Для `role` = `manager` и `analyst` (`GET /auth/me`); клиенту — `403 bank_staff_only`. Аналитик
видит всё, но действия — только у менеджера (`403 manager_only`). Черновиков банк не видит.

| Запрос | Что делает | Кто |
|---|---|---|
| `GET /api/v1/bank/applications?status=&assignee=&limit=` | очередь: по умолчанию `manual_review`, дольше всех ждущие сверху; `assignee` — `any`, `me`, `none`; `status` можно повторить | менеджер, аналитик |
| `GET /api/v1/bank/applications/{id}` | карточка + `ETag`: снимок профиля (`company`), ответы источников (`sources`), оценка с факторами (`risk`), расчёт политики (`proposal`), лимиты по стратегиям по снимку профиля (`strategy_limits`, как в 5.4), все решения с версией политики (`decisions`), документы, история с авторами, `actions` | менеджер, аналитик |
| `POST /api/v1/bank/applications/{id}/take` | взять в работу; `If-Match` — по желанию | менеджер |
| `POST /api/v1/bank/applications/{id}/decision` | решение (см. ниже); `If-Match` — по желанию | менеджер, взявший заявку |
| `GET /api/v1/bank/rules` | действующие правила скоринга и кредитной политики: `version`, `sha256`, текст файла | менеджер, аналитик |

Решение — `{outcome, comment, offer?, hints?, items?}`; `comment` (от 10 символов) увидит клиент:

| `outcome` | Что ещё передать | Статус заявки |
|---|---|---|
| `approve` | `offer.rate` — по желанию (иначе ставка из расчёта политики или верхняя граница продукта) | `pre_approved` |
| `approve_with_changes` | `offer: {product_slug?, amount?, term_months?, rate?}` — хотя бы одно отличие от заявки, в границах продукта; без `offer` — расчёт политики (`proposal`) | `pre_approved_with_changes` |
| `reject` | `hints` — по желанию (иначе подсказки автоматической оценки) | `rejected` |
| `request_info` | `items: [{document?, message}]`; без `items` — один пункт с текстом `comment`; с `document` (`bank_statement`…) клиент не отправит заявку снова без этого документа | `needs_info` |

Двое менеджеров не решат одну заявку: взять можно только свободную (`409 already_assigned`
с именем того, кто ведёт), решать — только свою (`409 not_assignee`), устаревшая версия —
`412 version_mismatch`, одновременные изменения — `409 application_changed`. Условия вне продукта,
нет пунктов запроса — `422 invalid_decision` со списком `issues`. После ответа на уточнения
заявка снова проходит конвейер и, если нужна ручная проверка, возвращается к тому же менеджеру.

**Оформление и выдача** — смоделированы, статусы и аудит настоящие:

1. `pre_approved` или `pre_approved_with_changes` → `POST /accept` (собственник, до `expires_at`).
   Банк сразу формирует договор и график платежей (`documents` с `origin: "bank"`, текст и CSV по
   условиям из `decision.offer`) — заявка «Документы готовы», срок подписи — в `expires_at`.
2. Клиент открывает документы (`GET /documents/{id}`) и подписывает: `POST /sign` с `sha256` обоих
   документов — подписывается ровно то, что он видел; документы изменились — `409 documents_changed`.
3. Банк выдаёт кредит (имитация): заявка «Кредит выдан», в истории — сумма и номер перевода.

Не успели — заявку закрывает воркер: `expired` с причиной в истории и уведомлением. Действие после
срока, но до закрытия, — `409 offer_expired` или `409 signature_expired`.

**Пересказ решения.** `GET /decision/explanation` — для `pre_approved*`, `rejected` и дальнейших
статусов; до решения — `409 decision_not_ready`. По умолчанию — шаблонный пересказ из полей
решения (`source: "template"`). С `EXPLAINER_BACKEND=ml` — пересказ ИИ-модели (`source: "model"`,
сохраняется, повторно модель не вызывается); модель не ответила за 20 с — шаблон и `fallback: true`.
Текст дополняет блок `decision`, а не заменяет его.

**Журнал аудита — только аналитику** (`403 analyst_only` остальным): `GET /api/v1/bank/audit?entity_type=&entity_id=&action=&before_id=&limit=`
— записи новые сверху: `actor` (`client`, `bank`, `system`), `actor_user_id`, `actor_role`, `action`
(`application.submit`, `enrichment.fetch`, `scoring.result`, `decision.auto`, `decision.manual`,
`application.assign`, `document.upload`, `company.update`…), `reason`, `data` (из какого статуса в какой,
версии и хеши правил, условия), `request_id`, `prev_hash`, `hash`; `action=application.` — все действия
с заявкой, `before_id` — следующая страница. `GET /api/v1/bank/audit/verify` — пересчитать цепочку
хешей: `{intact, checked, broken_at, last_hash}`.

### 5.9. Уведомления

Только в кабинете — без email и SMS. Клиент получает уведомления о своих заявках (кроме собственных
действий: о своей отправке автору не сообщаем), менеджеры — о заявках в очереди ручной проверки
(вернувшаяся после уточнений — тому, кто её ведёт).

| Запрос | Что делает |
|---|---|
| `GET /api/v1/notifications?unread_only=&limit=` | `{unread_count, items}`: `kind` (`action_required` — нужно действие, `status_changed`, `review_queue`), `title`, `body`, `application_id` (открыть заявку), `created_at`, `read_at` |
| `POST /api/v1/notifications/{id}/read` | отметить прочитанным; чужое — `404 notification_not_found` |
| `POST /api/v1/notifications/read-all` | отметить все: `{marked}` |

Новых уведомлений фронтенд узнаёт опросом `unread_count` (например, раз в 30 с) — push-канал в планах
([roadmap.md](roadmap.md)).

## 6. Ошибки

Формат `{code, detail}`; у `422 validation_error` ещё `errors: [{field, message}]`, у
`application_incomplete`, `info_still_missing` и `invalid_decision` — `issues: [{code, field, message}]`.
`detail` — готовый текст на русском.

| HTTP | `code` | Когда |
|---|---|---|
| 401 | `not_authenticated`, `invalid_token`, `invalid_credentials` | нет токена, токен испорчен или истёк, неверный пароль |
| 403 | `company_permission_denied`, `application_permission_denied`, `transition_forbidden` | роли не хватает прав; действие выполняет другой участник |
| 403 | `bank_staff_only`, `manager_only`, `analyst_only`, `client_only` | раздел банка — не для клиента; решения принимает менеджер; журнал аудита — аналитику; кабинет клиента — не для сотрудников банка |
| 404 | `company_not_found`, `application_not_found`, `consultation_not_found`, `credit_product_not_found`, `document_not_found`, `notification_not_found` | объекта нет **или он чужой** |
| 409 | `email_taken`, `company_name_taken`, `company_inn_taken`, `company_has_applications`, `company_legal_form_locked` | конфликт с данными |
| 409 | `invalid_transition`, `application_not_editable`, `application_changed`, `loan_params_incomplete` | действие не подходит к состоянию заявки или консультации |
| 409 | `already_assigned`, `not_assignee` | заявку ведёт другой менеджер; решает только взявший её |
| 409 | `idempotency_in_progress` | запрос с этим `Idempotency-Key` ещё выполняется — повторить через `Retry-After` |
| 409 | `offer_expired`, `signature_expired`, `documents_changed`, `decision_not_ready` | срок предложения или подписи прошёл; документы изменились после просмотра; решения ещё нет |
| 412 | `version_mismatch` | `If-Match` не совпал с версией заявки |
| 413 / 415 | `document_too_large`, `unsupported_document_type` | файл больше 5 МБ или не PDF/TXT/CSV/PNG/JPEG/XLSX |
| 400 | `consultation_company_required`, `invalid_idempotency_key` | стратегия или заявка из консультации без компании; ключ длиннее 128 символов или с пробелами |
| 422 | `validation_error`, `invalid_inn`, `company_not_in_registry`, `unknown_product`, `application_incomplete`, `info_still_missing`, `document_kind_not_allowed`, `empty_document`, `invalid_decision`, `idempotency_key_reused` | данные не прошли проверку |
| 429 | `rate_limited` | слишком много запросов — повторить через `Retry-After` секунд |
| 500 | `internal_error` | непредвиденная ошибка; в теле — `request_id` для поддержки |
| 502 | `ml_unavailable`, `ml_bad_response` | в ответах API не встречаются: если ИИ-модель не ответила, бэкенд отвечает без неё |
| 503 | `registry_unavailable` | реестр не ответил — можно ввести данные вручную |
| 404 / 405 | `path_not_found`, `method_not_allowed` | неверный адрес или метод |

## 7. Справочники

| `purpose` | Подпись |
|---|---|
| `cash_gap` | Кассовый разрыв |
| `working_capital` | Пополнение оборотных средств |
| `equipment` | Оборудование или транспорт |
| `real_estate` | Коммерческая недвижимость |
| `expansion` | Развитие бизнеса, новая точка |
| `tender` | Исполнение госконтракта |
| `refinancing` | Рефинансирование долга |
| `other` | Другая цель (опишите в `purpose_details`) |

| `strategy` | Карточка |
|---|---|
| `profitability` | Выйти в плюс |
| `growth` | Нарастить выручку |
| `balance` | Найти баланс |

Документы клиента (`kind`): `financial_statement` — бухгалтерская отчётность, `bank_statement` —
выписка по счёту, `collateral` — документы по залогу, `other`. `legal_form`: `ip` — ИП, `ooo` — ООО
(`ao` встречается только в условиях продуктов). `product_type`: `overdraft`, `express_loan`,
`working_capital`, `investment`, `business_card`, `leasing`, `government_program`.

## 8. Сценарий клиента

1. Вход или регистрация — `/api/v1/auth/*`.
2. Компания — `GET /api/v1/companies`; нет — `GET /companies/lookup?inn=…` → `POST /companies {inn}`.
3. Потребность и продукт — подбор `POST /companies/{id}/recommendations`, калькулятор
   `POST /calculator` или консультация с ассистентом.
4. Черновик — `POST /companies/{id}/applications` с выбранными параметрами (или из консультации).
5. Шаги формы — `PATCH /applications/{id}`; подсказки — в `checklist`.
6. Отправка — `POST /applications/{id}/submit`; статус и «что дальше» — в `status`.
7. Уточнения — `info_request` → `PATCH` и документы → `POST /applications/{id}/resubmit`.
8. Решение — `decision`: условия, причины, подсказки; простым языком —
   `GET /applications/{id}/decision/explanation`; встречное не устроило — `POST /applications/{id}/escalate`.
9. Оформление — `POST /applications/{id}/accept` → документы → `POST /applications/{id}/sign` с хешами.

Сценарий менеджера: `GET /bank/applications?assignee=none` → карточка → `take` → `decision`.
Сценарий аналитика: `GET /bank/applications?status=…` → карточка → `GET /bank/audit?entity_id=<заявка>`.

## 9. Экран → ручки

Какие ручки нужны каждому экрану. Роль из `GET /auth/me` решает, какой кабинет показать:
`client` — кабинет клиента, `manager` и `analyst` — кабинет банка. Кнопки действий над заявкой
показывайте по `actions` из ответа — их уже отфильтровали по статусу и правам пользователя.

### Кабинет клиента

| Экран | Ручки | Что показать |
|---|---|---|
| Вход и регистрация | `POST /auth/login`, `POST /auth/register`, `GET /auth/me` | ошибки входа — `401 invalid_credentials`, много попыток — `429` с `Retry-After` |
| Мои компании | `GET /companies`; добавить — `GET /companies/lookup?inn=` → `POST /companies {inn}` | роль в компании (`membership`), что подставится из реестров до сохранения |
| Компания (дашборд) | `GET /companies/{id}`, `GET /companies/{id}/finances`, `GET /notifications` (бейдж) | выручка и прибыль по месяцам, ПМкМ, стратегия, число непрочитанных уведомлений |
| Подбор кредита | `POST /companies/{id}/recommendations`, `GET /credits/products/{id}`, `POST /calculator` | продукты по рейтингу: шанс одобрения, ставка, платёж, `reasons`, `warnings`; неподходящие — с причинами |
| Лимиты по стратегиям | `GET /companies/{id}/recommendations/strategy-limits` | три продукта стратегий: доступен ли, «сумма до», платёж, нагрузка; продукт стратегии компании — первым |
| Консультация | `POST /consultations`, `GET /consultations/{id}/messages`, `POST …/messages`, `POST …/strategy`, `POST …/application` | ответы ассистента; карточки подбора из `payload.recommendations`; «Оформить заявку» — черновик по итогам диалога |
| Мои заявки | `GET /companies/{id}/applications` | номер, продукт, сумма, статус простым языком (`status.title`, `status.next_step`) |
| Форма заявки (шаги) | `POST /companies/{id}/applications` (с полями из подбора), `PATCH /applications/{id}` с `If-Match`, `POST …/documents`, `POST …/submit` | `checklist.issues` — что заполнить, с полем `field`; данные компании в форму не вводятся |
| Карточка заявки | `GET /applications/{id}` | `status`, `progress` (шкала), `next_steps` (что дальше и до какого срока), `history`, `documents`; кнопки — по `actions` |
| Нужны уточнения | `info_request` из карточки, `PATCH /applications/{id}`, `POST …/documents`, `POST …/resubmit` | что просит банк и до какого срока; `422 info_still_missing` — что ещё не добавлено |
| Решение банка | `decision` из карточки, `GET /applications/{id}/decision/explanation` | условия (`offer`, `changes`), причины, подсказки, вклад факторов (`risk.factors`); пересказ простым языком |
| Предложение | `POST /applications/{id}/accept`, `POST …/escalate`, `POST …/cancel` | срок действия (`offer.valid_until`); встречное — «Попросить пересмотра» (один раз) |
| Документы и подпись | `GET /applications/{id}/documents/{doc}`, `POST /applications/{id}/sign {document_hashes}` | договор и график (`origin: "bank"`); хеши — тех документов, что клиент открыл |
| Уведомления | `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all` | `action_required` — выделить, по нажатию — открыть заявку (`application_id`) |

Пока заявка в работе у банка (`status.waiting_for` — `system` или `bank`), обновляйте карточку
по уведомлениям или опросом раз в 10–30 с; после отправки и ответа на уточнения итог обычно уже
в ответе на сам запрос.

### Кабинет банка

| Экран | Ручки | Кто | Что показать |
|---|---|---|---|
| Очередь ручной проверки | `GET /bank/applications?assignee=none` (свободные), `?assignee=me` (мои), `?status=…` | менеджер, аналитик | компания, сумма, класс риска, причина ручной проверки, сколько ждёт |
| Карточка заявки | `GET /bank/applications/{id}` (+ `ETag`) | менеджер, аналитик | снимок профиля, ответы источников, оценка с факторами, расчёт политики (`proposal`), лимиты по стратегиям (`strategy_limits`), решения, документы, история; кнопки — по `actions` |
| Взять в работу | `POST /bank/applications/{id}/take` с `If-Match` | менеджер | `409 already_assigned` — кто уже ведёт заявку |
| Решение | `POST /bank/applications/{id}/decision` с `If-Match` | менеджер | форма: исход, обоснование (видит клиент), условия или пункты запроса; `422 invalid_decision` — что исправить |
| Правила | `GET /bank/rules` | менеджер, аналитик | версии, хеши и текст правил скоринга и кредитной политики |
| Журнал аудита | `GET /bank/audit?entity_id=…`, `GET /bank/audit/verify` | аналитик | кто, когда, что сделал и почему; цела ли цепочка хешей |
| Уведомления | `GET /notifications` | менеджер | новые заявки в очереди (`review_queue`) |
