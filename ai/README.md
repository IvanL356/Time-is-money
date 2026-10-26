# Виктор — локальный AI для кредитных стратегий

## Изменения по «Изменения ИИ.pdf», 24.10.2026

Основной `/chat` теперь работает в режиме **`CREDIT_CHAT_MODE=strategies`**.
Виктор поддерживает два сценария:

- **Помочь выбрать стратегию:** получает три готовых персональных расчёта backend,
  сравнивает доступные варианты и объясняет рекомендацию.
- **Обсудить калькулятор:** сравнивает пользовательский вариант с теми же расчётами;
  если выбор уже лучший, не предлагает сменить его без причины. Сумма выше лимита,
  другой срок/ставка/платёж явно отмечаются.

| Продукт | Стратегия |
|---|---|
| `express-loan` — Экспресс-кредит | `balance` — «Найти баланс» |
| `working-capital` — Оборотный кредит | `profitability` — «Выйти в плюс» |
| `investment` — Инвестиционный кредит | `growth` — «Нарастить выручку» |

Ручной опрос о сумме, сроке, форме бизнеса и залоге в основном чате убран.
Виктор просит выбрать компанию либо обновить недостающие показатели в кабинете.
Залог не запрашивается и не участвует в выборе. На посторонний вопрос помощник
мягко возвращает разговор к стратегии. Имя и роль помощника — Виктор.

### Откуда берутся условия и скоринг

Проверена свежая ветка **`backendV1`**, commit
`0e5432b` (полный hash — в `tests/fixtures/strategy_limits_v1.provenance.json`).
Источник — **`GET /api/v1/companies/{company_id}/recommendations/strategy-limits`**
с серверным Bearer JWT текущего пользователя и проверкой доступа к компании.
Ставки, сроки, лимиты, платежи, нагрузку и результаты проверок рассчитывает
backend. AI не повторяет формулы таблицы и не подменяет их генерацией.

У текущего API **общий скоринг клиента**, а не три разных рейтинга продуктов.
Поэтому Виктор не выдумывает отдельные оценки: после проверки доступности при
равенстве выбирает совпадение со стратегией компании, затем меньшую известную
нагрузку и фиксированный порядок. Причина выбора прямо написана в ответе.
Если backend передаст отдельный `products[].score` (0–1) для всех доступных
вариантов, первым становится максимальный рейтинг. Частичные рейтинги не
смешиваются с общим скорингом. Уверенность RuBERT не является рейтингом кредита
или вероятностью одобрения.

**Что ещё должен передать backend.** Сейчас его `ModelAgent` пересылает профиль,
стратегию и разрешает `need_data` только для заявок. Готовые `strategy_limits`
ещё не передаются. В AI уже поддержаны три способа: серверный snapshot в
`context.strategy_limits`, протокол `need_data/provided` для
`company.strategy_limits`, либо защищённый запрос по `company_id`.
Точная минимальная передача со стороны backend описана в [INTEGRATION.md](INTEGRATION.md).
В этой задаче исходники frontend/backend и их ветки не менялись. Без расчётов
Виктор честно сообщает об их отсутствии, не показывает фиктивные предложения.

### Как открыть модуль с формулами

Модуль находится в ветке **`backendV1`**, а не в `ai`:
[`app/modules/recommendations/domain/strategy_limits.py`](https://github.com/IvanL356/smart-credit-office-for-business/blob/backendV1/app/modules/recommendations/domain/strategy_limits.py).
Ссылка открывается с аккаунтом GitHub, которому доступен репозиторий.
Прочитать код из локального репозитория можно без переключения ветки:

```bash
git fetch origin
git show origin/backendV1:app/modules/recommendations/domain/strategy_limits.py
```

Точка входа — `calculate(revenues, profits, company_strategy=None, grade=None,
grade_source=None)`. Это чистая Python-функция: принимает месячные выручку и
прибыль (используются последние шесть месяцев), стратегию и оценку риска,
возвращает `StrategyLimits`. Сама функция не обращается к БД или HTTP;
вызывать её напрямую следует в Python-окружении backend.

Для AI предусмотрен доступ к готовым расчётам через API запущенного **backendV1**:

```bash
curl --fail-with-body \
  -H "Authorization: Bearer ${CREDIT_BACKEND_TOKEN}" \
  "${CREDIT_BACKEND_URL}/companies/${COMPANY_ID}/recommendations/strategy-limits"
```

Перед запуском задайте переменные окружения: `CREDIT_BACKEND_URL` — адрес backend
с окончанием `/api/v1`, `COMPANY_ID` — UUID компании, `CREDIT_BACKEND_TOKEN` — JWT
пользователя с доступом к этой компании. Это обычная авторизация backend;
отдельного ключа к формулам нет. Токен хранится на сервере в игнорируемом `.env`
и не передаётся в браузер или Git. Ответ — JSON с рассчитанными продуктами,
лимитами, ставками, сроками, платежами и проверками. Чужая компания возвращает
`404`, отсутствие действующей авторизации — `401`/`403`.

В старом backend из текущего локального launcher этого маршрута нет: для
проверки нужен именно backendV1. Подключение расчётов к чату описано в
[INTEGRATION.md](INTEGRATION.md).

### Калькулятор уже существующего frontendV1

Распознаётся его сообщение, которое backend уже передаёт как обычный текст:

> Рассчитал кредит: 1 500 000 ₽ на 24 месяца под 18,5%, платёж 75 000 ₽. Что скажешь?

Это **пользовательский сценарий**, не банковское предложение. Его параметры
сохраняются отдельно, не попадают в `extracted` и не запускают старый автоматический
подбор backend. Для новых интеграций есть типизированный `context.calculator`:

```json
{
  "product_slug": "express-loan",
  "amount": 100000,
  "term_months": 6,
  "rate": 21.5
}
```

Обычный свободный текст с суммой/сроком не возвращает старую анкету. `context.strategy`
поддерживает существующую кнопку выбора стратегии. Если калькулятор не привязан
к продукту, Виктор сравнит пользовательский сценарий с рекомендованным вариантом,
не выдавая его за выбранный банковский продукт.

### Локальная модель и запуск

**Qwen2.5-1.5B-Instruct Q4_K_M на CPU** пишет только короткую разговорную реплику.
Все финансовые значения и обоснование выбора формируются из проверенных данных
backend. Qwen не дообучалась, веса RuBERT не менялись; в новом сценарии RuBERT
не загружается и не нужен для повторного определения уже заданных трёх продуктов.
`/predict` остаётся отдельной диагностикой ранее обученного классификатора.
Нет Google, Gemini, внешних LLM API или новых экранов регистрации.

```bash
python3 scripts/local-stack.py up --build
```

Windows: `.\start-windows.cmd`, подробнее [WINDOWS.md](WINDOWS.md).
Тестер AI: http://127.0.0.1:18089/, сайт: http://127.0.0.1:18080/.
Сборка требует интернета; после установки Qwen работает внутри закрытой сети.
Локальный launcher пока использует **старый закреплённый backend integration**:
он не содержит API `backendV1` и не является подтверждением новой DB-интеграции.
Для подключения реального источника используйте контракт ниже и backendV1.
Поле `CREDIT_BACKEND_URL` включает `/api/v1`; серверные токены остаются в
игнорируемом `.env`. Ключи не помещаются в браузер или Git.

Тестер показывает источник разговорной реплики (`qwen2.5-1.5b-local` или
`deterministic`), а числовые условия всегда принадлежат backend. При ошибке,
обрезанном или небезопасном ответе Qwen остаётся явный резервный текст и
`question_error`. На странице без выбранной компании доступны знакомство и
общие подсказки; персональные расчёты должен передать доверенный backend.

### Проверки

24.10.2026: **843 теста прошли**, линтер без ошибок. Новая сборка прошла четыре
HTTP-сценария: три реплики доставлены от Qwen, одна заменена безопасным текстом
(`unsafe_guidance`). Время — 2,945–4,475 с; RuBERT не загрузился. Шесть исходников
в контейнере сверены с checkout по SHA256. Это разработческая проверка, не
независимая оценка качества. Предыдущий прогон выявил шутку без возврата к задаче;
теперь этот случай проверяется отдельно и не считается допустимой репликой.

```bash
PYTHONPATH=src python -m pytest -q
python scripts/verify-strategy-runtime.py --output .unlazy/pdf-ai-changes/runtime.json
python scripts/local-stack.py smoke
```

`--require-qwen` — дополнительный строгий флаг: при любом резервном тексте
верификатор завершится с кодом 1, даже если безопасный сценарий работает.

Последние две команды используют **синтетический snapshot**, полученный настоящей
функцией `calculate()` из закреплённой `backendV1`. Это проверка AI/HTTP, не живой
доступ к клиентской БД. Тестируются рейтинг/равенство, недоступные продукты,
калькулятор, отказ backend, `need_data`, отсутствие залога и повтор `request_id`.
Подключение backend описано в [INTEGRATION.md](INTEGRATION.md).

## Совместимость и архив прежнего intake

Основной чат — только два сценария выше. Ранее реализованный сбор анкеты доступен
только при явном `CREDIT_CHAT_MODE=intake` для старых диагностических стендов.
Старые тесты HTTP-интейка теперь выбирают этот режим явно; новые тесты проверяют
основной режим без классификатора и ручного опроса. Инструкции ниже относятся к
этому прежнему режиму, включая исторические замеры/проверки. Они не описывают
новый основной сценарий Виктора.

## Только AI и синтетический API каталога

Для отдельной проверки AI без полного банковского backend:

```bash
docker compose -f compose.ai.yaml -f deployment/compose.demo.yaml up --build
```

AI доступен на `http://127.0.0.1:8089`. `catalog-demo` — read-only синтетическая
фикстура профиля/каталога, **не backend команды и не полный кредитный продукт**.
Она не оформляет заявки и не моделирует весь банковский процесс.
В локальном демо входящий сервисный ключ не задан, поэтому тестовая страница
открывается без авторизации. Для открытой серверной установки включите ключ и
ограничьте доступ; секрет нельзя помещать в браузер. Пример:

```bash
curl --fail-with-body http://127.0.0.1:8089/chat/start \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"intro-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"context":{}}}'
```

Подробности фикстуры и её проверки: [deployment/README.md](deployment/README.md).
Без overlay можно запустить `docker compose -f compose.ai.yaml up --build` и
настроить свой каталог. Не передавайте секретный сервисный ключ браузеру;
защищённые вызовы профиля выполняет доверенный backend.

## Запуск Python без Docker

Зависимости и окружение лучше держать вне iCloud. Runtime-lock предназначен для
контейнерного Linux CPU; для локальной разработки используйте свой Python 3.13:

```bash
python3.13 -m venv ~/.cache/alfa-neural-runtime
~/.cache/alfa-neural-runtime/bin/pip install -r requirements-neural.txt
export PYTHONPATH=src
export CREDIT_DIALOGUE_BACKEND=local
export CREDIT_INTENT_BACKEND=transformer
export CREDIT_INTENT_DEVICE=cpu
export CREDIT_INTENT_THREADS=2
~/.cache/alfa-neural-runtime/bin/python -m credit_intent.app --backend transformer --port 8089
```

Чтобы читать продукты, задайте `CREDIT_CATALOG_URL`, например
`http://127.0.0.1:8000/api` для текущего монолита или адрес без `/api` для старого
`data_base`. Без каталога помощник прямо сообщает, что продукты не проверены;
выдуманных вариантов нет. Ключи для обычного локального диалога не требуются.
При необходимости заполните игнорируемый `.env` по [.env.example](.env.example)
и передайте его процессу через окружение: сервис сам `.env` не загружает.

`GET /health` возвращает `dialogue_backend`, `external_model_required`,
`inference_device`, `inference_threads`, `classifier_loaded`. Проверка здоровья
не загружает RuBERT: до готовности первого пакета `classifier_loaded` остаётся
`false`. В локальном режиме `external_model_required` равен `false`.

## API диалога и источники данных

Все запросы синхронные, JSON UTF-8; SSE не используется. Backend-конверт:
`{request_id, task: "chat", created_at, payload}` →
`{request_id, status, payload, error}`. Вводный `/chat/start` не требует сообщения
пользователя. `/chat` принимает всю историю, включая настоящее вводное сообщение.

| Отправитель → получатель | Метод и путь | Вход → выход | Авторизация |
|---|---|---|---|
| Backend → AI | `POST /chat/start` | `payload: {company_id?, context?}` → связный вводный запрос, `stage: collecting`, `missing_fields` | Необязательный Bearer `CREDIT_AI_API_KEY`; при UUID обязателен |
| Backend → AI | `POST /chat` | `payload.messages`, `context`, необязательный `company_id` → `content`, `extracted`, `business`, `stage`, `catalog?`, `profile?`, `assistant_backend` | Тот же сервисный ключ, если настроен |
| AI → backend | `GET /companies/{id}` | UUID → разрешённые поля компании | Серверный JWT `CREDIT_BACKEND_TOKEN` |
| AI → backend | `GET /companies/{id}/finances` | UUID → финансовые месяцы | Тот же JWT; после успешного GET компании |
| AI → backend | `GET /credits/products` | Query цели/типа продукта и суммы → записи каталога | Необязательный `CREDIT_CATALOG_TOKEN` |
| Диагностика → AI | `POST /predict` | `text`, `slots?`, `company_id?`, `consult`, `retrieve_products` → состояние сбора или категория/каталог | Сервисный ключ, если настроен |

В локальном режиме нет `POST` к Gemini или другим LLM. Python-сервис читает БД
через API своего backend и не составляет SQL. Каталог является единственным
источником ID, названий, сумм, сроков и ставок продуктов. Фильтры проверяют
явные сумму, срок кредита, стаж бизнеса, выручку, юрформу и залог; неизвестное
значение не заменяется нулём. Совпадение с фильтрами не означает одобрения.

### Начало диалога и ответ

Пример без ключей для обычного локального AI (для защищённой фикстуры добавьте
демонстрационный Bearer из предыдущего раздела):

```bash
curl --fail-with-body http://127.0.0.1:18089/chat/start \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"local-start-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"context":{}}}'
```

Обязательны цель, сумма и срок кредита. Форма, отрасль, выручка, стаж и залог
должны быть известны или явно обозначены пользователем как неизвестные.
Для цели, суммы и срока такой пропуск не допускается. Кредитный рейтинг
необязателен, не выводится из confidence и не блокирует подбор.

```json
{
  "request_id": "local-start-001",
  "status": "ok",
  "payload": {
    "content": "Расскажите, для какой цели нужен кредит, какая сумма требуется и на какой срок. Укажите форму и отрасль бизнеса, выручку, стаж и наличие залога. Можно ответить на всё сразу одним сообщением.",
    "extracted": {"amount": null, "term_months": null, "purpose": null},
    "business": {"legal_form": null, "industry": null, "annual_revenue": null, "business_age_months": null, "credit_rating": null},
    "stage": "collecting",
    "missing_fields": ["goal", "amount", "term_months", "legal_form", "industry", "revenue", "business_age_months", "collateral"],
    "unknown_fields": [],
    "assistant_backend": "local"
  },
  "error": null
}
```

Это пример формы ответа; локальный текст собирается правилами по действительно
недостающим полям. При частичном ответе сохраняются известные данные, помощник
спрашивает только об одном оставшемся поле. При `ready` запускается RuBERT;
неуверенная категория снова требует уточнить цель без GET каталога.

```bash
curl --fail-with-body http://127.0.0.1:18089/chat \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"local-message-002","task":"chat","created_at":"2026-10-21T09:01:00Z","payload":{"messages":[{"role":"user","content":"ООО, магазин, бизнесу 3 года, выручка 2 млн в месяц, без залога. Нужен 1 млн на закупку товара на 12 месяцев"}],"context":{}}}'
```

`payload.content` — объяснение по правилам, `extracted` — сумма/срок/цель,
`business` — известные сведения; `catalog` содержит найденные записи или явный
статус. `not_configured`, `unavailable`, `no_matches`, `needs_clarification`
не превращаются в вымышленный список. Советы по стратегии также формируются
локально по переданным фактам; новые финансовые показатели не генерируются.

### Профиль из БД по UUID

Регистрация в AI не нужна. В полном стенде backend передаёт проверенный снимок
`context.company`: внутренний вызов не требует прямого UUID-поиска или новых
ключей. Для другого серверного сценария поддерживается `payload.company_id`
на `/chat/start` и `/chat`, а на `/predict` — `company_id` рядом с `text`.

Для UUID-поиска настройте `CREDIT_BACKEND_URL`, настоящий JWT в
`CREDIT_BACKEND_TOKEN`, входящий `CREDIT_AI_API_KEY` и его Bearer-заголовок:

```bash
curl --fail-with-body http://127.0.0.1:8089/chat/start \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $CREDIT_AI_API_KEY" \
  -d '{"request_id":"profile-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"company_id":"a608ec8c-f30f-44ef-847d-2c16289bceae","context":{}}}'
```

До сбора данных AI читает профиль/финансы. Найденный профиль полностью заменяет
`context.company`; backend проверяет владельца по JWT. Уже известное не
спрашивается повторно. 404 компании даёт `profile.status: not_found`, очищает
старый снимок и запускает сбор сведений. 401/403, таймаут, неверный ответ дают
HTTP 502 без запуска диалога или модели. Частичный профиль не дополняется догадками.

`profile.missing_fields` описывает пробелы профиля; `payload.missing_fields` —
вопросы заявки. Отсутствующий необязательный рейтинг может быть в первом списке
и отсутствовать во втором. UUID определяет доверенный backend, не произвольный
текст пользователя; привилегированные токены не передаются браузеру. Полный
контракт и варианты backend: [INTEGRATION.md](INTEGRATION.md).

### Повтор и диагностический режим

Повтор тех же `request_id`, `task`, `payload` возвращает сохранённый ответ в
течение 24 часов, включая перезапуск процесса. GET профиля/каталога и inference
не повторяются; `created_at` может отличаться. Новое сообщение требует нового ID.
Изменение payload с прежним ID — HTTP 409; одновременный повтор — HTTP 425 с
`Retry-After: 2`. Ошибка не сохраняется как успех: запрос можно повторить.

`/predict` с `consult:true` (по умолчанию) использует тот же локальный сбор.
`consult:false` — явная диагностика, сразу запускающая классификатор; это не
первый автоматический шаг пользовательского чата. Отключить каталог можно
`retrieve_products:false`:

```bash
curl http://127.0.0.1:18089/predict \
  -H 'Content-Type: application/json' \
  -d '{"text":"Нужен 1 млн на закупку товара","consult":false,"retrieve_products":false}'
```

`/score` возвращает `status:error`, `scoring_model_not_configured`: в поставке нет
обученной модели вероятности одобрения. Для MVP используется объяснимый скоринг
backend по правилам, что допускается заданием. `/documents/classify` классифицирует
текстовые выдержки и checklist; это **не OCR** и не проверка подлинности документов.

## Проверки и лицензии

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/verify_neural_delivery.py
```

`test_local_intake.py`, `test_local_chat.py`, `test_local_adviser.py` проверяют
локальную цепочку и запрет удалённых LLM-вызовов. `test_profile_intake.py`,
`test_exchange.py`, `test_catalog.py` покрывают профиль, повторы, ошибки и условия
БД. `test_local_deployment.py` проверяет конфигурацию автономного AI-образа.
`verify_neural_delivery.py` сверяет хеши и прогнозы настоящего checkpoint;
это не замер общего потребления памяти контейнерного продукта.

Компоненты и ограничения перечислены в [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES).
Базовый `cointegrated/rubert-tiny2` распространяется по **MIT**, сохранённые
уведомление и model card находятся в [LICENSES](LICENSES). Данные обучения и
демонстрации синтетические; метрики не являются банковской валидацией.

Результаты реального прогона на VM 2 CPU / 2 GiB, память и ограничения:
[deployment/QWEN_RUNTIME_VERIFICATION.md](deployment/QWEN_RUNTIME_VERIFICATION.md).

## Режим разработки с внешней Gemini

**Не часть проверяемого локального решения.** PDF задания, стр. 11, разрешает
для LLM только открытые веса; закрытая Gemini этому условию не соответствует.
Прокси не меняет лицензию или расположение весов. По умолчанию он не вызывается;
при ошибке локальной обработки скрытого перехода к Gemini нет.

Для намеренной разработки вне сдаваемого runtime:

```bash
python3 scripts/install-google-proxy.py --source ~/.cache/alfa-gemini-proxy/discovery.json
python3 scripts/import-google-account.py --source ~/.cache/alfa-gemini-proxy/discovery.json
python3 scripts/start-google-proxy.py
export CREDIT_DIALOGUE_BACKEND=remote
export CREDIT_AGENT_BASE_URL=http://127.0.0.1:8317/v1
export CREDIT_AGENT_MODEL=gemini-3.8-flash-high
export CREDIT_AGENT_API_KEY="$(cat ~/.cache/alfa-gemini-proxy/api-key.txt)"
export CREDIT_AGENT_TIMEOUT_SECONDS=60
```

`discovery.json` — приватный экспорт одного уже авторизованного Antigravity IDE
аккаунта и его прокси. CLI OAuth-профиль не подходит. Установщик проверяет SHA256
CLIProxyAPI v8.0.32, импорт/запуск не меняют общий OmniRoute. Секреты и бинарник
остаются вне Git. Повторный импорт требует `--replace`; без него существующая
авторизация не затирается. Этот режим выполняет удалённый сбор и удалённое
объяснение после RuBERT/каталога, требует ключа и сетевого доступа. Изолированная
сеть основной Compose-сборки намеренно не предназначена для такого режима.

## Результаты обучения


| Модель | Accuracy на 125 новых запросах | Macro-F1 |
|---|---:|---:|
| Прежний RuBERT-tiny2 | 80,8% | 0,8086 |
| Дообученный RuBERT-tiny2 | **85,6%** | **0,8563** |
| LinearSVC | 74,4% | 0,7521 |

Обучение: 3075 примеров, 72 для настройки, выбрана эпоха 5 из 8.
Осталось 18 ошибок; из 10 отдельно проверенных неоднозначных фраз уточнение
включилось в 6 случаях. Это ограниченная авторская выборка, не гарантия качества
на реальных клиентах. Полный разбор: [RESULTS.md](data/evaluation/RESULTS.md).

Новый артефакт: `models/rubert-tiny2-v2/`; исходный checkpoint сохранён.
Параметры и хеши записаны в `models/rubert-tiny2-v2/metrics.json`.
Старый gold использовался для настройки и теперь считается development set.
Новый закрытый набор запечатан **до обучения**; его не используют для выбора
эпох, параметров и порогов. Данные составлены для проекта, не являются
обезличенной выборкой реальных клиентов. Метрики относятся только к этим наборам.

```bash
PYTHONPATH=src python scripts/prepare_neural_data.py
PYTHONPATH=src python -m credit_intent_transformer.train \
  --base-model ../ml-credit-intent-transformer/models/rubert-tiny2-intent \
  --out-dir models/new-run --epochs 8 --batch-size 32 --lr 1e-5
PYTHONPATH=src python scripts/evaluate_neural.py --help
PYTHONPATH=src python -m pytest -q
```

Для точного повторения обучения нужен исходный checkpoint по указанному пути
(его SHA256 есть в метриках); полное окружение — `requirements-training.lock`.
Выбор checkpoint и калибровка выполняются по `data/neural/dev.csv`.
Для новой итерации обучения нужен новый закрытый набор: опубликованный результат
проверки уже нельзя использовать как неизвестный тест.

Для прежней модели: `python -m credit_intent.app --backend linearsvc`.
Классификация документов `/documents/classify` сохранена.
