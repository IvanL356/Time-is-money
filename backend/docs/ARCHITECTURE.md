# Архитектура бэкенда (монолитный MVP)

Из каких частей состоит бэкенд, как проходит запрос, как гостевая сессия отделяет диалоги
одного посетителя от другого и как монолит потом разделить на сервисы. Актуально на 21 октября 2026.

Связанные документы: [STRUCTURE.md](STRUCTURE.md) — папки и правила зависимостей,
[DATABASE.md](DATABASE.md) — схема БД и DDL, [RUN.md](RUN.md) — запуск и контейнер,
[API.md](API.md) — ручки для фронтенда, [ML_INTEGRATION.md](ML_INTEGRATION.md) — обмен с ИИ-моделью.

## 1. Коротко

- **Модульный монолит** на FastAPI: один процесс, один контейнер. Внутри — пять бизнес-модулей
  с чёткими границами и общее ядро.
- **Слоистая (Clean) архитектура** в каждом модуле: `api → application → domain`, снаружи —
  `infrastructure`. Правила зависимостей проверяет тест.
- **Гостевой вход вместо регистрации.** `POST /assistant/guest-session` выдаёт случайный токен; им
  открываются только свои диалоги. Компании, показатели и каталог — общие справочные данные,
  открыты без входа и только читаются.
- **Адреса — как во фронтенде**: чат и сессия под `/assistant/*`, справочные данные под `/api/*`.
- **Две базы данных**: core (гостевые сессии, компании, консультации) и catalog (кредитные
  продукты, ведёт Data). Это будущие границы сервисов.
- **ИИ подключается портами**: сервис `ai/` (правила + RuBERT) по HTTP; встроенная заглушка
  работает без модели.

## 2. Компоненты

```mermaid
flowchart TB
    subgraph CLIENT["Браузер"]
        FE["Web-кабинет (frontend/)<br/>Vite dev или nginx"]
    end

    subgraph MONO["Монолит · порт 8000"]
        MAIN["app/main.py — точка сборки<br/>CORS · ошибки {code, detail}<br/>/assistant/* · /api/* · /health · /ready · /docs"]

        subgraph MODULES["app/modules — бизнес-модули"]
            GU["guests<br/>гостевые сессии"]
            CO["companies<br/>компании, показатели,<br/>ПМкМ, стратегия"]
            CA["catalog<br/>кредитные продукты"]
            RE["recommendations<br/>подбор: требования, шансы,<br/>ставка, платёж"]
            CS["consultations<br/>чат с ассистентом, журнал подборов"]
        end

        CORE["app/core<br/>настройки, БД, ошибки"]
        INT["app/integrations/ml<br/>обмен с моделью: HTTP или файлы"]
    end

    subgraph STORE["Хранилища"]
        CORE_DB[("БД core<br/>guest_sessions · companies · company_finances<br/>consultations · consultation_messages<br/>recommendation_runs · recommendation_items")]
        CAT_DB[("БД catalog<br/>credit_products")]
    end

    AI["ИИ-ассистент ai/ · порт 8089<br/>сбор сведений, RuBERT, объяснение"]
    DATA["Data-специалист<br/>каталог и показатели компаний"]

    FE <-->|"/assistant/* · Bearer гостевой сессии"| MAIN
    FE <-->|"/api/* · без входа"| MAIN
    MAIN --> GU & CO & CA & RE & CS
    CS -->|"профиль компании"| CO
    CS -->|"подбор"| RE
    RE -->|"профиль компании"| CO
    RE -->|"продукты"| CA
    GU & CO & CS --> CORE_DB
    CA --> CAT_DB
    CS -->|"POST /chat"| INT
    INT --> AI
    AI -->|"GET /api/credits/products"| MAIN
    DATA -->|"SQL"| CORE_DB & CAT_DB
```

| Модуль | Отвечает за | Ручки | Таблицы | Зависит от |
|---|---|---|---|---|
| guests | гостевые сессии | `/assistant/guest-session` | `guest_sessions` | — |
| companies | компании, показатели, ПМкМ, стратегия (только чтение) | `/api/companies`, `/api/companies/{ref}`, `…/finances` | `companies`, `company_finances` | — |
| catalog | каталог кредитов (только чтение) | `/api/credits/products`, `…/{id}` | `credit_products` | companies (тип `LegalForm`) |
| recommendations | подбор кредита | `/api/companies/{ref}/recommendations` | — (расчёт) | companies, catalog |
| consultations | чат с ассистентом, совет по стратегии, журнал подборов | `/assistant/chats`, `…/messages`, `…/strategy` | `consultations`, `consultation_messages`, `recommendation_runs`, `recommendation_items` | companies, catalog, recommendations |

Ручки чата получают гостевую сессию через `CurrentGuest` модуля guests.

## 3. Слои модуля

```mermaid
flowchart LR
    API["api<br/>роутеры, схемы, правила доступа"] --> APP["application<br/>сценарии, порты, фасад модуля"]
    APP --> DOM["domain<br/>правила, значения, ошибки"]
    APP --> INF["infrastructure<br/>модели БД, запросы, адаптеры"]
    INF --> DOM
    API -.-> DOM
```

- **domain** — чистые правила: формула ПМкМ, правило стратегии, требования продуктов, оценка шансов
  без модели, разбор суммы и срока из текста, формат ответа для фронтенда (`consultations/domain/payload.py`).
  Без веба, БД и сети.
- **application** — сценарии («создать диалог», «подобрать кредит») и **порты**: `CreditScorer`,
  `AssistantAgent`. Функции `application/services.py` — публичный фасад модуля для соседей.
- **infrastructure** — таблицы, запросы, адаптеры к модели ML, хеш токена сессии.
- **api** — HTTP: адреса, схемы, правила доступа (`CurrentGuest`, `OwnedConsultation`, `CompanyByRef`).

Подробные правила — [STRUCTURE.md](STRUCTURE.md), раздел 3.

## 4. Путь запроса: сообщение в чате

```mermaid
sequenceDiagram
    autonumber
    participant F as Фронтенд
    participant A as consultations.api
    participant S as consultations.application
    participant C as companies.application
    participant G as ИИ-ассистент ai/
    participant R as recommendations.application
    participant DB as БД core

    F->>A: POST /assistant/chats/{id}/messages {content} + Bearer
    A->>DB: CurrentGuest: сессия по SHA-256 токена, не истекла?
    Note over A: нет — 401, фронтенд заводит новую сессию и повторяет
    A->>DB: OwnedConsultation: чат этой сессии?
    Note over A: чужой или нет — 404 chat_not_found
    A->>S: send_message
    S->>DB: сообщение пользователя
    S->>C: get_profile(company_id)
    C-->>S: профиль: вид деятельности, стаж, выручка, ПМкМ, стратегия
    S->>DB: COMMIT — соединение свободно, пока думает модель
    S->>G: POST /chat: история + профиль компании
    G-->>S: текст, extracted, stage, missing_fields, business
    opt известны сумма, срок и цель
        S->>R: recommend(заёмщик, кредит)
        R-->>S: продукты по рейтингу и отклонённые с причинами
    end
    S->>DB: ответ ассистента (agent, latency_ms, payload) и журнал подбора
    A-->>F: 200 {user_message, assistant_message}
```

Кнопка стратегии (`…/strategy`) проходит тот же путь: стратегия запоминается в диалоге, в историю
пишется «Выбираю стратегию «…»», ассистент отвечает советом. Диалог без компании (страница
«Кредитный ассистент») подбирает по тому, что клиент рассказал о бизнесе: заёмщик собирается из
`business` ответа модели, неизвестное не отклоняет продукт, а попадает в предупреждения карточки.

## 5. Гостевая сессия и изоляция диалогов

Регистрации нет: фронтенд при первом сообщении получает токен `POST /assistant/guest-session`
и хранит его в `sessionStorage`. Чужие диалоги закрыты на трёх рубежах:

| Рубеж | Где | Как работает |
|---|---|---|
| 1. Сессия | `guests/api/dependencies.py` (`CurrentGuest`) | токен ищется по SHA-256 среди неистёкших сессий; нет — 401 |
| 2. Правило доступа | `consultations/api/dependencies.py` (`OwnedConsultation`) и запросы репозитория | чат читается только `WHERE id = :id AND guest_session_id = :guest`; список — только свои |
| 3. База данных | `consultations.guest_session_id NOT NULL` + внешний ключ на `guest_sessions` | диалог без существующей сессии не записать даже прямым SQL |

Решения:

- **Токен — случайная строка, а не JWT.** Подписывать нечего: сессия — строка в базе, её можно
  отозвать удалением и не нужен секрет. В базе только хеш — утечка таблицы не открывает чаты.
- **Истёк — 401.** Фронтенд это умеет: сбрасывает токен, заводит новую сессию и новый чат и повторяет
  сообщение один раз. История старой сессии остаётся в базе для аналитики, но посетителю недоступна.
- **Чужое — как несуществующее: 404, а не 403.** Ответ «нет прав» подтвердил бы, что чат с таким id есть.
- **Компании общие и только читаются.** У гостя нет «своих» компаний: справочник ведёт Data
  (локально — демо-данные с кодами фронтенда `cafe`, `build`, `shop`). Ручек записи нет — 405.

Сценарии проверяют `tests/test_guests.py` и `tests/test_acl.py`.

## 6. Консультации вместо заявок

Модуль заявок удалён: банк не рассматривает их в MVP. Проверку требований продуктов
(`check_eligibility`) сохранили — она объясняет в подборе, почему продукт не подходит. Для аналитики:

- `consultations` и `consultation_messages` — журнал диалогов: о какой компании, что спросили, что
  ответил ассистент (заглушка или модель) и за сколько миллисекунд, какую стратегию выбрали;
- `recommendation_runs` и `recommendation_items` — каждый подбор в диалоге: с какими суммой, сроком,
  целью и залогом клиент пришёл и какие продукты получил на каких местах.

## 7. ИИ: порты и адаптеры

| Порт | Встроенная реализация | Модель ML | Переключатель |
|---|---|---|---|
| `AssistantAgent` — ответ в чате | `StubAgent` (`consultations/domain`) | `ModelAgent` (`consultations/infrastructure`), задача `chat` → сервис `ai/` | `ASSISTANT_BACKEND` |
| `CreditScorer` — шансы одобрения | `RuleBasedScorer` (`recommendations/domain`) | `ModelScorer`, задача `score` (у `ai/` модели нет) | `SCORER_BACKEND` |

Обмен — `app/integrations/ml`: конверт `{request_id, task, payload}` по `POST {ML_HTTP_URL}/{task}`
или через папку. Модель не ответила за 120 с — `502 ml_unavailable`, сообщение пользователя уже в
журнале. Сервис `ai/` сам читает каталог бэкенда, чтобы назвать продукты в тексте; карточки строит
бэкенд по тем же фильтрам. Контракт — [ML_INTEGRATION.md](ML_INTEGRATION.md).

## 8. Монолит → микросервисы

Сейчас: один процесс uvicorn, порт 8000; рядом — сервис `ai/` и фронтенд (Vite или nginx), см. [RUN.md](RUN.md).
План разделения, когда понадобится:

| Сервис | Модули | База | Что меняется при выносе |
|---|---|---|---|
| sessions | guests | core → своя `guest_sessions` | проверка токена — HTTP или в шлюзе |
| catalog | catalog | catalog (уже отдельная) | `catalog.application.list_products` у соседей заменяется HTTP-клиентом |
| scoring | recommendations | без своих таблиц | вызов `recommend()` становится HTTP; порт `CreditScorer` уже отделяет модель |
| companies | companies | core → свои `companies`, `company_finances` | фасад `get_company/get_profile` — HTTP |
| consultations | consultations | core → свои 4 таблицы | внешние ключи на сессии и компании заменяются проверкой через сервисы |

Шлюз маршрутизирует по префиксам `/assistant`, `/api/companies`, `/api/credits` — те же адреса,
что сейчас, фронтенд не меняется.

## 9. Открытые вопросы

1. **Настоящий вход.** В планах фронтенда — «реальная авторизация вместо guest-session». Тогда
   сессия получит владельца-пользователя, а диалоги гостя можно будет перенести к нему.
2. **Модель вероятности одобрения.** Скоринг — правила бэкенда; задача `score` ждёт модель ML.
3. Вопросы к аналитику прошлой версии остаются в силе: правило стратегии по ПМкМ, ПМкМ при убытке
   ([DATABASE.md](DATABASE.md)).
