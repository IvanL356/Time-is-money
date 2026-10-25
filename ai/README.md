# Локальный помощник по кредитам для бизнеса

По умолчанию сервис работает **без внешней LLM, Google-аккаунта и API-ключей**.
Сведения собирает локальный диалог по правилам; затем настоящий дообученный
RuBERT определяет категорию запроса. Продукты и условия читаются из API каталога,
а локальные правила объясняют результат. Генеративная модель не имитируется:
`assistant_backend: local`, `agent.provider: local_rules`, `agent.model: null`.

Пять категорий: оборотные средства (`working_capital`), инвестиции (`investment`),
овердрафт, рефинансирование, консультация. Уверенность RuBERT — уверенность
категоризации, **не вероятность одобрения**. Банк принимает кредитное решение;
этот сервис не оформляет заявку, не подписывает документы и не выдаёт деньги.

## Архитектура

```text
Браузер → frontend → backend → AI /chat/start или /chat
                                ├─ проверенный профиль из context.company
                                │  или GET профиля по company_id (дополнительный режим)
                                ├─ локальный сбор недостающих сведений
                                └─ готовый пакет → локальный RuBERT
                                      → GET каталога backend → фильтры
                                      → объяснение по правилам и реальные ID продуктов
```

RuBERT работает внутри Python-процесса: веса читаются с диска, а не из внешнего
HTTP-сервиса. Обычный runtime обращается по сети только к настроенным API своего
backend/каталога. Загрузка и объяснение неполной заявки не вызывают RuBERT.
Невыбранная или неуверенно распознанная цель уточняется без поиска продуктов.

## Связка с сайтом и backend

Сервис работает вместе с соседними папками `../backend` и `../frontend`. Нужны Python 3.12+
и Node.js 20.19+. Из корня рабочей папки:

```bash
python run-local.py setup
python run-local.py
```

Сайт: **http://127.0.0.1:5173/** (backend — `:8000/docs`, AI — `:8089`). То же в Docker:
`docker compose up --build` в корне — сайт на **http://127.0.0.1:8080/**. Регистрации нет:
backend выдаёт гостевую сессию, передаёт AI историю диалога и снимок компании
(`context.company`), а AI читает каталог backend `GET /api/credits/products`. Скоринг backend
остаётся `rule_based`; AI не подменяет его вероятностями классификатора. Условия продуктов,
компании и финансы демонстрационные, **не действующие тарифы Альфа-Банка**. Контракт и
переменные — [INTEGRATION.md](INTEGRATION.md).

### Проверка сценария

Откройте «Кредитные продукты», нажмите подсказку «Нужны деньги на закупку товара» и ответьте
«1,5 млн на 12 месяцев, без залога». Сведения о компании помощник не спрашивает — их передал
backend. На странице «Кредитный ассистент» (без компании) можно сразу написать: «ООО, магазин,
бизнесу 3 года, выручка 2 млн в месяц, без залога. Нужен 1 млн на закупку товара на 12 месяцев».
После сбора данных локальная модель определяет категорию, а «Детали подбора» показывают карточки
backend. Первый подбор после старта — до ~20 с (загрузка RuBERT), дальше — доли секунды.

### Ресурсы

В корневом `docker-compose.yml` лимит памяти AI — 1536 MiB, backend — 512 MiB, веб-входа — 64 MiB.
В отдельном AI-стенде `compose.ai.yaml` лимит AI — 1536 MiB; у синтетического каталога — 96 MiB,
у HTTP-входа nginx — 48 MiB. Лимиты конфигурации не являются измерением: общий бюджет проверяется
на собранном стенде по памяти, нагрузке и холодному запуску. GPU не требуется: PyTorch ставится в
CPU-сборке, inference — два потока.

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
| AI → backend | `GET /companies/{id}` | UUID → разрешённые поля компании | Серверный Bearer `CREDIT_BACKEND_TOKEN` (текущий backend его не требует) |
| AI → backend | `GET /companies/{id}/finances` | UUID → финансовые месяцы | Тот же Bearer; после успешного GET компании |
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

Для UUID-поиска настройте `CREDIT_BACKEND_URL`, серверный Bearer в
`CREDIT_BACKEND_TOKEN`, входящий `CREDIT_AI_API_KEY` и его Bearer-заголовок.
Текущий backend отдаёт компании без входа (общий справочник), поэтому его токен
заголовок игнорирует; переменная остаётся явным включением этого режима:

```bash
curl --fail-with-body http://127.0.0.1:8089/chat/start \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $CREDIT_AI_API_KEY" \
  -d '{"request_id":"profile-001","task":"chat","created_at":"2026-10-21T09:00:00Z","payload":{"company_id":"a608ec8c-f30f-44ef-847d-2c16289bceae","context":{}}}'
```

До сбора данных AI читает профиль/финансы. Найденный профиль полностью заменяет
`context.company`. Уже известное не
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
[deployment/VERIFICATION.md](deployment/VERIFICATION.md).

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
