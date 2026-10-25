# Контракт и сборка локального AI

Основной режим — `CREDIT_DIALOGUE_BACKEND=local`: диалог и объяснение работают
по правилам, категорию определяет настоящий локальный RuBERT, условия берутся
из каталога. Внешняя LLM, её ключи и Google OAuth для этого режима не нужны.
Удалённый режим разработки описан отдельно в конце; он не соответствует
ограничению открытых весов LLM из PDF, стр. 11.

## Связка с backend и frontend

Сервис работает рядом с соседними папками рабочей копии — `../backend` (FastAPI) и `../frontend`
(Vue). Из корня рабочей папки:

```bash
python run-local.py setup
python run-local.py
```

Сайт — `http://127.0.0.1:5173`, backend — `http://127.0.0.1:8000/docs`, AI — `http://127.0.0.1:8089`.
То же в Docker: `docker compose up --build` в корне (сайт — `http://127.0.0.1:8080`, nginx
проксирует `/assistant/*` и `/api/*` на backend; AI и backend — во внутренней сети без выхода наружу).

```text
браузер → frontend → POST /assistant/chats/{id}/messages → backend
                                     backend → POST AI /chat {messages, context.company}
                                     AI      → GET backend /api/credits/products (каталог)
                     backend: подбор по своему каталогу и скорингу → карточки «Детали подбора»
```

- Регистрации нет: backend выдаёт гостевую сессию (`POST /assistant/guest-session`), AI о ней не
  знает и ключей не требует.
- Backend сам передаёт доверенный снимок компании в `context.company` (имя, юрформа, вид
  деятельности, стаж, выручка, 6 месяцев финансов, стратегия по ПМкМ) — прямой поиск по UUID
  связке не нужен, и сведения о компании у клиента повторно не спрашиваются.
- Backend: `ASSISTANT_BACKEND=ml`, `ML_TRANSPORT=http`, `ML_HTTP_URL=http://127.0.0.1:8089`
  (`http://ai:8089` в Docker), `SCORER_BACKEND=rule_based`. AI: `CREDIT_CATALOG_URL` —
  `http://127.0.0.1:8000/api` (`http://backend:8000/api` в Docker).
- Текст ответа AI называет продукты из того же каталога, по которому backend строит карточки, и
  фильтрует их по той же уточнённой цели (`extracted.purpose`), сумме, сроку и требованиям.

Прежняя сборка из закреплённых коммитов (`scripts/local-stack.py`, `compose.product.yaml`,
`product_runtime/`) опиралась на отсутствующую обёртку гостевой сессии и перенесена в
`legacy/pinned-stack/`. Отдельный AI с синтетической фикстурой каталога по-прежнему поднимает
`docker compose -f compose.ai.yaml -f deployment/compose.demo.yaml up --build` — см.
[deployment/README.md](deployment/README.md). В отдельном режиме AI имеет 1536 MiB и два CPU;
inference использует два потока.

## Порядок обработки

```text
POST /chat/start или /chat
  → проверить входящий ключ, если настроен
  → проверить request_id в SQLite: готовый повтор не запускает обработку
  → если есть company_id: GET профиля и финансов backend (связке не нужно: профиль приходит в context.company)
     найдено → полностью заменить снимок context.company
     404 компании → очистить снимок, собрать сведения у пользователя
     иная ошибка → HTTP 502, без локального inference
  → локально определить известные и недостающие поля
     collecting → связный вводный запрос или один уточняющий вопрос
     strategy → объяснимый совет по переданным финансовым фактам
     ready → локальный RuBERT определяет категорию
       неуверенность → уточнить цель, не обращаться в каталог
       уверенная цель → GET каталога → локальные фильтры → объяснение по правилам
```

Сбор и объяснение не являются LLM. Метаданные `assistant_backend: local` и
`agent.provider: local_rules`, `agent.model: null` явно показывают это.
RuBERT — модель категоризации, не генератор ответов и не банковский скоринг.
Никакого скрытого перехода в удалённую LLM при ошибке локальной обработки нет.

Обязательны цель, сумма и срок кредита. Для юрформы, отрасли, выручки, стажа и
залога принимаются известные значения или явный ответ пользователя, что он
не знает соответствующие сведения. Неизвестность сохраняется в `unknown_fields`,
условия продукта по этим сведениям не считаются подтверждёнными. Необязательный
кредитный рейтинг не блокирует подбор и не выдумывается из confidence.

## Настройки

| Переменная | Назначение |
|---|---|
| `CREDIT_DIALOGUE_BACKEND` | `local` по умолчанию; `remote` только для отдельной разработки |
| `CREDIT_INTENT_BACKEND` | `transformer` в основной поставке; прежний `linearsvc` доступен для диагностики |
| `CREDIT_INTENT_DEVICE` | `cpu` для воспроизводимого CPU-режима |
| `CREDIT_INTENT_THREADS` | Два потока в контейнерной поставке |
| `CREDIT_CATALOG_URL` | Адрес backend каталога: `http://127.0.0.1:8000/api` локально, `http://backend:8000/api` в Docker; без `/api` — для старого `data_base` |
| `CREDIT_CATALOG_TOKEN` | Необязательный Bearer каталога; текущий endpoint публичный |
| `CREDIT_CATALOG_TIMEOUT_SECONDS` | Таймаут каталога, по умолчанию 3 с, максимум 10 с |
| `CREDIT_BACKEND_URL` | Адрес профилей; при отсутствии используется `CREDIT_CATALOG_URL` |
| `CREDIT_BACKEND_TOKEN` | Серверный Bearer только для прямого UUID-поиска; связке не нужен |
| `CREDIT_BACKEND_TIMEOUT_SECONDS` | Таймаут GET профиля, по умолчанию 3 с, максимум 10 с |
| `CREDIT_AI_API_KEY` | Необязательный входящий Bearer; обязателен для запросов с `company_id` |
| `CREDIT_EXCHANGE_DB` | SQLite повторов; по умолчанию `~/.cache/alfa-credit-intent/exchange.sqlite3`, в контейнере `/data/exchange.sqlite3` |

AI сам не загружает `.env`. Для Python-разработки передайте настройки доверенного
локального файла окружению; рабочие ключи остаются в игнорируемом `.env` или
секретах деплоя. `.env.example` содержит только несекретный образец. В основной
локальной связке без UUID-поиска ключи не требуются.

`GET /health` не загружает модель; сообщает backend диалога, необходимость внешней
модели, устройство, потоки и `classifier_loaded`. Значение `status: ok` не
заменяет сквозной проверки API каталога и классификации.

## HTTP-контракты

HTTP синхронный, тела JSON UTF-8; потоковой выдачи/SSE нет. Входящий
`Content-Type: application/json`. Профиль и каталог читаются, SQL и изменения
компаний AI не выполняет. Swagger доступен на `/docs`, OpenAPI — `/openapi.json`.

| Вызов | Вход | Выход / доступ |
|---|---|---|
| `POST AI /chat/start` | ML-конверт, `task: chat`, payload с `context?`, `company_id?`, без messages | MLResponse, `stage: collecting`; связный текст всех недостающих сведений |
| `POST AI /chat` | ML-конверт, `messages` (1–30), `context?`, `company_id?`; хотя бы один user | MLResponse с `content`, `extracted` (сумма, срок, цель, залог), `goal`, `business`, `stage`, `missing_fields`, `unknown_fields`, `assistant_backend`, опциональными `catalog/profile` |
| `POST AI /predict` | `text`, `slots?`, `company_id?`, `consult`, `retrieve_products` | Тот же сбор при `consult:true`; прямой классификатор при явном `consult:false` |
| `GET backend /companies/{id}` | UUID в пути, серверный Bearer (текущий backend его не требует) | Разрешённые поля профиля, проверка владельца backend |
| `GET backend /companies/{id}/finances` | UUID, тот же Bearer | Финансовые месяцы; только после найденной компании |
| `GET backend /credits/products` | Query-параметры цели/типа и известной суммы | Массив настоящих записей каталога; необязательный Bearer каталога |
| `POST AI /score` | ML-конверт, `task: score` | HTTP 200 с `status:error`, `error:scoring_model_not_configured` |
| `POST AI /documents/classify` | Текстовая выдержка, intent?, already_uploaded? | Тип документа и checklist; не OCR и не проверка подлинности |

Конверт успешного ответа:

```json
{
  "request_id": "example-001",
  "status": "ok",
  "payload": {
    "content": "На какой срок нужен кредит?",
    "extracted": {"amount": 1000000, "term_months": null, "purpose": null, "has_collateral": null},
    "goal": null,
    "business": {"legal_form": "ooo", "industry": "Торговля", "annual_revenue": 24000000, "business_age_months": 36, "credit_rating": null},
    "stage": "collecting",
    "missing_fields": ["term_months"],
    "unknown_fields": [],
    "assistant_backend": "local"
  },
  "error": null
}
```

Вводное сообщение — связный текст без нумерации и маркеров. Оно предлагает
ответить сразу на всё. Полученный текст нужно сохранить как роль `assistant`;
последующие сообщения передаются в `/chat` с полной историей и новым ID.
Короткий ответ «на год» дополняет предыдущую цель. Известное повторно не
спрашивается. Ответ ассистента источником бизнес-фактов не является.

`extracted.has_collateral` — `true`/`false`, когда клиент сказал о залоге, иначе `null`: backend
проверяет по нему продукты, требующие залога. `goal` — цель словами клиента до классификации,
backend показывает её в «Деталях подбора». Сумма после слов «платёж»/«взнос» (сообщение
калькулятора сайта) не принимается за сумму кредита.

Поля `purpose` до классификации нет в смысле категории: значение `null`.
После уверенного RuBERT оно соответствует контракту backend:
`working_capital`, `cash_gap`, `refinancing` либо инвестиционной цели
`equipment`, `real_estate`, `expansion`. `confidence` не используется как
вероятность одобрения.

### Старт и сообщение

Пример для полного локального стенда, без UUID-поиска и ключей:

```bash
curl --fail-with-body http://127.0.0.1:18089/chat/start \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"intro-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"context":{}}}'
curl --fail-with-body http://127.0.0.1:18089/chat \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"message-002","task":"chat","created_at":"2026-10-21T09:01:00Z","payload":{"messages":[{"role":"user","content":"Нужен 1 млн на закупку товара на 12 месяцев"}],"context":{"company":{"name":"Магазин","legal_form":"ooo","activity":"Торговля","annual_revenue":24000000,"business_age_months":36,"has_collateral":false}}}}'
```

`context.company` — снимок доверенного backend. Поддерживаются имя, юрформа,
activity/industry, выручка, стаж, rating, has_collateral, business_size, месяцы
finances и recommended_strategy. Неизвестные поля не заполняются фиктивно.
`context.strategy` задаёт `profitability`, `growth` или `balance`; явный запрос
кредита не подменяется советом из ранее выбранной стратегии.

### Прямой поиск профиля по UUID

Это дополнительный серверный сценарий, не новая регистрация. На `/chat/start`
и `/chat` ID находится в `payload.company_id`; на `/predict` — рядом с `text`.
UUID выбирает backend в контексте компании пользователя, не свободный текст
чата. Входящий сервисный ключ и серверный Bearer backend имеют разные назначения
(текущий backend отдаёт компании без входа и Bearer игнорирует):

```bash
curl --fail-with-body http://127.0.0.1:8089/chat/start \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $CREDIT_AI_API_KEY" \
  -d '{"request_id":"profile-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"company_id":"a608ec8c-f30f-44ef-847d-2c16289bceae","context":{}}}'
```

AI эквивалентно выполняет:

```bash
curl --fail-with-body "$CREDIT_BACKEND_URL/companies/a608ec8c-f30f-44ef-847d-2c16289bceae" \
  -H 'Accept: application/json' -H "Authorization: Bearer $CREDIT_BACKEND_TOKEN"
curl --fail-with-body "$CREDIT_BACKEND_URL/companies/a608ec8c-f30f-44ef-847d-2c16289bceae/finances" \
  -H 'Accept: application/json' -H "Authorization: Bearer $CREDIT_BACKEND_TOKEN"
```

Найденный профиль полностью заменяет переданный `context.company`. 404 компании
очищает снимок и приводит к сбору неизвестного у пользователя. 404 только на
`/finances` допускается для старого API; 401/403 не игнорируются. Ответ проверяется
по whitelist и UUID, редиректы запрещены. Шесть месячных финансовых записей не
выдаются за годовую выручку. Стаж не вычисляется из `created_at` записи.

Для чата `profile` находится в `payload.profile`, для `/predict` — на верхнем
уровне. Он добавляется только при поиске по ID. В найденном профиле status —
`ok`, company — разрешённые поля; список `profile.missing_fields` относится к
пробелам профиля, а `payload.missing_fields` — к вопросам заявки. Пример отсутствия:

```json
{"status":"not_found","company":null,"missing_fields":["credit_rating","business_age_months"]}
```

| Ситуация | Результат |
|---|---|
| Компания не найдена | HTTP 200, `profile.status:not_found`; собрать неизвестные сведения |
| При ID ключ AI не настроен | HTTP 503, `detail:profile_lookup_requires_service_key` |
| Неверный/отсутствующий Bearer при настроенном ключе | HTTP 401, `detail:invalid_service_key` |
| Некорректный UUID или payload | HTTP 422 до внешних вызовов |
| Backend 401/403, таймаут, неверный JSON/UUID, редирект, неверная конфигурация | HTTP 502, `detail:backend_profile_unavailable`, без классификации |
| Каталог не настроен или недоступен | Явный catalog.status, без выдуманных продуктов |
| Некорректный режим диалога | Ошибка конфигурации; удалённого fallback нет |

Компании текущего backend — общий справочник без владельца, поэтому UUID-поиск
не раскрывает чужих данных; токены всё равно остаются на сервере и не выдаются
браузеру. HttpTransport backend не передаёт company_id: связка использует
внутренний снимок профиля `context.company`, UUID-поиск — для других серверных сценариев.

## Каталог, скоринг и состояние заявки

Каталог — единственный источник условий продуктов. Когда цель уточнена (`extracted.purpose`),
продукты отбираются по ней точно — так же, как backend строит карточки. Иначе интенты
сопоставляются так:
`working_capital` → purpose working_capital; overdraft → product_type overdraft;
refinance → purpose refinancing; investment → локальное объединение equipment,
real_estate, expansion. Известные срок, сумма, выручка, стаж, залог и юрформа
проверяются по ограничениям продуктов. Неизвестные условия не считаются
подтверждёнными. Статусы: `ok`, `no_matches`, `needs_clarification`,
`not_configured`, `unavailable`.

Локальное объяснение ссылается только на ID проверенных записей, цитирует их
названия и условия. Оно не сообщает, что заявка принята или кредит одобрен.
`stage:ready` означает готовность данных для подбора, не статус банковской заявки.
Состояние заявки, решение и дальнейшие этапы принадлежат backend продукта.

Скоринг backend по правилам допустим по PDF, стр. 14; сохраните
`SCORER_BACKEND=rule_based`. Если включить `ml`, backend получит от AI явный
`scoring_model_not_configured`, а не обученную вероятность. Числа rule_based
— демонстрационные эвристические оценки, не калиброванная банковская модель.

## Повторы и надёжность

Одинаковые `request_id`, task и payload возвращают тот же завершённый ответ
в течение 24 часов, включая перезапуск. Изменение created_at допустимо.
Обработчик и его GET/inference не повторяются; авторизация всё равно проверяется.
Другая фраза или payload требуют нового ID, иначе HTTP 409. Ещё выполняющийся
повтор получает HTTP 425 и Retry-After: 2. После падения процесса аренда
освобождается через 180 секунд. Ошибка обработки допускает явный повтор.
SQLite хранится вне Git или в томе /data; записи очищаются по TTL.

## Проверки и материалы

`tests/test_local_intake.py`, `test_local_chat.py`, `test_local_adviser.py`
проверяют локальный сценарий, недостающие поля и отсутствие LLM-вызовов.
`test_profile_intake.py`, `test_exchange.py`, `test_catalog.py` проверяют источники
профиля, фильтры и устойчивые повторы. `test_local_deployment.py` проверяет
контейнерную конфигурацию. `scripts/verify_neural_delivery.py` проверяет настоящие
веса и воспроизведение замороженных прогнозов. Сквозную цепочку проверяет запуск
`python run-local.py` в корне рабочей папки; контракт со стороны backend — его
`tests/test_ml_exchange.py`.

Компоненты, лицензии и смоделированные интеграции перечислены в
[THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES); исходная модель RuBERT-tiny2 — MIT.
Демонстрационные данные синтетические, не реальные клиенты и тарифы банка.

Результаты прогона на VM 2 CPU / 2 GiB: [deployment/VERIFICATION.md](deployment/VERIFICATION.md).

## Внешняя LLM только для разработки

`CREDIT_DIALOGUE_BACKEND=remote` намеренно включает прежний сбор и объяснение
через OpenAI-compatible `POST /v1/chat/completions`. Нужны
`CREDIT_AGENT_BASE_URL`, `CREDIT_AGENT_MODEL`, `CREDIT_AGENT_API_KEY`; ключ
отправляется только прокси. Ответ `choices[0].message.content` проверяется по
схеме, цитатам, полноте, категории и ID найденных продуктов. Ошибки дают явный
отказ, не автоматическое переключение другой модели.

Этот режим не входит в основную Compose-сборку и не соответствует правилу
открытых весов LLM (PDF, стр. 11) при использовании Gemini. Ключи, OAuth и
настройки аккаунта не коммитятся. Инструкция приватного CLIProxyAPI — в конце
README; основной локальный запуск её не требует.
